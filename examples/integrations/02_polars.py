"""
RiaGraph and polars.

Shows how to:

* turn any query result into a ``polars.DataFrame`` with ``get_as_pl()``,
* transform the result with the polars expression API,
* load a polars DataFrame into the graph through an ``UNWIND $rows`` parameter,
* expose a polars DataFrame as an Arrow memory-backed node table and a
  relationship table (``create_arrow_table`` / ``create_arrow_rel_table``).

Needs ``polars`` (``pip install polars``) in addition to ``riag``.

Not shown: scanning a DataFrame variable directly with ``LOAD FROM df`` or
``COPY ... FROM df``. That feature is implemented by the optional pybind
backend; with the default C-API backend only some cases work (see
``test/capi_xfails.py``).

Run it with::

    python examples/integrations/02_polars.py
"""

import datetime
import sys

import riag

try:
    import polars as pl
except ImportError:
    sys.exit("This example needs polars: pip install polars")


def main() -> None:
    """Move data between polars and RiaGraph."""
    # Plain ASCII tables so the output also prints on consoles that cannot show box-drawing characters.
    pl.Config.set_tbl_formatting("ASCII_FULL")

    with riag.Database() as db, riag.Connection(db) as conn:
        # 1. Schema ---------------------------------------------------------------------------
        conn.execute(
            "CREATE NODE TABLE Sensor(id INT64, site STRING, installed DATE, PRIMARY KEY (id))"
        )
        conn.execute(
            "CREATE NODE TABLE Reading(id INT64, sensor INT64, celsius DOUBLE, PRIMARY KEY (id))"
        )
        conn.execute("CREATE REL TABLE Measured(FROM Sensor TO Reading)")
        # 2. polars -> graph via a list-of-dicts parameter ---------------------------------
        sensors = pl.DataFrame(
            {
                "id": [1, 2, 3],
                "site": ["roof", "cellar", "garden"],
                "installed": [
                    datetime.date(2023, 1, 5),
                    datetime.date(2023, 2, 9),
                    datetime.date(2023, 4, 1),
                ],
            }
        )
        conn.execute(
            "UNWIND $rows AS r CREATE (:Sensor {id: r.id, site: r.site, installed: r.installed})",
            {"rows": sensors.to_dicts()},
        )
        readings = pl.DataFrame(
            {
                "id": list(range(1, 10)),
                "sensor": [1, 1, 1, 2, 2, 2, 3, 3, 3],
                "celsius": [20.5, 21.0, 22.5, 10.0, 11.5, 9.5, 5.0, 4.5, 6.0],
            }
        )
        conn.execute(
            "UNWIND $rows AS r CREATE (:Reading {id: r.id, sensor: r.sensor, celsius: r.celsius})",
            {"rows": readings.to_dicts()},
        )
        conn.execute(
            "MATCH (s:Sensor), (r:Reading) WHERE r.sensor = s.id CREATE (s)-[:Measured]->(r)"
        )

        # 3. Query result -> polars
        df = conn.execute(
            "MATCH (s:Sensor)-[:Measured]->(r:Reading) "
            "RETURN s.id AS sensor, s.site AS site, s.installed AS installed, r.celsius AS celsius ORDER BY r.id"
        ).get_as_pl()
        print(df.head(4))
        print("schema:", dict(df.schema))

        # 4. Use polars for the analysis ----------------------------------------------------
        summary = (
            df.group_by("sensor", "site")
            .agg(
                pl.col("celsius").mean().alias("mean"),
                pl.col("celsius").max().alias("max"),
            )
            .sort("sensor")
        )
        print("\nPer-sensor summary computed in polars:")
        print(summary)

        # 5. polars -> Arrow memory-backed tables ------------------------------------------
        # The DataFrames are exposed to Cypher directly, without importing them.
        # A relationship table needs "from" and "to" columns holding the values of
        # the primary-key column (here: id) of the connected nodes.
        stations = pl.DataFrame(
            {"id": [1, 2, 3, 4], "name": ["Alpha", "Beta", "Gamma", "Delta"]}
        )
        links = pl.DataFrame(
            {"from": [1, 1, 2, 3], "to": [2, 3, 4, 4], "minutes": [5, 12, 7, 3]}
        )
        conn.create_arrow_table("Station", stations)
        conn.create_arrow_rel_table("Link", links, "Station", "Station")

        print("\nStations reachable from Alpha in at most two hops:")
        result = conn.execute(
            "MATCH (a:Station {name: 'Alpha'})-[:Link*1..2]->(b:Station) "
            "RETURN DISTINCT b.name AS station ORDER BY station"
        )
        print(result.get_as_pl())

        print("\nTotal travel time of each two-hop route out of Alpha:")
        result = conn.execute(
            "MATCH (a:Station {name: 'Alpha'})-[l1:Link]->(b:Station)-[l2:Link]->(c:Station) "
            "RETURN b.name AS via, c.name AS destination, l1.minutes + l2.minutes AS minutes ORDER BY minutes"
        )
        print(result.get_as_pl())

        conn.drop_arrow_table("Link")
        conn.drop_arrow_table("Station")


if __name__ == "__main__":
    main()
