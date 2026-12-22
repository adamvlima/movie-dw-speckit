-- Every in-scope movie that is not analysed, with exactly one reason (FR-021).
-- release_year may be NULL here: this mart lists excluded movies, including those excluded
-- for a missing year, and doesn't depend on the year (plan A1). Columns follow contracts/marts.md.

select
    imdb_id,
    title,
    release_year,
    scope_rank,
    imdb_votes,
    exclusion_reason,
    tmdb_id,
    tmdb_votes,
    snapshot_date
from {{ ref('int_movie_comparison') }}
where not is_analysed
