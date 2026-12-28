# Contract: Pipeline command line

The single documented entry point (constitution IV) is:

```bash
uv run python -m pipeline rebuild [--fresh] [--var KEY=VALUE ...]
```

`rebuild --fresh` is the from-scratch rebuild required by constitution IV: it discards any
unfinished `data/next/` and runs every step. Plain `rebuild` resumes an unfinished snapshot.

## Environment

| Variable | Required | Meaning |
|---|---|---|
| `TMDB_API_TOKEN` | yes | TMDB API Read Access Token (bearer). Never committed. |
| `MOVIE_DW_DATA_DIR` | no | Root of the data folder. Defaults to `./data`. |

## `rebuild` steps (in order)

1. **Check**: the token is present. If `data/next/` exists, resume it unless `--fresh` is given,
   in which case delete it.
2. **Fetch IMDb**: download `title.basics.tsv.gz` and `title.ratings.tsv.gz` to
   `data/next/raw/imdb/`, and write `snapshot_date` to `data/next/raw/manifest.json`. On a resume
   where the files are already present, skip this step.
3. **Build scope**: `dbt build --select +int_movie_scope +stg_imdb_ratings_without_title --indirect-selection cautious`
   against `data/next/warehouse.duckdb`. This includes the ratings guard: if more than
   `max_ratings_without_title_share` of IMDb ratings have no title, the build fails (exit 4)
   before any TMDB request.
4. **Fetch TMDB**: for each scope ID with no `found` or `not_found` record, look it up and append
   to `data/next/raw/tmdb/lookups.jsonl`. Then update the manifest counts. Each run adds an entry
   to the manifest's `runs` list with `started_at`, `ended_at`, `result`, and the client's counts:
   `rate_limited_429`, `rate_limit_wait_seconds` and `retried_errors` (also printed in the log).
5. **Failure limit**: if `failed / scope_size > tmdb_failure_limit`, exit with code 3.
6. **Build all**: `dbt build`, which runs every model and test.
7. **Export CSV**: `python -m pipeline export-csv`, which writes `data/next/output/csv/*.csv`.
8. **Report**: `python -m pipeline report`, which writes `data/next/output/report.html`.
9. **Swap**: `current` → `previous`, `next` → `current`, then delete `previous`.

Steps 7 and 8 are separate commands, also callable on their own against `data/current`. Removing
them from step order does not affect steps 1–6 or 9.

## Other commands

| Command | Purpose |
|---|---|
| `python -m pipeline export-csv [--snapshot next\|current]` | Export every mart to CSV |
| `python -m pipeline report [--snapshot next\|current]` | Render the HTML report |
| `python -m pipeline status` | Show the current snapshot date, whether there is an unfinished `next/`, and its lookup counts |

## Exit codes

| Code | Meaning | Effect on `current/` |
|---|---|---|
| 0 | Success; the snapshot was swapped in | replaced |
| 1 | Unexpected error | untouched; `next/` kept |
| 2 | Configuration error (missing token, bad var) | untouched |
| 3 | TMDB failure share above the limit | untouched; `next/` kept for resume |
| 4 | `dbt build` failed (model or test) | untouched; `next/` kept |
| 5 | Export or report failed | untouched; `next/` kept |
| 6 | TMDB rejected the token (HTTP 401) | untouched |

## Settings (dbt vars in `dbt/dbt_project.yml`, overridable with `--var`)

| Var | Default | Spec |
|---|---|---|
| `scope_limit` | 1000 | FR-003 |
| `min_imdb_votes` | 1000 | FR-002 |
| `tmdb_exclude_below_votes` | 1 | FR-013 |
| `tmdb_low_votes_below` | 100 | FR-012 |
| `small_group_below` | 30 | FR-014 |
| `tmdb_failure_limit` | 0.05 | FR-026 |
| `max_ratings_without_title_share` | 0.005 | Constitution III (v2.1.0), spec Edge Cases |
| `largest_gaps_per_direction` | 20 | FR-019 |
| `rating_bands`, `imdb_votes_bands`, `tmdb_votes_bands`, `runtime_bands` | see research R-10 | FR-019 |
