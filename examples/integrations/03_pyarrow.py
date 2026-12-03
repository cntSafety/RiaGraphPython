"""
RiaGraph and PyArrow.

Shows how to:

* fetch a query result as a ``pyarrow.Table`` with ``get_as_arrow()`` and
  control the chunking,
* round-trip Arrow data through a Parquet file (``LOAD FROM`` / ``COPY FROM``
  understand Parquet files),
* register Arrow tables as *memory-backed* node tables with
  ``Connection.create_arrow_table()``,
* register FLAT and CSR relationship tables with
  ``Connection.create_arrow_rel_table()`` (``riag.ArrowRelTableLayout``),
* connect an Arrow-backed relationship table to an ordinary node table,
* drop the Arrow tables again with ``Connection.drop_arrow_table()``.

Arrow memory-backed tables are read-only views on your Arrow buffers: no data is
copied into the database, and you cannot CREATE, SET or DELETE on them.

Needs ``pyarrow`` (``pip install pyarrow``) in addition to ``riag``.

Run it with::

    python examples/integrations/03_pyarrow.py
"""

import sys
import tempfile
from pathlib import Path

import riag

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
except ImportError:
    sys.exit("This example needs pyarrow: pip install pyarrow")


def query_result_as_arrow(conn: riag.Connection) -> None:
    """Fetch results as Arrow tables."""
    conn.execute(
        "CREATE NODE TABLE Reading(id INT64, label STRING, value DOUBLE, PRIMARY KEY (id))"
    )
    conn.execute(
        "UNWIND range(1, 10) AS i CREATE (:Reading {id: i, label: 'r' + CAST(i AS STRING), value: i * 1.5})"
    )

    table = conn.execute(
        "MATCH (r:Reading) RETURN r.id AS id, r.label AS label, r.value AS value ORDER BY id"
    ).get_as_arrow()
    print(table.schema)
    print("rows:", table.num_rows, "chunks:", table.column("id").num_chunks)

    # chunk_size controls how many rows go into each record batch.
    result = conn.execute("MATCH (r:Reading) RETURN r.id AS id ORDER BY id")
    chunked = result.get_as_arrow(chunk_size=4)
    print(
        "chunk sizes with chunk_size=4:",
        [len(chunk) for chunk in chunked.column("id").chunks],
    )

    # Arrow tables convert cheaply to other formats.
    print("to_pylist:", table.slice(0, 2).to_pylist())


def parquet_round_trip(conn: riag.Connection, folder: Path) -> None:
    """Write Arrow data to Parquet and read it with Cypher."""
    parquet_file = folder / "cities.parquet"
    cities = pa.table(
        {
            "name": ["Oslo", "Bergen", "Trondheim"],
            "population": pa.array([700_000, 290_000, 210_000], type=pa.int64()),
        }
    )
    pq.write_table(cities, parquet_file)

    path = parquet_file.as_posix()  # forward slashes, also on Windows
    print(
        "LOAD FROM parquet:",
        conn.execute(
            f"LOAD FROM '{path}' WHERE population > 250000 RETURN name"
        ).get_all(),
    )

    conn.execute(
        "CREATE NODE TABLE City(name STRING, population INT64, PRIMARY KEY (name))"
    )
    print(conn.execute(f"COPY City FROM '{path}'").get_next()[0])


def arrow_memory_backed_tables(conn: riag.Connection) -> None:
    """Expose Arrow tables as node and relationship tables without importing them."""
    people = pa.table(
        {"id": pa.array([1, 2, 3], type=pa.int64()), "name": ["Alice", "Bob", "Carol"]}
    )
    conn.create_arrow_table("ArrowPerson", people)

    # FLAT layout: one row per edge with "from" and "to" columns that hold the
    # values of the node table's first column (id) -- plus any edge properties.
    knows = pa.table(
        {
            "from": pa.array([1, 1, 2], type=pa.int64()),
            "to": pa.array([2, 3, 3], type=pa.int64()),
            "weight": pa.array([10, 20, 30], type=pa.int64()),
        }
    )
    conn.create_arrow_rel_table("ArrowKnows", knows, "ArrowPerson", "ArrowPerson")

    print("FLAT layout:")
    result = conn.execute(
        "MATCH (a:ArrowPerson)-[k:ArrowKnows]->(b:ArrowPerson) RETURN a.name, b.name, k.weight ORDER BY a.id, b.id"
    )
    print(result.get_as_arrow().to_pylist())

    # CSR layout: edges are sorted by source node. "indptr" has one entry more than
    # there are source nodes; the edges of node i are indices[indptr[i]:indptr[i + 1]].
    # The "to" column holds the 0-based row offsets of the destination nodes.
    conn.create_arrow_table("CsrPerson", people)
    indices = pa.table(
        {
            "to": pa.array(
                [1, 2, 2], type=pa.uint64()
            ),  # Alice->Bob, Alice->Carol, Bob->Carol
            "weight": pa.array([10, 20, 30], type=pa.int64()),
        }
    )
    indptr = pa.table(
        {"indptr": pa.array([0, 2, 3, 3], type=pa.uint64())}
    )  # Alice: 0..2, Bob: 2..3, Carol: none
    conn.create_arrow_rel_table(
        "CsrKnows",
        indices,
        "CsrPerson",
        "CsrPerson",
        layout=riag.ArrowRelTableLayout.CSR,
        indptr_dataframe=indptr,
    )
    print("CSR layout:")
    result = conn.execute(
        "MATCH (a:CsrPerson)-[k:CsrKnows]->(b:CsrPerson) RETURN a.name, b.name, k.weight ORDER BY a.id, b.id"
    )
    print(result.get_as_arrow().to_pylist())

    # Graph algorithms work as usual, e.g. variable-length paths and aggregation.
    print(
        "reachable from Alice:",
        conn.execute(
            "MATCH (:CsrPerson {name: 'Alice'})-[:CsrKnows*1..2]->(b) RETURN DISTINCT b.name ORDER BY b.name"
        ).get_all(),
    )
    print(
        "total weight:",
        conn.execute("MATCH ()-[k:CsrKnows]->() RETURN sum(k.weight)").get_next()[0],
    )

    # Arrow-backed tables are read-only.
    try:
        conn.execute("CREATE (:ArrowPerson {id: 4, name: 'Dave'})")
    except RuntimeError as exc:
        print("expected error:", exc)

    # An Arrow-backed relationship table can also connect ordinary (native) node tables.
    conn.execute("CREATE NODE TABLE Team(id INT64, name STRING, PRIMARY KEY (id))")
    conn.execute("CREATE (:Team {id: 1, name: 'Red'}), (:Team {id: 2, name: 'Blue'})")
    rivals = pa.table(
        {
            "from": pa.array([1], type=pa.int64()),
            "to": pa.array([2], type=pa.int64()),
            "since": pa.array([1999]),
        }
    )
    conn.create_arrow_rel_table("Rivals", rivals, "Team", "Team")
    print(
        "native nodes + Arrow rels:",
        conn.execute(
            "MATCH (a:Team)-[r:Rivals]->(b:Team) RETURN a.name, b.name, r.since"
        ).get_all(),
    )

    for name in ("Rivals", "CsrKnows", "CsrPerson", "ArrowKnows", "ArrowPerson"):
        conn.drop_arrow_table(name)


def main() -> None:
    """Run the PyArrow examples."""
    with (
        tempfile.TemporaryDirectory() as tmp,
        riag.Database() as db,
        riag.Connection(db) as conn,
    ):
        query_result_as_arrow(conn)
        print()
        parquet_round_trip(conn, Path(tmp))
        print()
        arrow_memory_backed_tables(conn)


if __name__ == "__main__":
    main()
