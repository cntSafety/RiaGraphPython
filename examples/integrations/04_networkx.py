"""
RiaGraph and NetworkX.

Shows how to:

* convert nodes and relationships returned by a query into a NetworkX graph
  with ``get_as_networkx()`` (directed ``MultiDiGraph`` or undirected
  ``MultiGraph``),
* inspect node and edge attributes,
* run NetworkX algorithms on the extracted sub-graph,
* convert a result containing paths.

Only columns holding nodes or relationships end up in the graph; other columns
are ignored. Node ids in the NetworkX graph have the form ``"<Table>_<primary key>"``.

Needs ``networkx`` (``pip install networkx``) in addition to ``riag``.

Run it with::

    python examples/integrations/04_networkx.py
"""

import sys

import riag

try:
    import networkx as nx
except ImportError:
    sys.exit("This example needs networkx: pip install networkx")


def build_graph(conn: riag.Connection) -> None:
    """Create a small road network between cities."""
    conn.execute(
        "CREATE NODE TABLE City(name STRING, population INT64, PRIMARY KEY (name))"
    )
    conn.execute("CREATE REL TABLE Road(FROM City TO City, km DOUBLE)")
    conn.execute(
        "UNWIND $cities AS c CREATE (:City {name: c.name, population: c.population})",
        {
            "cities": [
                {"name": "Oslo", "population": 700_000},
                {"name": "Bergen", "population": 290_000},
                {"name": "Trondheim", "population": 210_000},
                {"name": "Stavanger", "population": 145_000},
                {"name": "Tromso", "population": 78_000},
            ]
        },
    )
    roads = [
        ("Oslo", "Bergen", 463.0),
        ("Oslo", "Trondheim", 495.0),
        ("Bergen", "Stavanger", 160.0),
        ("Bergen", "Trondheim", 650.5),
        ("Trondheim", "Tromso", 1100.0),
    ]
    conn.execute(
        "UNWIND $roads AS r MATCH (a:City {name: r.src}), (b:City {name: r.dst}) CREATE (a)-[:Road {km: r.km}]->(b)",
        {"roads": [{"src": a, "dst": b, "km": km} for a, b, km in roads]},
    )


def main() -> None:
    """Pull a graph out of the database and analyse it with NetworkX."""
    with riag.Database() as db, riag.Connection(db) as conn:
        build_graph(conn)

        # 1. Query result -> NetworkX graph ---------------------------------------------
        result = conn.execute("MATCH (a:City)-[r:Road]->(b:City) RETURN a, r, b")
        graph = result.get_as_networkx(directed=True)
        print(graph)
        print("nodes:", sorted(graph.nodes))

        # Node and edge attributes are the table properties plus a few internal fields.
        node_id = "City_Oslo"
        print(
            "attributes of",
            node_id,
            "->",
            {
                k: v
                for k, v in graph.nodes[node_id].items()
                if k in ("name", "population")
            },
        )
        source, target, edge_data = next(iter(graph.edges(data=True)))
        print(
            "first edge:",
            source,
            "->",
            target,
            {k: v for k, v in edge_data.items() if k == "km"},
        )

        # 2. Run NetworkX algorithms ------------------------------------------------------
        print(
            "\nweakly connected components:",
            len(list(nx.weakly_connected_components(graph))),
        )
        print("out-degree:", dict(sorted(graph.out_degree())))

        # MultiDiGraph edges carry the km attribute, which can be used as a weight.
        path = nx.shortest_path(graph, "City_Oslo", "City_Tromso", weight="km")
        length = nx.shortest_path_length(graph, "City_Oslo", "City_Tromso", weight="km")
        print(
            f"shortest road route Oslo -> Tromso: {' -> '.join(n.removeprefix('City_') for n in path)} ({length} km)"
        )

        # Compare with the database's own weighted shortest path.
        db_result = conn.execute(
            "MATCH p = (:City {name: 'Oslo'})-[r:Road* WSHORTEST(km)]->(:City {name: 'Tromso'}) "
            "RETURN cost(r), properties(nodes(p), 'name')"
        )
        print("database says:                      ", db_result.get_next())

        # 3. Undirected graph and sub-graphs --------------------------------------------------
        # Restrict the query to the part of the graph you are interested in, then convert.
        big_cities = conn.execute(
            "MATCH (a:City)-[r:Road]-(b:City) WHERE a.population > 200000 AND b.population > 200000 RETURN a, r, b"
        ).get_as_networkx(directed=False)
        print("\nundirected sub-graph of cities over 200000 inhabitants:", big_cities)
        print("is connected:", nx.is_connected(big_cities))

        # 4. Paths ------------------------------------------------------------------------------
        # Columns holding paths are converted too: their nodes and relationships are added.
        path_graph = conn.execute(
            "MATCH p = (:City {name: 'Oslo'})-[:Road*1..2]->(:City) RETURN p"
        ).get_as_networkx()
        print("graph built from 1..2 hop paths out of Oslo:", path_graph)


if __name__ == "__main__":
    main()
