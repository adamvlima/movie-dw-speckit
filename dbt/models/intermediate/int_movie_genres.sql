-- One row per analysed movie and genre (FR-017): IMDb's comma-separated genres are split here,
-- so a movie with three genres gives three rows and counts once in each genre. A movie with no
-- genre gets one row with genre 'Unknown' (FR-023). Only mart_genre_summary reads this model;
-- every other mart reads the one-row-per-movie int_movie_comparison.

with analysed as (

    select imdb_id, genres_raw, signed_gap, absolute_gap
    from {{ ref('int_movie_comparison') }}
    where is_analysed

),

split as (

    select
        imdb_id,
        trim(unnest(coalesce(string_split(genres_raw, ','), ['Unknown']))) as genre,
        signed_gap,
        absolute_gap
    from analysed

)

select
    imdb_id || '|' || genre as movie_genre_key,
    imdb_id,
    genre,
    signed_gap,
    absolute_gap
from split
