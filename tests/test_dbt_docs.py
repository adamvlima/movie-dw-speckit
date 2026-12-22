"""Every dbt model and every model column has a description (tasks.md T050, constitution I).

Runs ``dbt parse`` and reads ``dbt/target/manifest.json``. When a warehouse exists, each model's
documented columns are also compared with the built table's columns, so an undocumented column
cannot hide by being left out of schema.yml.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DBT_DIR = REPO_ROOT / "dbt"
CURRENT = REPO_ROOT / "data" / "current"


def _dbt() -> str:
    candidate = Path(sys.executable).parent / "dbt"
    return str(candidate) if candidate.exists() else (shutil.which("dbt") or "dbt")


@pytest.fixture(scope="module")
def manifest(tmp_path_factory: pytest.TempPathFactory) -> dict:
    snapshot_dir = CURRENT if (CURRENT / "warehouse.duckdb").exists() else tmp_path_factory.mktemp("snapshot")
    target = tmp_path_factory.mktemp("dbt_target")
    env = {**os.environ, "MOVIE_DW_SNAPSHOT_DIR": str(snapshot_dir)}
    result = subprocess.run(
        [_dbt(), "parse", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
         "--target-path", str(target), "--quiet"],
        env=env, capture_output=True, text=True, cwd=REPO_ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads((target / "manifest.json").read_text())


def _models(manifest: dict) -> list[dict]:
    models = [n for n in manifest["nodes"].values() if n["resource_type"] == "model"]
    assert models, "dbt parse found no models"
    return models


def test_every_model_has_a_description(manifest):
    missing = sorted(m["name"] for m in _models(manifest) if not m["description"].strip())
    assert not missing, f"models without a description: {missing}"


def test_every_documented_column_has_a_description(manifest):
    missing = sorted(
        f"{m['name']}.{name}"
        for m in _models(manifest)
        for name, column in m["columns"].items()
        if not column["description"].strip()
    )
    assert not missing, f"columns without a description: {missing}"


@pytest.mark.skipif(not (CURRENT / "warehouse.duckdb").exists(), reason="no data/current warehouse")
def test_every_built_column_is_documented(manifest):
    with duckdb.connect(str(CURRENT / "warehouse.duckdb"), read_only=True) as con:
        built: dict[str, set[str]] = {}
        for table, column in con.execute(
            "select table_name, column_name from information_schema.columns where table_schema = 'main'"
        ).fetchall():
            built.setdefault(table, set()).add(column.lower())
    undocumented = []
    for model in _models(manifest):
        documented = {name.lower() for name, c in model["columns"].items() if c["description"].strip()}
        for column in sorted(built.get(model["name"], set()) - documented):
            undocumented.append(f"{model['name']}.{column}")
    assert not undocumented, f"built columns without a description: {undocumented}"
    assert {m["name"] for m in _models(manifest)} <= set(built), "a model has no built table"
