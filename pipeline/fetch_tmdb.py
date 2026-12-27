"""Look up every in-scope movie on TMDB and keep the full responses (FR-006, FR-025, FR-026).

Follows research R-03, R-05 and R-06, and contracts/raw-sources.md:

- The scope IDs come from ``int_movie_scope`` in ``<snapshot>/warehouse.duckdb``.
- Each attempt appends one JSON Lines record to ``<snapshot>/raw/tmdb/lookups.jsonl`` as soon as
  it finishes. The TMDB responses are spliced in as the exact text TMDB sent, so numbers such as
  ``vote_average`` keep their form (R-08).
- On a re-run, IDs whose latest record is ``found`` or ``not_found`` are skipped; ``failed`` and
  missing IDs are tried again.
- Once every ID has been attempted, the manifest counts are updated, and if
  ``failed / scope_size > tmdb_failure_limit`` the run stops with ``FailureLimitExceeded``.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import duckdb

from pipeline import snapshot
from pipeline.errors import FailureLimitExceeded, LookupFailed

DONE_STATUSES = frozenset({"found", "not_found"})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(moment: datetime) -> str:
    moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def lookups_path(snapshot_dir: Path) -> Path:
    return snapshot_dir / "raw" / "tmdb" / "lookups.jsonl"


def read_scope_ids(snapshot_dir: Path) -> list[str]:
    """In-scope IMDb IDs, in scope order, from the snapshot's warehouse."""
    with duckdb.connect(str(snapshot_dir / "warehouse.duckdb"), read_only=True) as con:
        rows = con.execute("select imdb_id from int_movie_scope order by scope_rank").fetchall()
    return [row[0] for row in rows]


def _repair_and_read(path: Path) -> dict[str, str]:
    """Latest status per IMDb ID. A last line cut short by a crash is removed first."""
    if not path.exists():
        return {}
    data = path.read_bytes()
    if data and not data.endswith(b"\n"):
        data = data[: data.rfind(b"\n") + 1]
        path.write_bytes(data)
    latest: dict[str, str] = {}
    for line in data.decode("utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            latest[record["imdb_id"]] = record["status"]
    return latest


def _compact(raw: str) -> str:
    """One-line form of a JSON text. Raw newlines can only be whitespace in valid JSON
    (inside strings they are escaped), so removing them never changes a value."""
    return raw.strip().replace("\r", "").replace("\n", "")


def _record_line(
    imdb_id: str,
    fetched_at: str,
    status: str,
    http_status: int | None,
    error: str | None,
    find_raw: str | None,
    details_raw: Iterable[str],
) -> str:
    fields = [
        ("attempt_id", json.dumps(f"{imdb_id}-{fetched_at}")),
        ("imdb_id", json.dumps(imdb_id)),
        ("fetched_at", json.dumps(fetched_at)),
        ("status", json.dumps(status)),
        ("http_status", json.dumps(http_status)),
        ("error", json.dumps(error)),
        ("find_response", _compact(find_raw) if find_raw is not None else "null"),
        ("details_responses", "[" + ",".join(_compact(d) for d in details_raw) + "]"),
    ]
    return "{" + ", ".join(f'"{key}": {value}' for key, value in fields) + "}"


def _look_up(client: Any, imdb_id: str) -> tuple[str, int | None, str | None, str | None, list[str]]:
    """Return (status, http_status, error, find_raw, details_raw) for one IMDb ID."""
    find_raw: str | None = None
    try:
        find_raw = client.find(imdb_id)
        if find_raw is None:
            return "not_found", 404, None, None, []
        results = json.loads(find_raw).get("movie_results") or []
        details: list[str] = []
        for result in results:
            body = client.movie_details(int(result["id"]))
            if body is not None:
                json.loads(body)  # must be valid JSON before it is spliced into the line
                details.append(body)
        if not details:
            # No movie results, or every details call returned 404.
            return "not_found", 404 if results else 200, None, find_raw, []
        return "found", 200, None, find_raw, details
    except LookupFailed as exc:
        return "failed", exc.http_status, str(exc), find_raw, []
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return "failed", 200, f"unexpected TMDB response: {type(exc).__name__}: {exc}", None, []


def fetch(
    snapshot_dir: Path | None = None,
    client: Any = None,
    failure_limit: float = 0.05,
    scope_ids: list[str] | None = None,
    now: Callable[[], datetime] = _utc_now,
    log: Callable[[str], None] = lambda msg: print(msg, file=sys.stderr),
) -> dict[str, Any]:
    """Look up every pending scope ID, update the manifest, then apply the failure limit."""
    snapshot_dir = snapshot_dir or snapshot.next_dir()
    if client is None:
        from pipeline.tmdb_client import TmdbClient

        client = TmdbClient()
    if scope_ids is None:
        scope_ids = read_scope_ids(snapshot_dir)

    path = lookups_path(snapshot_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    latest = _repair_and_read(path)
    pending = [i for i in scope_ids if latest.get(i) not in DONE_STATUSES]
    log(f"TMDB: {len(scope_ids)} in scope, {len(scope_ids) - len(pending)} already done, {len(pending)} to look up")

    started_at = _timestamp(now())
    result = "error"
    try:
        with open(path, "a", encoding="utf-8") as out:
            for position, imdb_id in enumerate(pending, start=1):
                status, http_status, error, find_raw, details = _look_up(client, imdb_id)
                fetched_at = _timestamp(now())
                out.write(_record_line(imdb_id, fetched_at, status, http_status, error, find_raw, details) + "\n")
                out.flush()
                latest[imdb_id] = status
                if position % 100 == 0 or position == len(pending):
                    log(f"TMDB: {position}/{len(pending)} looked up")

        scope_size = len(scope_ids)
        attempted = sum(1 for i in scope_ids if i in latest)
        failed = sum(1 for i in scope_ids if latest.get(i) == "failed")
        share = failed / scope_size if scope_size else 0.0
        summary = {
            "scope_size": scope_size,
            "tmdb_attempted": attempted,
            "tmdb_failed": failed,
            "tmdb_failure_share": float(share),
        }
        result = "failure_limit" if share > failure_limit else "fetch_ok"
    finally:
        manifest = snapshot.read_manifest(snapshot_dir)
        if result != "error":
            manifest.update(summary)
        entry = {"started_at": started_at, "ended_at": _timestamp(now()), "result": result}
        stats = getattr(client, "stats", None)
        if isinstance(stats, dict):
            entry.update(stats)
            log(f"TMDB: {stats.get('rate_limited_429', 0)} HTTP 429 responses "
                f"(waited {stats.get('rate_limit_wait_seconds', 0):.0f} s), "
                f"{stats.get('retried_errors', 0)} retried errors")
        manifest.setdefault("runs", []).append(entry)
        snapshot.write_manifest(snapshot_dir, manifest)

    if result == "failure_limit":
        raise FailureLimitExceeded(
            f"{failed} of {scope_size} TMDB lookups failed ({share:.1%}), above the limit of "
            f"{failure_limit:.1%}; re-run to retry only the failed IDs"
        )
    return summary
