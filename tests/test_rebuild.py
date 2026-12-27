"""The rebuild command: step order, exit codes, snapshot safety, status (tasks.md T028).

The real CLI (``pipeline.__main__.main``) and the real snapshot swap run against a temporary
data root. The steps that touch the network or dbt are replaced by fakes that record calls.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from pipeline import rebuild, snapshot
from pipeline.__main__ import main
from pipeline.errors import AuthError, DbtFailed, FailureLimitExceeded


def tree_digest(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class Recorder:
    """Fakes for the steps; records them in order and can fail on a chosen step."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.dbt_args: list[list[str]] = []
        self.dbt_env: list[str] = []
        self.dbt_vars: list[str | None] = []
        self.fail: dict[str, BaseException] = {}
        self.dbt_fail_on: int | None = None  # 1 = scope build, 2 = full build

    def fetch_imdb(self, snapshot_dir: Path, **_: object) -> None:
        self.calls.append("fetch_imdb")
        if "fetch_imdb" in self.fail:
            raise self.fail["fetch_imdb"]
        (snapshot_dir / "raw" / "imdb" / "title.basics.tsv.gz").write_bytes(b"basics")

    def fetch_tmdb(self, snapshot_dir: Path, client: object, failure_limit: float, **_: object) -> dict:
        self.calls.append("fetch_tmdb")
        assert client is not None
        assert failure_limit == pytest.approx(self.expected_failure_limit)
        if "fetch_tmdb" in self.fail:
            raise self.fail["fetch_tmdb"]
        (snapshot_dir / "raw" / "tmdb" / "lookups.jsonl").write_text('{"imdb_id": "tt1"}\n')
        return {}

    expected_failure_limit = 0.05

    def export_csv(self, snapshot_dir: Path, **_: object) -> list:
        self.calls.append("export_csv")
        if "export_csv" in self.fail:
            raise self.fail["export_csv"]
        (snapshot_dir / "output" / "csv").mkdir(parents=True, exist_ok=True)
        (snapshot_dir / "output" / "csv" / "mart_x.csv").write_text("a\n1\n")
        return []

    def report(self, snapshot_dir: Path, **_: object) -> Path:
        self.calls.append("report")
        if "report" in self.fail:
            raise self.fail["report"]
        out = snapshot_dir / "output" / "report.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("<html></html>")
        return out

    def run_dbt(self, args: list[str], snapshot_dir: Path, vars_json: str | None) -> None:
        self.calls.append("dbt " + " ".join(args))
        self.dbt_args.append(args)
        self.dbt_env.append(str(snapshot_dir))
        self.dbt_vars.append(vars_json)
        if self.dbt_fail_on == len(self.dbt_args):
            raise DbtFailed(f"dbt {' '.join(args)} failed")
        (snapshot_dir / "warehouse.duckdb").write_bytes(f"built {len(self.dbt_args)}".encode())


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch, data_root: Path) -> Recorder:
    monkeypatch.setenv("TMDB_API_TOKEN", "test-token")
    recorder = Recorder()
    monkeypatch.setattr(rebuild.fetch_imdb, "fetch", recorder.fetch_imdb)
    monkeypatch.setattr(rebuild.fetch_tmdb, "fetch", recorder.fetch_tmdb)
    monkeypatch.setattr(rebuild, "run_dbt", recorder.run_dbt)
    monkeypatch.setattr(rebuild.export_csv, "export", recorder.export_csv)
    monkeypatch.setattr(rebuild.build_report, "build", recorder.report)
    return recorder


@pytest.fixture
def current(data_root: Path) -> Path:
    """An existing live snapshot that a failed run must leave byte-for-byte unchanged."""
    cur = data_root / "current"
    (cur / "raw").mkdir(parents=True, exist_ok=True)
    (cur / "raw" / "manifest.json").write_text(json.dumps(snapshot.new_manifest(date(2026, 1, 1))))
    (cur / "warehouse.duckdb").write_bytes(b"old warehouse")
    return cur


def test_steps_run_in_contract_order_and_swap_on_success(steps, current, data_root):
    assert main(["rebuild"]) == 0
    assert steps.calls == [
        "fetch_imdb",
        "dbt build --select +int_movie_scope +stg_imdb_ratings_without_title --indirect-selection cautious",
        "fetch_tmdb",
        "dbt build",
        "export_csv",
        "report",
    ]
    assert (data_root / "current" / "warehouse.duckdb").read_bytes() == b"built 2"
    assert (data_root / "current" / "output" / "report.html").exists()
    assert (data_root / "current" / "output" / "csv" / "mart_x.csv").exists()
    assert (data_root / "current" / "raw" / "tmdb" / "lookups.jsonl").exists()
    assert not (data_root / "next").exists()
    assert not (data_root / "previous").exists()


def test_dbt_runs_against_the_next_snapshot(steps, data_root):
    assert main(["rebuild"]) == 0
    assert steps.dbt_env == [str((data_root / "next").resolve())] * 2


def test_var_overrides_reach_settings_and_dbt(steps):
    steps.expected_failure_limit = 0.1
    assert main(["rebuild", "--var", "scope_limit=5000", "--var", "tmdb_failure_limit=0.1"]) == 0
    for vars_json in steps.dbt_vars:
        assert json.loads(vars_json) == {"scope_limit": 5000, "tmdb_failure_limit": 0.1}


def test_no_overrides_pass_no_vars(steps):
    assert main(["rebuild"]) == 0
    assert steps.dbt_vars == [None, None]


@pytest.mark.parametrize(
    ("setup", "expected_code"),
    [
        (lambda s: s.fail.__setitem__("fetch_imdb", RuntimeError("disk full")), 1),
        (lambda s: s.fail.__setitem__("fetch_tmdb", FailureLimitExceeded("6% failed")), 3),
        (lambda s: setattr(s, "dbt_fail_on", 1), 4),
        (lambda s: setattr(s, "dbt_fail_on", 2), 4),
        (lambda s: s.fail.__setitem__("fetch_tmdb", AuthError("HTTP 401")), 6),
        (lambda s: s.fail.__setitem__("export_csv", OSError("disk full")), 5),
        (lambda s: s.fail.__setitem__("report", ValueError("bad chart")), 5),
    ],
    ids=["unexpected-1", "failure-limit-3", "dbt-scope-4", "dbt-full-4", "auth-6", "export-5", "report-5"],
)
def test_failures_leave_current_unchanged_and_keep_next(steps, current, data_root, setup, expected_code):
    before = tree_digest(current)
    setup(steps)
    assert main(["rebuild"]) == expected_code
    assert tree_digest(current) == before
    assert (data_root / "next" / "raw" / "manifest.json").exists()  # kept for resume
    assert not (data_root / "previous").exists()


def test_missing_token_exits_2_before_any_step(steps, current, data_root, monkeypatch):
    monkeypatch.delenv("TMDB_API_TOKEN")
    before = tree_digest(current)
    assert main(["rebuild"]) == 2
    assert steps.calls == []
    assert tree_digest(current) == before
    assert not (data_root / "next" / "raw" / "manifest.json").exists()  # no snapshot started


def test_bad_var_exits_2_before_any_step(steps, current):
    before = tree_digest(current)
    assert main(["rebuild", "--var", "scope_limit=lots"]) == 2
    assert steps.calls == []
    assert tree_digest(current) == before


def test_resume_keeps_next_and_fresh_discards_it(steps, data_root):
    steps.fail["fetch_tmdb"] = FailureLimitExceeded("too many")
    assert main(["rebuild"]) == 3
    marker = data_root / "next" / "raw" / "tmdb" / "resume-marker"
    marker.write_text("from the first run")

    del steps.fail["fetch_tmdb"]
    steps.fail["fetch_imdb"] = RuntimeError("stop after the resume check")
    assert main(["rebuild"]) == 1
    assert marker.exists()  # plain rebuild resumed the unfinished next/

    assert main(["rebuild", "--fresh"]) == 1
    assert not marker.exists()  # --fresh threw it away


def test_status_with_no_snapshot(steps, capsys):
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "current snapshot: none" in out
    assert "unfinished next/: no" in out


def test_status_reports_current_date_and_unfinished_next(steps, current, data_root, capsys):
    next_dir = snapshot.start_or_resume(fresh=False, today=date(2026, 12, 22))
    manifest = snapshot.read_manifest(next_dir)
    manifest.update(scope_size=1000, tmdb_attempted=400, tmdb_failed=3, tmdb_failure_share=0.003)
    snapshot.write_manifest(next_dir, manifest)

    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "current snapshot: 2026-01-01" in out
    assert "unfinished next/: yes (snapshot date 2026-12-22)" in out
    assert "400 of 1000 attempted, 3 failed" in out


def test_delivery_slot_runs_between_build_and_swap(steps, monkeypatch, data_root):
    seen: list[str] = []

    def delivery(snapshot_dir: Path) -> None:
        seen.append(snapshot_dir.name)
        steps.calls.append("delivery")

    monkeypatch.setattr(rebuild, "DELIVERY_STEPS", [delivery])
    assert main(["rebuild"]) == 0
    assert steps.calls[-2:] == ["dbt build", "delivery"]
    assert seen == ["next"]


def test_report_failure_stops_before_swap(steps, current, data_root):
    steps.fail["report"] = ValueError("bad chart")
    assert main(["rebuild"]) == 5
    assert steps.calls[-2:] == ["export_csv", "report"]
    assert (data_root / "current" / "warehouse.duckdb").read_bytes() == b"old warehouse"


def test_removing_the_delivery_steps_leaves_steps_1_to_6_and_9_working(steps, current, monkeypatch, data_root):
    monkeypatch.setattr(rebuild, "DELIVERY_STEPS", [])
    assert main(["rebuild"]) == 0
    assert steps.calls == [
        "fetch_imdb",
        "dbt build --select +int_movie_scope +stg_imdb_ratings_without_title --indirect-selection cautious",
        "fetch_tmdb",
        "dbt build",
    ]
    assert (data_root / "current" / "warehouse.duckdb").read_bytes() == b"built 2"
    assert not (data_root / "current" / "output").exists()
    assert not (data_root / "next").exists()


@pytest.mark.parametrize("command", ["export-csv", "report"])
@pytest.mark.parametrize("which", ["current", "next"])
def test_standalone_delivery_commands_use_the_chosen_snapshot(steps, data_root, command, which):
    (data_root / which).mkdir(parents=True, exist_ok=True)
    assert main([command, "--snapshot", which]) == 0
    produced = data_root / which / "output" / ("report.html" if command == "report" else "csv/mart_x.csv")
    assert produced.exists()


@pytest.mark.parametrize("command", ["export-csv", "report"])
def test_standalone_delivery_failure_exits_5(steps, command):
    steps.fail["report" if command == "report" else "export_csv"] = FileNotFoundError("no warehouse")
    assert main([command]) == 5


@pytest.mark.parametrize("value", ["-0.1", "1.5", "abc"])
def test_bad_ratings_without_title_share_exits_2(steps, current, value):
    assert main(["rebuild", "--var", f"max_ratings_without_title_share={value}"]) == 2
    assert steps.calls == []


def test_ratings_without_title_share_reaches_dbt(steps):
    assert main(["rebuild", "--var", "max_ratings_without_title_share=0.01"]) == 0
    assert json.loads(steps.dbt_vars[0]) == {"max_ratings_without_title_share": 0.01}
