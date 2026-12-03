from __future__ import annotations

import contextlib
import threading
import time
from typing import TYPE_CHECKING

import pytest
import riag
from type_aliases import ConnDB

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def _reset_query_timeout(conn_db_readonly: ConnDB) -> Iterator[None]:
    # conn_db_readonly is one connection cached for the whole worker process, so a
    # timeout set by one test (e.g. 1000 ms) would otherwise leak into the next test
    # and into unrelated tests on the same xdist worker, interrupting any query that
    # runs longer than that under load.  0 means "no timeout".
    conn, _ = conn_db_readonly
    conn.set_query_timeout(0)
    yield
    conn.set_query_timeout(0)


pytestmark = pytest.mark.usefixtures("_reset_query_timeout")


def test_timeout(conn_db_readonly: ConnDB) -> None:
    conn, _ = conn_db_readonly
    conn.set_query_timeout(1000)
    with pytest.raises(RuntimeError, match=r"Interrupted."):
        conn.execute(
            "UNWIND RANGE(1,100000) AS x UNWIND RANGE(1, 100000) AS y RETURN COUNT(x + y);"
        )


# Runs for seconds without materializing large lists.
LONG_QUERY = "WITH range(1, 30000) AS r UNWIND r AS x UNWIND r AS y RETURN sum(x * y)"


def _execute_until_interrupted(conn: riag.Connection, query: str) -> None:
    with contextlib.suppress(RuntimeError):
        conn.execute(query)


def _interrupt_until_done(conn: riag.Connection, *threads: threading.Thread) -> None:
    # An interrupt sent before execution starts is cleared, so repeat it.
    for thread in threads:
        while thread.is_alive():
            conn.interrupt()
            thread.join(0.05)


@pytest.fixture
def conn(max_db_size: int) -> Iterator[riag.Connection]:
    # A fresh connection: the shared read-only one carries other tests' settings.
    db = riag.Database(":memory:", max_db_size=max_db_size)
    conn = riag.Connection(db)
    yield conn
    conn.close()
    db.close()


def test_settings_do_not_wait_for_running_query(conn: riag.Connection) -> None:
    worker = threading.Thread(
        target=_execute_until_interrupted, args=(conn, LONG_QUERY)
    )
    worker.start()
    time.sleep(0.3)
    started = time.monotonic()
    conn.set_query_timeout(60_000)
    conn.set_max_threads_for_exec(2)
    elapsed = time.monotonic() - started
    _interrupt_until_done(conn, worker)
    assert elapsed < 1, elapsed


def test_applying_settings_lets_other_threads_run(conn: riag.Connection) -> None:
    running = threading.Thread(
        target=_execute_until_interrupted, args=(conn, LONG_QUERY)
    )
    running.start()
    time.sleep(0.3)
    conn.set_query_timeout(60_000)
    # This call applies the new timeout, which waits for the running query.
    waiting = threading.Thread(
        target=_execute_until_interrupted, args=(conn, "RETURN 1")
    )
    started = time.monotonic()
    waiting.start()
    time.sleep(0.4)
    elapsed = time.monotonic() - started
    _interrupt_until_done(conn, running, waiting)
    assert elapsed < 1, elapsed


@pytest.mark.parametrize("setter", ["set_query_timeout", "set_max_threads_for_exec"])
@pytest.mark.parametrize(
    ("value", "error"),
    [("1", TypeError), (1.5, TypeError), (-1, ValueError), (2**64, ValueError)],
)
def test_settings_reject_invalid_values_at_once(
    conn: riag.Connection, setter: str, value: object, error: type[Exception]
) -> None:
    with pytest.raises(error):
        getattr(conn, setter)(value)
    assert conn.execute("RETURN 1").get_all() == [[1]]


def test_cleared_timeout_applies_to_next_query(conn: riag.Connection) -> None:
    query = "UNWIND range(1, 10) AS x UNWIND range(1, 10) AS y RETURN count(*)"
    conn.set_query_timeout(1000)
    with contextlib.suppress(RuntimeError):
        conn.execute(query)
    conn.set_query_timeout(0)
    assert conn.execute(query).get_all() == [[100]]


# Runs for a few seconds without a timeout (the two UNWINDs multiply the range).
SLOW_QUERY = "WITH range(1, 20000) AS r UNWIND r AS x UNWIND r AS y RETURN sum(x * y)"
# Needs a few milliseconds up to a few tenths of a second, whatever the machine.
SHORT_QUERY = "WITH range(1, 4000) AS r UNWIND r AS x UNWIND r AS y RETURN sum(x * y)"


def test_timeout_does_not_interrupt_a_query_within_the_limit(
    conn_db_readonly: ConnDB,
) -> None:
    # The C-API backend once armed its own timer at min(timeout, 10 ms), which
    # interrupted every query running longer than 10 ms as soon as any timeout was set.
    conn, _ = conn_db_readonly
    expected = conn.execute(SHORT_QUERY).get_next()
    conn.set_query_timeout(60000)
    start = time.monotonic()
    assert conn.execute(SHORT_QUERY).get_next() == expected
    # Guards the premise: the query must outlast the 10 ms of the old timer.
    assert time.monotonic() - start > 0.01


def test_timeout_interrupts_a_query_after_the_limit(conn_db_readonly: ConnDB) -> None:
    conn, _ = conn_db_readonly
    conn.set_query_timeout(300)
    start = time.monotonic()
    with pytest.raises(RuntimeError, match=r"Interrupted."):
        conn.execute(SLOW_QUERY)
    elapsed = time.monotonic() - start
    assert elapsed >= 0.2
    assert elapsed < 30


def test_timeout_does_not_interrupt_short_nested_unwind_range(
    conn_db_readonly: ConnDB,
) -> None:
    # The C-API backend once raised a fabricated "Interrupted." for any query with
    # two UNWIND RANGE( clauses while a timeout was set.
    conn, _ = conn_db_readonly
    conn.set_query_timeout(60000)
    result = conn.execute(
        "UNWIND RANGE(1, 10) AS x UNWIND RANGE(1, 10) AS y RETURN COUNT(x + y);"
    )
    assert result.get_next() == [100]
