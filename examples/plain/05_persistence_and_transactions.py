"""
On-disk databases, transactions and read-only access.

Shows how to:

* create a database file in a temporary directory and reopen it later,
* group statements in an explicit ``BEGIN TRANSACTION`` ... ``COMMIT``,
* undo changes with ``ROLLBACK``,
* see that a failing statement aborts the open transaction,
* use a read-only transaction,
* open an existing database with ``read_only=True``,
* what happens when a second ``Database`` opens a file that is already open.

Only ``riag`` and the Python standard library are needed. The database lives in
a temporary directory that is removed at the end, so nothing is left behind.

Run it with::

    python examples/plain/05_persistence_and_transactions.py
"""

import tempfile
from pathlib import Path

import riag


def balances(conn: riag.Connection) -> dict[int, int]:
    """Return the current account balances keyed by account id."""
    return dict(conn.execute("MATCH (a:Account) RETURN a.id, a.balance"))


def transfer(conn: riag.Connection, source: int, target: int, amount: int) -> None:
    """Move money between two accounts using the statements of one transaction."""
    params = {"src": source, "dst": target, "amount": amount}
    conn.execute(
        "MATCH (a:Account {id: $src}) SET a.balance = a.balance - $amount", params
    )
    conn.execute(
        "MATCH (a:Account {id: $dst}) SET a.balance = a.balance + $amount", params
    )


def main() -> None:
    """Walk through persistence and transactions."""
    with tempfile.TemporaryDirectory() as tmp:
        # The ".riag" suffix is the convention for RiaGraph database files.
        path = Path(tmp) / "bank.riag"

        # 1. Create and fill an on-disk database ------------------------------
        with riag.Database(path) as db, riag.Connection(db) as conn:
            conn.execute(
                "CREATE NODE TABLE Account(id INT64, balance INT64, PRIMARY KEY (id))"
            )
            conn.execute(
                "CREATE (:Account {id: 1, balance: 100}), (:Account {id: 2, balance: 50})"
            )
            print("initial:             ", balances(conn))

            # 2. ROLLBACK discards everything done inside the transaction -------
            conn.execute("BEGIN TRANSACTION")
            transfer(conn, 1, 2, 30)
            print("inside transaction:  ", balances(conn))
            conn.execute("ROLLBACK")
            print("after ROLLBACK:      ", balances(conn))

            # 3. COMMIT makes the changes permanent -----------------------------
            conn.execute("BEGIN TRANSACTION")
            transfer(conn, 1, 2, 30)
            conn.execute("COMMIT")
            print("after COMMIT:        ", balances(conn))

            # 4. An error inside a transaction aborts it -------------------------
            conn.execute("BEGIN TRANSACTION")
            transfer(conn, 1, 2, 10)
            try:
                conn.execute(
                    "CREATE (:Account {id: 1, balance: 0})"
                )  # duplicate primary key
            except RuntimeError as exc:
                print("statement failed:     ", exc)
            # The whole transaction was rolled back, including the transfer.
            print("after failed tx:     ", balances(conn))
            try:
                conn.execute("COMMIT")
            except RuntimeError as exc:
                print("COMMIT afterwards:    ", exc)

            # 5. Read-only transactions reject writes ----------------------------
            conn.execute("BEGIN TRANSACTION READ ONLY")
            print("read-only tx sees:   ", balances(conn))
            try:
                conn.execute("CREATE (:Account {id: 9, balance: 0})")
            except RuntimeError as exc:
                print("write in read-only tx:", exc)
            # That error aborts the transaction as well, so there is nothing to COMMIT.

        print("files on disk:       ", sorted(p.name for p in Path(tmp).iterdir()))

        # 6. Reopen the database: the committed state was persisted ------------
        with riag.Database(path) as db, riag.Connection(db) as conn:
            print("after reopening:     ", balances(conn))

            # Only one read-write Database may have the file open at a time.
            try:
                riag.Database(path)
            except RuntimeError as exc:
                print(
                    "second open fails:   ",
                    str(exc).splitlines()[0].split(":")[0],
                    "...",
                )

        # 7. Read-only access ---------------------------------------------------
        with (
            riag.Database(path, read_only=True) as ro_db,
            riag.Connection(ro_db) as ro_conn,
        ):
            print("read-only database:  ", balances(ro_conn))
            try:
                ro_conn.execute("CREATE (:Account {id: 3, balance: 1})")
            except RuntimeError as exc:
                print("write rejected:       ", exc)

            # Several read-only databases can share the same file.
            with (
                riag.Database(path, read_only=True) as ro_db2,
                riag.Connection(ro_db2) as ro_conn2,
            ):
                print("second read-only open:", balances(ro_conn2))


if __name__ == "__main__":
    main()
