"""
Graph queries on a small social and city graph.

Shows how to:

* load a graph with parameterized, bulk ``UNWIND`` inserts,
* run multi-hop pattern matches,
* use variable-length paths (``*1..3``),
* find (all) shortest paths and weighted shortest paths,
* aggregate with ``count``, ``avg`` and ``collect``,
* sort and limit results, and filter with ``EXISTS`` subqueries.

Only ``riag`` and the Python standard library are needed.

Run it with::

    python examples/plain/04_graph_queries.py
"""

import riag

PEOPLE = [("Ada", 36), ("Ben", 29), ("Cy", 41), ("Dee", 25), ("Eli", 33), ("Fay", 52)]
CITIES = [("Oslo", 700_000), ("Bergen", 290_000), ("Trondheim", 210_000)]
FOLLOWS = [
    ("Ada", "Ben", 2019),
    ("Ben", "Cy", 2020),
    ("Cy", "Dee", 2021),
    ("Dee", "Eli", 2022),
    ("Ada", "Fay", 2018),
    ("Fay", "Eli", 2023),
]
LIVES_IN = [
    ("Ada", "Oslo"),
    ("Ben", "Oslo"),
    ("Cy", "Bergen"),
    ("Dee", "Bergen"),
    ("Eli", "Trondheim"),
    ("Fay", "Oslo"),
]
ROADS = [
    ("Oslo", "Bergen", 463.0),
    ("Bergen", "Trondheim", 650.5),
    ("Oslo", "Trondheim", 495.0),
]


def rows(tuples: list[tuple]) -> list[dict]:
    """Turn tuples into dicts with keys a, b, c so that UNWIND can address fields by name."""
    return [dict(zip("abc", values, strict=False)) for values in tuples]


def load(conn: riag.Connection) -> None:
    """Create the schema and fill it with data."""
    conn.execute("CREATE NODE TABLE Person(name STRING, age INT64, PRIMARY KEY (name))")
    conn.execute(
        "CREATE NODE TABLE City(name STRING, population INT64, PRIMARY KEY (name))"
    )
    conn.execute("CREATE REL TABLE Follows(FROM Person TO Person, since INT64)")
    conn.execute("CREATE REL TABLE LivesIn(FROM Person TO City)")
    conn.execute("CREATE REL TABLE Road(FROM City TO City, km DOUBLE)")

    conn.execute(
        "UNWIND $rows AS r CREATE (:Person {name: r.a, age: r.b})",
        {"rows": rows(PEOPLE)},
    )
    conn.execute(
        "UNWIND $rows AS r CREATE (:City {name: r.a, population: r.b})",
        {"rows": rows(CITIES)},
    )
    conn.execute(
        "UNWIND $rows AS r MATCH (a:Person {name: r.a}), (b:Person {name: r.b}) "
        "CREATE (a)-[:Follows {since: r.c}]->(b)",
        {"rows": rows(FOLLOWS)},
    )
    conn.execute(
        "UNWIND $rows AS r MATCH (p:Person {name: r.a}), (c:City {name: r.b}) CREATE (p)-[:LivesIn]->(c)",
        {"rows": rows(LIVES_IN)},
    )
    conn.execute(
        "UNWIND $rows AS r MATCH (a:City {name: r.a}), (b:City {name: r.b}) CREATE (a)-[:Road {km: r.c}]->(b)",
        {"rows": rows(ROADS)},
    )


def run(conn: riag.Connection, title: str, query: str) -> None:
    """Execute a query and print every row under a heading."""
    print(f"\n{title}")
    for row in conn.execute(query):
        print("  ", row)


def main() -> None:
    """Run a tour of graph queries."""
    with riag.Database() as db, riag.Connection(db) as conn:
        load(conn)

        # Multi-hop: friends of friends of Ada (exactly two Follows hops).
        run(
            conn,
            "Who does Ada reach in exactly two hops?",
            "MATCH (a:Person {name: 'Ada'})-[:Follows]->(b)-[:Follows]->(c) RETURN b.name AS via, c.name AS reached",
        )

        # Variable-length paths: 1 to 5 hops. DISTINCT removes duplicate endpoints.
        run(
            conn,
            "Everyone Ada can reach in 1..5 hops",
            "MATCH (a:Person {name: 'Ada'})-[:Follows*1..5]->(b) RETURN DISTINCT b.name ORDER BY b.name",
        )

        # Every path (not just the shortest) from Ada to Eli, with the names along the path.
        run(
            conn,
            "All Follows paths from Ada to Eli (length, names)",
            "MATCH p = (:Person {name: 'Ada'})-[:Follows*1..5]->(:Person {name: 'Eli'}) "
            "RETURN length(p) AS hops, properties(nodes(p), 'name') AS names ORDER BY hops",
        )

        # Shortest path between two nodes.
        run(
            conn,
            "Shortest Follows path from Ada to Eli",
            "MATCH p = (:Person {name: 'Ada'})-[:Follows* SHORTEST 1..5]->(:Person {name: 'Eli'}) "
            "RETURN length(p) AS hops, properties(nodes(p), 'name') AS names",
        )

        # Weighted shortest path: minimise the sum of the km property.
        run(
            conn,
            "Cheapest road route Oslo -> Trondheim (WSHORTEST on km)",
            "MATCH p = (:City {name: 'Oslo'})-[r:Road* WSHORTEST(km) 1..3]->(:City {name: 'Trondheim'}) "
            "RETURN cost(r) AS total_km, properties(nodes(p), 'name') AS route",
        )

        # Aggregation: people per city with the average age, biggest city first.
        run(
            conn,
            "Residents and average age per city",
            "MATCH (p:Person)-[:LivesIn]->(c:City) "
            "RETURN c.name AS city, count(*) AS residents, avg(p.age) AS avg_age "
            "ORDER BY residents DESC, city",
        )

        # collect() gathers values into a list; WITH pipes intermediate results.
        run(
            conn,
            "Who lives where",
            "MATCH (p:Person)-[:LivesIn]->(c:City) "
            "WITH c, collect(p.name) AS people RETURN c.name, people ORDER BY c.name",
        )

        # ORDER BY + LIMIT: the three most recent follows.
        run(
            conn,
            "Three most recent follows",
            "MATCH (a:Person)-[f:Follows]->(b:Person) RETURN a.name, b.name, f.since ORDER BY f.since DESC LIMIT 3",
        )

        # Incoming edges: the most followed people.
        run(
            conn,
            "Follower counts",
            "MATCH (a:Person)<-[:Follows]-(b:Person) "
            "RETURN a.name AS person, count(b) AS followers ORDER BY followers DESC, person LIMIT 3",
        )

        # Pattern joins: pairs who live in the same city (a.name < b.name avoids duplicates).
        run(
            conn,
            "Neighbours (same city)",
            "MATCH (a:Person)-[:LivesIn]->(c:City)<-[:LivesIn]-(b:Person) WHERE a.name < b.name "
            "RETURN c.name, a.name, b.name ORDER BY c.name, a.name, b.name",
        )

        # EXISTS subquery: people who follow nobody.
        run(
            conn,
            "People who follow nobody",
            "MATCH (p:Person) WHERE NOT EXISTS { MATCH (p)-[:Follows]->() } RETURN p.name",
        )

        # Crossing node tables: people whose city has a road to Trondheim.
        run(
            conn,
            "Residents of cities with a direct road to Trondheim",
            "MATCH (p:Person)-[:LivesIn]->(:City)-[:Road]->(:City {name: 'Trondheim'}) "
            "RETURN DISTINCT p.name ORDER BY p.name",
        )


if __name__ == "__main__":
    main()
