"""
Asynchronous queries with AsyncConnection.

Shows how to:

* create an ``AsyncConnection`` (a pool of connections plus worker threads),
* ``await`` queries and run many of them concurrently with ``asyncio.gather``,
* pass parameters and handle errors in coroutines,
* set a query timeout,
* cancel a long-running query by cancelling its task.

Only ``riag`` and the Python standard library are needed.

Note: unless the database is opened with ``enable_multi_writes=True``, only one
write transaction can run at a time, so run writes one after another (or in a
single statement) and fan out only the reads.

Run it with::

    python examples/plain/07_async.py
"""

import asyncio
import time

import riag

# A deliberately expensive query: a three-way cross product that can be interrupted.
SLOW_QUERY = (
    "MATCH (a:Number), (b:Number), (c:Number) WHERE a.n + b.n + c.n = 7 RETURN count(*)"
)


async def run() -> None:
    """Run concurrent, failing, timed-out and cancelled queries."""
    with riag.Database() as db:
        # max_concurrent_queries is both the number of connections and of threads.
        conn = riag.AsyncConnection(db, max_concurrent_queries=4)
        try:
            # 1. Setup: a single write statement ----------------------------------------
            await conn.execute("CREATE NODE TABLE Number(n INT64, PRIMARY KEY (n))")
            await conn.execute("UNWIND range(1, 3000) AS i CREATE (:Number {n: i})")

            # 2. Many reads at once -------------------------------------------------------
            started = time.perf_counter()
            results = await asyncio.gather(
                *(
                    conn.execute(
                        "MATCH (x:Number) WHERE x.n % 5 = $remainder RETURN $remainder, count(*)",
                        {"remainder": r},
                    )
                    for r in range(5)
                )
            )
            for result in results:
                print("  remainder, count:", result.get_next())
            print(
                f"5 concurrent queries finished in {time.perf_counter() - started:.3f}s"
            )

            # 3. Errors surface when the coroutine is awaited -----------------------------
            try:
                await conn.execute("MATCH (x:DoesNotExist) RETURN x")
            except RuntimeError as exc:
                print("expected error:", exc)

            # With return_exceptions=True, gather() reports failures without raising.
            outcomes = await asyncio.gather(
                conn.execute("RETURN 1"),
                conn.execute("THIS IS NOT CYPHER"),
                return_exceptions=True,
            )
            print("gather outcomes:", [type(o).__name__ for o in outcomes])

            # 4. Timeouts --------------------------------------------------------------------
            conn.set_query_timeout(
                500
            )  # milliseconds, applies to every pooled connection
            started = time.perf_counter()
            try:
                await conn.execute(SLOW_QUERY)
            except RuntimeError as exc:
                print(f"timeout after {time.perf_counter() - started:.1f}s:", exc)
            conn.set_query_timeout(0)  # 0 disables the timeout again

            # 5. Cancellation ------------------------------------------------------------------
            # Cancelling the awaiting task interrupts the running query.
            task = asyncio.create_task(conn.execute(SLOW_QUERY))
            await asyncio.sleep(0.3)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                print("task cancelled, the query was interrupted")

            # The pool keeps working afterwards.
            print("still alive:", (await conn.execute("RETURN 'ok'")).get_next())
        finally:
            conn.close()  # also happens automatically when the object is garbage collected


def main() -> None:
    """Run the coroutine on a fresh event loop."""
    asyncio.run(run())


if __name__ == "__main__":
    main()
