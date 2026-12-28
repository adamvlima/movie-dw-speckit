-- One row per rated IMDb title that is also in title.basics: rating as an exact DECIMAL(3,1)
-- (research R-08), votes as integer.
-- Duplicate rule: the file is unique on tconst; if a duplicate appears, the first row in file
-- order is kept.
-- Ratings without a title: IMDb sometimes publishes ratings for IDs that are not in
-- title.basics (removed or merged titles, or the two files refreshed out of step). They cannot
-- be in scope, so they are left out here and listed in stg_imdb_ratings_without_title; the
-- count is reported in mart_data_quality (rating_without_title).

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
semi join {{ ref('stg_imdb_movies') }} as movies using (imdb_id)
