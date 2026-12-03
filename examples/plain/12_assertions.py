"""Use RiaGraph's ASSERT clause to check data inside a query."""

import riag


def main() -> None:
    """Demonstrate a passing check and an expected assertion failure."""
    with riag.Database(":memory:") as db, riag.Connection(db) as conn:
        conn.execute(
            "CREATE NODE TABLE Product(id INT64, price INT64, PRIMARY KEY(id))"
        )
        conn.execute(
            "CREATE (:Product {id: 1, price: 10}), (:Product {id: 2, price: 25})"
        )
        result = conn.execute(
            "MATCH (p:Product) ASSERT p.price > 0 AS 'price must be positive' "
            "RETURN p.id, p.price ORDER BY p.id"
        )
        print("Validated products:", result.get_all())
        result.close()

        try:
            conn.execute(
                "MATCH (p:Product) ASSERT p.price < 20 AS 'price is too high' RETURN p.id"
            )
        except RuntimeError as error:
            if "Assertion failed" not in str(error):
                raise
            print("Expected assertion failure:", error)
        else:
            raise AssertionError


if __name__ == "__main__":
    main()
