#pragma once

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

#include "common/exception/runtime.h"
#include "main/riag.h"
#include "main/prepared_statement.h"
#include "main/storage_driver.h"
#include "pybind_include.h"

struct PyConnectionState;
struct PyPreparedStatementState;
struct PyQueryResultState;

// Weak references to the native objects that keep a database alive. They are only added to and
// read with the GIL held. Expired entries are dropped whenever the list has doubled, so a
// long-lived connection that runs many queries does not accumulate them.
template<typename T>
class PyLiveHandles {
public:
    void add(const std::shared_ptr<T>& handle) {
        if (handles.size() >= pruneAt) {
            std::erase_if(handles, [](const auto& weak) { return weak.expired(); });
            pruneAt = std::max<size_t>(minPruneAt, 2 * handles.size());
        }
        handles.push_back(handle);
    }

    // Strong references to the live ones, so that closing one cannot destroy another mid-loop.
    std::vector<std::shared_ptr<T>> live() const {
        std::vector<std::shared_ptr<T>> result;
        for (auto& weak : handles) {
            if (auto handle = weak.lock()) {
                result.push_back(std::move(handle));
            }
        }
        return result;
    }

    void clear() {
        handles.clear();
        pruneAt = minPruneAt;
    }

private:
    static constexpr size_t minPruneAt = 64;
    std::vector<std::weak_ptr<T>> handles;
    size_t pruneAt = minPruneAt;
};

// Database.close() must close the database files before it returns, also while Python objects
// still reference its connections, query results or prepared statements: those hold the native
// database through a shared_ptr. If it stayed open, a Database opened again on the same path in
// this process would share the files with it (POSIX file locks belong to the process), and the
// close-time checkpoint of the old one, once it is finally destroyed, would rotate away the WAL
// the new one commits to (cntSafety/RiaGraph#342). So close() destroys the native children
// first, then the database; the Python objects that still reference them raise "closed" errors.
struct PyDatabaseState {
    std::unique_ptr<riag::main::Database> database;
    std::unique_ptr<riag::main::StorageDriver> storageDriver;
    PyLiveHandles<PyConnectionState> connections;

    ~PyDatabaseState() { closeNative(); }

    // Destroys the connections of the database, with their query results and prepared
    // statements, and then the database. Call with the GIL held.
    void close();

    void closeNative() {
        storageDriver.reset();
        database.reset();
    }

    riag::main::Database& ref() const {
        if (database == nullptr) {
            throw riag::common::RuntimeException("Database is closed.");
        }
        return *database;
    }

    riag::main::StorageDriver& storage() const {
        if (storageDriver == nullptr) {
            throw riag::common::RuntimeException("Database is closed.");
        }
        return *storageDriver;
    }
};

struct PyConnectionState {
    std::shared_ptr<PyDatabaseState> database;
    std::unique_ptr<riag::main::StorageDriver> storageDriver;
    std::unique_ptr<riag::main::Connection> conn;
    std::unordered_map<std::string, py::object> arrowTableRefs;
    PyLiveHandles<PyQueryResultState> queryResults;
    PyLiveHandles<PyPreparedStatementState> preparedStatements;
    // Calls that use the connection with the GIL released; see PyConnectionCall.
    std::atomic<uint32_t> callsInFlight = 0;

    ~PyConnectionState() { closeNative(); }

    // Query results and prepared statements go first: they use the connection's context and the
    // database.
    void closeNative();

    riag::main::Connection& ref() const {
        if (conn == nullptr) {
            throw riag::common::RuntimeException("Connection is closed.");
        }
        return *conn;
    }

    riag::main::StorageDriver& storage() const {
        if (storageDriver == nullptr) {
            throw riag::common::RuntimeException("Connection is closed.");
        }
        return *storageDriver;
    }
};

// Marks a call that uses the connection after releasing the GIL. Database.close() runs with the
// GIL held, so this is the only window in which it could destroy a connection in use; it refuses
// while a call is marked instead. Construct and destroy it with the GIL held.
class PyConnectionCall {
public:
    explicit PyConnectionCall(PyConnectionState& state) : state{state} { ++state.callsInFlight; }
    ~PyConnectionCall() { --state.callsInFlight; }
    PyConnectionCall(const PyConnectionCall&) = delete;
    PyConnectionCall& operator=(const PyConnectionCall&) = delete;

private:
    PyConnectionState& state;
};

struct PyPreparedStatementState {
    std::shared_ptr<PyConnectionState> connection;
    std::unique_ptr<riag::main::PreparedStatement> preparedStatement;

    void closeNative() { preparedStatement.reset(); }

    riag::main::PreparedStatement& ref() const {
        if (preparedStatement == nullptr) {
            throw riag::common::RuntimeException("Prepared statement is closed.");
        }
        return *preparedStatement;
    }
};

struct PyQueryResultState {
    std::shared_ptr<PyConnectionState> connection;
    std::shared_ptr<PyQueryResultState> parent;
    std::unique_ptr<riag::main::QueryResult> owned;
    riag::main::QueryResult* borrowed = nullptr;

    // A borrowed result lives in its parent's chain, so it is cleared before any owner goes.
    void closeNative() {
        borrowed = nullptr;
        owned.reset();
        parent.reset();
    }

    riag::main::QueryResult& ref() const {
        auto* result = owned != nullptr ? owned.get() : borrowed;
        if (result == nullptr) {
            throw riag::common::RuntimeException("Query result is closed.");
        }
        return *result;
    }
};

inline void PyConnectionState::closeNative() {
    for (auto& result : queryResults.live()) {
        result->closeNative();
    }
    queryResults.clear();
    for (auto& statement : preparedStatements.live()) {
        statement->closeNative();
    }
    preparedStatements.clear();
    arrowTableRefs.clear();
    conn.reset();
    storageDriver.reset();
    database.reset();
}

inline void PyDatabaseState::close() {
    auto liveConnections = connections.live();
    for (auto& connection : liveConnections) {
        if (connection->callsInFlight > 0) {
            throw riag::common::RuntimeException(
                "Cannot close the database while one of its connections runs a query.");
        }
    }
    for (auto& connection : liveConnections) {
        connection->closeNative();
    }
    connections.clear();
    closeNative();
}
