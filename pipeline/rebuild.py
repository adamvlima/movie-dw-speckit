"""The rebuild command and status (contracts/cli.md, research R-06).

Steps, in order:

1. Check: settings and ``--var`` overrides are valid, and ``TMDB_API_TOKEN`` is set (before any
   download). Then resume the unfinished ``next/``, or start a new one (``--fresh`` deletes it).
2. Fetch IMDb into ``next/raw/imdb/`` (files already present are skipped).
3. ``dbt build --select +int_movie_scope +stg_imdb_ratings_without_title --indirect-selection
   cautious``: builds the scope, and the IMDb ratings left out for having no title, so the
   ratings guard (``max_ratings_without_title_share``) fails the run before any TMDB request.
   Cautious selection leaves out tests that also need unselected models, such as
   ``stg_tmdb_movies``, which has no data before step 4.
4. Fetch TMDB for every scope ID without a ``found`` or ``not_found`` record.
5. Failure limit: applied by step 4 once every ID has been tried (exit 3).
6. ``dbt build``: every model and test.
7–8. Delivery steps from ``DELIVERY_STEPS``: CSV export, then the HTML report (exit 5 on failure).
   Removing them from the list leaves steps 1–6 and 9 working.
9. Swap ``next/`` in as ``current/``.

Any failure leaves ``current/`` untouched and keeps ``next/`` for resuming.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable

from pipeline import build_report, export_csv, fetch_imdb, fetch_tmdb, settings, snapshot
from pipeline.errors import DbtFailed, DeliveryFailed
from pipeline.settings import REPO_ROOT
from pipeline.tmdb_client import TmdbClient

DBT_PROJECT_DIR = REPO_ROOT / "dbt"

def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _dbt_executable() -> str:
    """The dbt installed next to this Python (the uv environment), else ``dbt`` on PATH."""
    candidate = Path(sys.executable).with_name("dbt")
    return str(candidate) if candidate.exists() else "dbt"


def export_csv_step(snapshot_dir: Path) -> None:
    """Step 7: export every mart to ``<snapshot>/output/csv/``. Any failure is exit 5."""
    try:
        export_csv.export(snapshot_dir, log=_log)
    except Exception as exc:
        raise DeliveryFailed(f"CSV export failed: {type(exc).__name__}: {exc}") from exc


def report_step(snapshot_dir: Path) -> None:
    """Step 8: render ``<snapshot>/output/report.html``. Any failure is exit 5."""
    try:
        build_report.build(snapshot_dir, log=_log)
    except Exception as exc:
        raise DeliveryFailed(f"report failed: {type(exc).__name__}: {exc}") from exc


# Steps 7-8: callables taking the snapshot folder. Removing them leaves steps 1-6 and 9 working.
DELIVERY_STEPS: list[Callable[[Path], None]] = [export_csv_step, report_step]


def run_dbt(args: list[str], snapshot_dir: Path, vars_json: str | None) -> None:
    """Run one dbt command against ``snapshot_dir``; raise ``DbtFailed`` on a non-zero exit."""
    command = [_dbt_executable(), *args, "--project-dir", str(DBT_PROJECT_DIR), "--profiles-dir", str(DBT_PROJECT_DIR)]
    if vars_json:
        command += ["--vars", vars_json]
    env = {**os.environ, "MOVIE_DW_SNAPSHOT_DIR": str(snapshot_dir)}
    result = subprocess.run(command, env=env, cwd=REPO_ROOT, check=False)
    if result.returncode != 0:
        raise DbtFailed(f"dbt {' '.join(args)} failed (exit {result.returncode}); see the dbt output above")


def rebuild(fresh: bool = False, overrides: Iterable[tuple[str, str]] = ()) -> None:
    """Run steps 1-9. Raises a ``PipelineError`` (with its exit code) on failure."""
    _log("[1/9] check settings and TMDB token")
    values = settings.load_settings(overrides)
    vars_json = settings.dbt_vars_json(values)
    client = TmdbClient()  # ConfigError (exit 2) if TMDB_API_TOKEN is missing
    next_dir = snapshot.start_or_resume(fresh=fresh).resolve()
    _log(f"      snapshot {snapshot.read_manifest(next_dir)['snapshot_date']} in {next_dir}")

    _log("[2/9] fetch IMDb files")
    fetch_imdb.fetch(next_dir)

    _log("[3/9] dbt build: scope")
    run_dbt(["build", "--select", "+int_movie_scope", "+stg_imdb_ratings_without_title",
             "--indirect-selection", "cautious"], next_dir, vars_json)

    _log("[4/9] fetch TMDB lookups  [5/9] apply the failure limit")
    fetch_tmdb.fetch(snapshot_dir=next_dir, client=client, failure_limit=values["tmdb_failure_limit"])

    _log("[6/9] dbt build: all models and tests")
    run_dbt(["build"], next_dir, vars_json)

    for position, step in enumerate(DELIVERY_STEPS, start=7):
        _log(f"[{position}/9] {getattr(step, '__name__', 'delivery step')}")
        step(next_dir)

    _log("[9/9] swap the new snapshot in as current/")
    snapshot.swap()
    _log(f"done: data/current/ now holds snapshot {snapshot.read_manifest(snapshot.current_dir())['snapshot_date']}")


def status() -> str:
    """Current snapshot date, and whether an unfinished ``next/`` exists with its lookup counts."""
    lines = []
    current = snapshot.current_dir()
    if snapshot.manifest_path(current).exists():
        lines.append(f"current snapshot: {snapshot.read_manifest(current)['snapshot_date']} ({current})")
    else:
        lines.append("current snapshot: none")
    nxt = snapshot.next_dir()
    if snapshot.manifest_path(nxt).exists():
        manifest = snapshot.read_manifest(nxt)
        lines.append(f"unfinished next/: yes (snapshot date {manifest['snapshot_date']})")
        lines.append(
            f"  TMDB lookups: {manifest['tmdb_attempted']} of {manifest['scope_size']} attempted, "
            f"{manifest['tmdb_failed']} failed"
        )
    else:
        lines.append("unfinished next/: no")
    return "\n".join(lines)
