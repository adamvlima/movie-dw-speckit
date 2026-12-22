"""Pipeline errors. Each one carries the exit code from contracts/cli.md."""

from __future__ import annotations


class PipelineError(Exception):
    exit_code = 1


class ConfigError(PipelineError):
    """Missing token, unknown setting or bad value (exit 2)."""

    exit_code = 2


class FailureLimitExceeded(PipelineError):
    """Share of failed TMDB lookups is above ``tmdb_failure_limit`` (exit 3)."""

    exit_code = 3


class DbtFailed(PipelineError):
    """``dbt build`` failed (exit 4)."""

    exit_code = 4


class DeliveryFailed(PipelineError):
    """CSV export or report failed (exit 5)."""

    exit_code = 5


class AuthError(PipelineError):
    """TMDB rejected the token, HTTP 401 (exit 6)."""

    exit_code = 6


class LookupFailed(PipelineError):
    """A TMDB request still failed after retries (5xx, timeout, connection error).

    Not a run-level error: ``fetch_tmdb`` records the movie as ``failed`` and carries on.
    """

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status
