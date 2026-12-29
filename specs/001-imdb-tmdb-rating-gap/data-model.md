# Data Model: IMDb vs TMDB Rating Gap

Phase 1 output for [plan.md](./plan.md). The design is listed layer by layer. Every model has a
description, and every column has a description in `schema.yml` (constitution I). **PK** marks the
column tested `unique` + `not_null`.

## Lineage

```text
raw_imdb_title_basics  ──► stg_imdb_movies ──────────────────┐
                               │ semi / anti join on imdb_id │
                               ▼                             │
raw_imdb_title_ratings ──┬─► stg_imdb_ratings ───────────────┴─► int_movie_scope ─┐
                         └─► stg_imdb_ratings_without_title                       │
raw_tmdb_lookups       ────► stg_tmdb_movies ─────────────────────────────────────┼─► int_movie_comparison ─┬─► int_movie_genres
raw_snapshot_manifest  ────► stg_snapshot ────────────────────────────────────────┘                         │
                                                                                                            ▼
                                                                                              marts (reads below)
```

`stg_imdb_ratings` keeps the ratings whose ID is in `stg_imdb_movies`; its companion
`stg_imdb_ratings_without_title` keeps the rest (constitution III; reading another staging
model only for this split is allowed by constitution I). `stg_imdb_movies` and
`stg_tmdb_movies` also read `raw_snapshot_manifest`, for the snapshot date their year and
release-date checks use (the `snapshot_date()` macro). The marts read:

| Mart | Reads |
|---|---|
| `mart_movie_gap`, `mart_largest_gaps`, `mart_excluded_movies` | `int_movie_comparison` |
| `mart_overall_summary`, `mart_decade_summary`, `mart_dimension_summary` | `int_movie_comparison`, `stg_snapshot` |
| `mart_genre_summary` | `int_movie_genres`, `stg_snapshot` |
| `mart_reconciliation` | `int_movie_comparison`, `int_movie_scope`, `stg_snapshot` |
| `mart_data_quality` | `int_movie_comparison`, `stg_snapshot`, `stg_imdb_movies`, `stg_imdb_ratings`, `stg_imdb_ratings_without_title` |

## Raw (`raw_`): files as received, every column text, no filtering, no data tests

| Model | Grain | Source | Notes |
|---|---|---|---|
| `raw_imdb_title_basics` | one row per file line | `raw/imdb/title.basics.tsv.gz` | All 9 columns as received. |
| `raw_imdb_title_ratings` | one row per file line | `raw/imdb/title.ratings.tsv.gz` | `tconst`, `averageRating`, `numVotes`. |
| `raw_tmdb_lookups` | one row per lookup attempt (JSONL line) | `raw/tmdb/lookups.jsonl` | `imdb_id`, `attempt_id`, `fetched_at`, `status`, `http_status`, `error`, `find_response` (JSON), `details_responses` (JSON list). See [contracts/raw-sources.md](./contracts/raw-sources.md). |
| `raw_snapshot_manifest` | one row | `raw/manifest.json` | `snapshot_date`, IMDb download times, TMDB attempt and failure counts. |

Raw models are kept complete for later specs (FR-025). They are a copy of the source and carry
no data tests (constitution v2.0.0, Principle II): primary keys, relationships, ranges and
accepted values are tested from staging onward. Raw models and columns still get descriptions
(Principle I). Raw row counts are compared with the files during profiling (T023).

## Staging (`stg_`): cleaned, typed, one row per source ID

Rules applied in every staging model: `\N` and `''` → NULL, both sides trimmed, explicit types.

### `stg_imdb_movies`: one row per IMDb title (all types)

| Column | Type | Rule / test |
|---|---|---|
| `imdb_id` | text | **PK**. From `tconst`. |
| `title_type` | text | not_null |
| `primary_title` | text | **not_null** (constitution II) |
| `original_title` | text | **not_null** (constitution II) |
| `is_adult` | boolean | |
| `start_year` | integer | nullable in staging; NULL if invalid (<1870 or > the snapshot's year) |
| `start_year_invalid_flag` | boolean | true when the raw value existed but was invalid |
| `runtime_minutes` | integer | NULL if not a positive number |
| `genres_raw` | text | comma list; NULL if missing |

Text cleaning (constitution III, macro `clean_text`, every text column in staging): zero-width
characters are removed; each run of tabs, newlines, other control characters or non-breaking
spaces becomes one space; spaces are trimmed at both ends; `\N` and empty strings become NULL.
`stg_imdb_movies.title_special_chars_flag` (not_null) and
`stg_tmdb_movies.tmdb_title_special_chars_flag` are true when the raw title contained any of those
characters; ordinary spaces never set them. The title columns are tested with
`no_control_characters`. `int_movie_scope` carries the IMDb flag, and
`int_movie_comparison.title_special_chars_flag` (not_null) is true when either title had them;
`mart_data_quality` counts it as `title_special_characters`.

Duplicate rule: the IMDb files are unique on `tconst`. If a duplicate appears, the first row in
file order is kept, and the rule is written in the model's description. Each IMDb staging model
(`stg_imdb_movies`, `stg_imdb_ratings`, `stg_imdb_ratings_without_title`) has
`duplicate_rows_removed` (not_null, ≥ 0): the number of extra rows dropped for the ID.
`mart_data_quality` sums them as `duplicate_imdb_rows` (FR-024).

### `stg_imdb_ratings`: one row per rated IMDb title

| Column | Type | Rule / test |
|---|---|---|
| `imdb_id` | text | **PK**; `relationships` → `stg_imdb_movies.imdb_id` |
| `imdb_rating` | decimal(3,1) | range 1–10 |
| `imdb_votes` | integer | ≥ 0 (`non_negative`) |

Only ratings whose `imdb_id` is in `stg_imdb_movies` are kept; the others go to
`stg_imdb_ratings_without_title`. The singular test `assert_imdb_ratings_split_adds_up` checks
that raw distinct IDs = kept + without title, with no overlap.

### `stg_imdb_ratings_without_title`: one row per IMDb rating with no title

IMDb ratings whose ID is not in `title.basics` (a removed or merged title, or the two files
refreshed out of step). They cannot be in scope. Kept in raw, counted in `mart_data_quality` as
`rating_without_title`. Same columns, parsing and duplicate rule as `stg_imdb_ratings`.
Guard (constitution III, v2.1.0): the singular test `assert_ratings_without_title_within_limit`
fails the build when this model's row count divided by the raw distinct rating IDs is above
`max_ratings_without_title_share` (default 0.005). It runs in rebuild step 3.

| Column | Type | Rule / test |
|---|---|---|
| `imdb_id` | text | **PK** (unique, not_null); by definition not in `stg_imdb_movies` |
| `imdb_rating` | decimal(3,1) | range 1–10 |
| `imdb_votes` | integer | ≥ 0 (`non_negative`) |

### `stg_tmdb_movies`: one row per IMDb ID looked up

One staging model for the one raw TMDB table. Under the amended Principle II (plan C2), TMDB
columns, title included, are NULL when the lookup found nothing; `imdb_id` is never NULL.

| Column | Type | Rule / test |
|---|---|---|
| `imdb_id` | text | **PK**; `relationships` → `stg_imdb_movies.imdb_id` |
| `lookup_status` | text | accepted values: `found`, `not_found`, `failed` |
| `tmdb_result_count` | integer | number of `movie_results` returned |
| `tmdb_id` | integer | not_null where `lookup_status = 'found'` |
| `tmdb_title` | text | not_null where `lookup_status = 'found'`; NULL otherwise (amended Principle II) |
| `tmdb_release_date` | date | NULL if invalid or after the snapshot date (see `release_date_invalid_flag`) |
| `release_date_invalid_flag` | boolean | true when the raw date existed but was invalid or after the snapshot date |
| `tmdb_release_year` | integer | from the date |
| `tmdb_rating_raw` | decimal(18,9) | from the JSON text, with a wide scale so the cast never rounds (R-08); NULL when the rating is 0 and votes are 0 (constitution III); range 1–10 |
| `tmdb_votes` | integer | ≥ 0 (`non_negative`) |
| `fetched_at` | timestamp | |
| `error` | text | for `failed` only |

Duplicate rules: the latest attempt per `imdb_id` wins, ordered by `fetched_at` and then
`attempt_id`. When TMDB returns several movies for one IMDb ID, the TMDB columns come from the one
with the most votes, then the lowest `tmdb_id`; `tmdb_result_count > 1` is reported in
`mart_data_quality`.

Only the fields this feature uses are typed here. Everything else (credits, budget, revenue…)
stays in `raw_tmdb_lookups`.

### `stg_snapshot`: one row

`snapshot_date` (**PK**, date), `tmdb_attempted`, `tmdb_failed`, `tmdb_failure_share`.

## Intermediate (`int_`)

### `int_movie_scope`: one row per in-scope movie (FR-001 to FR-004)

Scope = `title_type = 'movie'`, joined to ratings with `imdb_votes ≥ var('min_imdb_votes')`. Movies
are ranked by `imdb_votes` (descending), with ties broken by `imdb_id` (ascending) only. The top
`var('scope_limit')` are kept.

| Column | Notes |
|---|---|
| `imdb_id` | **PK**; `relationships` → `stg_imdb_movies` |
| `scope_rank` | 1..N, unique |
| `primary_title`, `original_title`, `start_year`, `start_year_invalid_flag`, `runtime_minutes`, `genres_raw`, `imdb_votes` | from IMDb; `original_title` is used by `int_movie_comparison.title_mismatch_flag` |
| `imdb_rating` | from IMDb; range 1–10 (`rating_between_1_and_10`, constitution II) |

### `int_movie_comparison`: one row per in-scope movie, with the outcome

| Column | Notes |
|---|---|
| `imdb_id` | **PK**; `relationships` → `int_movie_scope` |
| `scope_rank` | from `int_movie_scope`; not_null. Read by `mart_excluded_movies.scope_rank` |
| `tmdb_id` | nullable; `relationships` → `stg_tmdb_movies.tmdb_id` |
| `title`, `release_year` | IMDb values (IMDb wins) |
| `decade` | `'1990s'` etc.; NULL only for excluded movies; not_null for analysed movies |
| `tmdb_title`, `tmdb_release_year` | kept for audit |
| `title_mismatch_flag` | not_null. True only when `tmdb_title` is not NULL and matches neither the IMDb primary nor original title (after trim + lower-case); false otherwise, including when there is no TMDB title |
| `year_mismatch_flag` | not_null. True only when both years are not NULL and differ; false otherwise (a NULL TMDB year is already counted in `invalid_tmdb_release_date`) |
| `genres_raw` | from `int_movie_scope`; NULL if missing. Read by `mart_movie_gap.genres` and `int_movie_genres.genre` |
| `runtime_minutes` | from `int_movie_scope`; nullable; source of `runtime_band` |
| `imdb_rating`, `imdb_votes` | `imdb_rating` range 1–10 |
| `tmdb_rating` | decimal(3,1) = `ROUND(tmdb_rating_raw, 1)` (FR-011); range 1–10 |
| `tmdb_votes` | |
| `low_tmdb_votes_flag` | `tmdb_votes < var('tmdb_low_votes_below')` (default 100) |
| `missing_genre_flag`, `missing_year_flag` | `missing_year_flag` is true when `release_year` is NULL, whether it was missing or made NULL as invalid; it leads to the `missing_release_year` exclusion |
| `start_year_invalid_flag` | from `int_movie_scope`; the subset of `missing_year_flag` where a raw year existed but was invalid |
| `tmdb_result_count`, `release_date_invalid_flag` | from `stg_tmdb_movies`; NULL when there was no lookup record |
| `exclusion_reason` | NULL if analysed, else the first match in this order: `no_imdb_rating` → `missing_release_year` → `tmdb_lookup_failed` → `no_tmdb_match` → `no_tmdb_rating` → `too_few_tmdb_votes` (votes missing, or < `var('tmdb_exclude_below_votes')`, default 1). With the default of 1, a movie with 0 votes has a rating of 0, which staging turns into NULL, so it is excluded as `no_tmdb_rating` first; `too_few_tmdb_votes` only occurs when the minimum is above 1, or when TMDB gives a rating with no vote count (at any minimum, 0 included). Accepted values tested. |
| `is_analysed` | `exclusion_reason IS NULL` |
| `signed_gap` | decimal(3,1) = `imdb_rating − tmdb_rating`; analysed only |
| `absolute_gap` | `ABS(signed_gap)` |
| `imdb_rating_band`, `imdb_votes_band`, `tmdb_votes_band`, `runtime_band` | from band vars (R-10) |
| `snapshot_date` | from `stg_snapshot`; not_null; `relationships` → `stg_snapshot.snapshot_date` |

### `int_movie_genres`: one row per analysed movie and genre (FR-017)

| Column | Notes |
|---|---|
| `movie_genre_key` | **PK** = `imdb_id \|\| '\|' \|\| genre` |
| `imdb_id` | `relationships` → `int_movie_comparison` |
| `genre` | from splitting `genres_raw` on `,`; `'Unknown'` when the genre is missing |
| `signed_gap`, `absolute_gap` | copied |

## Marts (`mart_`): exactly what the analyst receives

Every mart carries `snapshot_date` (not_null; `relationships` → `stg_snapshot.snapshot_date`,
constitution II). Columns are listed in
[contracts/marts.md](./contracts/marts.md).

| Mart | Grain / PK | Reads | Covers |
|---|---|---|---|
| `mart_movie_gap` | `imdb_id` | `int_movie_comparison` (analysed only) | FR-015. Ratings, `release_year` and `decade` not_null. `tmdb_id` `relationships` → `int_movie_comparison.tmdb_id`. |
| `mart_overall_summary` | `snapshot_date` (one row) | `int_movie_comparison`, `stg_snapshot` | FR-016 |
| `mart_genre_summary` | `genre` | `int_movie_genres`, `stg_snapshot` | FR-017, FR-020, FR-014 |
| `mart_decade_summary` | `decade` | `int_movie_comparison`, `stg_snapshot` | FR-018, FR-020, FR-014 |
| `mart_dimension_summary` | `dimension_group_key` = `dimension \|\| '\|' \|\| band` | `int_movie_comparison`, `stg_snapshot` | FR-019, FR-020 |
| `mart_largest_gaps` | `gap_rank_key` = `direction \|\| '\|' \|\| rank` | `int_movie_comparison` | FR-019 (top 20 per direction, a var) |
| `mart_excluded_movies` | `imdb_id` | `int_movie_comparison` (excluded only) | FR-021. `release_year` may be NULL: this mart lists excluded movies and doesn't depend on the year (plan A1). `tmdb_id` (nullable) `relationships` → `int_movie_comparison.tmdb_id`. |
| `mart_reconciliation` | `snapshot_date` (one row) | `int_movie_scope`, `int_movie_comparison`, `stg_snapshot` | FR-022 |
| `mart_data_quality` | `check_name` | `int_movie_comparison`, `stg_snapshot`, `stg_imdb_movies`, `stg_imdb_ratings`, `stg_imdb_ratings_without_title` | FR-023, FR-024. Every check counts in-scope movies except `rating_without_title` (IMDb ratings with no title) and `duplicate_imdb_rows` (duplicate IMDb rows removed), which count across all IMDb titles. |

Summary groups have `is_small_group = movie_count < var('small_group_below')` (default 30).

## Lifecycle of a snapshot

```text
(none) ──rebuild──► next/ [fetching] ──fetch ok──► next/ [building] ──dbt build + export + report ok──► current/
                       │                               │
                       └──>5% failed / error───────────┴──► next/ kept (resumable); current/ untouched
```
