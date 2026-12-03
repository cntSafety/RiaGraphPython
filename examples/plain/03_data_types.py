"""
How Cypher data types map to Python values.

Shows how to:

* read scalar types (INT, DOUBLE, STRING, BOOL, NULL) and temporal types
  (DATE, TIMESTAMP, INTERVAL) as Python objects,
* read UUID, DECIMAL and BLOB values,
* read nested types: LIST, fixed-size ARRAY, STRUCT and MAP,
* store typed values in a table and read them back,
* get nodes, relationships and paths back as plain dictionaries.

Only ``riag`` and the Python standard library are needed.

Run it with::

    python examples/plain/03_data_types.py
"""

import riag


def show(conn: riag.Connection, label: str, query: str) -> None:
    """Run a single-value query and print the Cypher type and the Python value."""
    result = conn.execute(query)
    (value,) = result.get_next()
    cypher_type = result.get_column_data_types()[0]
    print(f"{label:<10} {cypher_type:<14} {type(value).__name__:<10} {value!r}")


def main() -> None:
    """Print how each Cypher type shows up in Python."""
    with riag.Database() as db, riag.Connection(db) as conn:
        print(f"{'example':<10} {'Cypher type':<14} {'Python':<10} value")

        # 1. Scalars --------------------------------------------------------
        show(conn, "INT64", "RETURN 42")
        show(conn, "DOUBLE", "RETURN 3.14")
        show(conn, "STRING", "RETURN 'hello'")
        show(conn, "BOOL", "RETURN true")
        show(conn, "NULL", "RETURN null")  # NULL is None in Python
        show(conn, "INT8", "RETURN CAST(5 AS INT8)")
        show(conn, "UINT16", "RETURN CAST(5 AS UINT16)")
        show(conn, "FLOAT", "RETURN CAST(2.5 AS FLOAT)")
        show(
            conn,
            "INT128",
            "RETURN CAST(170141183460469231731687303715884105727 AS INT128)",
        )

        # 2. Temporal types -------------------------------------------------
        show(conn, "DATE", "RETURN DATE('2024-03-15')")  # datetime.date
        show(
            conn, "TIMESTAMP", "RETURN TIMESTAMP('2024-03-15 10:30:00')"
        )  # datetime.datetime
        show(
            conn, "INTERVAL", "RETURN INTERVAL('3 days 4 hours')"
        )  # datetime.timedelta
        show(conn, "date math", "RETURN DATE('2024-03-15') + INTERVAL('10 days')")

        # 3. UUID, DECIMAL, BLOB --------------------------------------------
        show(
            conn, "UUID", "RETURN UUID('a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11')"
        )  # uuid.UUID
        show(
            conn, "DECIMAL", "RETURN CAST('123.456' AS DECIMAL(10, 3))"
        )  # decimal.Decimal
        # Non-ASCII bytes in BLOB literals are written as \xNN escapes, so the
        # backslash itself has to be escaped in a regular Cypher string.
        show(conn, "BLOB", r"RETURN BLOB('\xAA\xBB')")  # bytes

        # 4. Nested types -----------------------------------------------------
        show(conn, "LIST", "RETURN [1, 2, 3]")  # list
        show(conn, "LIST", "RETURN [['a'], ['b', 'c']]")  # nested lists
        show(
            conn, "ARRAY", "RETURN CAST([1, 2, 3] AS INT64[3])"
        )  # fixed-size, also a list
        show(conn, "STRUCT", "RETURN {name: 'Alice', age: 30}")  # dict with string keys
        show(conn, "MAP", "RETURN map([1, 2], ['one', 'two'])")  # dict with any keys
        show(conn, "UNION", "RETURN union_value(num := 2)")  # the active member's value

        # 5. Typed table columns ----------------------------------------------
        print()
        conn.execute("""
            CREATE NODE TABLE Sample(
                id INT64,
                label STRING,
                born DATE,
                seen TIMESTAMP,
                took INTERVAL,
                tags STRING[],
                scores DOUBLE[3],
                address STRUCT(city STRING, zip STRING),
                attrs MAP(STRING, INT64),
                blob BLOB,
                PRIMARY KEY (id)
            )
            """)
        conn.execute("""
            CREATE (:Sample {
                id: 1,
                label: 'first',
                born: DATE('1990-05-17'),
                seen: TIMESTAMP('2024-01-02 03:04:05.678'),
                took: INTERVAL('90 minutes'),
                tags: ['a', 'b'],
                scores: [0.5, 1.5, 2.5],
                address: {city: 'Oslo', zip: '0150'},
                attrs: map(['x', 'y'], [10, 20]),
                blob: BLOB('abc')
            })
            """)
        # A row with NULLs: every unset property comes back as None.
        conn.execute("CREATE (:Sample {id: 2})")

        result = conn.execute("MATCH (s:Sample) RETURN s.* ORDER BY s.id")
        names = result.get_column_names()
        types = result.get_column_data_types()
        for row in result.get_all():
            print("row:")
            for name, cypher_type, value in zip(names, types, row, strict=True):
                print(f"  {name:<10} {cypher_type:<28} {value!r}")

        # 6. Nodes, relationships and paths are dictionaries -------------------
        print()
        conn.execute(
            "CREATE NODE TABLE City(name STRING, population INT64, PRIMARY KEY (name))"
        )
        conn.execute("CREATE REL TABLE Road(FROM City TO City, km DOUBLE)")
        conn.execute("CREATE (:City {name: 'Oslo', population: 700000})")
        conn.execute("CREATE (:City {name: 'Bergen', population: 290000})")
        conn.execute(
            "MATCH (a:City {name: 'Oslo'}), (b:City {name: 'Bergen'}) CREATE (a)-[:Road {km: 463.0}]->(b)"
        )

        node, rel = conn.execute(
            "MATCH (a:City)-[r:Road]->(b:City) RETURN a, r"
        ).get_next()
        print("node:", node)  # _ID is {table, offset}; _LABEL is the table name
        print("rel: ", rel)  # additionally has _SRC and _DST internal ids

        (path,) = conn.execute(
            "MATCH p = (:City {name: 'Oslo'})-[:Road]->(:City) RETURN p"
        ).get_next()
        print("path keys:", sorted(path))  # {'_NODES': [...], '_RELS': [...]}
        print("path nodes:", [n["name"] for n in path["_NODES"]])
        print("path rels: ", [r["km"] for r in path["_RELS"]])

        # Properties can also be projected individually, which is usually what you want.
        print(
            conn.execute(
                "MATCH (a:City)-[r:Road]->(b:City) RETURN a.name, r.km, b.name"
            ).get_next()
        )


if __name__ == "__main__":
    main()
