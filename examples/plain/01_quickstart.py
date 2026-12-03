"""
Quickstart: schema, inserts, queries and iterating over results.

Shows how to:

* open an in-memory database and a connection (as context managers),
* create node and relationship tables,
* insert data with CREATE and MERGE,
* read data back with MATCH and iterate over the rows,
* inspect column names and types, and get rows as dictionaries.

Only ``riag`` and the Python standard library are needed.

Run it with::

    python examples/plain/01_quickstart.py
"""

import riag


def main() -> None:
    """Build a tiny social graph and query it."""
    # ":memory:" (or no path at all) creates a transient in-memory database.
    # Both Database and Connection can be used as context managers, which
    # closes them (and any open query results) when the block ends.
    with riag.Database(":memory:") as db, riag.Connection(db) as conn:
        print(f"RiaGraph version {riag.__version__}")

        # 1. Schema ---------------------------------------------------------
        conn.execute(
            "CREATE NODE TABLE Person(name STRING, age INT64, PRIMARY KEY (name))"
        )
        conn.execute(
            "CREATE NODE TABLE City(name STRING, population INT64, PRIMARY KEY (name))"
        )
        conn.execute("CREATE REL TABLE Follows(FROM Person TO Person, since INT64)")
        conn.execute("CREATE REL TABLE LivesIn(FROM Person TO City)")

        # 2. Inserts --------------------------------------------------------
        # CREATE always creates a new node (and fails on a duplicate primary key).
        conn.execute(
            "CREATE (:Person {name: 'Alice', age: 30}), (:Person {name: 'Bob', age: 25})"
        )
        # MERGE creates the node only if it does not exist yet, so it is safe to repeat.
        for _ in range(2):
            conn.execute("MERGE (:Person {name: 'Carol', age: 41})")
        conn.execute("MERGE (:City {name: 'Oslo', population: 700000})")

        conn.execute(
            "MATCH (a:Person {name: 'Alice'}), (b:Person {name: 'Bob'}) CREATE (a)-[:Follows {since: 2020}]->(b)"
        )
        conn.execute(
            "MATCH (b:Person {name: 'Bob'}), (c:Person {name: 'Carol'}) CREATE (b)-[:Follows {since: 2022}]->(c)"
        )
        conn.execute(
            "MATCH (p:Person), (c:City {name: 'Oslo'}) CREATE (p)-[:LivesIn]->(c)"
        )

        # 3. Queries --------------------------------------------------------
        result = conn.execute("MATCH (p:Person) RETURN p.name, p.age ORDER BY p.name")

        # Column names and types are available on the result.
        print("columns:", result.get_column_names())
        print("types:  ", result.get_column_data_types())
        print("rows:   ", result.get_num_tuples())

        # A QueryResult is an iterator; each row is a list of Python values.
        for name, age in result:
            print(f"  {name} is {age}")

        # The same pattern, written with has_next()/get_next().
        result = conn.execute(
            "MATCH (a:Person)-[f:Follows]->(b:Person) RETURN a.name, b.name, f.since"
        )
        while result.has_next():
            follower, followed, since = result.get_next()
            print(f"  {follower} follows {followed} since {since}")

        # get_all() collects the remaining rows into a list.
        print(conn.execute("MATCH (p:Person) RETURN count(*)").get_all())

        # rows_as_dict() switches the result to dict rows keyed by column name.
        result = conn.execute(
            "MATCH (p:Person) RETURN p.name AS name, p.age AS age ORDER BY age"
        )
        for row in result.rows_as_dict():
            print(" ", row)

        # Results can be used as context managers to release them early.
        with conn.execute(
            "MATCH (p:Person) WHERE p.age > 28 RETURN p.name ORDER BY p.name"
        ) as older:
            print("older than 28:", [row[0] for row in older])

        # Errors are raised as Python exceptions (RuntimeError).
        try:
            conn.execute("CREATE (:Person {name: 'Alice', age: 99})")
        except RuntimeError as exc:
            print("expected error:", exc)

    # Without ``with`` you would close explicitly: conn.close(); db.close()


if __name__ == "__main__":
    main()
