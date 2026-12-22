"""CSV export of every mart (tasks.md T044, research R-12, FR-027, SC-009)."""

from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from marts_contract import MART_COLUMNS, build_tiny_warehouse
from pipeline import export_csv

REPO_ROOT = Path(__file__).resolve().parent.parent
REAL_WAREHOUSE = REPO_ROOT / "data" / "current" / "warehouse.duckdb"


@pytest.fixture
def snapshot_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "current"
    build_tiny_warehouse(directory)
    return directory


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


def table_as_text(con: duckdb.DuckDBPyConnection, mart: str) -> list[list[str]]:
    """The table's rows as the text DuckDB gives each value, NULL as '', in export order."""
    rows = con.execute(f"select columns(*)::varchar from {mart} order by all").fetchall()
    return [["" if value is None else value for value in row] for row in rows]


def test_one_csv_per_mart_and_nothing_else(snapshot_dir):
    written = export_csv.export(snapshot_dir)
    csv_dir = snapshot_dir / "output" / "csv"
    assert sorted(p.name for p in csv_dir.iterdir()) == sorted(f"{m}.csv" for m in MART_COLUMNS)
    assert sorted(written) == sorted(csv_dir / f"{m}.csv" for m in MART_COLUMNS)


@pytest.mark.parametrize("mart", sorted(MART_COLUMNS))
def test_headers_match_the_contract(snapshot_dir, mart):
    export_csv.export(snapshot_dir)
    header, _ = read_csv(snapshot_dir / "output" / "csv" / f"{mart}.csv")
    assert header == MART_COLUMNS[mart]


@pytest.mark.parametrize("mart", sorted(MART_COLUMNS))
def test_rows_and_values_equal_the_table(snapshot_dir, mart):
    export_csv.export(snapshot_dir)
    _, rows = read_csv(snapshot_dir / "output" / "csv" / f"{mart}.csv")
    with duckdb.connect(str(snapshot_dir / "warehouse.duckdb"), read_only=True) as con:
        assert rows == table_as_text(con, mart)


def test_text_with_commas_and_quotes_survives(snapshot_dir):
    export_csv.export(snapshot_dir)
    _, rows = read_csv(snapshot_dir / "output" / "csv" / "mart_movie_gap.csv")
    assert 'Hello, "World"' in [row[2] for row in rows]


def test_export_replaces_stale_files(snapshot_dir):
    csv_dir = snapshot_dir / "output" / "csv"
    csv_dir.mkdir(parents=True)
    (csv_dir / "mart_removed_long_ago.csv").write_text("old")
    export_csv.export(snapshot_dir)
    assert not (csv_dir / "mart_removed_long_ago.csv").exists()


def test_rerun_gives_identical_files(snapshot_dir):
    first = {p.name: p.read_bytes() for p in export_csv.export(snapshot_dir)}
    second = {p.name: p.read_bytes() for p in export_csv.export(snapshot_dir)}
    assert first == second  # deterministic order (SC-007)


def test_missing_warehouse_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        export_csv.export(tmp_path / "empty")


@pytest.mark.skipif(not REAL_WAREHOUSE.exists(), reason="no data/current snapshot yet")
def test_real_marts_match_the_contract():
    with duckdb.connect(str(REAL_WAREHOUSE), read_only=True) as con:
        for mart, columns in MART_COLUMNS.items():
            actual = [row[0] for row in con.execute(f"describe {mart}").fetchall()]
            assert actual == columns, mart
