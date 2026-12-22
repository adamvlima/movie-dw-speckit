"""Export every mart to CSV (FR-027, research R-12). A separate, removable delivery step.

Writes ``<snapshot>/output/csv/<mart>.csv`` for every ``mart_*`` table in the snapshot's
warehouse: UTF-8, comma-separated, with a header row, ``.`` as the decimal point and an empty
field for NULL. Rows are sorted (``ORDER BY ALL``) so a rebuild from the same snapshot writes
identical files (SC-007). Old CSV files in the folder are removed first.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

import duckdb

from pipeline import snapshot


def mart_names(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        "select table_name from information_schema.tables "
        "where table_schema = 'main' and table_name like 'mart\\_%' escape '\\' order by table_name"
    ).fetchall()
    return [row[0] for row in rows]


def export(
    snapshot_dir: Path | None = None,
    log: Callable[[str], None] = lambda msg: print(msg, file=sys.stderr),
) -> list[Path]:
    """Write one CSV per mart and return their paths."""
    snapshot_dir = snapshot_dir or snapshot.current_dir()
    warehouse = snapshot_dir / "warehouse.duckdb"
    if not warehouse.exists():
        raise FileNotFoundError(f"no warehouse to export: {warehouse} does not exist")
    out_dir = snapshot_dir / "output" / "csv"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.csv"):
        old.unlink()

    written = []
    with duckdb.connect(str(warehouse), read_only=True) as con:
        for mart in mart_names(con):
            path = out_dir / f"{mart}.csv"
            target = str(path).replace("'", "''")
            con.execute(f"copy (select * from {mart} order by all) to '{target}' (header, delimiter ',')")
            written.append(path)
    log(f"CSV: wrote {len(written)} files to {out_dir}")
    return written
