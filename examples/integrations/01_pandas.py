"""
RiaGraph and pandas.

Shows how to:

* turn any query result into a ``pandas.DataFrame`` with ``get_as_df()``,
* continue with ordinary pandas operations (``groupby``, ``merge`` ...),
* load a DataFrame into the graph through an ``UNWIND $rows`` parameter,
* expose a DataFrame as a read-only Arrow memory-backed table with
  ``Connection.create_arrow_table()`` and query it with Cypher.

Needs ``pandas`` (``pip install pandas``) in addition to ``riag``.

Not shown: scanning a DataFrame variable directly with ``LOAD FROM df`` or
``COPY ... FROM df``. That feature is implemented by the optional pybind
backend; with the default C-API backend only some cases work (see
``test/capi_xfails.py``).

Run it with::

    python examples/integrations/01_pandas.py
"""

import sys

import riag

try:
    import pandas as pd
except ImportError:
    sys.exit("This example needs pandas: pip install pandas")


def main() -> None:
    """Move data between pandas and RiaGraph."""
    pd.set_option("display.width", 100)

    with riag.Database() as db, riag.Connection(db) as conn:
        # 1. DataFrame -> graph, using a list-of-dicts parameter -------------------
        employees = pd.DataFrame(
            {
                "name": ["Ada", "Ben", "Cy", "Dee", "Eli"],
                "team": ["core", "core", "web", "web", "web"],
                "salary": [120.0, 100.0, 90.0, 95.0, 70.0],
                "hired": pd.to_datetime(
                    [
                        "2019-03-01",
                        "2020-07-15",
                        "2021-01-10",
                        "2018-11-30",
                        "2022-05-02",
                    ]
                ),
            }
        )
        conn.execute(
            "CREATE NODE TABLE Employee(name STRING, team STRING, salary DOUBLE, hired DATE, PRIMARY KEY (name))"
        )
        rows = [
            {**row, "hired": row["hired"].date()}
            for row in employees.to_dict("records")
        ]
        conn.execute(
            "UNWIND $rows AS r CREATE (:Employee {name: r.name, team: r.team, salary: r.salary, hired: r.hired})",
            {"rows": rows},
        )

        # 2. Query result -> DataFrame ---------------------------------------------
        df = conn.execute(
            "MATCH (e:Employee) RETURN e.name AS name, e.team AS team, e.salary AS salary, e.hired AS hired"
        ).get_as_df()
        print(df)
        print()
        print(df.dtypes)

        # 3. Carry on in pandas ------------------------------------------------------
        print("\nAverage salary per team (pandas):")
        print(df.groupby("team")["salary"].mean())

        # ... or let the database aggregate and fetch the small result.
        print("\nSame thing in Cypher:")
        print(
            conn.execute(
                "MATCH (e:Employee) RETURN e.team AS team, avg(e.salary) AS avg_salary ORDER BY team"
            ).get_as_df()
        )

        # 4. DataFrame -> Arrow memory-backed table ------------------------------------
        # The DataFrame is exposed as a node table without copying it into the
        # database file. Such tables are read-only: you cannot CREATE into them.
        projects = pd.DataFrame(
            {
                "id": [1, 2, 3],
                "title": ["Compiler", "Website", "Docs"],
                "owner": ["Ada", "Cy", "Eli"],
            }
        )
        conn.create_arrow_table("Project", projects)
        result = conn.execute("MATCH (p:Project) RETURN p.title, p.owner ORDER BY p.id")
        print("\nArrow-backed Project table:")
        print(result.get_as_df())

        # Arrow-backed tables take part in ordinary Cypher: here we join them with
        # the native Employee table through the owner column.
        joined = conn.execute(
            "MATCH (p:Project), (e:Employee) WHERE p.owner = e.name "
            "RETURN p.title AS project, e.name AS owner, e.team AS team ORDER BY project"
        ).get_as_df()
        print("\nProjects joined with employees:")
        print(joined)

        conn.drop_arrow_table("Project")


if __name__ == "__main__":
    main()
