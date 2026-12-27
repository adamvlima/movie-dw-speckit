"""TMDB fetch: JSON Lines records, resume, manifest counts, failure limit (tasks.md T013).

Contract: contracts/raw-sources.md → ``tmdb/lookups.jsonl`` and ``manifest.json``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import pytest

from pipeline import fetch_tmdb, snapshot
from pipeline.errors import AuthError, FailureLimitExceeded, LookupFailed

RECORD_FIELDS = {
    "attempt_id",
    "imdb_id",
    "fetched_at",
    "status",
    "http_status",
    "error",
    "find_response",
    "details_responses",
}


def find_body(*tmdb_ids: int) -> str:
    results = ",".join(f'{{"id":{i},"title":"Movie {i}"}}' for i in tmdb_ids)
    return f'{{"movie_results":[{results}],"tv_results":[]}}'


def details_body(tmdb_id: int, vote_average: str = "7.10") -> str:
    # vote_average is spliced in as text so the test can check its exact form survives.
    return f'{{"id":{tmdb_id},"vote_average":{vote_average},"vote_count":1234,"budget":0}}'


class FakeClient:
    """Stands in for TmdbClient. Values: raw text, None (404) or an exception to raise."""

    def __init__(self, finds: dict | None = None, details: dict | None = None) -> None:
        self.finds = finds or {}
        self.details = details or {}
        self.find_calls: list[str] = []
        self.details_calls: list[int] = []

    @staticmethod
    def _answer(value):
        if isinstance(value, BaseException):
            raise value
        return value

    def find(self, imdb_id: str):
        self.find_calls.append(imdb_id)
        return self._answer(self.finds.get(imdb_id, find_body()))

    def movie_details(self, tmdb_id: int):
        self.details_calls.append(tmdb_id)
        return self._answer(self.details.get(tmdb_id, details_body(tmdb_id)))


class Clock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 21, 10, 15, 2, 123000, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        self.moment += timedelta(milliseconds=1)
        return self.moment


@pytest.fixture
def next_dir(data_root: Path) -> Path:
    return snapshot.start_or_resume(fresh=False, today=date(2026, 12, 21))


def run(next_dir: Path, client: FakeClient, scope_ids: list[str], failure_limit: float = 0.05):
    return fetch_tmdb.fetch(
        snapshot_dir=next_dir,
        client=client,
        scope_ids=scope_ids,
        failure_limit=failure_limit,
        now=Clock(),
        log=lambda message: None,
    )


def lines(next_dir: Path) -> list[dict]:
    path = next_dir / "raw" / "tmdb" / "lookups.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def raw_lines(next_dir: Path) -> list[str]:
    return (next_dir / "raw" / "tmdb" / "lookups.jsonl").read_text().splitlines()


def test_each_attempt_appends_one_record_with_contract_fields(next_dir):
    client = FakeClient(finds={"tt0111161": find_body(278)})
    run(next_dir, client, ["tt0111161"])
    (record,) = lines(next_dir)
    assert set(record) == RECORD_FIELDS
    assert record["imdb_id"] == "tt0111161"
    assert record["status"] == "found"
    assert record["http_status"] == 200
    assert record["error"] is None
    assert record["fetched_at"].endswith("Z")
    assert record["attempt_id"] == f"tt0111161-{record['fetched_at']}"
    assert record["find_response"]["movie_results"][0]["id"] == 278
    assert record["details_responses"][0]["id"] == 278


def test_numbers_are_written_exactly_as_tmdb_sent_them(next_dir):
    client = FakeClient(finds={"tt1": find_body(5)}, details={5: details_body(5, "6.950")})
    run(next_dir, client, ["tt1"])
    (line,) = raw_lines(next_dir)
    assert '"vote_average":6.950' in line


def test_several_movie_results_fetch_details_for_each(next_dir):
    client = FakeClient(finds={"tt1": find_body(11, 22)})
    run(next_dir, client, ["tt1"])
    (record,) = lines(next_dir)
    assert client.details_calls == [11, 22]
    assert [d["id"] for d in record["details_responses"]] == [11, 22]
    assert record["status"] == "found"


def test_empty_movie_results_is_not_found(next_dir):
    client = FakeClient(finds={"tt1": find_body()})
    run(next_dir, client, ["tt1"])
    (record,) = lines(next_dir)
    assert record["status"] == "not_found"
    assert record["details_responses"] == []
    assert record["find_response"] == {"movie_results": [], "tv_results": []}
    assert client.details_calls == []


def test_details_404_is_not_found(next_dir):
    client = FakeClient(finds={"tt1": find_body(7)}, details={7: None})
    run(next_dir, client, ["tt1"])
    (record,) = lines(next_dir)
    assert record["status"] == "not_found"
    assert record["details_responses"] == []


def test_failed_lookup_is_recorded_with_error(next_dir):
    client = FakeClient(finds={"tt1": LookupFailed("HTTP 503 after 3 retries", http_status=503)})
    run(next_dir, client, ["tt1"], failure_limit=1.0)
    (record,) = lines(next_dir)
    assert record["status"] == "failed"
    assert record["http_status"] == 503
    assert "503" in record["error"]
    assert record["find_response"] is None
    assert record["details_responses"] == []


def test_failed_details_call_marks_the_lookup_failed(next_dir):
    client = FakeClient(finds={"tt1": find_body(7)}, details={7: LookupFailed("timeout", http_status=None)})
    run(next_dir, client, ["tt1"], failure_limit=1.0)
    (record,) = lines(next_dir)
    assert record["status"] == "failed"
    assert record["find_response"]["movie_results"][0]["id"] == 7


def test_resume_skips_found_and_not_found_and_retries_failed_and_missing(next_dir):
    first = FakeClient(
        finds={
            "tt1": find_body(1),
            "tt2": find_body(),
            "tt3": LookupFailed("HTTP 500", http_status=500),
        }
    )
    run(next_dir, first, ["tt1", "tt2", "tt3"], failure_limit=1.0)

    second = FakeClient(finds={"tt3": find_body(3), "tt4": find_body(4)})
    run(next_dir, second, ["tt1", "tt2", "tt3", "tt4"])

    assert second.find_calls == ["tt3", "tt4"]
    statuses = [(r["imdb_id"], r["status"]) for r in lines(next_dir)]
    assert statuses == [
        ("tt1", "found"),
        ("tt2", "not_found"),
        ("tt3", "failed"),
        ("tt3", "found"),  # a retry adds a new line; staging keeps the latest
        ("tt4", "found"),
    ]


def test_manifest_counts_are_updated(next_dir):
    client = FakeClient(
        finds={"tt1": find_body(1), "tt2": LookupFailed("HTTP 500", http_status=500), "tt3": find_body()}
    )
    run(next_dir, client, ["tt1", "tt2", "tt3"], failure_limit=1.0)
    manifest = snapshot.read_manifest(next_dir)
    assert manifest["scope_size"] == 3
    assert manifest["tmdb_attempted"] == 3
    assert manifest["tmdb_failed"] == 1
    assert manifest["tmdb_failure_share"] == pytest.approx(1 / 3)
    assert manifest["snapshot_date"] == "2026-12-21"  # untouched
    assert manifest["runs"][-1]["result"] == "fetch_ok"
    assert {"started_at", "ended_at", "result"} <= set(manifest["runs"][-1])


def test_counts_use_latest_attempt_after_resume(next_dir):
    run(next_dir, FakeClient(finds={"tt1": LookupFailed("HTTP 500", http_status=500)}), ["tt1"], 1.0)
    run(next_dir, FakeClient(finds={"tt1": find_body(1)}), ["tt1"])
    manifest = snapshot.read_manifest(next_dir)
    assert manifest["tmdb_failed"] == 0
    assert manifest["tmdb_failure_share"] == 0.0


def test_failure_limit_checked_only_after_every_id_is_attempted(next_dir):
    scope = [f"tt{i}" for i in range(10)]
    failing = {"tt0": LookupFailed("HTTP 500", 500), "tt1": LookupFailed("HTTP 500", 500)}
    client = FakeClient(finds=failing)
    with pytest.raises(FailureLimitExceeded) as excinfo:
        run(next_dir, client, scope, failure_limit=0.05)
    assert excinfo.value.exit_code == 3
    assert client.find_calls == scope  # every ID was tried before stopping
    assert len(lines(next_dir)) == 10
    manifest = snapshot.read_manifest(next_dir)
    assert manifest["tmdb_failed"] == 2
    assert manifest["tmdb_failure_share"] == pytest.approx(0.2)
    assert manifest["runs"][-1]["result"] == "failure_limit"


def test_failure_share_equal_to_limit_does_not_stop(next_dir):
    scope = [f"tt{i}" for i in range(20)]
    client = FakeClient(finds={"tt0": LookupFailed("HTTP 500", 500)})  # 1/20 = 0.05
    run(next_dir, client, scope, failure_limit=0.05)
    assert snapshot.read_manifest(next_dir)["tmdb_failure_share"] == pytest.approx(0.05)


def test_auth_error_stops_at_once_without_a_failed_line(next_dir):
    client = FakeClient(finds={"tt1": find_body(1), "tt2": AuthError("HTTP 401")})
    with pytest.raises(AuthError):
        run(next_dir, client, ["tt1", "tt2", "tt3"])
    assert [r["imdb_id"] for r in lines(next_dir)] == ["tt1"]
    assert client.find_calls == ["tt1", "tt2"]
    assert snapshot.read_manifest(next_dir)["runs"][-1]["result"] == "error"


def test_read_scope_ids_from_int_movie_scope(next_dir):
    with duckdb.connect(str(next_dir / "warehouse.duckdb")) as con:
        con.execute("create table int_movie_scope (imdb_id varchar, scope_rank integer)")
        con.execute("insert into int_movie_scope values ('tt3', 3), ('tt1', 1), ('tt2', 2)")
    assert fetch_tmdb.read_scope_ids(next_dir) == ["tt1", "tt2", "tt3"]


def test_fetch_reads_scope_from_warehouse_when_not_given(next_dir):
    with duckdb.connect(str(next_dir / "warehouse.duckdb")) as con:
        con.execute("create table int_movie_scope as select 'tt9' as imdb_id, 1 as scope_rank")
    client = FakeClient(finds={"tt9": find_body(9)})
    fetch_tmdb.fetch(snapshot_dir=next_dir, client=client, failure_limit=0.05, now=Clock(), log=lambda m: None)
    assert client.find_calls == ["tt9"]


def test_run_records_429s_and_retries_from_the_client(next_dir):
    client = FakeClient(finds={"tt1": find_body()})
    client.stats = {"rate_limited_429": 4, "rate_limit_wait_seconds": 9.5, "retried_errors": 2}
    run(next_dir, client, ["tt1"])
    last = snapshot.read_manifest(next_dir)["runs"][-1]
    assert last["rate_limited_429"] == 4
    assert last["rate_limit_wait_seconds"] == 9.5
    assert last["retried_errors"] == 2
