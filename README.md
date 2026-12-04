# RiaGraph for Python

RiaGraph is an embedded property graph database, built for query speed,
scalability and reliability. It runs inside your Python process, with no
server to set up, and you query it in Cypher. Features:

- property graph data model and the Cypher query language
- columnar, disk-based storage, or a purely in-memory database
- serializable ACID transactions
- vectorized, multi-core query processing
- results as Python lists, pandas and Polars data frames, Arrow tables,
  NetworkX graphs, and PyTorch Geometric data

RiaGraph is a fork of [ladybug](https://github.com/ladybugdb/ladybug), which is itself a <!-- riag-rename:skip lineage -->
fork of [Kùzu](https://github.com/kuzudb/kuzu). Its focus is quality and reliability. <!-- riag-rename:skip lineage -->

## Installation

```bash
pip install riagraph
```

The package is imported as `riag`. Wheels are built for CPython 3.11 to 3.15 on

- Linux x86_64, with glibc 2.28 or newer (manylinux)
- macOS arm64 (macOS 15 or newer)
- Windows x86_64

The wheels do not bundle OpenSSL; they load the OpenSSL 3 libraries of your
system. Most Linux distributions install them by default (otherwise install
your distribution's OpenSSL 3 runtime package). On macOS run
`brew install openssl@3`; on Windows install the OpenSSL 3 DLLs. Other
platforms, musl-based Linux such as Alpine included, build from the source
distribution, which needs CMake, a C++20 compiler and the OpenSSL 3 headers.

## Example

```python
import riag

# A path opens (or creates) a database on disk; riag.Database() is in-memory.
db = riag.Database("example.riag")
conn = riag.Connection(db)

conn.execute("CREATE NODE TABLE Person(name STRING PRIMARY KEY, age INT64)")
conn.execute("CREATE REL TABLE Knows(FROM Person TO Person, since INT64)")
conn.execute("CREATE (:Person {name: 'Alice', age: 30}), (:Person {name: 'Bob', age: 27})")
conn.execute(
    "MATCH (a:Person {name: 'Alice'}), (b:Person {name: 'Bob'}) "
    "CREATE (a)-[:Knows {since: 2020}]->(b)"
)

result = conn.execute(
    "MATCH (a:Person)-[k:Knows]->(b:Person) WHERE a.age > $min_age "
    "RETURN a.name, b.name, k.since",
    {"min_age": 18},
)
while result.has_next():
    print(result.get_next())  # ['Alice', 'Bob', 2020]
```

`result.get_as_df()` returns a pandas data frame instead (`pip install pandas`).
`riag.AsyncConnection` offers the same API for `asyncio`.

## Links

- Homepage: <https://graph.RiaCore.tech/>
- Engine, documentation and releases: <https://github.com/cntSafety/RiaGraph>
- Documentation: <https://github.com/cntSafety/RiaGraph/tree/main/docs>
- Python API sources: <https://github.com/cntSafety/RiaGraphPython>
- Runnable examples (standard library only, and with pandas, Polars, Arrow,
  NetworkX, PyTorch Geometric):
  <https://github.com/cntSafety/RiaGraphPython/tree/main/examples>
- Issues: <https://github.com/cntSafety/RiaGraph/issues>
- Building the package and running its tests:
  [DEVELOPMENT.md](https://github.com/cntSafety/RiaGraphPython/blob/main/DEVELOPMENT.md)

## License

RiaGraph is available under the
[MIT License](https://github.com/cntSafety/RiaGraphPython/blob/main/LICENSE).
