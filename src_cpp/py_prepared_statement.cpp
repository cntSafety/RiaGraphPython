#include "include/py_prepared_statement.h"

#include "binder/binder.h"
#include "planner/operator/logical_plan.h"

void PyPreparedStatement::initialize(py::handle& m) {
    py::class_<PyPreparedStatement>(m, "PreparedStatement")
        .def("get_error_message", &PyPreparedStatement::getErrorMessage)
        .def("is_success", &PyPreparedStatement::isSuccess)
        .def("close", &PyPreparedStatement::close);
}

void PyPreparedStatement::close() {
    state.reset();
}

py::str PyPreparedStatement::getErrorMessage() const {
    if (state == nullptr) {
        throw riag::common::RuntimeException("Prepared statement is closed.");
    }
    return state->ref().getErrorMessage();
}

bool PyPreparedStatement::isSuccess() const {
    if (state == nullptr) {
        throw riag::common::RuntimeException("Prepared statement is closed.");
    }
    return state->ref().isSuccess();
}
