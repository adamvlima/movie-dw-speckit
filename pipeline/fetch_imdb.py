"""Download the IMDb bulk files unchanged (research R-01, contracts/raw-sources.md).

Each file is streamed to ``<name>.part`` and renamed when complete, so a partial download is
never mistaken for a finished one. Files already present are skipped when resuming. File
contents are never printed (constitution agent rule).
"""

from __future__ import annotations

import os
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from pipeline import snapshot

BASE_URL = "https://datasets.imdbws.com/"
FILES = ("title.basics.tsv.gz", "title.ratings.tsv.gz")
USER_AGENT = "movie-dw/0.1"
CHUNK_BYTES = 1 << 20
TIMEOUT_SECONDS = 60


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _download(url: str, dest: Path, opener: Callable) -> int:
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener(request, timeout=TIMEOUT_SECONDS) as response, open(part, "wb") as out:
        shutil.copyfileobj(response, out, CHUNK_BYTES)
    size = part.stat().st_size
    os.replace(part, dest)
    return size


def fetch(
    snapshot_dir: Path | None = None,
    opener: Callable | None = None,
    now: Callable[[], datetime] = _utc_now,
    log: Callable[[str], None] = lambda msg: print(msg, file=sys.stderr),
) -> list[Path]:
    """Download any missing IMDb file into ``<snapshot>/raw/imdb/`` and update the manifest.

    The snapshot date is the date of the first file actually downloaded for this snapshot; a
    resumed snapshot whose files are already present keeps its original date (R-06).
    """
    snapshot_dir = snapshot_dir or snapshot.next_dir()
    opener = opener or urllib.request.urlopen
    target = snapshot_dir / "raw" / "imdb"
    target.mkdir(parents=True, exist_ok=True)
    manifest = snapshot.read_manifest(snapshot_dir)
    downloaded_at: dict[str, str] = manifest.setdefault("imdb_downloaded_at", {})

    paths = []
    for name in FILES:
        dest = target / name
        paths.append(dest)
        if dest.exists():
            log(f"IMDb {name}: already present, skipped")
            continue
        size = _download(BASE_URL + name, dest, opener)
        moment = now()
        if not downloaded_at:
            manifest["snapshot_date"] = moment.astimezone(timezone.utc).date().isoformat()
        downloaded_at[name.removesuffix(".tsv.gz")] = _iso(moment)
        snapshot.write_manifest(snapshot_dir, manifest)
        log(f"IMDb {name}: downloaded {size / 1e6:.1f} MB")
    return paths
