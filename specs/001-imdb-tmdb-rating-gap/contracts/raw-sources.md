# Contract: Raw source files (per snapshot folder)

These are the files the Python scripts produce and the `raw_` models read. They are gitignored and
never edited after they are written.

```text
data/<next|current>/raw/
├── manifest.json
├── imdb/
│   ├── title.basics.tsv.gz      # unchanged IMDb file
│   └── title.ratings.tsv.gz     # unchanged IMDb file
└── tmdb/
    └── lookups.jsonl            # one JSON object per lookup attempt, append-only
```

## IMDb files

Unchanged from `https://datasets.imdbws.com/`. Tab-separated, with a header row, `\N` for NULL, and
no quoting.

- `title.basics`: `tconst, titleType, primaryTitle, originalTitle, isAdult, startYear, endYear,
  runtimeMinutes, genres`
- `title.ratings`: `tconst, averageRating, numVotes`

## `tmdb/lookups.jsonl`

There is one line per attempt. Retries after a failure add a new line; staging keeps the latest
attempt for each `imdb_id`.

```json
{
  "attempt_id": "tt0111161-2026-12-21T10:15:02.123Z",
  "imdb_id": "tt0111161",
  "fetched_at": "2026-12-21T10:15:02.123Z",
  "status": "found | not_found | failed",
  "http_status": 200,
  "error": null,
  "find_response": { "...": "full JSON of GET /3/find/{imdb_id}?external_source=imdb_id" },
  "details_responses": [
    { "...": "full JSON of GET /3/movie/{tmdb_id}?append_to_response=credits,external_ids" }
  ]
}
```

Rules:

- `found`: `find_response.movie_results` is not empty, and the details call succeeded for every
  result.
- `not_found`: `movie_results` is empty, or details returned 404. `details_responses` is `[]`.
- `failed`: still failing after retries (5xx, timeout, connection). `error` holds the last error.
  Rate-limit (429) waits never create a `failed` line.
- Numbers are written exactly as TMDB sent them. Staging reads `vote_average` as text before
  casting it to a decimal (research R-08).

## `manifest.json`

The manifest is written with every key as soon as a snapshot starts. Counts start at 0 and
`tmdb_failure_share` at 0.0, so `stg_snapshot` can be built before any TMDB lookup.

```json
{
  "snapshot_date": "2026-12-21",
  "imdb_downloaded_at": { "title.basics": "2026-12-21T10:01:10Z", "title.ratings": "2026-12-21T10:01:40Z" },
  "scope_size": 1000,
  "tmdb_attempted": 1000,
  "tmdb_failed": 3,
  "tmdb_failure_share": 0.003,
  "runs": [ { "started_at": "…", "ended_at": "…", "result": "fetch_ok | failure_limit | error" } ]
}
```
