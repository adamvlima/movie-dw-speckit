-- One row per analysed movie (FR-015): both ratings, both gaps, flags and the snapshot date.
-- Excluded movies are in mart_excluded_movies. Columns follow contracts/marts.md.

select
    imdb_id,
    tmdb_id,
    title,
    release_year,
    decade,
    coalesce(genres_raw, 'Unknown') as genres,
    runtime_minutes,
    imdb_rating,
    imdb_votes,
    tmdb_rating,
    tmdb_votes,
    signed_gap,
    absolute_gap,
    case
        when signed_gap > 0 then 'IMDb'
        when signed_gap < 0 then 'TMDB'
        else 'Equal'
    end as higher_on,
    low_tmdb_votes_flag,
    title_mismatch_flag,
    year_mismatch_flag,
    missing_genre_flag,
    coalesce(release_date_invalid_flag, false) as release_date_invalid_flag,
    title_special_chars_flag,
    snapshot_date
from {{ ref('int_movie_comparison') }}
where is_analysed
