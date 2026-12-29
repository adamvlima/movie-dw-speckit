# Contract: Analyst outputs (marts = tables = CSV files)

Each mart is a table in `warehouse.duckdb`. It is also exported unchanged as
`output/csv/<mart>.csv`, and summarised in `output/report.html`. All three forms come from the same
snapshot (SC-009). Every mart has `snapshot_date`. Gaps are `IMDb − TMDB`, with one decimal place:
a positive gap means IMDb rates the movie higher.

## `mart_movie_gap`: one row per analysed movie (FR-015)

| Column | Type | Null? | Meaning |
|---|---|---|---|
| `imdb_id` | text | no | PK |
| `tmdb_id` | integer | no | |
| `title` | text | no | IMDb title |
| `release_year` | integer | no | IMDb year (movies without one are excluded) |
| `decade` | text | no | `1990s` … |
| `genres` | text | no | comma list or `Unknown` |
| `runtime_minutes` | integer | yes | |
| `imdb_rating` | decimal(3,1) | no | 1–10 |
| `imdb_votes` | integer | no | |
| `tmdb_rating` | decimal(3,1) | no | rounded to 1 decimal place; 1–10 |
| `tmdb_votes` | integer | no | |
| `signed_gap` | decimal(3,1) | no | |
| `absolute_gap` | decimal(3,1) | no | |
| `higher_on` | text | no | `IMDb`, `TMDB`, `Equal` |
| `low_tmdb_votes_flag` | boolean | no | |
| `title_mismatch_flag`, `year_mismatch_flag` | boolean | no | IMDb value used |
| `missing_genre_flag` | boolean | no | |
| `release_date_invalid_flag` | boolean | no | TMDB date invalid or after the snapshot date, so no year mismatch was checked |
| `title_special_chars_flag` | boolean | no | a title had special characters that staging replaced or removed |
| `snapshot_date` | date | no | |

## `mart_overall_summary`: one row (FR-016)

`snapshot_date` (PK), `movie_count`, `avg_signed_gap`, `median_signed_gap`, `avg_absolute_gap`,
`stddev_signed_gap`, `min_signed_gap`, `max_signed_gap`, `rating_correlation`,
`share_imdb_higher`, `share_tmdb_higher`, `share_equal`, `share_within_0_5`, `share_within_1_0`,
`low_tmdb_votes_count`.

## Group summaries (FR-017 to FR-020, FR-014)

All three have: `movie_count`, `avg_signed_gap`, `median_signed_gap`, `avg_absolute_gap`,
`share_imdb_higher`, `share_tmdb_higher`, `is_small_group`, `snapshot_date`.

| Mart | Key columns |
|---|---|
| `mart_genre_summary` | `genre` (PK). A movie counts once in each of its genres. |
| `mart_decade_summary` | `decade` (PK), `decade_start` (for sorting) |
| `mart_dimension_summary` | `dimension_group_key` (PK), `dimension` (`imdb_rating_band`, `imdb_votes_band`, `tmdb_votes_band`, `runtime_band`), `band`, `band_order` |

## `mart_largest_gaps` (FR-019)

`gap_rank_key` (PK), `direction` (`imdb_higher`, `tmdb_higher`), `rank`, `imdb_id`, `title`,
`release_year`, `imdb_rating`, `tmdb_rating`, `signed_gap`, `low_tmdb_votes_flag`, `snapshot_date`.
Ties are ranked by `imdb_id` (ascending).

## `mart_excluded_movies` (FR-021)

`imdb_id` (PK), `title`, `release_year` (nullable: this mart doesn't depend on the year, plan A1), `scope_rank`, `imdb_votes`, `exclusion_reason`
(`no_imdb_rating`, `missing_release_year`, `tmdb_lookup_failed`, `no_tmdb_match`, `no_tmdb_rating`, `too_few_tmdb_votes`),
`tmdb_id` (nullable), `tmdb_votes` (nullable), `snapshot_date`.

## `mart_reconciliation`: one row (FR-022, SC-001, SC-002)

`snapshot_date` (PK), `scope_size`, `analysed_count`, and `excluded_count`. Then one count column
per exclusion reason: `excluded_no_imdb_rating`, `excluded_missing_release_year`, `excluded_tmdb_lookup_failed`,
`excluded_no_tmdb_match`, `excluded_no_tmdb_rating`, `excluded_too_few_tmdb_votes`. Finally
`reconciles` (boolean, tested `= true`).

## `mart_data_quality` (FR-023, FR-024)

`check_name` (PK), `affected_count`, `handling`, `snapshot_date`. Every check counts in-scope
movies only (not all IMDb titles), except `rating_without_title`, which counts IMDb ratings whose
ID is not in `title.basics` (dropped in staging; such titles cannot be in scope), and
`duplicate_imdb_rows`, which counts duplicate rows in the IMDb files (all titles). `missing_year` includes years made NULL as invalid;
`invalid_imdb_year` is the subset of those. The checks are:

- `missing_genre`
- `shared_tmdb_id` (analysed movies whose TMDB ID is also used by another in-scope IMDb ID; kept and reported)
- `missing_year`
- `invalid_imdb_year`
- `title_mismatch`
- `year_mismatch`
- `low_tmdb_votes`
- `multiple_tmdb_results`
- `tmdb_lookup_failed`
- `invalid_tmdb_release_date`
- `title_special_characters` (in-scope movies whose IMDb or TMDB title had tabs, newlines, other control characters, zero-width characters or non-breaking spaces, which staging replaced or removed; ordinary spaces are not counted)
- `duplicate_imdb_rows` (rows in title.basics or title.ratings whose ID already appeared earlier in the same file; first row in file order kept, the rest removed in staging; all IMDb titles, not only in-scope; FR-024)
- `rating_without_title` (IMDb ratings with no title; all IMDb titles, not only in-scope)
