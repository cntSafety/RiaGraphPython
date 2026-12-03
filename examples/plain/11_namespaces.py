"""Scope graph reads and writes to named namespaces."""

import riag


def main() -> None:
    """Show shared table schema and namespace-specific data."""
    with riag.Database(":memory:") as db, riag.Connection(db) as conn:
        conn.execute("CREATE NAMESPACE red")
        conn.execute("CREATE NAMESPACE blue")
        conn.execute("CREATE NODE TABLE Person(id INT64, name STRING, PRIMARY KEY(id))")
        conn.execute(
            "CREATE (:Person {id: 1, name: 'Ada'} IN red), "
            "(:Person {id: 2, name: 'Ben'} IN blue), "
            "(:Person {id: 3, name: 'Cy'})"
        )

        # An unrestricted connection sees all namespaces, including GLOBAL.
        print(
            "All:",
            conn.execute(
                "MATCH (p:Person) RETURN p.name, namespace(p) ORDER BY p.id"
            ).get_all(),
        )
        conn.execute("USE NAMESPACE red")
        print("Red:", conn.execute("MATCH (p:Person) RETURN p.name").get_all())
        conn.execute("USE NAMESPACE ALL NAMESPACES")
        print("Blue:", conn.execute("MATCH (p:Person IN blue) RETURN p.name").get_all())


if __name__ == "__main__":
    main()
