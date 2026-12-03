"""
Parameterized queries and prepared statements.

Shows how to:

* pass values to a query with ``$name`` placeholders instead of formatting
  strings (safe against injection, and plans are cached by the connection),
* which Python types can be used as parameters,
* use ``IN $list`` and ``UNWIND $rows`` for bulk inserts,
* explicitly prepare a statement once and execute it many times.

Only ``riag`` and the Python standard library are needed.

Run it with::

    python examples/plain/02_parameters.py
"""

import datetime
import decimal
import uuid
import warnings

import riag


def main() -> None:
    """Demonstrate query parameters."""
    with riag.Database() as db, riag.Connection(db) as conn:
        conn.execute(
            "CREATE NODE TABLE Person(id INT64, name STRING, age INT64, PRIMARY KEY (id))"
        )

        # 1. Named parameters ------------------------------------------------
        # Pass a dict as the second argument; keys are the names without '$'.
        conn.execute(
            "CREATE (:Person {id: $id, name: $name, age: $age})",
            {"id": 1, "name": "Alice", "age": 30},
        )

        # execute() prepares the statement implicitly and caches it, so repeating
        # the same query text with different values is cheap.
        for person_id, name, age in [(2, "Bob", 25), (3, "Carol", 41), (4, "Dave", 35)]:
            conn.execute(
                "CREATE (:Person {id: $id, name: $name, age: $age})",
                {"id": person_id, "name": name, "age": age},
            )

        result = conn.execute(
            "MATCH (p:Person) WHERE p.age >= $min_age RETURN p.name ORDER BY p.name",
            {"min_age": 30},
        )
        print("age >= 30:", [row[0] for row in result])

        # 2. Lists and bulk inserts -------------------------------------------
        result = conn.execute(
            "MATCH (p:Person) WHERE p.id IN $ids RETURN p.name ORDER BY p.id",
            {"ids": [1, 3]},
        )
        print("ids in [1, 3]:", [row[0] for row in result])

        # UNWIND turns a list parameter (here a list of dicts) into rows.
        new_people = [
            {"id": 10, "name": "Erin", "age": 28},
            {"id": 11, "name": "Frank", "age": 52},
        ]
        conn.execute(
            "UNWIND $rows AS r CREATE (:Person {id: r.id, name: r.name, age: r.age})",
            {"rows": new_people},
        )
        print(
            "people now:",
            conn.execute("MATCH (p:Person) RETURN count(*)").get_next()[0],
        )

        # 3. Python types as parameters ---------------------------------------
        samples = {
            "int": 42,
            "float": 3.14,
            "str": "hello",
            "bool": True,
            "None (NULL)": None,
            "date": datetime.date(2024, 3, 15),
            "datetime": datetime.datetime(2024, 3, 15, 10, 30, 0),
            "datetime with tz": datetime.datetime(
                2024, 3, 15, 10, 30, 0, tzinfo=datetime.UTC
            ),
            "timedelta": datetime.timedelta(days=2, hours=3),
            "uuid.UUID": uuid.UUID("a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11"),
            "bytes": b"\x00\x01\xff",
            "list": [1, 2, 3],
            "list of str": ["a", "b"],
            "dict (STRUCT)": {"k": 1, "label": "x"},
        }
        print()
        print(f"{'Python value':<20} {'Cypher type':<14} round-tripped value")
        for label, value in samples.items():
            result = conn.execute("RETURN $v", {"v": value})
            (back,) = result.get_next()
            print(f"{label:<20} {result.get_column_data_types()[0]:<14} {back!r}")

        # Python ints are bound with the narrowest integer type that fits (42 is
        # INT8 above), so arithmetic on two small parameters can overflow. Cast
        # to INT64 explicitly when you compute with parameters.
        try:
            conn.execute("RETURN $x * $x", {"x": 100})
        except RuntimeError as exc:
            print("\nexpected error:", exc)
        result = conn.execute(
            "RETURN CAST($x AS INT64) * CAST($x AS INT64)", {"x": 100}
        )
        print("with CAST:", result.get_next()[0])

        # decimal.Decimal binds as DECIMAL(precision, scale) taken from the value
        # itself, so exact amounts survive the round trip (a float would not).
        result = conn.execute("RETURN $v, typeof($v)", {"v": decimal.Decimal("19.99")})
        print("Decimal parameter:", result.get_next())

        # 4. Explicit prepared statements -------------------------------------
        # conn.prepare() is deprecated in favour of passing the query string to
        # execute() (which caches the plan for you), but it still works and can
        # be handy to pre-validate a query.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            statement = conn.prepare(
                "MATCH (p:Person) WHERE p.age > $age RETURN count(*)"
            )
        print("\nprepared ok:", statement.is_success())
        for age in (20, 30, 40, 60):
            count = conn.execute(statement, {"age": age}).get_next()[0]
            print(f"  people older than {age}: {count}")


if __name__ == "__main__":
    main()
