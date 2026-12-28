"""TMDB API client: bearer auth, rate limiting, 429 backoff and retries.

Follows research R-03 (two calls per movie), R-04 (token from ``TMDB_API_TOKEN``, sent as a
bearer header and never in the URL) and R-05:

- HTTP 429: wait ``Retry-After`` seconds (else 2 s, doubling to 60 s; only these fallback
  waits advance the doubling) and retry with no limit.
  429s are not failures and don't use up the retries below.
- HTTP 5xx, timeouts and connection errors: retry 3 times with exponential backoff and jitter,
  then raise ``LookupFailed``.
- HTTP 404: return ``None``.
- HTTP 401: raise ``AuthError`` at once (the token is invalid).
- About 20 requests per second on the client side.

Responses are returned as raw text, so numbers keep the exact form TMDB sent.
"""

from __future__ import annotations

import http.client
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from pipeline.errors import AuthError, ConfigError, LookupFailed

BASE_URL = "https://api.themoviedb.org/3"
MAX_FAILURE_RETRIES = 3
RATE_LIMIT_START_SECONDS = 2.0
RATE_LIMIT_MAX_SECONDS = 60.0
TIMEOUT_SECONDS = 30

_NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException)


class TmdbClient:
    def __init__(
        self,
        token: str | None = None,
        opener: Callable | None = None,
        requests_per_second: float | None = 20,
        jitter: Callable[[], float] = random.random,
        base_url: str = BASE_URL,
    ) -> None:
        token = token if token is not None else os.environ.get("TMDB_API_TOKEN", "")
        if not token.strip():
            raise ConfigError("TMDB_API_TOKEN is not set")
        self._token = token.strip()
        self._opener = opener
        self._interval = 1.0 / requests_per_second if requests_per_second else None
        self._jitter = jitter
        self._base_url = base_url.rstrip("/")
        self._last_request: float | None = None
        # Counts for the whole run, recorded in the manifest by fetch_tmdb.
        self.stats: dict[str, float] = {"rate_limited_429": 0, "rate_limit_wait_seconds": 0.0, "retried_errors": 0}

    # Public calls ---------------------------------------------------------------------------

    def find(self, imdb_id: str) -> str | None:
        """``GET /3/find/{imdb_id}?external_source=imdb_id``: raw JSON text, or None on 404."""
        path = f"/find/{urllib.parse.quote(imdb_id)}"
        return self._get(path, {"external_source": "imdb_id"})

    def movie_details(self, tmdb_id: int) -> str | None:
        """``GET /3/movie/{id}?append_to_response=credits,external_ids``: raw text, or None on 404."""
        return self._get(f"/movie/{int(tmdb_id)}", {"append_to_response": "credits,external_ids"})

    # Internals ------------------------------------------------------------------------------

    def _throttle(self) -> None:
        if self._interval is None:
            return
        now = time.monotonic()
        if self._last_request is not None:
            wait = self._last_request + self._interval - now
            if wait > 0:
                time.sleep(wait)
                now = time.monotonic()
        self._last_request = now

    def _open(self, request: urllib.request.Request):
        opener = self._opener or urllib.request.urlopen
        return opener(request, timeout=TIMEOUT_SECONDS)

    @staticmethod
    def _retry_after(error: urllib.error.HTTPError) -> float | None:
        value = error.headers.get("Retry-After") if error.headers else None
        try:
            seconds = float(value) if value is not None else None
        except ValueError:
            return None  # an HTTP-date value: fall back to our own backoff
        return seconds if seconds is not None and seconds >= 0 else None

    def _get(self, path: str, params: dict[str, str]) -> str | None:
        url = f"{self._base_url}{path}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json"},
        )
        failures = 0
        rate_limit_wait = RATE_LIMIT_START_SECONDS
        while True:
            self._throttle()
            status: int | None = None
            try:
                with self._open(request) as response:
                    return response.read().decode("utf-8")
            except urllib.error.HTTPError as error:
                status = error.code
                if status == 429:
                    wait = self._retry_after(error)
                    if wait is None:
                        # No usable Retry-After: use our own backoff, and double it for next time.
                        wait = rate_limit_wait
                        rate_limit_wait = min(rate_limit_wait * 2, RATE_LIMIT_MAX_SECONDS)
                    self.stats["rate_limited_429"] += 1
                    self.stats["rate_limit_wait_seconds"] += wait
                    time.sleep(wait)
                    continue
                if status == 404:
                    return None
                if status == 401:
                    raise AuthError("TMDB rejected the token (HTTP 401)") from error
                if status < 500:
                    raise LookupFailed(f"HTTP {status} for {path}", http_status=status) from error
                last_error = f"HTTP {status}"
            except _NETWORK_ERRORS as error:
                last_error = f"{type(error).__name__}: {error}"
            failures += 1
            if failures > MAX_FAILURE_RETRIES:
                raise LookupFailed(f"{last_error} for {path} after {MAX_FAILURE_RETRIES} retries", http_status=status)
            self.stats["retried_errors"] += 1
            base = 2.0 ** (failures - 1)
            time.sleep(base * (1 + 0.25 * self._jitter()))
