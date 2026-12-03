"""Create relationships, traverse the graph, and transform stored data."""

import riag


def main() -> None:
    """Build and query a small social graph."""
    with riag.Database(":memory:") as db, riag.Connection(db) as conn:
        conn.execute(
            "CREATE NODE TABLE Person(id INT64, name STRING, points INT64, PRIMARY KEY(id))"
        )
        conn.execute("CREATE REL TABLE Knows(FROM Person TO Person, since INT64)")
        conn.execute(
            "CREATE (:Person {id: 1, name: 'Ada', points: 10}), "
            "(:Person {id: 2, name: 'Ben', points: 20}), "
            "(:Person {id: 3, name: 'Cy', points: 30})"
        )
        conn.execute(
            "MATCH (a:Person), (b:Person) WHERE a.id = 1 AND b.id = 2 "
            "CREATE (a)-[:Knows {since: 2020}]->(b)"
        )
        conn.execute(
            "MATCH (a:Person), (b:Person) WHERE a.id = 1 AND b.id = 3 "
            "CREATE (a)-[:Knows {since: 2022}]->(b)"
        )

        # SET persists a transformation; the RETURN expression computes one on read.
        conn.execute("MATCH (p:Person) WHERE p.points < 30 SET p.points = p.points + 5")
        result = conn.execute(
            "MATCH (a:Person)-[r:Knows]->(friend:Person) "
            "RETURN a.name, friend.name, r.since, friend.points * 2 AS doubled "
            "ORDER BY friend.name"
        )
        print("Friends and transformed points:")
        for row in result.get_all():
            print(" ", row)
        result.close()
        print(
            "Total points:",
            conn.execute("MATCH (p:Person) RETURN sum(p.points)").get_next()[0],
        )


if __name__ == "__main__":
    main()
