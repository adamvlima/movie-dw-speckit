# movie-dw-speckit

A local data warehouse that answers one question: **do IMDb voters and TMDB voters agree on how
good a movie is, and if not, how big is the gap?**

It takes the 1,000 most-voted IMDb feature films (with at least 1,000 IMDb votes), finds each one
on TMDB, and compares the two ratings. The headline measure is the **absolute gap** (how far apart
the two ratings are). The **signed gap** = IMDb rating − TMDB rating shows the direction:
positive = IMDb higher, negative = TMDB higher. Results are broken down by genre, decade, IMDb
rating, IMDb votes, TMDB votes and runtime. Every in-scope movie that cannot be compared is listed
with its reason, and the counts reconcile.

Everything runs on your machine: Python, dbt and DuckDB, with no cloud services.
The specification is in [specs/001-imdb-tmdb-rating-gap/](specs/001-imdb-tmdb-rating-gap/).

## Prerequisites

- [uv](https://docs.astral.sh/uv/). It installs Python 3.12 and the dependencies (dbt-core,
  dbt-duckdb, matplotlib, pytest) from `uv.lock` on first use.
- A TMDB API read access token (free; create one in your TMDB account under Settings → API). Put
  it in your shell profile, never in this repository:

  ```sh
  # ~/.zshrc
  export TMDB_API_TOKEN="<your read access token>"
  ```

## Rebuild

One command fetches the data, builds and tests every model, writes the outputs and swaps the new
snapshot in:

```sh
uv run python -m pipeline rebuild --fresh   # rebuild everything from scratch
uv run python -m pipeline rebuild           # resume an unfinished snapshot (data/next/)
```

A full rebuild takes about 8–10 minutes, mostly downloading IMDb files and making about 2,000
TMDB requests. If a run fails, the live snapshot in `data/current/` is untouched; run `rebuild`
again to resume where it stopped.

Override any setting for one run with `--var` (repeatable):

```sh
uv run python -m pipeline rebuild --var scope_limit=5000 --var small_group_below=50
```

Other commands:

| Command | What it does |
|---|---|
| `uv run python -m pipeline status` | Current snapshot date, and any unfinished `data/next/` with its lookup progress |
| `uv run python -m pipeline export-csv [--snapshot next\|current]` | Rewrite the CSV files (default: current) |
| `uv run python -m pipeline report [--snapshot next\|current]` | Rewrite the HTML report (default: current) |

Exit codes: 0 success, 1 unexpected error, 2 configuration error (missing token, bad `--var`),
3 too many TMDB lookups failed, 4 a dbt model or test failed, 5 CSV export or report failed,
6 TMDB rejected the token. See [contracts/cli.md](specs/001-imdb-tmdb-rating-gap/contracts/cli.md).

## Outputs

Everything for the live snapshot is in `data/current/`:

| Where | What |
|---|---|
| `data/current/output/report.html` | One self-contained report with summaries and charts; opens offline in any browser |
| `data/current/output/csv/*.csv` | One CSV per results table (UTF-8, comma-separated, `.` decimals) |
| `data/current/warehouse.duckdb` | The DuckDB database; the `mart_*` tables are the results |
| `data/current/raw/` | The source files of this snapshot, and `manifest.json` with its date |

The results tables are described in
[contracts/marts.md](specs/001-imdb-tmdb-rating-gap/contracts/marts.md). All three forms come from
the same snapshot and show the same numbers. `data/` is not committed.

## Settings

Defaults live as dbt vars in [dbt/dbt_project.yml](dbt/dbt_project.yml); `--var` overrides them
for one run.

| Setting | Default | Meaning |
|---|---|---|
| `scope_limit` | 1000 | Number of most-voted IMDb movies in scope |
| `min_imdb_votes` | 1000 | Minimum IMDb votes to be eligible |
| `tmdb_exclude_below_votes` | 1 | Movies with fewer TMDB votes are excluded (`too_few_tmdb_votes`) |
| `tmdb_low_votes_below` | 100 | Movies with fewer TMDB votes are kept but flagged as low-votes |
| `small_group_below` | 30 | Groups with fewer movies are marked as small (noisy averages) |
| `tmdb_failure_limit` | 0.05 | The rebuild stops if more than this share of TMDB lookups fail |
| `max_ratings_without_title_share` | 0.005 | The rebuild stops (exit 4, before any TMDB request) if more than this share of IMDb ratings have no title in `title.basics` |
| `largest_gaps_per_direction` | 20 | Movies listed in each direction of the largest gaps |
| `rating_bands` | <6.5, 6.5-6.9, 7.0-7.4, 7.5-7.9, 8.0+ | IMDb rating bands |
| `imdb_votes_bands` | <350k, 350k-499k, 500k-749k, 750k-999k, 1M+ | IMDb votes bands |
| `tmdb_votes_bands` | <5k, 5k-9.9k, 10k-19.9k, 20k+ | TMDB votes bands |
| `runtime_bands` | <90, 90-119, 120-149, 150+ | Runtime bands, in minutes |

## Tests

```sh
uv run pytest                                              # Python tests (no network)
MOVIE_DW_SNAPSHOT_DIR=data/current uv run dbt test \
  --project-dir dbt --profiles-dir dbt                     # dbt data tests on the live snapshot
MOVIE_DW_SNAPSHOT_DIR=data/current uv run dbt test \
  --project-dir dbt --profiles-dir dbt --select test_type:unit   # dbt unit tests
```

dbt reads `MOVIE_DW_SNAPSHOT_DIR` to find the snapshot (`profiles.yml` and `sources.yml` have no
default). The rebuild sets it for you. `dbt test` only reads the warehouse; `dbt build` or `dbt run`
rewrite it, so point those at a copy rather than `data/current`.

## Data sources and attribution

- **IMDb**: [IMDb non-commercial datasets](https://developer.imdb.com/non-commercial-datasets/)
  (`title.basics`, `title.ratings`). Information courtesy of IMDb (https://www.imdb.com). Used with
  permission, for personal and non-commercial use only.
- **TMDB**: ratings, vote counts and titles from [The Movie Database (TMDB)](https://www.themoviedb.org/).
  This product uses the TMDB API but is not endorsed or certified by TMDB.
