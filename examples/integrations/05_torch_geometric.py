"""
RiaGraph and PyTorch Geometric.

Shows how to:

* convert a query result into a ``torch_geometric.data.Data`` object with
  ``get_as_torch_geometric()`` (numeric and boolean node properties become
  tensors, relationships become ``edge_index``),
* read the three extra return values: the mapping from tensor position to
  primary key, node properties that could not be converted, and edge properties,
* get a ``HeteroData`` object when the query returns several node and
  relationship tables,
* feed the result into a tiny graph convolution.

Needs ``torch`` and ``torch_geometric`` in addition to ``riag``
(``pip install torch torch_geometric``). Always ``import riag`` before ``torch``.

Run it with::

    python examples/integrations/05_torch_geometric.py
"""

import sys
import warnings

import riag

try:
    import torch
    from torch_geometric.nn import GCNConv
except ImportError:
    sys.exit("This example needs PyTorch Geometric: pip install torch torch_geometric")


def build_citation_graph(conn: riag.Connection) -> None:
    """Create papers with numeric features and citations between them."""
    conn.execute(
        "CREATE NODE TABLE Paper("
        "id INT64, title STRING, year INT64, features DOUBLE[3], is_survey BOOL, PRIMARY KEY (id))"
    )
    conn.execute(
        "CREATE NODE TABLE Author(id INT64, name STRING, h_index INT64, PRIMARY KEY (id))"
    )
    conn.execute("CREATE REL TABLE Cites(FROM Paper TO Paper, weight DOUBLE)")
    conn.execute("CREATE REL TABLE Wrote(FROM Author TO Paper)")

    papers = [
        (0, "Graphs 101", 2015, [0.1, 0.9, 0.0], False),
        (1, "Fast traversal", 2018, [0.8, 0.1, 0.1], False),
        (2, "A survey of graphs", 2020, [0.4, 0.4, 0.2], True),
        (3, "Embeddings", 2021, [0.0, 0.2, 0.8], False),
        (4, "Learning on graphs", 2022, [0.1, 0.1, 0.9], False),
    ]
    conn.execute(
        "UNWIND $rows AS r "
        "CREATE (:Paper {id: r.id, title: r.title, year: r.year, features: r.features, is_survey: r.is_survey})",
        {
            "rows": [
                {"id": i, "title": t, "year": y, "features": f, "is_survey": s}
                for i, t, y, f, s in papers
            ]
        },
    )
    cites = [
        (1, 0, 0.5),
        (2, 0, 1.0),
        (2, 1, 0.7),
        (3, 2, 0.9),
        (4, 2, 0.8),
        (4, 3, 1.0),
    ]
    conn.execute(
        "UNWIND $rows AS r MATCH (a:Paper {id: r.src}), (b:Paper {id: r.dst}) CREATE (a)-[:Cites {weight: r.w}]->(b)",
        {"rows": [{"src": a, "dst": b, "w": w} for a, b, w in cites]},
    )
    conn.execute(
        "UNWIND $rows AS r CREATE (:Author {id: r.id, name: r.name, h_index: r.h})",
        {
            "rows": [
                {"id": 100, "name": "Ada", "h": 25},
                {"id": 101, "name": "Ben", "h": 12},
            ]
        },
    )
    wrote = [(100, 0), (100, 2), (101, 1), (101, 3), (100, 4)]
    conn.execute(
        "UNWIND $rows AS r MATCH (a:Author {id: r.author}), (p:Paper {id: r.paper}) CREATE (a)-[:Wrote]->(p)",
        {"rows": [{"author": a, "paper": p} for a, p in wrote]},
    )


def homogeneous(conn: riag.Connection) -> None:
    """Convert one node table and one relationship table into a Data object."""
    result = conn.execute("MATCH (a:Paper)-[c:Cites]->(b:Paper) RETURN a, c, b")
    with warnings.catch_warnings():
        # The converter warns about every property it cannot turn into a tensor
        # (here: title). They are also returned in `unconverted`, so silence the warnings.
        warnings.simplefilter("ignore", UserWarning)
        data, pos_to_id, unconverted, edge_properties = result.get_as_torch_geometric()

    print(data)
    print("year tensor:       ", data.year)
    print("is_survey tensor:  ", data.is_survey)
    print("features shape:    ", tuple(data.features.shape))
    print("edge_index:\n", data.edge_index)

    # Row i of every node tensor belongs to the node with primary key pos_to_id[i].
    print("position -> id:    ", pos_to_id)
    # Strings and other non-numeric properties come back as plain Python lists, in tensor order.
    print("unconverted:       ", unconverted)
    # Relationship properties are listed in edge_index order.
    print("edge properties:   ", edge_properties)

    # The tensors are ready for a model, e.g. one graph convolution layer:
    torch.manual_seed(0)
    conv = GCNConv(in_channels=3, out_channels=2)
    out = conv(data.features.float(), data.edge_index)
    print("GCNConv output shape:", tuple(out.shape))


def heterogeneous(conn: riag.Connection) -> None:
    """Return two node tables and two relationship tables as HeteroData."""
    result = conn.execute(
        "MATCH (a:Author)-[w:Wrote]->(p:Paper)-[c:Cites]->(q:Paper) RETURN a, w, p, c, q"
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        data, _, unconverted, _ = result.get_as_torch_geometric()

    print(data)
    print("node types:", data.node_types)
    print(
        "edge types:", data.edge_types
    )  # named (source table, "to", destination table)
    print("Author h_index:", data["Author"].h_index)
    print("unconverted properties:", unconverted)


def main() -> None:
    """Run the PyTorch Geometric examples."""
    with riag.Database() as db, riag.Connection(db) as conn:
        build_citation_graph(conn)
        print("=== Homogeneous graph (Paper -Cites-> Paper) ===")
        homogeneous(conn)
        print("\n=== Heterogeneous graph (Author, Paper) ===")
        heterogeneous(conn)


if __name__ == "__main__":
    main()
