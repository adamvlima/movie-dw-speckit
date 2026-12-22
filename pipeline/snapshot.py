"""Snapshot folders, manifest and the atomic swap (research R-06, contracts/raw-sources.md).

Layout under the data root (``MOVIE_DW_DATA_DIR``, default ``./data``)::

    next/      the snapshot being built; resumable
    current/   the live snapshot
    previous/  exists only for a moment during swap()

Each snapshot folder holds ``raw/`` (manifest.json, imdb/, tmdb/), ``warehouse.duckdb`` and
``output/``.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

MANIFEST_NAME = "manifest.json"


def data_root() -> Path:
    return Path(os.environ.get("MOVIE_DW_DATA_DIR", "data"))


def next_dir() -> Path:
    return data_root() / "next"


def current_dir() -> Path:
    return data_root() / "current"


def previous_dir() -> Path:
    return data_root() / "previous"


def manifest_path(snapshot_dir: Path) -> Path:
    return snapshot_dir / "raw" / MANIFEST_NAME


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def new_manifest(snapshot_date: date) -> dict[str, Any]:
    """Every key from the start, so ``stg_snapshot`` builds before any TMDB lookup."""
    return {
        "snapshot_date": snapshot_date.isoformat(),
        "imdb_downloaded_at": {},
        "scope_size": 0,
        "tmdb_attempted": 0,
        "tmdb_failed": 0,
        "tmdb_failure_share": 0.0,
        "runs": [],
    }


def read_manifest(snapshot_dir: Path) -> dict[str, Any]:
    with open(manifest_path(snapshot_dir), encoding="utf-8") as fh:
        return json.load(fh)


def write_manifest(snapshot_dir: Path, manifest: dict[str, Any]) -> None:
    """Write through a temporary file and rename, so a crash never leaves half a manifest."""
    path = manifest_path(snapshot_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def start_or_resume(fresh: bool, today: date | None = None) -> Path:
    """Return ``next/``, creating it with a new manifest, or resuming the unfinished one.

    ``fresh`` deletes any existing ``next/`` first. A resumed snapshot keeps the
    ``snapshot_date`` already in its manifest.
    """
    target = next_dir()
    if fresh and target.exists():
        shutil.rmtree(target)
    (target / "raw" / "imdb").mkdir(parents=True, exist_ok=True)
    (target / "raw" / "tmdb").mkdir(parents=True, exist_ok=True)
    if not manifest_path(target).exists():
        write_manifest(target, new_manifest(today or utc_today()))
    return target


def swap() -> None:
    """``current`` → ``previous``, ``next`` → ``current``, then delete ``previous``.

    Both renames are on one disk, so each is atomic. If an earlier swap stopped between the
    two renames (``previous`` exists, ``current`` doesn't), the old snapshot is restored first.
    """
    nxt, cur, prev = next_dir(), current_dir(), previous_dir()
    if not nxt.is_dir():
        raise FileNotFoundError(f"no snapshot to swap in: {nxt} does not exist")
    if prev.exists():
        if cur.exists():
            shutil.rmtree(prev)
        else:
            os.rename(prev, cur)
    if cur.exists():
        os.rename(cur, prev)
    os.rename(nxt, cur)
    if prev.exists():
        shutil.rmtree(prev)
