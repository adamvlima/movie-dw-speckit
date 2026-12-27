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

## Validation run (2026-12-27, T052)

Snapshot `data/current`, dated 2026-12-27, from `uv run python -m pipeline rebuild --fresh`:
exit 0 in **8 min 40 s** (520 s), within the plan's under-15-minutes goal. 1,000 TMDB lookups,
0 failed; dbt 24/24 at step 3 and 191/191 at step 6; CSV export and report written. (The ratings
guard, committed right after this run, adds one test to step 3; it passes on this snapshot.)

| # | Result | Evidence |
|---|---|---|
| V1 | Pass | scope 1,000 = analysed 1,000 + excluded 0; per-reason counts sum to 0; `reconciles = true` |
| V2 | Pass | 12/12 dbt unit tests; 0 of 1,000 movies with a wrong signed gap, absolute gap, `higher_on` or scale; spot check The Shawshank Redemption 9.3 − 8.7 = 0.6 (IMDb) |
| V3 | Pass | 1 row, 15 columns, none empty, snapshot 2026-12-27; the report opens with "The two ratings are 0.216 points apart on average" |
| V4 | Pass | tt0027977 has 3 genres and counts in all 3; genre counts 2,687 = expanded genre rows; small-group flag right in every genre and decade group |
| V5 | Pass | 4 dimensions (5, 5, 4, 4 bands); 20 largest gaps per direction |
| V6 | Pass | 0 excluded movies, so 0 rows without exactly one valid reason |
| V7 | Pass | all 9 CSVs equal their tables row for row and value for value; every overall-summary value appears in the report |
| V8 | Pass | `dbt build` on a scratch copy (192/192): `mart_movie_gap` (1,000 rows), `mart_excluded_movies` (0) and `mart_reconciliation` (1) identical to `data/current` |
| V9 | Pass | `MOVIE_DW_DATA_DIR=<scratch> rebuild --fresh --var scope_limit=5000`: exit 0 in 33 min 49 s (TMDB lookups 33 min 7 s, run one after another); scope 5,000 = analysed 5,000 + excluded 0, `reconciles = true`; 5,000 lookups, 0 failed (0% against the 5% limit), 0 HTTP 429 responses, 0 retried errors; dbt 31/31 at step 3 and 192/192 at step 6; V1–V7 and V11 also pass on this snapshot; `data/current/` untouched |
| V10 | Pass | `uv run pytest`: 108 passed (simulated 5xx, 429 and 401; failure limit; safe swap; resume) |
| V11 | Pass | title.basics 13,105,802 and title.ratings 1,748,309 file lines (minus header) = raw rows; all 1,000 found lookups have budget, revenue and credits |

V9 notes (scope 5,000 vs 1,000): average absolute gap 0.2604 vs 0.216; average signed gap −0.016
vs +0.103 (median +0.1 in both); correlation 0.915 vs 0.9358; IMDb higher / TMDB higher / equal
50.3% / 36.7% / 13.0% vs 67.1% / 20.5% / 12.4%. 34 movies flagged low TMDB votes (0 at 1,000).
The default bands were tuned for 1,000: at 5,000, `<350k` IMDb votes holds 4,335 movies and `<5k`
TMDB votes 3,884, so a larger scope needs its own bands (a setting change, not code). The
15-minute goal holds at the default scope only.
