from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from capi_xfails import CAPI_XFAILS
from riag_test_paths import DATASET_ROOT, RIAG_ROOT

python_build_dir = Path(__file__).parent.parent / "build"
try:
    import riag
except ModuleNotFoundError:
    sys.path.append(str(python_build_dir))
    import riag

if TYPE_CHECKING:
    from type_aliases import ConnDB


_USING_CAPI_BACKEND: bool | None = None


def _using_capi_backend() -> bool:
    global _USING_CAPI_BACKEND
    if _USING_CAPI_BACKEND is None:
        db = riag.Database(":memory:", lazy_init=True)
        _USING_CAPI_BACKEND = not db._use_pybind_backend
    return _USING_CAPI_BACKEND


# Probe outcome per extension: ("ok", ""), ("unavailable", reason) or ("broken", reason).
_EXTENSION_PROBE_CACHE: dict[str, tuple[str, str]] = {}

# Runs in a fresh interpreter. In-process, INSTALL segfaults on Linux with the
# released libriag.so once a library that loads the system libstdc++.so.6 (pyarrow,
# pandas, torch) has been imported: libriag.so links libstdc++ statically and exports
# its symbols, and the two runtimes' locale state collide in std::regex while httplib
# builds the download client. That is an engine packaging bug; the probe must not
# take the whole test run down with it.
_EXTENSION_PROBE_SCRIPT = """
import json, sys
import riag

name, pool, max_db = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
db = riag.Database(":memory:", buffer_pool_size=pool, max_db_size=max_db)
conn = riag.Connection(db)
try:
    conn.execute(f"INSTALL {name};")
    outcome = {"installed": True}
except RuntimeError as install_error:
    outcome = {"install_error": str(install_error)}
    try:
        conn.execute(f"LOAD {name};")
        outcome["loaded"] = True  # already installed locally
    except RuntimeError:
        pass
conn.close()
db.close()
print(json.dumps(outcome))
"""


def _is_extension_download_failure(message: str) -> bool:
    """Return True if an INSTALL error is a download/IO failure (not a logic error)."""
    return "Failed to download extension" in message or message.startswith(
        "IO exception: HTTP"
    )


def _probe_extension(name: str) -> tuple[str, str]:
    """
    Find out once per process whether extension ``name`` can be installed.

    Returns ``("ok", "")`` when ``INSTALL`` (or, after a failed download, ``LOAD`` of an
    already-installed copy) works, ``("unavailable", reason)`` when only the download
    failed, and ``("broken", reason)`` for any other failure, including a crash of the
    probe itself. The database is sized like the other fixtures: the default
    max_db_size reserves an 8 TiB mmap, which CI runners refuse.
    """
    if name in _EXTENSION_PROBE_CACHE:
        return _EXTENSION_PROBE_CACHE[name]

    import json
    import subprocess

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            _EXTENSION_PROBE_SCRIPT,
            name,
            str(_POOL_SIZE_),
            str(_MAX_DB_SIZE_),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0:
        tail = " ".join(proc.stderr.split()[-60:])
        outcome = ("broken", f"probe exited with {proc.returncode}: {tail}")
    else:
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        message = result.get("install_error", "")
        if result.get("installed") or result.get("loaded"):
            outcome = ("ok", "")
        elif _is_extension_download_failure(message):
            outcome = ("unavailable", message)
        else:
            outcome = ("broken", message)

    _EXTENSION_PROBE_CACHE[name] = outcome
    return outcome


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "requires_extension(name): skip the test when the named engine extension "
        "cannot be downloaded/installed (e.g. the extension server is unreachable)",
    )


def pytest_runtest_setup(item: pytest.Item) -> None:
    for marker in item.iter_markers(name="requires_extension"):
        for name in marker.args:
            status, reason = _probe_extension(name)
            if status == "unavailable":
                pytest.skip(f"extension '{name}' is not available: {reason}")
            if status == "broken":
                pytest.fail(f"extension '{name}' could not be installed: {reason}")


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    del config
    if not _using_capi_backend():
        return

    reason = "Known C-API backend failure"
    for item in items:
        if item.nodeid in CAPI_XFAILS:
            item.add_marker(pytest.mark.xfail(reason=reason, strict=True, run=False))


def init_npy(conn: riag.Connection) -> None:
    conn.execute("""
        CREATE NODE TABLE npyoned (
          i64 INT64,
          i32 INT32,
          i16 INT16,
          f64 DOUBLE,
          f32 FLOAT,
          PRIMARY KEY(i64)
        );
        """)
    conn.execute(f"""
        COPY npyoned from (
          "{RIAG_ROOT}/dataset/npy-1d/one_dim_int64.npy",
          "{RIAG_ROOT}/dataset/npy-1d/one_dim_int32.npy",
          "{RIAG_ROOT}/dataset/npy-1d/one_dim_int16.npy",
          "{RIAG_ROOT}/dataset/npy-1d/one_dim_double.npy",
          "{RIAG_ROOT}/dataset/npy-1d/one_dim_float.npy") BY COLUMN;
        """)
    conn.execute("""
        CREATE NODE TABLE npytwod (
          id INT64,
          i64 INT64[3],
          i32 INT32[3],
          i16 INT16[3],
          f64 DOUBLE[3],
          f32 FLOAT[3],
          PRIMARY KEY(id)
        );
        """)
    conn.execute(f"""
        COPY npytwod FROM (
          "{RIAG_ROOT}/dataset/npy-2d/id_int64.npy",
          "{RIAG_ROOT}/dataset/npy-2d/two_dim_int64.npy",
          "{RIAG_ROOT}/dataset/npy-2d/two_dim_int32.npy",
          "{RIAG_ROOT}/dataset/npy-2d/two_dim_int16.npy",
          "{RIAG_ROOT}/dataset/npy-2d/two_dim_double.npy",
          "{RIAG_ROOT}/dataset/npy-2d/two_dim_float.npy") BY COLUMN;
        """)


def init_tensor(conn: riag.Connection) -> None:
    conn.execute("""
        CREATE NODE TABLE tensor (
          ID INT64,
          boolTensor BOOLEAN[],
          doubleTensor DOUBLE[][],
          intTensor INT64[][][],
          oneDimInt INT64,
          PRIMARY KEY (ID)
        );
        """)
    conn.execute(
        f'COPY tensor FROM "{RIAG_ROOT}/dataset/tensor-list/vTensor.csv" (HEADER=true)'
    )


def init_long_str(conn: riag.Connection) -> None:
    conn.execute(
        "CREATE NODE TABLE personLongString (name STRING, spouse STRING, PRIMARY KEY(name))"
    )
    conn.execute(
        f'COPY personLongString FROM "{RIAG_ROOT}/dataset/long-string-pk-tests/vPerson.csv"'
    )
    conn.execute(
        "CREATE REL TABLE knowsLongString (FROM personLongString TO personLongString, MANY_MANY)"
    )
    conn.execute(
        f'COPY knowsLongString FROM "{RIAG_ROOT}/dataset/long-string-pk-tests/eKnows.csv"'
    )


data_file_extentions = ["csv", "parquet", "npy", "ttl", "nq", "json", "riag_extension"]
data_file_pattern = "|".join(data_file_extentions)
data_file_regex = re.compile(rf'"([^"]+\.({data_file_pattern}))"', re.IGNORECASE)


def _rewrite_data_paths(line: str, base_dir: Path) -> str:
    """
    Prefix every quoted data file in ``line`` with ``base_dir``.

    The directory is spliced in through a replacement function (so backslashes
    or other regex-template characters in the path are never interpreted) and
    rendered with forward slashes, because riag's Cypher parser does not accept
    Windows path separators.
    """
    prefix = base_dir.as_posix()
    return data_file_regex.sub(lambda m: f'"{prefix}/{m.group(1)}"', line)


def init_tinysnb(conn: riag.Connection) -> None:
    tinysnb_path = (DATASET_ROOT / "tinysnb").resolve()

    schema_path = tinysnb_path / "schema.cypher"
    with schema_path.open(mode="r") as f:
        for line in f.readlines():
            line = line.strip()
            if line:
                conn.execute(line)

    copy_path = tinysnb_path / "copy.cypher"
    with copy_path.open(mode="r") as f:
        for line in f.readlines():
            line = line.strip()

            # handle multiple file paths in one COPY statement
            line = _rewrite_data_paths(line, tinysnb_path)

            if line:
                conn.execute(line)


def init_demo(conn: riag.Connection) -> None:
    demodb_path = (DATASET_ROOT / "demo-db" / "csv").resolve()

    schema_path = demodb_path / "schema.cypher"
    with schema_path.open(mode="r") as f:
        for line in f.readlines():
            line = line.strip()
            if line:
                conn.execute(line)

    copy_path = demodb_path / "copy.cypher"
    with copy_path.open(mode="r") as f:
        for line in f.readlines():
            line = line.strip()

            # handle multiple file paths in one COPY statement
            line = _rewrite_data_paths(line, demodb_path)

            if line:
                conn.execute(line)


def init_movie_serial(conn: riag.Connection) -> None:
    conn.execute("""
        CREATE NODE TABLE moviesSerial (
          ID SERIAL,
          name STRING,
          length INT32,
          note STRING,
          PRIMARY KEY (ID)
        );""")
    conn.execute(
        f'COPY moviesSerial from "{RIAG_ROOT}/dataset/tinysnb-serial/vMovies.csv"'
    )


_POOL_SIZE_: int = 256 * 1024 * 1024
# Use 1GB max DB size for tests to avoid exhausting virtual address space
# when many databases are open simultaneously (CI runners may have tight VA limits)
_MAX_DB_SIZE_: int = 1 << 30


def get_db_file_path(tmp_path: Path) -> Path:
    """Return the path to the database file."""
    return tmp_path / "db.riag"


def init_db(path: Path) -> Path:
    if Path(path).exists():
        shutil.rmtree(path)
        Path.mkdir(path)

    db_path = get_db_file_path(path)
    conn, db = create_conn_db(db_path, read_only=False)
    try:
        init_tinysnb(conn)
        init_demo(conn)
        init_npy(conn)
        init_tensor(conn)
        init_long_str(conn)
        init_movie_serial(conn)
    finally:
        conn.close()
        db.close()
    return db_path


_READONLY_CONN_DB_: ConnDB | None = None
_READONLY_ASYNC_CONNECTION_: riag.AsyncConnection | None = None


def _close_cached_readonly_state() -> None:
    global _READONLY_ASYNC_CONNECTION_, _READONLY_CONN_DB_

    if _READONLY_ASYNC_CONNECTION_ is not None:
        _READONLY_ASYNC_CONNECTION_.close()
        _READONLY_ASYNC_CONNECTION_ = None

    if _READONLY_CONN_DB_ is not None:
        conn, db = _READONLY_CONN_DB_
        conn.close()
        db.close()
        _READONLY_CONN_DB_ = None


def create_conn_db(path: Path, *, read_only: bool) -> ConnDB:
    """Return a new connection and database."""
    db = riag.Database(
        path,
        buffer_pool_size=_POOL_SIZE_,
        read_only=read_only,
        max_db_size=_MAX_DB_SIZE_,
    )
    conn = riag.Connection(db, num_threads=4)
    return conn, db


@pytest.fixture
def conn_db_readonly(tmp_path: Path) -> ConnDB:
    """Return a cached read-only connection and database."""
    global _READONLY_CONN_DB_
    if _READONLY_CONN_DB_ is None:
        _READONLY_CONN_DB_ = create_conn_db(init_db(tmp_path), read_only=True)
    return _READONLY_CONN_DB_


@pytest.fixture
def conn_db_readwrite(tmp_path: Path) -> ConnDB:
    """Return a new writable connection and database."""
    conn, db = create_conn_db(init_db(tmp_path), read_only=False)
    try:
        yield conn, db
    finally:
        conn.close()
        db.close()


@pytest.fixture
def async_connection_readonly(tmp_path: Path) -> riag.AsyncConnection:
    """Return a read-only async connection."""
    conn, db = create_conn_db(init_db(tmp_path), read_only=True)
    conn.close()
    async_conn = riag.AsyncConnection(db, max_threads_per_query=4)
    try:
        yield async_conn
    finally:
        async_conn.close()
        db.close()


@pytest.fixture
def async_connection_readwrite(tmp_path: Path) -> riag.AsyncConnection:
    """Return a writeable async connection."""
    conn, db = create_conn_db(init_db(tmp_path), read_only=False)
    conn.close()
    async_conn = riag.AsyncConnection(db, max_threads_per_query=4)
    try:
        yield async_conn
    finally:
        async_conn.close()
        db.close()


@pytest.fixture
def conn_db_empty(tmp_path: Path) -> ConnDB:
    """Return a new empty connection and database."""
    conn, db = create_conn_db(get_db_file_path(tmp_path), read_only=False)
    try:
        yield conn, db
    finally:
        conn.close()
        db.close()


@pytest.fixture(scope="session")
def max_db_size() -> int:
    """Return the maximum database size used across tests."""
    return _MAX_DB_SIZE_


@pytest.fixture
def conn_db_in_mem() -> ConnDB:
    """Return a new in-memory connection and database."""
    db = riag.Database(
        database_path=":memory:",
        buffer_pool_size=_POOL_SIZE_,
        read_only=False,
        max_db_size=_MAX_DB_SIZE_,
    )
    conn = riag.Connection(db, num_threads=4)
    try:
        yield conn, db
    finally:
        conn.close()
        db.close()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    del session, exitstatus
    _close_cached_readonly_state()


@pytest.fixture
def build_dir() -> Path:
    return python_build_dir
