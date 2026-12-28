"""TMDB HTTP client: auth, rate-limit backoff, retries (tasks.md T011, research R-03 to R-05)."""

from __future__ import annotations

import urllib.error

import pytest

from pipeline.errors import AuthError, ConfigError, LookupFailed
from pipeline.tmdb_client import TmdbClient

TOKEN = "test-token-abc123"
FIND_BODY = '{"movie_results":[{"id":278,"vote_average":8.70,"vote_count":28000}],"tv_results":[]}'


@pytest.fixture
def client(fake_opener, no_sleep):
    # No client-side rate limiting and no jitter, so no_sleep records only backoff delays.
    return TmdbClient(token=TOKEN, opener=fake_opener, requests_per_second=None, jitter=lambda: 0.0)


def test_missing_token_raises_config_error(monkeypatch, fake_opener):
    monkeypatch.delenv("TMDB_API_TOKEN", raising=False)
    with pytest.raises(ConfigError):
        TmdbClient(opener=fake_opener)


def test_token_read_from_environment(monkeypatch, fake_opener, scripted, no_sleep):
    monkeypatch.setenv("TMDB_API_TOKEN", "env-token-xyz")
    fake_opener.script(scripted(200, FIND_BODY))
    TmdbClient(opener=fake_opener, requests_per_second=None).find("tt0111161")
    assert fake_opener.requests[0].get_header("Authorization") == "Bearer env-token-xyz"


def test_bearer_header_sent_and_token_never_in_url(client, fake_opener, scripted):
    fake_opener.script(scripted(200, FIND_BODY), scripted(200, '{"id":278}'))
    client.find("tt0111161")
    client.movie_details(278)
    for request in fake_opener.requests:
        assert request.get_header("Authorization") == f"Bearer {TOKEN}"
        assert TOKEN not in request.full_url
        assert "api_key" not in request.full_url


def test_find_and_details_urls(client, fake_opener, scripted):
    fake_opener.script(scripted(200, FIND_BODY), scripted(200, '{"id":278}'))
    client.find("tt0111161")
    client.movie_details(278)
    find_url, details_url = (r.full_url for r in fake_opener.requests)
    assert find_url == "https://api.themoviedb.org/3/find/tt0111161?external_source=imdb_id"
    assert details_url.startswith("https://api.themoviedb.org/3/movie/278?")
    assert "append_to_response=credits%2Cexternal_ids" in details_url or (
        "append_to_response=credits,external_ids" in details_url
    )


def test_returns_raw_text_so_numbers_keep_their_form(client, fake_opener, scripted):
    fake_opener.script(scripted(200, FIND_BODY))
    assert client.find("tt0111161") == FIND_BODY  # "8.70" is not turned into 8.7


def test_429_waits_for_retry_after(client, fake_opener, scripted, no_sleep):
    fake_opener.script(scripted(429, headers={"Retry-After": "7"}), scripted(200, FIND_BODY))
    assert client.find("tt0111161") == FIND_BODY
    assert no_sleep == [7.0]


def test_429_without_retry_after_backs_off_doubling_to_60(client, fake_opener, scripted, no_sleep):
    fake_opener.script(*[scripted(429) for _ in range(7)], scripted(200, FIND_BODY))
    assert client.find("tt0111161") == FIND_BODY
    assert no_sleep == [2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0]


def test_retry_after_does_not_advance_our_own_backoff(client, fake_opener, scripted, no_sleep):
    # Our backoff doubles only when we used it: a Retry-After wait leaves it where it was.
    fake_opener.script(
        scripted(429, headers={"Retry-After": "3"}), scripted(429),
        scripted(429, headers={"Retry-After": "1"}), scripted(429), scripted(200, FIND_BODY),
    )
    assert client.find("tt0111161") == FIND_BODY
    assert no_sleep == [3.0, 2.0, 1.0, 4.0]


def test_429_retries_without_limit_and_is_not_a_failure(client, fake_opener, scripted, no_sleep):
    # Many 429s, then 3 server errors: the 429s must not use up the 3 failure retries.
    fake_opener.script(
        *[scripted(429) for _ in range(25)],
        scripted(500),
        scripted(502),
        scripted(503),
        scripted(200, FIND_BODY),
    )
    assert client.find("tt0111161") == FIND_BODY
    assert len(fake_opener.requests) == 29


def test_5xx_retried_three_times_then_lookup_failed(client, fake_opener, scripted, no_sleep):
    fake_opener.script(*[scripted(500) for _ in range(4)])
    with pytest.raises(LookupFailed) as excinfo:
        client.find("tt0111161")
    assert len(fake_opener.requests) == 4  # first try + 3 retries
    assert excinfo.value.http_status == 500
    assert len(no_sleep) == 3


def test_5xx_then_success(client, fake_opener, scripted):
    fake_opener.script(scripted(503), scripted(200, FIND_BODY))
    assert client.find("tt0111161") == FIND_BODY


def test_timeouts_retried_then_lookup_failed(client, fake_opener, scripted):
    fake_opener.script(*[scripted(raise_error=TimeoutError("timed out")) for _ in range(4)])
    with pytest.raises(LookupFailed) as excinfo:
        client.find("tt0111161")
    assert len(fake_opener.requests) == 4
    assert excinfo.value.http_status is None


def test_connection_errors_retried(client, fake_opener, scripted):
    fake_opener.script(
        scripted(raise_error=urllib.error.URLError("connection refused")),
        scripted(raise_error=ConnectionResetError("reset")),
        scripted(200, FIND_BODY),
    )
    assert client.find("tt0111161") == FIND_BODY


def test_backoff_on_failures_is_exponential(client, fake_opener, scripted, no_sleep):
    fake_opener.script(*[scripted(500) for _ in range(4)])
    with pytest.raises(LookupFailed):
        client.find("tt0111161")
    assert no_sleep == [1.0, 2.0, 4.0]


def test_404_returns_none(client, fake_opener, scripted):
    fake_opener.script(scripted(404, '{"status_code":34}'))
    assert client.movie_details(999999999) is None
    assert len(fake_opener.requests) == 1


def test_401_raises_auth_error_without_retry(client, fake_opener, scripted):
    fake_opener.script(scripted(401, '{"status_code":7}'))
    with pytest.raises(AuthError):
        client.find("tt0111161")
    assert len(fake_opener.requests) == 1


def test_rate_limit_spaces_requests(fake_opener, scripted, no_sleep, monkeypatch):
    clock = iter([100.0, 100.01, 100.05])  # 1st request, 2nd request, after the wait
    monkeypatch.setattr("pipeline.tmdb_client.time.monotonic", lambda: next(clock))
    limited = TmdbClient(token=TOKEN, opener=fake_opener, requests_per_second=20, jitter=lambda: 0.0)
    fake_opener.script(scripted(200, FIND_BODY), scripted(200, FIND_BODY))
    limited.find("tt1")
    limited.find("tt2")
    assert no_sleep == [pytest.approx(0.04)]  # 1/20 s between starts, 0.01 s already passed


def test_429s_and_retries_are_counted(client, fake_opener, scripted, no_sleep):
    fake_opener.script(
        scripted(429, headers={"Retry-After": "3"}), scripted(429), scripted(500), scripted(200, FIND_BODY)
    )
    assert client.find("tt0111161") == FIND_BODY
    # Retry-After 3 s, then our own backoff's first step, 2 s.
    assert client.stats == {"rate_limited_429": 2, "rate_limit_wait_seconds": 5.0, "retried_errors": 1}
