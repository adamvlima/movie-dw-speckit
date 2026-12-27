"""Settings: the ``vars`` block of dbt/dbt_project.yml is the single source (research R-09).

``--var KEY=VALUE`` overrides are cast to the type of the default and validated. The same
overrides are passed to dbt with ``--vars`` (see ``dbt_vars_json``), so Python and dbt never
disagree.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from pipeline.errors import ConfigError

REPO_ROOT = Path(__file__).resolve().parent.parent
DBT_PROJECT_FILE = REPO_ROOT / "dbt" / "dbt_project.yml"

BAND_VARS = ("rating_bands", "imdb_votes_bands", "tmdb_votes_bands", "runtime_bands")

# Lower bounds (inclusive) for numeric settings; the share settings are also capped at 1.
_MINIMUMS: dict[str, float] = {
    "scope_limit": 1,
    "min_imdb_votes": 0,
    "tmdb_exclude_below_votes": 0,
    "tmdb_low_votes_below": 0,
    "small_group_below": 1,
    "tmdb_failure_limit": 0,
    "max_ratings_without_title_share": 0,
    "largest_gaps_per_direction": 1,
}

__all__ = ["ConfigError", "load_defaults", "load_settings", "dbt_vars_json"]


def load_defaults(project_file: Path = DBT_PROJECT_FILE) -> dict[str, Any]:
    try:
        with open(project_file, encoding="utf-8") as fh:
            project = yaml.safe_load(fh) or {}
    except OSError as exc:
        raise ConfigError(f"cannot read {project_file}: {exc}") from exc
    values = project.get("vars")
    if not isinstance(values, dict) or not values:
        raise ConfigError(f"{project_file} has no 'vars' block")
    return dict(values)


def _cast(key: str, raw: str, default: Any) -> Any:
    text = raw.strip()
    try:
        if isinstance(default, bool):
            lowered = text.lower()
            if lowered not in ("true", "false"):
                raise ValueError("expected true or false")
            return lowered == "true"
        if isinstance(default, int):
            return int(text)
        if isinstance(default, float):
            return float(text)
        if isinstance(default, list):
            value = yaml.safe_load(text)
            if not isinstance(value, list):
                raise ValueError("expected a YAML/JSON list")
            return value
        return text
    except ValueError as exc:
        raise ConfigError(f"bad value for {key}: {raw!r} ({exc})") from exc


def _check_bands(key: str, bands: Any) -> None:
    if not isinstance(bands, list) or not bands:
        raise ConfigError(f"{key} must be a non-empty list of bands")
    labels: set[str] = set()
    previous_max: Any = None
    for position, band in enumerate(bands):
        if not isinstance(band, dict) or set(band) != {"label", "min", "max"}:
            raise ConfigError(f"{key}[{position}] must have exactly label, min and max")
        label, low, high = band["label"], band["min"], band["max"]
        if not isinstance(label, str) or not label or label in labels:
            raise ConfigError(f"{key}[{position}] needs a unique, non-empty label")
        labels.add(label)
        for bound in (low, high):
            if bound is not None and (isinstance(bound, bool) or not isinstance(bound, (int, float))):
                raise ConfigError(f"{key}[{position}] bounds must be numbers or null")
        first, last = position == 0, position == len(bands) - 1
        if (low is None) != first or (high is None) != last:
            raise ConfigError(f"{key}: only the first band may have min null and only the last max null")
        if low is not None and high is not None and low >= high:
            raise ConfigError(f"{key}[{position}]: min must be below max")
        if not first and low != previous_max:
            raise ConfigError(f"{key}[{position}]: min must equal the previous band's max (no gaps)")
        previous_max = high


def _validate(values: Mapping[str, Any]) -> None:
    for key, minimum in _MINIMUMS.items():
        if key not in values:
            continue
        value = values[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{key} must be a number")
        if value < minimum:
            raise ConfigError(f"{key} must be at least {minimum}")
    for key in ("tmdb_failure_limit", "max_ratings_without_title_share"):
        if values.get(key, 0) > 1:
            raise ConfigError(f"{key} must be a share between 0 and 1")
    for key in BAND_VARS:
        if key in values:
            _check_bands(key, values[key])


def load_settings(
    overrides: Iterable[tuple[str, str]] | Mapping[str, str] = (),
    project_file: Path = DBT_PROJECT_FILE,
) -> dict[str, Any]:
    """Return every setting, with ``overrides`` (strings from ``--var``) applied."""
    values = load_defaults(project_file)
    pairs = overrides.items() if isinstance(overrides, Mapping) else overrides
    for key, raw in pairs:
        if key not in values:
            known = ", ".join(sorted(values))
            raise ConfigError(f"unknown setting {key!r}; known settings: {known}")
        values[key] = _cast(key, raw, values[key])
    _validate(values)
    return values


def dbt_vars_json(settings: Mapping[str, Any], project_file: Path = DBT_PROJECT_FILE) -> str | None:
    """JSON for ``dbt --vars``: only the values that differ from dbt_project.yml."""
    defaults = load_defaults(project_file)
    changed = {key: value for key, value in settings.items() if defaults.get(key) != value}
    return json.dumps(changed) if changed else None
