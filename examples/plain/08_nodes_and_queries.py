"""Create a table, insert Python values, and read the resulting nodes."""

import riag


def main() -> None:
    """Run the example in a fresh, in-memory database."""
    with riag.Database(":memory:") as db, riag.Connection(db) as conn:
        conn.execute(
            "CREATE NODE TABLE Person(id INT64, name STRING, age INT64, PRIMARY KEY(id))"
        )
        # Parameters keep Python data separate from the query text.
        for person in [(1, "Ada", 36), (2, "Ben", 27), (3, "Cy", 42)]:
            conn.execute(
                "CREATE (:Person {id: $id, name: $name, age: $age})",
                {"id": person[0], "name": person[1], "age": person[2]},
            )

        result = conn.execute(
            "MATCH (p:Person) WHERE p.age >= $minimum "
            "RETURN p.name AS name, p.age AS age ORDER BY p.age",
            {"minimum": 30},
        )
        print("People aged 30 or older:")
        while result.has_next():
            name, age = result.get_next()
            print(f"  {name}: {age}")
        result.close()


if __name__ == "__main__":
    main()
