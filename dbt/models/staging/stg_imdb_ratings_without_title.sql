-- One row per IMDb rating whose ID is not in title.basics (see stg_imdb_ratings). These rows
-- are kept in raw_imdb_title_ratings, left out of stg_imdb_ratings, and counted in
-- mart_data_quality as rating_without_title. Same parsing and duplicate rule as stg_imdb_ratings.

with source as (

    select
        rowid as file_row,
        {{ clean_text('tconst') }} as imdb_id,
        try_cast({{ clean_text('"averageRating"') }} as decimal(3, 1)) as imdb_rating,
        try_cast({{ clean_text('"numVotes"') }} as integer) as imdb_votes
    from {{ ref('raw_imdb_title_ratings') }}

),

deduplicated as (

    select
        imdb_id,
        imdb_rating,
        imdb_votes,
        count(*) over (partition by imdb_id) - 1 as duplicate_rows_removed
    from source
    qualify row_number() over (partition by imdb_id order by file_row) = 1

)

select deduplicated.*
from deduplicated
anti join {{ ref('stg_imdb_movies') }} as movies using (imdb_id)
