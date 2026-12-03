"""
Importing CSV files with COPY and LOAD FROM.

Shows how to:

* write CSV files with the standard ``csv`` module,
* read them ad hoc with ``LOAD FROM`` (optionally with typed columns, filters
  and options such as ``header`` and ``delim``),
* bulk-load them into node and relationship tables with ``COPY ... FROM``,
* export a query result back to CSV with ``COPY (...) TO``,
* see how constraint violations are reported.

Only ``riag`` and the Python standard library are needed. All files are written
to a temporary directory that is removed at the end.

Note for Windows users: paths inside Cypher strings must use forward slashes,
so use ``Path.as_posix()`` rather than ``str(path)``.

Run it with::

    python examples/plain/06_csv_import.py
"""

import csv
import tempfile
from pathlib import Path

import riag


def write_csv(path: Path, header: list[str] | None, rows: list[list]) -> None:
    """Write rows (and an optional header line) to a CSV file."""
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if header:
            writer.writerow(header)
        writer.writerows(rows)


def main() -> None:
    """Create CSV files and load them into a database."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        people_csv = folder / "people.csv"
        follows_csv = folder / "follows.csv"
        pipes_csv = folder / "pipes.csv"
        raw_csv = folder / "raw.csv"

        write_csv(
            people_csv,
            ["name", "age"],
            [["Ada", 36], ["Ben", 29], ["Cy", 41], ["Dee", 25]],
        )
        write_csv(
            follows_csv,
            ["from", "to", "since"],
            [["Ada", "Ben", 2019], ["Ben", "Cy", 2020], ["Cy", "Dee", 2021]],
        )
        write_csv(raw_csv, None, [["x", 1], ["y", 2]])  # no header line
        pipes_csv.write_text("id|label\n1|alpha\n2|beta\n", encoding="utf-8")

        # Cypher string literals need forward slashes, even on Windows.
        people = people_csv.as_posix()
        follows = follows_csv.as_posix()

        with riag.Database() as db, riag.Connection(db) as conn:
            # 1. LOAD FROM: query a file without importing it ----------------------
            print("LOAD FROM, header detected automatically:")
            result = conn.execute(f"LOAD FROM '{people}' RETURN *")
            print(
                "  columns:", result.get_column_names(), result.get_column_data_types()
            )
            print("  rows:   ", result.get_all())

            # Declare column types and filter while loading.
            print("LOAD WITH HEADERS and a filter:")
            result = conn.execute(
                f"LOAD WITH HEADERS (name STRING, age INT64) FROM '{people}' WHERE age > 30 RETURN name, age"
            )
            print("  ", result.get_all())

            # Files without a header, or with a different delimiter.
            print(
                "header=false:",
                conn.execute(
                    f"LOAD FROM '{raw_csv.as_posix()}' (header = false) RETURN *"
                ).get_all(),
            )
            print(
                "delim='|':   ",
                conn.execute(
                    f"LOAD FROM '{pipes_csv.as_posix()}' (delim = '|') RETURN *"
                ).get_all(),
            )

            # Aggregate straight from the file.
            print(
                "avg age:     ",
                conn.execute(f"LOAD FROM '{people}' RETURN avg(age)").get_next()[0],
            )

            # 2. COPY FROM: bulk load into tables -----------------------------------
            conn.execute(
                "CREATE NODE TABLE Person(name STRING, age INT64, PRIMARY KEY (name))"
            )
            conn.execute("CREATE REL TABLE Follows(FROM Person TO Person, since INT64)")

            # Node tables first, then relationship tables. For relationships the first
            # two CSV columns are the primary keys of the source and target nodes.
            print()
            print(
                conn.execute(f"COPY Person FROM '{people}' (header = true)").get_next()[
                    0
                ]
            )
            print(
                conn.execute(
                    f"COPY Follows FROM '{follows}' (header = true)"
                ).get_next()[0]
            )

            print("loaded:")
            for row in conn.execute(
                "MATCH (a:Person)-[f:Follows]->(b:Person) RETURN a.name, b.name, f.since ORDER BY f.since"
            ):
                print("  ", row)

            # Loading the same people again violates the primary key constraint.
            try:
                conn.execute(f"COPY Person FROM '{people}' (header = true)")
            except RuntimeError as exc:
                print("expected error:", exc)

            # 3. COPY TO: export a query result ---------------------------------------
            export = folder / "over_30.csv"
            conn.execute(
                f"COPY (MATCH (p:Person) WHERE p.age > 30 RETURN p.name, p.age ORDER BY p.name) "
                f"TO '{export.as_posix()}'"
            )
            print("exported file content:")
            print(export.read_text(encoding="utf-8"), end="")


if __name__ == "__main__":
    main()
