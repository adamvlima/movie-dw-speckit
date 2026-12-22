# Quickstart: Validate the IMDb vs TMDB Rating Gap feature

This guide shows how to run the pipeline and check that it meets the spec. For the details it
refers to, see [contracts/cli.md](./contracts/cli.md), [contracts/marts.md](./contracts/marts.md)
and [data-model.md](./data-model.md).

## Prerequisites

- `uv` installed. It provides Python 3.12 and the pinned dependencies from `uv.lock`.
- A TMDB API Read Access Token in your environment: `export TMDB_API_TOKEN=...`
- About 2 GB of free disk space for the IMDb files and the database.

## 1. Install

```bash
uv sync
```

## 2. Run the full rebuild

```bash
uv run python -m pipeline rebuild
```

Expected: exit code 0. `data/current/` contains `raw/`, `warehouse.duckdb`, `output/csv/*.csv` and
`output/report.html`. `uv run python -m pipeline status` shows today's snapshot date.

## 3. Validation scenarios

| # | Scenario | How to check | Expected |
|---|---|---|---|
| V1 | Reconciliation (SC-001, SC-002) | Open `mart_reconciliation.csv` | `analysed_count + excluded_count = scope_size`; the per-reason counts sum to `excluded_count`; `reconciles = true` |
| V2 | Gap sign and rounding (US1, FR-009 to FR-011) | dbt unit tests pass in `dbt build`; spot-check a movie in `mart_movie_gap.csv` | `signed_gap = imdb_rating − tmdb_rating`, one decimal place; `higher_on` matches the sign |
| V3 | Overall summary (US1, FR-016) | `mart_overall_summary.csv`, and the top of `report.html` | One row with every listed statistic and the snapshot date |
| V4 | Genre and decade (US2) | `mart_genre_summary.csv`, `mart_decade_summary.csv` | A movie with 3 genres counts in all 3; groups under 30 movies have `is_small_group = true` |
| V5 | Other patterns (US3) | `mart_dimension_summary.csv`, `mart_largest_gaps.csv` | 4 dimensions with bands; top 20 per direction |
| V6 | Exclusions (US4) | `mart_excluded_movies.csv` | Every row has exactly one reason from the fixed list |
| V7 | Same numbers in every form (SC-009) | Compare CSV row counts and the report figures with the DuckDB tables | 0 mismatches |
| V8 | Repeatable (SC-007) | Copy `data/current/` to a scratch folder, run `dbt build` again with `MOVIE_DW_SNAPSHOT_DIR` pointed at the copy (never at `data/current/`), then compare `mart_movie_gap`, `mart_excluded_movies` and `mart_reconciliation` with `data/current/` | Identical: same movies, same gaps, same exclusions |
| V9 | Scope grows with one setting (SC-006) | `MOVIE_DW_DATA_DIR=<scratch folder> uv run python -m pipeline rebuild --fresh --var scope_limit=5000` (a separate data root, so `data/current/` keeps the default snapshot; about 10,000 TMDB requests) | The scope is 5,000 and V1 still holds |
| V10 | Failure limit and safe swap (FR-026) | `uv run pytest tests/` (simulated 5xx/429/401) | More than 5% failures → exit 3; `current/` unchanged; a re-run retries only the failed IDs; 429s are never counted |
| V11 | Raw data kept (FR-025, SC-008) | Count rows in `raw_imdb_*` and compare with `zcat … \| wc -l` minus the header; check that `raw_tmdb_lookups` has credits and budget fields | Counts match; the fields are present |

## 4. Tests only

```bash
uv run pytest
cd dbt && uv run dbt build --profiles-dir .   # against the current snapshot
```

All tests must pass. No test may be weakened or skipped to make it pass (constitution II).
