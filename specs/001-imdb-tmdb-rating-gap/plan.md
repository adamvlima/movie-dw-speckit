# Implementation Plan: IMDb vs TMDB Rating Gap

**Branch**: `001-imdb-tmdb-rating-gap` | **Date**: 2026-12-21 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-imdb-tmdb-rating-gap/spec.md`

## Summary

Build a local data warehouse that compares IMDb and TMDB ratings for the 1,000 most-voted IMDb
feature films (the limit can be configured). Standalone Python scripts download the IMDb bulk files
and look up each in-scope movie on TMDB by IMDb ID. A dbt project on DuckDB then cleans, joins and
analyses the data in four layers (raw → staging → intermediate → marts). The marts are exactly what
the analyst receives:

- per-movie gaps
- overall, genre, decade and other-dimension summaries
- largest gaps in each direction
- excluded movies
- reconciliation and data quality

Two separate, removable steps export the marts as CSV files and render one HTML report with charts.
Each run builds a new snapshot in a separate folder and swaps it in only when every step and test
has passed.

## Technical Context

**Language/Version**: Python 3.12, pinned with uv (`.python-version`). SQL is DuckDB's dialect,
used through dbt.

**Primary Dependencies** (all new; approved by the user on 2026-12-21, see C4):

- `dbt-core` and `dbt-duckdb`, which bring in `duckdb`, `jinja2` and `pyyaml`
- `matplotlib`, for report charts
- `pytest`, as a dev dependency

HTTP calls use the standard library (`urllib`), so no HTTP client package is needed.

**Storage**: DuckDB, one database file per snapshot, inside the gitignored `data/` folder. Raw source
files stay as received: IMDb `.tsv.gz` files, and TMDB responses as JSON Lines.

**Testing**:

- dbt data tests: primary keys, relationships, accepted values, ranges, and singular tests for
  reconciliation.
- dbt unit tests: gap calculation, rounding, exclusion order and decade logic.
- pytest: the TMDB client (retry, rate limit, failure limit), resuming a snapshot, and swapping the
  snapshot in.

**Target Platform**: A local laptop (macOS or Linux). No cloud services.

**Project Type**: A data pipeline: Python ingestion command line plus a dbt project.

**Performance Goals**: A full rebuild from scratch finishes in under 15 minutes on a laptop. The
TMDB step makes about 2 requests per in-scope movie (about 2,000 in total).

**Constraints**:

- Keep under TMDB's rate limit: back off on HTTP 429.
- No secrets in the repo: the token comes from `TMDB_API_TOKEN`.
- The previous snapshot stays untouched until a new run succeeds.
- Ratings use exact decimals (`DECIMAL`), never floats, in the gap calculation.

**Scale/Scope**:

- The IMDb title file has about 11–12M rows (all title types). The ratings file has about 1.5M rows.
- Scope is 1,000 movies by default, designed to grow to at least 5,000 by changing one setting
  (SC-006).

## Constitution Check

Checked against constitution **v2.3.0** (amended 2026-12-29). v2.0.0 made raw models a plain
copy of the source with no data tests; testing starts at staging. v2.1.0 lets a staging model
leave out rows that can never be matched into a documented companion model, with a split test, a
reported count and a configurable maximum share (Principle III). v2.2.0 spells out the
text-cleaning rule (which characters are removed or replaced, in what order) and requires a flag,
a data-quality count and a test for titles (Principle III). v2.3.0 lets a staging model and its
companion read one other staging model, only to split rows (Principle I). Re-checked 2026-12-29:
the Principle I layers row and the two Principle III staging rows are affected, and all pass.

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle / rule | How the plan meets it | Status |
|---|---|---|
| I. Layers and naming | dbt models use `raw_`, `stg_`, `int_` and `mart_` prefixes. Staging reads only raw models, except the v2.3.0 split: `stg_imdb_ratings` and `stg_imdb_ratings_without_title` semi / anti join `stg_imdb_movies` on `imdb_id` and take no columns from it (no cycle). `stg_imdb_movies` and `stg_tmdb_movies` also read `raw_snapshot_manifest` for the snapshot date. Intermediate reads staging (and other intermediate models); marts read intermediate and may read staging: the summary marts, `mart_reconciliation` and `mart_data_quality` read `stg_snapshot`, and `mart_data_quality` also reads `stg_imdb_movies`, `stg_imdb_ratings` and `stg_imdb_ratings_without_title` for the `duplicate_imdb_rows` and `rating_without_title` checks. Every model and column has a description in `schema.yml`. | Pass |
| II. Raw models carry no data tests | Raw models only read the files and get descriptions; no keys, ranges or accepted values are tested there (v2.0.0). | Pass |
| II. Primary keys tested | Every staging, intermediate and mart model has a single-column key tested `unique` + `not_null`. Multi-column grains get a concatenated key column (e.g. `movie_genre_key`), so no extra dbt package is needed. | Pass |
| II. Relationships tested | Every staging → staging, intermediate → staging, mart → intermediate and mart → staging foreign key (`imdb_id`, `tmdb_id`, `snapshot_date`) has a `relationships` test, including `stg_tmdb_movies.imdb_id` → `stg_imdb_movies`, `mart_excluded_movies.imdb_id`, `mart_largest_gaps.imdb_id`, and `snapshot_date` → `stg_snapshot` in `int_movie_comparison` and every mart. | Pass |
| II. Ratings between 1 and 10 | Every IMDb and TMDB rating column in staging, intermediate and marts, `int_movie_scope` and `mart_largest_gaps` included, is tested with a 1–10 range test (NULL allowed in staging only). Raw text ratings are not tested (v2.0.0). See risk R1. | Pass (with risk) |
| II. Titles not null in staging | IMDb `primary_title` and `original_title` are not null. In `stg_tmdb_movies` the TMDB title is NULL for lookups with no match, but `imdb_id` is never NULL. Allowed by Principle II (amended in v1.1.0, C2). | Pass |
| II. Dates/ratings not null in marts | The release year may be NULL in staging only. Intermediate excludes movies with no valid year (reason `missing_release_year`), so ratings and year are not null in every mart that depends on them, `mart_largest_gaps` included. `mart_excluded_movies.release_year` may be NULL, because that mart doesn't depend on the year (A1). See C3. | Pass |
| II. Never weaken tests | Recorded as a rule for implementation. A failing test is fixed in the logic or brought to the user. | Pass |
| III. Messy data in staging | Every string field goes through the `clean_text` macro in the v2.2.0 order: zero-width characters removed, control characters and the non-breaking space replaced by one space, both sides trimmed, `\N`/empty → NULL. Titles carry `title_special_chars_flag` / `tmdb_title_special_chars_flag`, counted as `title_special_characters` in `mart_data_quality`, and `primary_title`, `original_title` and `tmdb_title` have the `no_control_characters` test. Years outside 1870 to the snapshot's year, and TMDB release dates after the snapshot date, become NULL and are flagged. TMDB rating 0 with 0 votes → NULL. | Pass |
| III. One row per source ID | Staging removes duplicates with documented rules (C1). Raw keeps every row. IMDb ratings with no title go to the companion model `stg_imdb_ratings_without_title` (constitution v2.1.0), with the split test, the `rating_without_title` count in `mart_data_quality` and the `max_ratings_without_title_share` guard. | Pass after C1; v2.1.0 companion model (2026-12-27) |
| III. Match on IMDb ID; IMDb wins; flag disagreements | `int_movie_comparison` joins on `imdb_id` only. IMDb title and year win, with `title_mismatch_flag` and `year_mismatch_flag`. | Pass |
| III. Unmatched rows reported | `mart_excluded_movies` and `mart_reconciliation`. | Pass |
| IV. DuckDB only, local | Yes. | Pass |
| IV. Versions pinned with uv | `pyproject.toml` + `uv.lock` + `.python-version`. dbt packages are not used. | Pass |
| IV. One rebuild command | `uv run python -m pipeline rebuild` (see contracts/cli.md). | Pass |
| IV. Raw data gitignored, fetched by scripts | `data/` is added to `.gitignore`; `pipeline` fetches it. | Pass |
| IV. Keys from env vars | `TMDB_API_TOKEN`; the run fails fast if it is missing. `.env` is already gitignored. | Pass |
| V. Sources and attribution | IMDb and TMDB only. The README gets TMDB's required attribution and the IMDb non-commercial note (a task). | Pass |
| Agent: ask before commit/push | Follows the rule. | Pass |
| Agent: ask before overwriting raw data / DuckDB | The rebuild command replaces the previous snapshot. The agent asks before running it when a snapshot exists (C5). | Pass (operational) |
| Agent: ask before new dependencies | The four packages above were approved by the user on 2026-12-21 (C4). Any other package still needs approval. | Pass |
| Agent: never load full IMDb files into the conversation | Profiling uses `head` and DuckDB aggregate queries only. | Pass |
| Agent: stay in scope | Credits, budget and revenue are fetched and kept raw (FR-025) but not modelled. | Pass |

### Conflicts and points for the user

- **C1 — Staging "nothing is filtered" vs. one row per source ID (Principle III). Agreed.** The constitution
  requires staging to remove duplicates by a documented rule, so staging cannot keep every row.
  *Resolution*: raw keeps every row and column (which meets FR-025). Staging removes duplicates by
  documented rules:
  - IMDb: one row per `tconst`. The files are already unique, and a test proves it.
  - TMDB: one row per `imdb_id` (the latest attempt wins). When TMDB returns several movies for
    one IMDb ID, the one with the most votes is kept, then the lowest `tmdb_id`. The number of
    duplicates is reported in `mart_data_quality`.

  Apart from that, staging filters nothing. Missing release years are filtered in intermediate
  (C3).
- **C2 — Empty TMDB titles in staging (Principle II). Resolved: constitution amended to v1.1.0.** The TMDB
  raw table holds every lookup, including "not found" and "failed" ones, which have no title.
  *Decision (user, 2026-12-21)*: a staging row may have an empty title as long as it has an IMDb
  ID. The raw TMDB table feeds one staging model, `stg_tmdb_movies`, with one row per IMDb ID, as
  your data design said. Principle II was amended on 2026-12-21 (v1.1.0) to read: "Titles MUST
  NOT be null in staging, except in rows for a source record that was looked up but not found;
  those rows MUST have a non-null IMDb ID."
- **C3 — Missing release year (Principle II vs. FR-023). Decided: exclude in intermediate.**
  *Decision (user, 2026-12-21)*: the year may be empty in staging. `int_movie_comparison` excludes
  movies with no valid year under the reason `missing_release_year`, which comes right after
  `no_imdb_rating` in the reason order. They are reported, not dropped. The spec (FR-021, FR-023,
  the edge cases and Story 4) was updated to match. No rule exception is left.
- **C4 — New dependencies (Agent rule). Approved.** The user approved `dbt-core`, `dbt-duckdb`,
  `matplotlib` and `pytest` on 2026-12-21. Any other package still needs approval.
- **C5 — Replacing the snapshot (Agent rule). Agreed.** The pipeline replaces the previous snapshot by
  design, after a successful run. When you run the command, that is your decision. When the agent
  would run it with `--fresh`, or when a snapshot or raw files in `data/next/` already exist, it
  asks you first.
- **C6 — Spec outputs missing from the mart list (spec gap, not the constitution).** Your mart list
  had five marts. The spec also needs the other-dimension summaries and largest gaps (FR-019), the
  reconciliation (FR-022) and the data-quality report (FR-023, FR-024). The plan adds
  `mart_dimension_summary`, `mart_largest_gaps`, `mart_reconciliation` and `mart_data_quality`.
- **A1 — Release year in the excluded report (Principle II). Decided.** `mart_excluded_movies`
  lists movies excluded for any reason, including `missing_release_year`. It shows the year but
  doesn't depend on it, so `release_year` may be NULL there. Its column description says so. Every
  mart that does depend on the year tests it `not_null`.
- **R1 — Risk: TMDB ratings below 1.** TMDB ratings can range from 0 to 10. A movie with a few votes
  could average below 1, which would fail the 1–10 test. This is very unlikely among the 1,000
  most-voted films. If it happens, the test is not loosened: it goes to the user per Principle II.
- **A2 — No future-date check on `stg_snapshot.snapshot_date` (Principle III). Decided.**
  Principle III's "valid and not in the future" rule is for dates that come from a source
  (IMDb years, TMDB release dates), which can be wrong and are made NULL and flagged. The snapshot
  date doesn't come from a source: the pipeline sets it to the fetch date when a snapshot is started
  (a resumed snapshot keeps that date) and writes it to `manifest.json`
  (contracts/raw-sources.md). By design it can't be in the future,
  and it can't be made NULL because it is the primary key that every mart relates to. Its validity
  is covered by the `date` type and the PK tests. Source dates are checked against the snapshot
  date (the `snapshot_date()` macro, read from `raw_snapshot_manifest`), not the build's clock, so
  rebuilding a snapshot on a later day gives the same result (SC-007; code review 2026-12-29).

**Gate result**: Passes against v2.3.0 (re-checked 2026-12-29; it passed against v2.2.0, v2.1.0 and v2.0.0 before). C1 to C6, A1 and A2 are all settled, and R1 is a risk to
watch, not a conflict. The /speckit-analyze findings of 2026-12-22 are resolved in tasks.md,
data-model.md and the contracts.

### Re-check after Phase 1 design

The data model ([data-model.md](./data-model.md)) and contracts ([contracts/](./contracts/)) were
re-checked against every row above:

- Every staging, intermediate and mart model has a tested key; raw models carry no data tests.
- Every model reads only from allowed layers.
- Every rating column from staging onward has a range test.
- No open items remain.

No new conflicts.

## Project Structure

### Documentation (this feature)

```text
specs/001-imdb-tmdb-rating-gap/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/
│   ├── cli.md           # The rebuild command and its steps, exit codes, settings
│   ├── raw-sources.md   # Raw file formats: IMDb TSVs, TMDB JSON Lines, snapshot manifest
│   └── marts.md         # Columns of every mart = CSV files the analyst receives
├── checklists/
│   └── requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks)
```

### Source Code (repository root)

```text
pyproject.toml            # uv project; pinned deps; Python 3.12
uv.lock
.python-version
README.md                 # rebuild command, settings, IMDb/TMDB attribution

pipeline/                 # standalone Python ingestion + delivery
├── __main__.py           # `python -m pipeline <command>`
├── rebuild.py            # orchestrates the full run and the snapshot swap
├── settings.py           # reads vars from dbt/dbt_project.yml (single source of settings)
├── snapshot.py           # next/current folders, manifest, atomic swap
├── fetch_imdb.py         # downloads IMDb bulk files
├── tmdb_client.py        # HTTP, auth, 429 backoff, retries
├── fetch_tmdb.py         # looks up the scope list, stores JSONL, resumes, applies the 5% limit
├── export_csv.py         # marts → CSV (separate, removable step)
└── build_report.py       # marts → one HTML report with charts (separate, removable step)

tests/                    # pytest
├── conftest.py
├── test_tmdb_client.py
├── test_fetch_tmdb.py
├── test_snapshot.py
├── test_rebuild.py
├── test_export_csv.py
├── test_build_report.py
└── test_dbt_docs.py

dbt/                      # dbt project (DuckDB adapter)
├── dbt_project.yml       # vars: scope limit, thresholds, bands
├── profiles.yml          # DuckDB path from env var set by the pipeline
├── models/
│   ├── raw/              # raw_* : read source files as-is, all columns as text
│   ├── staging/          # stg_* : clean, type, dedupe
│   ├── intermediate/     # int_* : scope, join, exclusions, genre expansion
│   └── marts/            # mart_* : analyst-facing results
├── macros/               # null-cleaning, rating-range and non-negative tests
└── tests/                # singular tests (reconciliation, sums)

data/                     # gitignored
├── current/              # the live snapshot: raw/, warehouse.duckdb, output/
└── next/                 # the snapshot being built; resumable; swapped in on success
```

**Structure Decision**: The repo holds one Python package (`pipeline/`) for ingestion and delivery,
and one dbt project (`dbt/`) for every model. Tests sit next to each part: pytest in `tests/`, and
dbt tests in `dbt/models/**/schema.yml` and `dbt/tests/`. Each snapshot (raw files, database,
outputs) lives in one folder, so it can be swapped in with a single rename.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| None | C2 was resolved by amending the constitution (v1.1.0), not by an exception. C3 was resolved by excluding movies with no year. | — |
