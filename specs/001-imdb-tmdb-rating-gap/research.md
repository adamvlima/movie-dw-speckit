# Research: IMDb vs TMDB Rating Gap

Phase 0 output for [plan.md](./plan.md). Each entry gives the decision, the reasons for it, and the
alternatives that were considered. No NEEDS CLARIFICATION items remain.

## R-01 IMDb source files

- **Decision**: Use `title.basics.tsv.gz` (type, titles, year, runtime, genres) and
  `title.ratings.tsv.gz` (average rating, votes) from the IMDb non-commercial datasets
  (`https://datasets.imdbws.com/`). Download them unchanged to `data/next/raw/imdb/`.
- **Rationale**: Together they have every field this feature needs. Keeping the original files
  meets FR-025. Later specs that need directors and actors can add `title.crew` and
  `title.principals` with one new download each.
- **Alternatives**: Download every IMDb file now. Rejected: they are several GB that this feature
  doesn't use. FR-025 covers the files this feature uses.
- **Notes**:
  - The files are tab-separated, use `\N` for NULL, and have no quoting. Read them with
    `quote=''` and every column as text.
  - "Feature film" means `titleType = 'movie'`, which leaves out `tvMovie`, `video`, `short`,
    `tvSeries` and the other types.

## R-02 How raw data gets into DuckDB

- **Decision**: The `raw_` models are dbt models that read the files directly with DuckDB
  (`read_csv` for the TSVs, `read_json` for the TMDB JSON Lines). The files are declared as dbt
  sources with an external location. Every column is read as text, and nothing is renamed or
  filtered.
- **Rationale**: dbt owns every model, as you asked. The Python scripts only download and fetch, so
  they stay standalone. There is no separate loading step to keep in sync.
- **Alternatives**: Have Python load the files into DuckDB tables, with dbt sources over them.
  Rejected: it adds a step and a second place where the schema lives.

## R-03 TMDB lookup strategy

- **Decision**: Use two calls per in-scope movie:
  1. `GET /3/find/{imdb_id}?external_source=imdb_id`, which gives the TMDB ID(s) in
     `movie_results`.
  2. `GET /3/movie/{tmdb_id}?append_to_response=credits,external_ids` for the chosen ID.

  Store the full JSON of both responses in one JSON Lines record per IMDb ID.
- **Rationale**:
  - The find call is the matching method TMDB documents for IMDb IDs, which keeps matching on
    IMDb ID only (constitution III).
  - The details response has `vote_average`, `vote_count`, `runtime`, `budget`, `revenue` and
    `original_language`. With `credits` it also has the cast and crew. Keeping all of it meets
    FR-025, so the later director, actor, budget and revenue specs need no re-fetch.
- **Alternatives**:
  - Find call only. Rejected: it has no budget, revenue or credits, so later specs would have to
    fetch again.
  - Matching by title search. Ruled out by the constitution.
- **Edge cases**:
  - `movie_results` is empty (even if `tv_results` has a hit): status `not_found`, which leads to
    reason "no TMDB match".
  - Several `movie_results`: fetch details for each, and let `stg_tmdb_movies` keep one by a
    documented rule (most votes, then lowest `tmdb_id`). The count is reported.

## R-04 TMDB authentication and secrets

- **Decision**: Use a TMDB "API Read Access Token" (bearer token) from the environment variable
  `TMDB_API_TOKEN`. If it is missing, the run stops before any download.
- **Rationale**: A bearer header keeps the key out of URLs and logs. The constitution requires the
  key to come from an environment variable.
- **Alternatives**: The v3 `api_key` query parameter. Rejected: the key would show up in URLs and
  in any logged request.

## R-05 Rate limits, retries and the failure limit

- **Decision**:
  - **HTTP 429**: wait for `Retry-After` (or 2 s, doubling up to 60 s; a `Retry-After` wait does not advance the doubling), then retry with no limit
    on the count. These are *not* counted as failures, as you asked.
  - **HTTP 5xx, timeouts and connection errors**: retry up to 3 times with exponential backoff and
    jitter. If it still fails, record status `failed`.
  - **HTTP 404 on the details call**: status `not_found`.
  - **HTTP 401**: stop the whole run at once, because the token is invalid.
  - **Client limit**: about 20 requests per second, well under TMDB's published limit.
  - **Counts per run** (added 2026-12-27 at the user's request): the client counts HTTP 429
    responses (`rate_limited_429`), the seconds spent waiting on them (`rate_limit_wait_seconds`)
    and retried errors (`retried_errors`). Each fetch run logs them and stores them in its entry
    in `raw/manifest.json` → `runs`.
  - **Failure limit**: once every in-scope ID has been attempted, if
    `failed / scope_size > tmdb_failure_limit` (default 0.05), the run exits with an error. The
    `next/` folder is kept for resuming, and `current/` is not touched.
- **Rationale**: This matches FR-026 and your reliability notes. Counting failures only after
  every ID has been tried gives the true share.
- **Alternatives**: Stop at the first 5% of attempts. Rejected: early failures would stop runs
  that could still finish under the limit.

## R-06 Resuming and swapping in the snapshot

- **Decision**:
  - Each run builds into `data/next/`.
  - TMDB results are appended to `data/next/raw/tmdb/lookups.jsonl` as each lookup finishes.
  - On a re-run, IDs that already have status `found` or `not_found` are skipped, and only
    `failed` and missing IDs are retried.
  - When every step has passed (fetch → `dbt build` → CSV export → report), `data/current` is
    renamed to `data/previous`, `data/next` to `data/current`, and then `data/previous` is
    deleted.
  - `rebuild --fresh` throws away an unfinished `next/`.
- **Rationale**: This meets "only failed lookups are retried" and "the previous snapshot stays
  untouched until success". Renames within one disk are atomic. Each snapshot keeps one consistent
  set of raw files, database and outputs.
- **Alternatives**: One database file updated in place. Rejected: a failed run would leave a
  half-updated warehouse.
- **Snapshot date**: the date the IMDb files were downloaded for this `next/`, recorded in
  `data/next/raw/manifest.json`. A resumed run keeps the original date. Each TMDB record also keeps
  its own `fetched_at`.

## R-07 Where the scope is computed

- **Decision**: Scope is the dbt model `int_movie_scope`, which uses the vars `min_imdb_votes`,
  `scope_limit` and the movie type. The pipeline runs `dbt build --select +int_movie_scope
  +stg_imdb_ratings_without_title` first (the second part adds the ratings guard, 2026-12-27),
  reads the scope IDs from DuckDB, fetches TMDB for those IDs, then runs the full `dbt build`.
- **Rationale**: The scope is defined once and reused by later specs (FR-004). Python never copies
  the logic.
- **Alternatives**: Compute the scope in Python before fetching. Rejected: the rule would then live
  in two places.

## R-08 Exact rounding

- **Decision**:
  - IMDb `averageRating` text → `DECIMAL(3,1)`.
  - TMDB `vote_average` is pulled out of the JSON *as text* and cast to `DECIMAL(18,9)`, then
    `ROUND(…, 1)` → `DECIMAL(3,1)`. DuckDB rounds decimals half away from zero, which matches
    FR-011.
  - The wide scale means the cast itself never rounds TMDB's values (3 decimals or fewer), so
    there is only one rounding step. A narrow type such as `DECIMAL(6,3)` would round a longer
    value twice (7.2496 → 7.250 → 7.3 instead of 7.2).
  - The gap is `DECIMAL(3,1)` minus `DECIMAL(3,1)`, so it is exact.
- **Rationale**: Reading the JSON number as a float and then rounding would turn e.g. 7.25 into
  7.2 (the float is 7.2499…). Reading it as text avoids that.
- **Alternatives**: Floats with `round()`. Rejected: values on the .x5 boundary round the wrong
  way.
- **Test**: dbt unit tests with boundary values (7.25 → 7.3, 7.249 → 7.2, 7.2496 → 7.2, 6.95 → 7.0).

## R-09 Settings in one place

- **Decision**: Every setting is a dbt var in `dbt/dbt_project.yml`:
  - `scope_limit`, `min_imdb_votes`
  - `tmdb_exclude_below_votes`, `tmdb_low_votes_below`
  - `small_group_below`, `tmdb_failure_limit`
  - band edges

  `pipeline/settings.py` reads the same file with `pyyaml`. A command-line `--var` override passes
  through to dbt.
- **Rationale**: SC-006 asks for "one setting only". dbt and Python must never disagree.
- **Alternatives**: A separate `pipeline.toml`. Rejected: there would then be two sources of
  settings.

## R-10 Bands for other dimensions (initial values, tune after profiling)

- **Decision**: These starting bands are set as vars:
  - IMDb rating: `<6.0`, `6.0–6.9`, `7.0–7.9`, `8.0+`
  - IMDb votes: `<100k`, `100k–249k`, `250k–499k`, `500k–999k`, `1M+`
  - TMDB votes: `<1k`, `1k–4.9k`, `5k–9.9k`, `10k+`
  - Runtime: `<90`, `90–119`, `120–149`, `150+` minutes, plus `Unknown`
- **Rationale**: The spec puts off the band choice until profiling. Having vars means the bands can
  change without changing models.
- **Update after profiling (T023, user 2026-12-22)**: the starting IMDb bands didn't fit the top
  1,000 (every movie has over 261k votes; `<6.0` held 25 movies). Now:
  - IMDb rating: `<6.5`, `6.5–6.9`, `7.0–7.4`, `7.5–7.9`, `8.0+`
  - IMDb votes: `<350k`, `350k–499k`, `500k–749k`, `750k–999k`, `1M+`
  - Runtime unchanged; TMDB votes reviewed in T051. See [profiling.md](./profiling.md).
- **Update after TMDB profiling (T051, user 2026-12-27)**: `<1k` always held one movie (median
  TMDB votes 8,669). TMDB votes bands are now `<5k`, `5k–9.9k`, `10k–19.9k`, `20k+`
  (141 / 458 / 319 / 82 movies at scope 1,000).

## R-11 Report generation

- **Decision**: `build_report.py` reads the marts and writes one standalone `report.html`, with
  charts made by matplotlib and embedded as PNGs. The charts are a gap histogram, genre gaps,
  decade gaps and dimension gaps. Small groups are marked, and the snapshot date is in the header.
- **Presentation**: the average absolute gap is the headline measure and comes first. The signed gap
  comes second and is always labelled in words ("positive = IMDb higher", e.g. "IMDb higher by +0.10
  on average"). Group charts use the absolute gap as bar length, colored by the direction of the
  average signed gap. Mart columns are unchanged.
- **Rationale**: It works offline, with no CDN or cloud (constitution IV). It is one file the
  analyst can open or email.
- **Alternatives**:
  - Plotly or Vega via CDN. Rejected: it needs a network connection.
  - A notebook. Rejected: the analyst would need Python.

## R-12 CSV export

- **Decision**: `export_csv.py` runs `COPY mart_x TO 'output/csv/mart_x.csv' (HEADER)` for each mart,
  using the DuckDB package that comes with dbt-duckdb. The files are UTF-8, comma-separated, and
  decimals use `.`.
- **Rationale**: It is a separate step from `dbt build`, so it can be changed or removed
  independently, as you asked.
- **Alternatives**: dbt-duckdb external materializations. Rejected: that ties the export to the
  models.

## R-13 Testing approach

- **Decision**:
  - **dbt generic tests**: `unique`, `not_null`, `relationships`, `accepted_values` (exclusion
    reasons, statuses), and a custom `rating_between_1_and_10` macro test.
  - **Singular tests**:
    - analysed + excluded = scope
    - per-reason counts sum to the excluded total
    - the movie counts in the genre summary match the genre expansion
  - **dbt unit tests**: rounding, gap sign, exclusion priority order (including
    `missing_release_year`), decade labels.
  - **pytest**: the TMDB client, with the HTTP layer mocked, covering 429, 5xx, 401, 404 and the
    failure limit. Also resuming, and swapping the snapshot in a temporary folder.
- **Rationale**: Together these cover SC-001, SC-002, SC-005 and SC-007, and the reliability rules.
  None of them needs a dbt package.

## R-14 Tool versions

- **Decision**: Python 3.12. Use the latest stable `dbt-core` and `dbt-duckdb` 1.x when they are
  added (dbt unit tests need 1.8 or later), plus `matplotlib` and `pytest`. Exact versions are
  locked in `uv.lock`.
- **Rationale**: The constitution requires versions pinned with uv. The machine's system Python
  (3.9) is not used.
