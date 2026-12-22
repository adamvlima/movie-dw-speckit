"""Snapshot folders, manifest and the atomic swap (tasks.md T008, research R-06)."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

import pytest

from pipeline import snapshot


def tree_digest(root: Path) -> dict[str, str]:
    """Relative path → sha256 of every file under ``root`` (byte-for-byte comparison)."""
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def make_current(data_root: Path) -> Path:
    current = data_root / "current"
    (current / "raw").mkdir(parents=True, exist_ok=True)
    (current / "raw" / "manifest.json").write_text('{"snapshot_date": "2026-01-01"}')
    (current / "warehouse.duckdb").write_bytes(b"old warehouse \x00\x01")
    return current


def test_paths_follow_data_dir(data_root: Path) -> None:
    assert snapshot.data_root() == data_root
    assert snapshot.next_dir() == data_root / "next"
    assert snapshot.current_dir() == data_root / "current"
    assert snapshot.previous_dir() == data_root / "previous"


def test_data_dir_defaults_to_dot_data(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MOVIE_DW_DATA_DIR", raising=False)
    assert snapshot.data_root() == Path("data")


def test_new_snapshot_writes_full_manifest(data_root: Path) -> None:
    next_dir = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))
    assert next_dir == data_root / "next"
    assert (next_dir / "raw" / "imdb").is_dir()
    assert (next_dir / "raw" / "tmdb").is_dir()
    manifest = snapshot.read_manifest(next_dir)
    assert manifest["snapshot_date"] == "2026-12-21"
    assert manifest["imdb_downloaded_at"] == {}
    assert manifest["scope_size"] == 0
    assert manifest["tmdb_attempted"] == 0
    assert manifest["tmdb_failed"] == 0
    assert manifest["tmdb_failure_share"] == 0.0
    assert isinstance(manifest["tmdb_failure_share"], float)
    assert manifest["runs"] == []


def test_resume_keeps_snapshot_date(data_root: Path) -> None:
    first = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))
    (first / "raw" / "imdb" / "title.basics.tsv.gz").write_bytes(b"partial work")
    resumed = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 23))
    assert resumed == first
    assert snapshot.read_manifest(resumed)["snapshot_date"] == "2026-12-21"
    assert (resumed / "raw" / "imdb" / "title.basics.tsv.gz").read_bytes() == b"partial work"


def test_fresh_deletes_next(data_root: Path) -> None:
    first = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))
    leftover = first / "raw" / "tmdb" / "lookups.jsonl"
    leftover.write_text('{"imdb_id": "tt1"}\n')
    fresh = snapshot.start_or_resume(fresh=True, today=date(2026, 12, 23))
    assert not leftover.exists()
    assert snapshot.read_manifest(fresh)["snapshot_date"] == "2026-12-23"


def test_write_then_read_manifest_round_trips(data_root: Path) -> None:
    next_dir = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))
    manifest = snapshot.read_manifest(next_dir)
    manifest["tmdb_failed"] = 3
    snapshot.write_manifest(next_dir, manifest)
    assert snapshot.read_manifest(next_dir)["tmdb_failed"] == 3
    assert not list((next_dir / "raw").glob("*.tmp"))


def test_swap_replaces_current_and_deletes_previous(data_root: Path) -> None:
    make_current(data_root)
    next_dir = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))
    (next_dir / "warehouse.duckdb").write_bytes(b"new warehouse")
    new_digest = tree_digest(next_dir)

    snapshot.swap()

    current = data_root / "current"
    assert tree_digest(current) == new_digest
    assert not (data_root / "next").exists()
    assert not (data_root / "previous").exists()


def test_swap_without_existing_current(data_root: Path) -> None:
    (data_root / "current").rmdir()
    next_dir = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))
    snapshot.swap()
    assert snapshot.read_manifest(data_root / "current")["snapshot_date"] == "2026-12-21"
    assert not next_dir.exists()


def test_failure_before_swap_leaves_current_unchanged(data_root: Path) -> None:
    current = make_current(data_root)
    before = tree_digest(current)

    def failing_run() -> None:
        next_dir = snapshot.start_or_resume(fresh=True, today=date(2026, 12, 21))
        (next_dir / "warehouse.duckdb").write_bytes(b"half built")
        raise RuntimeError("dbt build failed")  # the run stops before swap()

    with pytest.raises(RuntimeError):
        failing_run()

    assert tree_digest(current) == before
    assert (data_root / "next" / "warehouse.duckdb").exists()  # next/ kept for resume


def test_swap_with_no_next_raises_and_keeps_current(data_root: Path) -> None:
    current = make_current(data_root)
    before = tree_digest(current)
    (data_root / "next").rmdir()
    with pytest.raises(FileNotFoundError):
        snapshot.swap()
    assert tree_digest(current) == before
