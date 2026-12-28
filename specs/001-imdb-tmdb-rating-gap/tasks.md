---

description: "Task list for 001 IMDb vs TMDB Rating Gap"
---

# Tasks: IMDb vs TMDB Rating Gap

**Input**: Design documents from `specs/001-imdb-tmdb-rating-gap/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md),
[data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Included. Constitution II and the "Development Workflow" section require every model to
ship with its tests in the same change. The plan (research R-13) also requires pytest tests for the
TMDB client, resuming and the snapshot swap. pytest tests are written before the code they test.

**Organization**: Tasks are grouped by user story. The phase order follows priority: US1 (P1), US4
(P1), US2 (P2), US3 (P3).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: The user story the task belongs to (US1–US4, from spec.md)

## Conventions used by every task

- Repo layout as in [plan.md → Project Structure](./plan.md#project-structure).
- **dbt model tasks** create `dbt/models/<layer>/<model>.sql` *and* add the model's entry to that
  layer's `dbt/models/<layer>/schema.yml` in the same task:
  - a model description (including any duplicate rule)
  - a description for every column
  - the tests named in data-model.md (raw models get descriptions only, never data tests:
    constitution v2.0.0, Principle II)

  Because the tasks in a layer share `schema.yml`, model tasks in the same layer are not marked
  [P].
- Field constraints are cited as `data-model.md Entity.field`. The definition in data-model.md is
  the source of truth. A task states a constraint only when it narrows that definition.
- **Every mart task** implements data-model.md `mart_*.snapshot_date` (not_null and
  `relationships` → `stg_snapshot.snapshot_date`, constitution II), for the mart it creates. In
  `mart_overall_summary` and `mart_reconciliation` it is also the PK.
- **One environment variable**, `MOVIE_DW_SNAPSHOT_DIR`, points dbt at the snapshot folder being
  built (`data/next`) or read (`data/current`):
  - The DuckDB file is `$MOVIE_DW_SNAPSHOT_DIR/warehouse.duckdb`.
  - Raw files are under `$MOVIE_DW_SNAPSHOT_DIR/raw/`.
- **Agent rules** (constitution):
  - Never add a dependency beyond the four approved (C4).
  - Never load a full IMDb file into the conversation.
  - Ask before running `rebuild --fresh`, or any `rebuild` when `data/current/` or `data/next/raw/`
    exists: both can delete or overwrite raw data and the DuckDB file (C5, constitution agent rules).
  - Ask before any `rebuild` or direct `dbt build` that writes to an existing `warehouse.duckdb`
    (in `data/current/` or `data/next/`): rebuilding its tables overwrites the DuckDB file
    (constitution agent rules).
  - Ask before committing.
  - Never weaken a test to make it pass.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [X] T001 Add `data/`, `dbt/target/`, `dbt/logs/` and `dbt/dbt_packages/` to `.gitignore` (constitution IV: raw data is never committed)
- [X] T002 Create `pyproject.toml` (uv project, `requires-python = ">=3.12,<3.13"`) and `.python-version` (`3.12`). Then run `uv add dbt-core dbt-duckdb matplotlib` and `uv add --dev pytest`, producing `uv.lock`. These are the only approved dependencies (plan C4, research R-14).
- [X] T003 [P] Create `pipeline/__init__.py` and `pipeline/__main__.py` with an argparse CLI with the subcommands `rebuild [--fresh] [--var KEY=VALUE ...]`, `export-csv [--snapshot next|current]`, `report [--snapshot next|current]` and `status`. Each one is a stub that exits with code 1, "not implemented". Follow contracts/cli.md.
- [X] T004 [P] Create `dbt/dbt_project.yml`:
  - project `movie_dw`; model folders `raw`, `staging`, `intermediate`, `marts`, all materialized as tables
  - every var from the Settings table in contracts/cli.md, with its default
  - the band vars `rating_bands`, `imdb_votes_bands`, `tmdb_votes_bands` and `runtime_bands`, with the starting edges from research R-10
- [X] T005 [P] Create `dbt/profiles.yml`: profile `movie_dw`, type `duckdb`, `path: "{{ env_var('MOVIE_DW_SNAPSHOT_DIR') }}/warehouse.duckdb"`, threads 4.
- [X] T006 [P] Create `tests/conftest.py` with pytest fixtures:
  - a temporary `data/` root containing `current/` and `next/`
  - a fake HTTP opener that returns scripted TMDB responses (status, headers, JSON body) in sequence
  - a no-op `sleep` so the backoff tests run instantly

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Ingestion, raw/staging/intermediate models and the rebuild command. Every user story's
marts read `int_movie_comparison`.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

### Settings and snapshot folders

- [X] T007 [P] Implement `pipeline/settings.py`:
  - read `vars` from `dbt/dbt_project.yml` with `pyyaml`
  - apply `--var KEY=VALUE` overrides, cast to each default's type
  - reject unknown keys or bad values with `ConfigError`, which `__main__` maps to exit 2
  - follow research R-09
- [X] T008 [P] Write `tests/test_snapshot.py`, which must fail at first. It covers:
  - `swap()` renames `current`→`previous`, `next`→`current`, then deletes `previous`
  - a failure before `swap()` leaves `current/` byte-for-byte unchanged
  - `--fresh` deletes `next/`
  - a resumed `next/` keeps the `snapshot_date` from its manifest
- [X] T009 Implement `pipeline/snapshot.py` so that T008 passes:
  - path helpers for `data/{next,current,previous}`, with the data root from `MOVIE_DW_DATA_DIR` (default `./data`)
  - `start_or_resume(fresh)`
  - `read_manifest` and `write_manifest`, using the shape in contracts/raw-sources.md → `manifest.json`. A new manifest is written with every key from the start (`scope_size`, `tmdb_attempted` and `tmdb_failed` at 0, `tmdb_failure_share` at 0.0), so `stg_snapshot` can be built before any TMDB lookup.
  - `swap()`
  - follow research R-06

### Ingestion

- [X] T010 [P] Implement `pipeline/fetch_imdb.py`:
  - stream `title.basics.tsv.gz` and `title.ratings.tsv.gz` from `https://datasets.imdbws.com/` into `data/next/raw/imdb/` through a `.part` file plus rename, unchanged
  - skip files that are already present when resuming
  - record `snapshot_date` and `imdb_downloaded_at` in the manifest
  - follow research R-01
  - never print file contents
- [X] T011 [P] Write `tests/test_tmdb_client.py`, which must fail at first. It covers:
  - the bearer header is sent, and the token never appears in the URL
  - 429 waits for `Retry-After` (or backs off 2 s doubling to 60 s), retries without limit, and is not counted as a failure
  - 5xx, timeouts and connection errors retry 3 times and then raise `LookupFailed`
  - 404 returns `None`
  - 401 raises `AuthError`
  - follow research R-05
- [X] T012 Implement `pipeline/tmdb_client.py` so that T011 passes:
  - `urllib` only
  - token from `TMDB_API_TOKEN` (raise `ConfigError` if missing)
  - about 20 requests per second
  - `find(imdb_id)` and `movie_details(tmdb_id)` with `append_to_response=credits,external_ids`
  - return the raw response text, so numbers keep their exact form
  - follow research R-03 and R-04
- [X] T013 [P] Write `tests/test_fetch_tmdb.py`, which must fail at first. It covers:
  - each attempt appends one JSON Lines record with the fields in contracts/raw-sources.md → `tmdb/lookups.jsonl`
  - several `movie_results` → details are fetched for each
  - an empty `movie_results` → `not_found`
  - a resumed run skips `found` and `not_found` IDs, and retries only `failed` and missing IDs
  - the manifest counts are updated
  - when `failed/scope_size > tmdb_failure_limit`, checked only after every ID has been attempted → `FailureLimitExceeded`, which maps to exit 3
- [X] T014 Implement `pipeline/fetch_tmdb.py` so that T013 passes:
  - read the scope IDs with `duckdb` from `int_movie_scope` in `data/next/warehouse.duckdb`
  - look up each pending ID through `tmdb_client`
  - append each record to `data/next/raw/tmdb/lookups.jsonl` as soon as it finishes, with `attempt_id = imdb_id + "-" + fetched_at`
  - update the manifest
  - apply the failure limit (FR-026, research R-05 and R-06)

### dbt macros

- [X] T015 [P] Create `dbt/macros/clean_text.sql`: a macro `clean_text(col)` returning `NULLIF(NULLIF(TRIM(col), '\N'), '')` (constitution III).
- [X] T016 [P] Create two generic tests (no dbt packages are used):
  - `dbt/macros/test_rating_between_1_and_10.sql`: fails rows where the value is not NULL and is outside [1, 10]. It takes an argument `allow_null` (default true); when it is false, NULLs fail too. Follow constitution II and research R-13.
  - `dbt/macros/test_non_negative.sql`: fails rows where the value is not NULL and is below 0. It is used for data-model.md `stg_imdb_ratings.imdb_votes` and `stg_tmdb_movies.tmdb_votes` (≥ 0).

### Raw layer (files as received, every column text)

- [X] T017 Create `dbt/models/raw/sources.yml`, declaring each raw file as a source with an external location under `{{ env_var('MOVIE_DW_SNAPSHOT_DIR') }}/raw/`. Create `raw_imdb_title_basics.sql` and `raw_imdb_title_ratings.sql`:
  - `read_csv(..., delim='\t', header=true, quote='', escape='', all_varchar=true)`
  - no renames, no filtering
  - follow research R-02

  Add both to `dbt/models/raw/schema.yml`, with a description for the model and every column, and no data tests (constitution v2.0.0, Principle II).
- [X] T018 Create `dbt/models/raw/raw_tmdb_lookups.sql` (`read_json` over `lookups.jsonl`; `find_response` and `details_responses` kept as JSON) and `dbt/models/raw/raw_snapshot_manifest.sql` (`read_json` over `manifest.json`). Add them to `dbt/models/raw/schema.yml`, with descriptions only and no data tests (constitution v2.0.0, Principle II). The lookup status values are tested in staging, on `stg_tmdb_movies.lookup_status`.

### Staging layer (clean, typed, one row per source ID)

- [X] T019 Create `dbt/models/staging/stg_imdb_movies.sql` from `raw_imdb_title_basics`, using `clean_text` on every column. Implement these columns from data-model.md:
  - `stg_imdb_movies.imdb_id` (PK)
  - `stg_imdb_movies.title_type`
  - `stg_imdb_movies.primary_title`, which must be not_null (constitution II)
  - `stg_imdb_movies.original_title`, which must be not_null (constitution II). If profiling (T023) finds empty values, bring them to the user; don't loosen the test.
  - `stg_imdb_movies.is_adult`
  - `stg_imdb_movies.start_year`, nullable in staging, with `stg_imdb_movies.start_year_invalid_flag`
  - `stg_imdb_movies.runtime_minutes`
  - `stg_imdb_movies.genres_raw`

  Apply the duplicate rule from data-model.md, written into the model description. Add the model to `dbt/models/staging/schema.yml` with its tests.
- [X] T020 Create `dbt/models/staging/stg_imdb_ratings.sql`, implementing these columns from data-model.md:
  - `stg_imdb_ratings.imdb_id` (PK, `relationships` → `stg_imdb_movies`)
  - `stg_imdb_ratings.imdb_rating`, as `DECIMAL(3,1)`, tested with `rating_between_1_and_10`
  - `stg_imdb_ratings.imdb_votes`, tested with `non_negative`

  Add the model to `dbt/models/staging/schema.yml`.
  Added 2026-12-27 (a real download had 9 ratings with no title): keep only ratings whose ID is in
  `stg_imdb_movies`; list the rest in `stg_imdb_ratings_without_title` (data-model.md), and check
  the split with `dbt/tests/assert_imdb_ratings_split_adds_up.sql`. Guard (constitution v2.1.0):
  `dbt/tests/assert_ratings_without_title_within_limit.sql` fails the build above
  `max_ratings_without_title_share` (default 0.005), in rebuild step 3.
  Added 2026-12-27: `clean_text` also removes zero-width characters and turns runs of tabs,
  newlines, other control characters and non-breaking spaces into one space; the title columns
  get the `no_control_characters` test; a `title_special_chars_flag` flows through
  `int_movie_scope` and `int_movie_comparison` into the `title_special_characters` check in
  `mart_data_quality` (tests/test_clean_text.py, unit test comparison_title_special_chars_flag).
- [X] T021 Create `dbt/models/staging/stg_tmdb_movies.sql` from `raw_tmdb_lookups`:
  - keep the latest attempt per `imdb_id`
  - pick the primary TMDB movie (most votes, then lowest `tmdb_id`)
  - read `vote_average` as text, then cast to `DECIMAL(18,9)`, a wide scale so the cast never rounds before the one-decimal rounding in `int_movie_comparison` (research R-08)
  - a rating of 0 with 0 votes → NULL (constitution III)

  Implement these columns from data-model.md:
  - `stg_tmdb_movies.imdb_id` (PK, `relationships` → `stg_imdb_movies`)
  - `stg_tmdb_movies.lookup_status`
  - `stg_tmdb_movies.tmdb_result_count`
  - `stg_tmdb_movies.tmdb_id`
  - `stg_tmdb_movies.tmdb_title`
  - `stg_tmdb_movies.tmdb_release_date` and `stg_tmdb_movies.release_date_invalid_flag`
  - `stg_tmdb_movies.tmdb_release_year`
  - `stg_tmdb_movies.tmdb_rating_raw`, tested with `rating_between_1_and_10` (constitution II)
  - `stg_tmdb_movies.tmdb_votes`, tested with `non_negative`
  - `stg_tmdb_movies.fetched_at`
  - `stg_tmdb_movies.error`

  Add the model to `dbt/models/staging/schema.yml`. Test `tmdb_id` and `tmdb_title` with `not_null` using `config: where: "lookup_status = 'found'"`, per amended Principle II (v1.1.0).
- [X] T022 Create `dbt/models/staging/stg_snapshot.sql` from `raw_snapshot_manifest`, with data-model.md `stg_snapshot.snapshot_date` (PK, date), `tmdb_attempted`, `tmdb_failed` and `tmdb_failure_share`. Add the model to `dbt/models/staging/schema.yml`.

### Early profiling checkpoint (IMDb raw and staging, before intermediate)

- [X] T023 Profile the IMDb data before writing any intermediate model, and stop for the user's review:
  - Download the IMDb files with `pipeline/fetch_imdb.py` into `data/next/` (no TMDB token needed). Ask first if `data/next/raw/imdb/` already has files or `data/next/warehouse.duckdb` already exists (constitution, C5).
  - Run `MOVIE_DW_SNAPSHOT_DIR=data/next uv run dbt build --project-dir dbt --profiles-dir dbt --select +stg_imdb_movies +stg_imdb_ratings +stg_snapshot --indirect-selection cautious`. The TMDB models are skipped, because there are no lookups until the scope exists.
  - Profile with DuckDB aggregate queries only, never full files or row dumps (agent rule). Cover:
    - row counts: raw vs file lines, and raw vs staging
    - counts by `title_type`
    - the share of `\N`/empty per column
    - `start_year_invalid_flag` and NULL-year counts
    - the distribution of IMDb ratings and votes
    - how many movies have 1,000+ votes; the vote count at rank 1,000, and how many movies tie there
    - among the top 1,000 candidates: missing years, missing genres, missing runtimes, genres per movie, movies per genre and per decade
  - Write the results to `specs/001-imdb-tmdb-rating-gap/profiling.md`, with each query and its result.
  - Bring three things to the user for a decision:
    - whether the multi-genre rule (FR-017) stands
    - the IMDb band edges (R-10)
    - whether `small_group_below = 30` suits the genre and decade sizes

  Do not change any default, and do not start T024, without the user's approval. If a staging test fails on real data, fix the model or bring it to the user. Never loosen the test (constitution II).

### Intermediate layer

- [X] T024 Create `dbt/models/intermediate/int_movie_scope.sql`:
  - `title_type = 'movie'`, joined to ratings with `imdb_votes >= var('min_imdb_votes')`
  - rank by `imdb_votes` (descending), then `imdb_id` (ascending) only, using `row_number`
  - keep `scope_rank <= var('scope_limit')`

  Implement data-model.md `int_movie_scope.imdb_id` (PK, `relationships` → `stg_imdb_movies`), `int_movie_scope.scope_rank` (unique), `int_movie_scope.imdb_rating` (tested with `rating_between_1_and_10`, constitution II), `int_movie_scope.original_title`, `int_movie_scope.genres_raw`, `int_movie_scope.runtime_minutes`, `int_movie_scope.start_year_invalid_flag`, and the other IMDb columns. Add the model to `dbt/models/intermediate/schema.yml`.
- [X] T025 Add dbt unit tests for `int_movie_scope` in `dbt/models/intermediate/unit_tests.yml`:
  - ties at the limit are broken by `imdb_id` (ascending)
  - non-`movie` types and movies under the vote minimum are left out
  - fewer eligible movies than the limit → every eligible movie is in scope
- [X] T026 Create `dbt/models/intermediate/int_movie_comparison.sql`. It joins `int_movie_scope` to `stg_tmdb_movies` on `imdb_id` only, and `stg_snapshot` for the date. Implement these columns from data-model.md:
  - `int_movie_comparison.imdb_id` (PK, `relationships` → `int_movie_scope`)
  - `int_movie_comparison.scope_rank` (from `int_movie_scope`; read by `mart_excluded_movies.scope_rank`)
  - `int_movie_comparison.tmdb_id` (`relationships` → `stg_tmdb_movies.tmdb_id`)
  - `int_movie_comparison.title` and `int_movie_comparison.release_year` (IMDb wins)
  - `int_movie_comparison.genres_raw` and `int_movie_comparison.runtime_minutes` (from `int_movie_scope`)
  - `int_movie_comparison.imdb_rating` (tested with `rating_between_1_and_10`, constitution II) and `int_movie_comparison.imdb_votes`
  - `int_movie_comparison.decade`
  - `int_movie_comparison.title_mismatch_flag` (also accepts a match on `int_movie_scope.original_title`) and `int_movie_comparison.year_mismatch_flag`, both not_null, with the NULL rule from data-model.md
  - `int_movie_comparison.tmdb_rating` (`ROUND(tmdb_rating_raw, 1)`, FR-011)
  - `int_movie_comparison.low_tmdb_votes_flag`
  - `int_movie_comparison.missing_genre_flag` and `int_movie_comparison.missing_year_flag`
  - `int_movie_comparison.start_year_invalid_flag` (from `int_movie_scope`), and `int_movie_comparison.tmdb_result_count` and `int_movie_comparison.release_date_invalid_flag` (from `stg_tmdb_movies`), for `mart_data_quality`
  - `int_movie_comparison.exclusion_reason`, in this priority order: `no_imdb_rating` → `missing_release_year` → `tmdb_lookup_failed` → `no_tmdb_match` → `no_tmdb_rating` → `too_few_tmdb_votes`. Test it with `accepted_values`.
  - `int_movie_comparison.is_analysed`
  - `int_movie_comparison.signed_gap` and `int_movie_comparison.absolute_gap` (analysed only)
  - `int_movie_comparison.imdb_rating_band`, `int_movie_comparison.imdb_votes_band`, `int_movie_comparison.tmdb_votes_band` and `int_movie_comparison.runtime_band`, from the band vars
  - `int_movie_comparison.snapshot_date` (not_null, `relationships` → `stg_snapshot.snapshot_date`)

  Use `rating_between_1_and_10` on both `imdb_rating` and `tmdb_rating`. Test `decade` not_null where `is_analysed`. Add the model to `dbt/models/intermediate/schema.yml`.
- [X] T027 Add dbt unit tests for `int_movie_comparison` in `dbt/models/intermediate/unit_tests.yml`:
  - rounding boundaries: 7.25→7.3, 7.249→7.2, 7.2496→7.2, 6.95→7.0 (research R-08)
  - gap sign: 8.0/7.5 → +0.5 and 6.8/7.3 → −0.5
  - each exclusion reason, plus a movie with several reasons that gets the first one
  - decade label: 1994 → `1990s`
  - the low-votes flag at 99 and 100 votes
  - `too_few_tmdb_votes` with `tmdb_exclude_below_votes` raised above 1 (for example 10, and a movie with 5 votes and a rating); and, with the default of 1, a movie with 0 votes and rating 0 gets `no_tmdb_rating`
  - mismatch flags: a TMDB title matching only the IMDb original title → `title_mismatch_flag = false`; a found movie with a NULL TMDB year → `year_mismatch_flag = false`; differing years → `true`
  - band assignment at each edge from research R-10, for all four band columns

### Rebuild command

- [X] T028 [P] Write `tests/test_rebuild.py`, which must fail at first. Mock the step functions and the dbt subprocess, and check that:
  - steps run in the order in contracts/cli.md
  - every failure exit code (1–4 and 6) leaves `current/` unchanged and keeps `next/`. Exit 5 is added with the delivery steps in T048.
  - exit 0 swaps the snapshot
  - `status` reports the snapshot date and whether there is an unfinished `next/`
- [X] T029 Implement `pipeline/rebuild.py` and wire `rebuild` and `status` into `pipeline/__main__.py`, so that T028 passes:
  - steps 1–6 and 9 of contracts/cli.md: check → fetch IMDb → `dbt build --select +int_movie_scope +stg_imdb_ratings_without_title` → fetch TMDB → failure limit → `dbt build` → swap
  - dbt runs as a subprocess: `uv run dbt build --project-dir dbt --profiles-dir dbt`, with `MOVIE_DW_SNAPSHOT_DIR=data/next` and `--vars` from the settings
  - the partial build in step 3 adds `--indirect-selection cautious`, so tests that also depend on unselected models (e.g. `stg_tmdb_movies.imdb_id` → `stg_imdb_movies`) are not run before the TMDB lookups exist (found in T023)
  - map errors to the exit codes in contracts/cli.md
  - leave a slot between steps 6 and 9 for the delivery steps (Phase 7)

**Checkpoint**: `uv run pytest` passes. Then run the first real rebuild,
`uv run python -m pipeline rebuild` (steps 1–6 and 9; the delivery steps are not wired yet). Ask
the user first if `data/current/` or `data/next/raw/` exists (C5), and the user's `TMDB_API_TOKEN`
is needed. `dbt build` must pass through `int_movie_comparison` on this real snapshot. User story
work can begin, and each story's marts are checked against `data/current/`.

---

## Phase 3: User Story 1 - Overall agreement between IMDb and TMDB (Priority: P1) 🎯 MVP

**Goal**: The analyst can see each analysed movie's two ratings and gaps, and one overall summary
of how closely the ratings match.

**Independent Test**: After `dbt build`, `mart_movie_gap` has one row per analysed movie with
correct signed and absolute gaps. `mart_overall_summary` has one row with every FR-016 statistic
and the snapshot date (quickstart V2, V3).

- [X] T030 [US1] Create `dbt/models/marts/mart_movie_gap.sql` from `int_movie_comparison` where `is_analysed`, with every column of contracts/marts.md → `mart_movie_gap`:
  - `higher_on` derived from the sign of `signed_gap`
  - `genres` = `genres_raw`, or `'Unknown'` when it is missing

  Follow data-model.md `mart_movie_gap` (PK `imdb_id`, `relationships` → `int_movie_comparison`; `mart_movie_gap.tmdb_id` `relationships` → `int_movie_comparison.tmdb_id`, constitution II; ratings, `release_year` and `decade` not_null). Add the model to `dbt/models/marts/schema.yml`, with `rating_between_1_and_10` (`allow_null: false`) on both ratings, `accepted_values` on `higher_on`, and `not_null` on every column that contracts/marts.md → `mart_movie_gap` marks "no" in Null? (all except `runtime_minutes`).
- [X] T031 [US1] Create `dbt/models/marts/mart_overall_summary.sql`, with one row and the columns in contracts/marts.md → `mart_overall_summary`. Use `median`, `stddev_samp` and `corr` on the decimal gaps. Shares are fractions from 0 to 1, and "equal" means `signed_gap = 0.0`. PK is `snapshot_date`. Add the model to `dbt/models/marts/schema.yml`.
- [X] T032 [US1] Create the singular test `dbt/tests/assert_movie_gap_consistent.sql`. It fails if the `mart_movie_gap` row count ≠ the analysed count in `int_movie_comparison`, if any `signed_gap ≠ imdb_rating − tmdb_rating`, or if any `absolute_gap ≠ ABS(signed_gap)`.

**Checkpoint**: US1 is complete. The MVP answers "how closely do the ratings match overall?".

---

## Phase 4: User Story 4 - Exclusion and reconciliation report (Priority: P1)

**Goal**: Every in-scope movie that isn't analysed is listed with one reason, and the counts
reconcile.

**Independent Test**: `mart_reconciliation.reconciles = true`. Per-reason counts sum to the
excluded total. `mart_excluded_movies` covers every non-analysed scope movie exactly once
(quickstart V1, V6).

- [X] T033 [US4] Create `dbt/models/marts/mart_excluded_movies.sql` from `int_movie_comparison` where `NOT is_analysed`, with the columns in contracts/marts.md → `mart_excluded_movies`. PK is `imdb_id`, with `relationships` → `int_movie_comparison.imdb_id`; `mart_excluded_movies.tmdb_id` (nullable) gets `relationships` → `int_movie_comparison.tmdb_id` (constitution II); `exclusion_reason` gets `accepted_values` for the six reasons. `release_year` may be NULL: the `release_year` column description must say this mart only lists excluded movies and doesn't depend on the year (plan A1). Add the model to `dbt/models/marts/schema.yml`.
- [X] T034 [US4] Create `dbt/models/marts/mart_reconciliation.sql`, with one row and the columns in contracts/marts.md → `mart_reconciliation`. `scope_size` comes from `int_movie_scope`, and there is one count column per reason. Test `reconciles` with `accepted_values: [true]`. Add the model to `dbt/models/marts/schema.yml`.
- [X] T035 [US4] Create `dbt/models/marts/mart_data_quality.sql` from `int_movie_comparison` and `stg_snapshot` (plus `stg_imdb_ratings_without_title` for the `rating_without_title` check, added 2026-12-27), with one row per check from contracts/marts.md → `mart_data_quality`. Every check counts in-scope movies only; `missing_year` includes years flagged invalid, and `invalid_imdb_year` counts `start_year_invalid_flag`. Each row has `affected_count` and a `handling` text: excluded / flagged / grouped as Unknown / IMDb value used. Include `shared_tmdb_id`: the number of analysed movies whose `tmdb_id` is also used by another in-scope IMDb ID (handling: kept and reported). PK is `check_name`. Add the model to `dbt/models/marts/schema.yml`.
- [X] T036 [US4] Create the singular tests `dbt/tests/assert_reconciliation_adds_up.sql` and `dbt/tests/assert_every_scope_movie_once.sql`:
  - analysed + excluded = scope size
  - per-reason counts sum to the excluded total
  - every `int_movie_scope.imdb_id` is in exactly one of `mart_movie_gap` or `mart_excluded_movies`

  These cover SC-001 and SC-002.

**Checkpoint**: US1 and US4 together give the trusted P1 slice.

---

## Phase 5: User Story 2 - Divergence by genre and by decade (Priority: P2)

**Goal**: Per-genre and per-decade gap summaries, with small groups flagged.

**Independent Test**: A movie with 3 genres counts in all 3. 1994 → `1990s`. Groups under
`small_group_below` are flagged (quickstart V4).

- [X] T037 [US2] Create `dbt/models/intermediate/int_movie_genres.sql` from `int_movie_comparison` where `is_analysed`. Split `genres_raw` on `,`, using `'Unknown'` when it is missing. Implement data-model.md `int_movie_genres.movie_genre_key` (PK), `int_movie_genres.imdb_id` (`relationships` → `int_movie_comparison`), `int_movie_genres.genre`, and `int_movie_genres.signed_gap` and `int_movie_genres.absolute_gap` (copied; T038 averages them). Add the model to `dbt/models/intermediate/schema.yml`, and add a unit test to `dbt/models/intermediate/unit_tests.yml` for the 3-genre and missing-genre cases.
- [X] T038 [US2] Create `dbt/models/marts/mart_genre_summary.sql` from `int_movie_genres`, with the shared group-summary columns in contracts/marts.md. PK is `genre`; `is_small_group = movie_count < var('small_group_below')`. Add the model to `dbt/models/marts/schema.yml`.
- [X] T039 [US2] Create `dbt/models/marts/mart_decade_summary.sql` from analysed `int_movie_comparison` rows, with the shared group-summary columns plus `decade_start`. PK is `decade`. Add the model to `dbt/models/marts/schema.yml`.
- [X] T040 [US2] Create the singular test `dbt/tests/assert_genre_counts_match_expansion.sql`: the sum of `mart_genre_summary.movie_count` = the row count of `int_movie_genres`, and the sum of `mart_decade_summary.movie_count` = the analysed count.

**Checkpoint**: The analyst can rank genres and decades by gap (SC-004).

---

## Phase 6: User Story 3 - Other divergence patterns (Priority: P3)

**Goal**: Gap summaries by IMDb rating, IMDb votes, TMDB votes and runtime bands, plus the
largest gaps in each direction.

**Independent Test**: `mart_dimension_summary` has 4 dimensions with ordered bands and small-group
flags. `mart_largest_gaps` has the top `largest_gaps_per_direction` movies per direction
(quickstart V5).

- [X] T041 [US3] Create `dbt/models/marts/mart_dimension_summary.sql` by unpivoting the band columns of analysed `int_movie_comparison` rows into `dimension` / `band` / `band_order`, with the shared group-summary columns. PK is `dimension_group_key` (`dimension || '|' || band`). Add the model to `dbt/models/marts/schema.yml`.
- [X] T042 [US3] Create `dbt/models/marts/mart_largest_gaps.sql`, with the columns in contracts/marts.md → `mart_largest_gaps`. Take the top `var('largest_gaps_per_direction')` by `signed_gap` (descending) for `imdb_higher` and by `signed_gap` (ascending) for `tmdb_higher`, with ties broken by `imdb_id` (ascending). PK is `gap_rank_key`. `imdb_id` gets `relationships` → `int_movie_comparison.imdb_id`. `imdb_rating` and `tmdb_rating` get `rating_between_1_and_10` (`allow_null: false`), and `imdb_rating`, `tmdb_rating` and `release_year` get `not_null` (constitution II). Add the model to `dbt/models/marts/schema.yml`.
- [X] T043 [US3] Add a dbt unit test in `dbt/models/marts/unit_tests.yml` for the tie order in `mart_largest_gaps`. Band-edge tests live with the band logic, in T027.

**Checkpoint**: Every mart in contracts/marts.md exists and `dbt build` passes.

---

## Phase 7: Delivery: CSV export and report (FR-027; separate and removable)

**Purpose**: Deliver the marts as CSV files and one HTML report. These are kept apart from the core
tables, so they can be changed or removed without touching Phases 1–6.

- [X] T044 [P] Write `tests/test_export_csv.py`, which must fail at first. Build a temporary DuckDB with tiny mart tables, run the export, and check:
  - one CSV per mart
  - the headers match contracts/marts.md
  - row counts and values equal the tables (SC-009)
- [X] T045 Implement `pipeline/export_csv.py` so that T044 passes: `COPY <mart> TO '<snapshot>/output/csv/<mart>.csv' (HEADER, DELIMITER ',')` for every `mart_*` table, following research R-12.
- [X] T046 [P] Write `tests/test_build_report.py`, which must fail at first. Build a temporary DuckDB with tiny mart tables, render the report, and check that it contains the snapshot date, the overall-summary figures and the small-group markers exactly as in the tables (SC-009).
- [X] T047 Implement `pipeline/build_report.py` so that T046 passes. It writes `<snapshot>/output/report.html` as one self-contained file with matplotlib PNGs embedded as base64. It contains:
  - a header with the snapshot date
  - the overall summary
  - a gap histogram
  - genre and decade bar charts with small groups marked
  - the dimension summaries
  - the largest-gaps tables
  - reconciliation and data quality

  Small groups are marked in every summary chart and table (genre, decade and dimension), and the snapshot date is in the header (FR-027). Lead with the average absolute gap; show the signed gap second, labelled in words (R-11). Follow research R-11. No network access.
- [X] T048 Wire `export-csv` and `report` into `pipeline/__main__.py`, and add them as steps 7–8 in `pipeline/rebuild.py` (exit 5 on failure). Extend `tests/test_rebuild.py` to cover exit 5, and to check that removing the two steps leaves steps 1–6 and 9 working.

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T049 [P] Update `README.md` with these sections:
  - what the project does
  - prerequisites (`uv`, `TMDB_API_TOKEN`)
  - the single rebuild command: `uv run python -m pipeline rebuild --fresh` rebuilds everything from scratch (constitution IV), while plain `rebuild` resumes an unfinished snapshot; and `--var`
  - where the outputs are (`data/current/output/`)
  - the settings table
  - running the tests (`MOVIE_DW_SNAPSHOT_DIR=data/current`)
  - data sources and attribution: the TMDB notice "This product uses the TMDB API but is not endorsed or certified by TMDB" with the TMDB logo/link, and the IMDb note "personal and non-commercial use" (constitution V)
- [X] T050 [P] Add `tests/test_dbt_docs.py`. It runs `uv run dbt parse --project-dir dbt --profiles-dir dbt` with `MOVIE_DW_SNAPSHOT_DIR` set in the subprocess environment (to `data/current` when it exists, otherwise to a pytest temporary folder), because `profiles.yml` and `sources.yml` read that variable with no default. It reads `dbt/target/manifest.json`, and fails when any model, or any column of a model (compared against the built table's columns when a warehouse exists), has an empty description (constitution I).
- [X] T051 Run the first rebuild with every step, delivery included (the Phase 2 checkpoint ran without delivery). Ask the user first if `data/current/` exists (C5), and the user's `TMDB_API_TOKEN` is needed. Then profile the TMDB side, which T023 could not cover, with DuckDB aggregate queries only, never full files (agent rule). Cover lookup statuses, TMDB vote counts near the exclusion and low-votes limits, the TMDB votes bands, and title and year mismatches. Add the results to `specs/001-imdb-tmdb-rating-gap/profiling.md`, and propose any changes to the TMDB thresholds or bands for the user to approve. Do not change the defaults without approval.
- [X] T052 Run `uv run python -m pipeline rebuild --fresh` (ask first, C5) and record how long it takes against the plan's under-15-minutes goal. Then run every check in quickstart.md (V1–V11) against `data/current/`. Run V8 against a copy of the snapshot (copy `data/current/` to a scratch folder and point `MOVIE_DW_SNAPSHOT_DIR` at it), so its `dbt build` never writes to `data/current/warehouse.duckdb`. Run V9 last and against a separate data root (`MOVIE_DW_DATA_DIR` set to a scratch folder), so the default 1,000-movie snapshot in `data/current/` is not replaced; ask the user first, because it makes about 10,000 TMDB requests. Record the results in `specs/001-imdb-tmdb-rating-gap/quickstart.md` under a dated "Validation run" note.

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (Phase 1)** → **Foundational (Phase 2)**, which blocks every story.
- **US1 (Phase 3)** and **US4 (Phase 4)**: both need only Phase 2, except T036 (US4), which also
  needs T030 (US1) because it reads `mart_movie_gap`. Otherwise run them in either order or in
  parallel. They share `dbt/models/marts/schema.yml`, so coordinate edits.
- **US2 (Phase 5)** and **US3 (Phase 6)**: need only Phase 2. They are independent of US1 and US4.
- **Delivery (Phase 7)**: needs the marts it exports. It is useful after US1 and fully complete
  after US3.
- **Polish (Phase 8)**: T049 and T050 can start any time after Phase 2. T051 and T052 need Phases
  1–7.

### Key task dependencies

- T009 ← T008; T012 ← T011; T014 ← T009, T012, T024; T029 ← T007, T009, T010, T014, T028
- T017–T018 ← T004, T005, T015; staging T019–T022 ← raw
- T023 (profiling checkpoint) ← T009, T010, T017–T020, T022; **every intermediate task (T024–T027) waits for T023 and the user's review**
- T024 ← T019, T020, T023; T026 ← T021–T024
- T025 ← T024; T027 ← T026; every mart ← T026 (T038 ← T037; T036 ← T030, T033)
- T045 ← T044; T047 ← T046; T048 ← T029, T045, T047

### Story completion order

```text
Setup → Foundational ─┬─► US1 (MVP) ─┐
                      ├─► US4 ───────┼─► Delivery ─► Polish
                      ├─► US2 ───────┤
                      └─► US3 ───────┘
```

## Parallel Opportunities

- Setup: T003, T004, T005 and T006 together, after T002.
- Foundational: T007, T008, T010, T011, T013, T015, T016 and T028 together, since they are
  different files. Then T009, T012 and T014 as their tests are in place.
- Stories: US1, US4, US2 and US3 can be built in parallel once Phase 2 is done. Within a story,
  the mart tasks share `schema.yml`, so they run one after another.
- Delivery: T044 and T046 (the two tests) together. Then T045 and T047, each once its test is in
  place.

## Parallel Example: Foundational

```bash
Task: "Write tests/test_tmdb_client.py (T011)"
Task: "Write tests/test_fetch_tmdb.py (T013)"
Task: "Write tests/test_snapshot.py (T008)"
Task: "Implement pipeline/fetch_imdb.py (T010)"
Task: "Create dbt/macros/clean_text.sql (T015)"
Task: "Create dbt/macros/test_rating_between_1_and_10.sql (T016)"
```

## Parallel Example: After Phase 2

```bash
Task: "US1: mart_movie_gap + mart_overall_summary (T030–T032)"
Task: "US2: int_movie_genres + genre/decade summaries (T037–T040)"
Task: "Delivery tests (T044, T046), then exporters (T045, T047)"
```

## Implementation Strategy

### MVP first

1. Phase 1 → Phase 2, stopping at the T023 profiling checkpoint for your review before any
   intermediate model is written. Phase 2 ends with pytest green and a first real rebuild (ask
   first, C5) whose `dbt build` passes through `int_movie_comparison`.
2. Phase 3 (US1) → **stop and validate** with quickstart V2 and V3.
3. Phase 4 (US4) right after, because the numbers can't be trusted until they reconcile
   (quickstart V1, V6).

### Incremental delivery

1. US1 + US4: the trusted overall answer.
2. US2: genre and decade insight.
3. US3: other patterns.
4. Phase 7: CSV files and the report for the analyst.
5. Phase 8: README, TMDB-side profiling and tuning (with approval), full quickstart run.

## Notes

- Commit only when the user asks (agent rule). A natural commit point is the end of each phase.
- A failing dbt test is fixed in the model logic, or brought to the user. It is never loosened or
  skipped (constitution II).
- If a TMDB rating below 1 trips the range test (plan R1), stop and ask the user.

## Phase 9: Convergence

- [X] T053 Add a `mart_data_quality` check that counts duplicate IMDb IDs removed by the first-in-file-order rule in `stg_imdb_movies` and `stg_imdb_ratings` (contracts/marts.md, `accepted_values`, docs and tests follow) per FR-024 (partial)
- [X] T054 Ask the user whether `mart_movie_gap` should carry `release_date_invalid_flag` and `title_special_chars_flag` (a mart column change: contracts/marts.md, CSV, report and tests follow), or whether FR-015's "all flags" should name only the analyst-facing flags; then do what they decide per FR-015 (partial)
- [X] T055 Update the Constitution Check header and gate result in `plan.md` from v2.0.0 to v2.1.0, re-checking each principle row against the amended Principle III per Constitution: Development Workflow (partial)
- [X] T056 Document the TMDB client's per-run counts (`rate_limited_429`, `rate_limit_wait_seconds`, `retried_errors`, logged and stored in the manifest's `runs` entries) in contracts/cli.md step 4 and research R-06, or remove them if the user prefers per contracts/cli.md / research R-06 (unrequested)

## Phase 10: Convergence

- [X] T057 In `pipeline/build_report.py`, replace the data-quality note "Counts are for in-scope movies only." and the "Movies" column heading so the report says `rating_without_title` and `duplicate_imdb_rows` count all IMDb titles (ratings and rows, not in-scope movies); extend `tests/test_build_report.py` to check the wording per FR-027 / contracts/marts.md mart_data_quality (contradicts)
- [X] T058 Add `duplicate_imdb_rows` to the `affected_count` description of `mart_data_quality` in `dbt/models/marts/schema.yml` per contracts/marts.md mart_data_quality (partial)
- [X] T059 Update the `mart_data_quality` row in data-model.md's mart table: sources `int_movie_comparison`, `stg_snapshot` and the IMDb staging models, and every check counts in-scope movies except `rating_without_title` and `duplicate_imdb_rows` per plan: data model (partial)

## Phase 11: Convergence

- [X] T060 In plan.md's Constitution Check row "I. Layers and naming", replace "`mart_data_quality` also reads `stg_snapshot`" with the current reads: the summary marts and `mart_reconciliation` read `stg_snapshot`, and `mart_data_quality` also reads `stg_imdb_movies`, `stg_imdb_ratings` and `stg_imdb_ratings_without_title` for the `duplicate_imdb_rows` and `rating_without_title` checks per plan: Constitution Check I (partial)

## Phase 12: Convergence

- [X] T061 Update the lineage diagram at the top of data-model.md: add `stg_imdb_ratings_without_title` (from `raw_imdb_title_ratings` and `stg_imdb_movies`), show that `stg_imdb_ratings` also reads `stg_imdb_movies`, and show that `mart_data_quality` reads `stg_imdb_movies`, `stg_imdb_ratings` and `stg_imdb_ratings_without_title` directly, alongside the existing lineage per plan: data model / Constitution Check I (partial)

## Phase 13: Convergence

- [X] T062 In data-model.md's marts table, add `stg_snapshot` to the Reads column of `mart_overall_summary`, `mart_genre_summary`, `mart_decade_summary`, `mart_dimension_summary` and `mart_reconciliation`, so the table matches the "The marts read" table under Lineage and the models' `ref()` calls per plan: data model (partial)
