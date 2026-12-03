"""
Database.close() closes the database for real, also while connections, query results and
prepared statements of it are still referenced (cntSafety/RiaGraph#342).

It used to drop only its own reference to the native database. The connections kept it alive
with its files open, a Database opened again on the same path in the same process shared the
files with it, and when the old native database was finally destroyed, its close-time checkpoint
rotated away the WAL the new one had committed to: the commit was lost and the next CHECKPOINT
put the database into a panic state.

Each scenario runs in its own interpreter, since a regression crashes or corrupts the process.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

PRELUDE = """
import gc, sys, threading, time
import riag

path = sys.argv[1]


def one(conn, query):
    result = conn.execute(query)
    return result.get_next()[0] if result.has_next() else None


def expect_error(what, call, *fragments):
    try:
        call()
    except RuntimeError as e:
        assert any(f in str(e) for f in fragments), (what, str(e))
        print("RAISED", what, "|", e)
    else:
        raise AssertionError(what + " did not raise")


def setup():
    db = riag.Database(path)
    conns = [riag.Connection(db) for _ in range(3)]
    conns[0].execute("CREATE NODE TABLE T(id INT64, v INT64, PRIMARY KEY (id))")
    conns[0].execute("UNWIND range(1, 10) AS i CREATE (:T {id: i, v: i})")
    return db, conns
"""

SCENARIOS = {
    # The reported sequence: the old connections go only after a commit on the reopened database.
    "commit_after_reopen_survives": """
db, conns = setup()
old_result = conns[1].execute("MATCH (n:T) RETURN n.id ORDER BY n.id")
db.close()
db2 = riag.Database(path)
w = riag.Connection(db2)
w.execute("BEGIN TRANSACTION")
w.execute("MATCH (n:T {id: 6}) SET n.v = 600")
w.execute("COMMIT")
del conns, old_result, db
gc.collect()
w.execute("CHECKPOINT")
assert one(w, "MATCH (n:T {id: 6}) RETURN n.v") == 600
w.close()
db2.close()
db3 = riag.Database(path)
value = one(riag.Connection(db3), "MATCH (n:T {id: 6}) RETURN n.v")
print("VALUE", value)
assert value == 600, value
""",
    # Reopening while the old objects are still referenced, and using them afterwards.
    "use_after_close_raises": """
db, conns = setup()
result = conns[0].execute("MATCH (n:T) RETURN n.id ORDER BY n.id")
assert result.get_next() == [1]
with pytest_warns():
    statement = conns[2].prepare("MATCH (n:T) RETURN count(*)")
db.close()
db2 = riag.Database(path)
riag.Connection(db2).execute("MATCH (n:T {id: 1}) SET n.v = 100")
expect_error("execute", lambda: conns[0].execute("RETURN 1"), "Database is closed")
expect_error("execute prepared", lambda: conns[2].execute(statement), "Database is closed")
expect_error("get_next", result.get_next, "the parent database is closed")
expect_error("has_next", result.has_next, "the parent database is closed")
expect_error("get_as_df", result.get_as_df, "the parent database is closed")
expect_error("is_success", statement.is_success, "Database is closed")
expect_error("new connection", lambda: riag.Connection(db), "Database is closed")
# Closing them again is a no-op, in any order.
for _ in range(2):
    result.close()
    statement.close()
    for c in conns:
        c.close()
    db.close()
del conns, result, statement, db
gc.collect()
assert one(riag.Connection(db2), "MATCH (n:T {id: 1}) RETURN n.v") == 100
print("OK")
""",
    # close() releases the file lock: another process can open the path at once.
    "lock_released": """
import subprocess
db, conns = setup()
result = conns[0].execute("MATCH (n:T) RETURN n.id")
db.close()
code = "import riag, sys; c = riag.Connection(riag.Database(sys.argv[1])); print(c.execute('MATCH (n:T) RETURN count(*)').get_next()[0])"
out = subprocess.run([sys.executable, "-c", code, path], capture_output=True, text=True)
print("CHILD", out.returncode, out.stdout.strip(), out.stderr.strip()[-300:])
assert out.returncode == 0 and out.stdout.strip() == "10"
print("OK", conns, result)
""",
    # A query running on another thread is interrupted, and close() returns once it has left.
    "query_in_flight_on_another_thread": """
db, conns = setup()
LONG_QUERY = "WITH range(1, 60000) AS r UNWIND r AS x UNWIND r AS y RETURN sum(x * y)"
outcome = []

def run():
    try:
        conns[1].execute(LONG_QUERY)
        outcome.append("finished")
    except RuntimeError as e:
        outcome.append(str(e))

worker = threading.Thread(target=run)
worker.start()
time.sleep(0.3)
started = time.monotonic()
db.close()
print("CLOSE", time.monotonic() - started)
worker.join()
print("OUTCOME", outcome[0])
db2 = riag.Database(path)
assert one(riag.Connection(db2), "MATCH (n:T) RETURN count(*)") == 10
print("OK")
""",
    # Reading a result on another thread while the database closes: the read finishes or raises.
    "result_read_on_another_thread": """
db, conns = setup()
conns[0].execute("UNWIND range(11, 200000) AS i CREATE (:T {id: i, v: i})")
result = conns[1].execute("MATCH (n:T) RETURN n.id, n.v")
outcome = []
started = threading.Event()

def read():
    rows = 0
    try:
        while result.has_next():
            result.get_next()
            rows += 1
            if rows == 1000:
                started.set()
        outcome.append(f"read {rows}")
    except RuntimeError as e:
        outcome.append(str(e))
    started.set()

worker = threading.Thread(target=read)
worker.start()
started.wait()
db.close()
worker.join()
print("OUTCOME", outcome[0])
assert outcome[0].startswith("read") or "closed" in outcome[0], outcome
db2 = riag.Database(path)
assert one(riag.Connection(db2), "MATCH (n:T) RETURN count(*)") == 200000
print("OK")
""",
    # From a UDF, close() would wait for the query that runs the UDF: it raises instead.
    "close_from_a_udf": """
db, conns = setup()
conn = conns[0]
errors = []

def closer(x: int) -> int:
    try:
        db.close()
    except RuntimeError as e:
        errors.append(str(e))
    return x

conn.create_function("closer", closer)
conn.execute("UNWIND range(1, 3) AS i RETURN closer(i)").get_all()
print("ERRORS", errors)
assert errors and all("from a UDF" in e for e in errors), errors
assert not db.is_closed
assert one(conn, "MATCH (n:T) RETURN count(*)") == 10
db.close()
print("OK")
""",
    # Also from a folded UDF, which runs on the calling thread below the connection's call.
    "close_from_a_folded_udf": """
db, conns = setup()
conn = conns[0]
errors = []

def closer(x: int) -> int:
    try:
        db.close()
    except RuntimeError as e:
        errors.append(str(e))
    return x

conn.create_function("closer", closer)
conn.execute("RETURN closer(1)").get_all()
print("ERRORS", errors)
assert errors and all("from a UDF" in e for e in errors), errors
assert not db.is_closed
db.close()
print("OK")
""",
    # The context manager closes the database with its live connections, too.
    "context_manager_then_reopen": """
with riag.Database(path) as db:
    conn = riag.Connection(db)
    conn.execute("CREATE NODE TABLE T(id INT64, PRIMARY KEY (id))")
    conn.execute("CREATE (:T {id: 1})")
    result = conn.execute("MATCH (n:T) RETURN n.id")
assert conn.is_closed and result.is_closed
with riag.Database(path) as db2:
    c2 = riag.Connection(db2)
    c2.execute("CREATE (:T {id: 2})")
    c2.execute("CHECKPOINT")
    assert one(c2, "MATCH (n:T) RETURN count(*)") == 2
print("OK")
""",
}

PYTEST_WARNS = """
import contextlib, warnings

@contextlib.contextmanager
def pytest_warns():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        yield
"""


def run_scenario(tmp_path: Path, scenario: str) -> subprocess.CompletedProcess[str]:
    script = textwrap.dedent(PRELUDE) + PYTEST_WARNS + SCENARIOS[scenario]
    try:
        return subprocess.run(
            [sys.executable, "-c", script, str(tmp_path / "db")],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"{scenario}: hung")


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_database_close(tmp_path: Path, scenario: str) -> None:
    if scenario == "lock_released" and sys.platform == "win32":
        pytest.skip(
            "the read-only lock check is not run on Windows (see test_database_close)"
        )
    proc = run_scenario(tmp_path, scenario)
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-3000:]
    if scenario == "query_in_flight_on_another_thread":
        close_seconds = float(proc.stdout.split("CLOSE")[1].split()[0])
        assert close_seconds < 5, close_seconds
        assert "OUTCOME finished" not in proc.stdout, proc.stdout


def test_pybind_native_close_destroys_children(tmp_path: Path) -> None:
    """The native module's Database.close() takes down what still references it."""
    script = textwrap.dedent("""
        import gc, sys
        from riag._backend import get_pybind_module

        pybind = get_pybind_module()
        if pybind is None:
            raise SystemExit(77)
        path = sys.argv[1]
        db = pybind.Database(path)
        conn = pybind.Connection(db)
        conn.query("CREATE NODE TABLE T(id INT64, PRIMARY KEY (id))")
        conn.query("UNWIND range(1, 10) AS i CREATE (:T {id: i})")
        result = conn.query("MATCH (n:T) RETURN n.id; RETURN 2;")
        child = result.getNextQueryResult()
        statement = conn.prepare("MATCH (n:T) RETURN count(*)")
        db.close()
        for what, call in [
            ("query", lambda: conn.query("RETURN 1")),
            ("hasNext", result.hasNext),
            ("child hasNext", child.hasNext),
            ("is_success", statement.is_success),
            ("execute", lambda: conn.execute(statement)),
        ]:
            try:
                call()
            except RuntimeError as e:
                assert "closed" in str(e), (what, str(e))
            else:
                raise AssertionError(what + " ran on a closed database")
        # The files are closed although conn, result, child and statement are alive.
        db2 = pybind.Database(path)
        c2 = pybind.Connection(db2)
        c2.query("CREATE (:T {id: 11})")
        c2.query("CHECKPOINT")
        del conn, result, child, statement, db
        gc.collect()
        c2.query("CREATE (:T {id: 12})")
        c2.query("CHECKPOINT")
        r = c2.query("MATCH (n:T) RETURN count(*)")
        assert r.getNext() == [12], "rows lost"
        print("OK")
        """)
    proc = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "db")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode == 77:
        pytest.skip("pybind extension is not available")
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-3000:]
