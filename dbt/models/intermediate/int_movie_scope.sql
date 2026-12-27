-- One row per in-scope movie (FR-001 to FR-004). The scope is defined once, here, and is
-- reusable by later features:
--   feature films only (title_type = 'movie'), with at least var('min_imdb_votes') IMDb votes,
--   ranked by IMDb votes (descending) with ties broken by imdb_id (ascending) only,
--   keeping the top var('scope_limit').

with eligible as (

    select
        movies.imdb_id,
        movies.primary_title,
        movies.original_title,
        movies.title_special_chars_flag,
        movies.start_year,
        movies.start_year_invalid_flag,
        movies.runtime_minutes,
        movies.genres_raw,
        ratings.imdb_rating,
        ratings.imdb_votes
    from {{ ref('stg_imdb_movies') }} as movies
    inner join {{ ref('stg_imdb_ratings') }} as ratings
        on ratings.imdb_id = movies.imdb_id
    where movies.title_type = 'movie'
      and ratings.imdb_votes >= {{ var('min_imdb_votes') }}

),

ranked as (

    select
        *,
        row_number() over (order by imdb_votes desc, imdb_id asc) as scope_rank
    from eligible

)

select
    imdb_id,
    scope_rank,
    primary_title,
    original_title,
    title_special_chars_flag,
    start_year,
    start_year_invalid_flag,
    runtime_minutes,
    genres_raw,
    imdb_votes,
    imdb_rating
from ranked
where scope_rank <= {{ var('scope_limit') }}
