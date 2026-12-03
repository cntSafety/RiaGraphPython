# RiaGraph Python examples

Runnable examples for the RiaGraph Python binding. Every script is
self-contained, prints readable output, and leaves nothing behind (it uses an
in-memory database or a temporary directory).

```bash
pip install riagraph          # provides `import riag`
python examples/plain/01_quickstart.py
```

All examples use plain `import riag` and run against the default C-API
backend.

## `plain/` - needs only `riag` and the standard library

| Script | What it shows |
| --- | --- |
| `01_quickstart.py` | Schema (node and rel tables), `CREATE` / `MERGE`, `MATCH`, iterating results, column names and types, `rows_as_dict()`, context managers, error handling. |
| `02_parameters.py` | `$param` placeholders, supported Python parameter types, `IN $list` and `UNWIND $rows` bulk inserts, the INT8 narrowing pitfall (use `CAST`), explicit prepared statements. |
| `03_data_types.py` | How Cypher types map to Python: ints, floats, strings, bools, NULL, DATE / TIMESTAMP / INTERVAL, UUID, DECIMAL, BLOB, LIST, ARRAY, STRUCT, MAP, UNION; nodes, rels and paths as dicts. |
| `04_graph_queries.py` | A small social and city graph: multi-hop matches, variable-length paths, `SHORTEST`, weighted `WSHORTEST`, aggregation, `collect`, `ORDER BY` / `LIMIT`, `EXISTS`. |
| `05_persistence_and_transactions.py` | On-disk `.riag` database in a temp dir, `BEGIN TRANSACTION` / `COMMIT` / `ROLLBACK`, errors aborting a transaction, read-only transactions, reopening, `read_only=True`, file locking. |
| `06_csv_import.py` | Writing CSVs with the `csv` module, `LOAD FROM` (headers, types, filters, delimiters), `COPY ... FROM`, `COPY (...) TO`. Paths in Cypher strings use `Path.as_posix()` (forward slashes, also on Windows). |
| `07_async.py` | `AsyncConnection` with `asyncio`: concurrent reads with `gather`, error handling, query timeouts, cancellation. |
| `08_nodes_and_queries.py` | Create a node table, insert parameterized Python data, filter and iterate over results. |
| `09_relationships_and_transformations.py` | Create and traverse relationships, update properties, compute expressions and aggregate results. |
| `10_csv_import_export.py` | Import and export CSV using temporary files. |
| `11_namespaces.py` | Create namespaces, scope queries and inspect membership. |
| `12_assertions.py` | Validate query rows with RiaGraph's `ASSERT` clause. |

The namespace and assertion examples require a RiaGraph engine version that
supports these features. If the shared library cannot be found automatically,
set `RIAG_C_API_LIB_PATH` to its absolute path.

## `integrations/` - optional libraries

Each script prints a clear message and exits if its library is missing.

| Script | Extra needed | What it shows |
| --- | --- | --- |
| `01_pandas.py` | `pip install pandas` | `get_as_df()`, loading a DataFrame via `UNWIND $rows`, DataFrame as an Arrow memory-backed table. |
| `02_polars.py` | `pip install polars` | `get_as_pl()`, loading via `UNWIND`, polars DataFrames as Arrow memory-backed node and rel tables. |
| `03_pyarrow.py` | `pip install pyarrow` | `get_as_arrow()` and chunking, Parquet with `LOAD FROM` / `COPY`, `create_arrow_table`, `create_arrow_rel_table` (FLAT and CSR layouts via `riag.ArrowRelTableLayout`), `drop_arrow_table`. |
| `04_networkx.py` | `pip install networkx` | `get_as_networkx()` (directed and undirected), node and edge attributes, NetworkX algorithms. |
| `05_torch_geometric.py` | `pip install torch torch_geometric` | `get_as_torch_geometric()` returning `Data` and `HeteroData`, id mapping, unconverted properties, a `GCNConv` layer. |

Arrow memory-backed tables are read-only views over your Arrow buffers: you can
query them with Cypher (including joins with native tables) but not write to
them.

## Running everything

```bash
python -m pytest test/test_examples.py
```

runs each script in a subprocess and checks that it exits with status 0.
Integration examples are skipped when their library is not installed.

## Backend caveat: pybind-only features

The examples target the default C-API (ctypes) backend. A few features are
implemented only by the optional pybind module (`_riag`) and are therefore
**not demonstrated** here:

* scanning Python DataFrames directly with `LOAD FROM df` / `COPY ... FROM df`
  (only some simple cases work on the C-API backend; see `test/capi_xfails.py`),
* Python user-defined functions (`Connection.create_function` /
  `remove_function`).

Use `create_arrow_table` / `create_arrow_rel_table`, `UNWIND $rows`, or files
(CSV, Parquet) to get data into the database instead. Extensions
(`INSTALL ...`) are not used by any example.

`examples/ice_disk_to_arrow_memory.py` is a separate command-line tool for
registering icebug-disk Parquet files as Arrow memory-backed tables; it needs
arguments and is not part of the automated example run.
