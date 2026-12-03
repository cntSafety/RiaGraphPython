"""Run every script in examples/plain and examples/integrations as a subprocess."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"

# Importable module that each integration example needs (skipped when missing).
INTEGRATION_REQUIREMENTS = {
    "01_pandas.py": "pandas",
    "02_polars.py": "polars",
    "03_pyarrow.py": "pyarrow",
    "04_networkx.py": "networkx",
    "05_torch_geometric.py": "torch_geometric",
}

PLAIN_EXAMPLES = sorted((EXAMPLES_DIR / "plain").glob("*.py"))
INTEGRATION_EXAMPLES = sorted((EXAMPLES_DIR / "integrations").glob("*.py"))


def run_example(script: Path, workdir: Path) -> None:
    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=workdir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, (
        f"{script.name} exited with {completed.returncode}\n"
        f"--- stdout ---\n{completed.stdout}\n--- stderr ---\n{completed.stderr}"
    )
    assert completed.stdout.strip(), f"{script.name} printed nothing"


def test_examples_are_discovered() -> None:
    assert PLAIN_EXAMPLES, "no examples found in examples/plain"
    assert INTEGRATION_EXAMPLES, "no examples found in examples/integrations"
    # Every integration example must declare which library it needs.
    assert {p.name for p in INTEGRATION_EXAMPLES} == set(INTEGRATION_REQUIREMENTS)


@pytest.mark.parametrize("script", PLAIN_EXAMPLES, ids=lambda p: p.name)
def test_plain_example(script: Path, tmp_path: Path) -> None:
    run_example(script, tmp_path)


@pytest.mark.parametrize("script", INTEGRATION_EXAMPLES, ids=lambda p: p.name)
def test_integration_example(script: Path, tmp_path: Path) -> None:
    pytest.importorskip(INTEGRATION_REQUIREMENTS[script.name])
    run_example(script, tmp_path)
