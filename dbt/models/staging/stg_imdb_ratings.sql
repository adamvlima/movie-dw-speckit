-- One row per rated IMDb title: rating as an exact DECIMAL(3,1) (research R-08), votes as integer.
-- Duplicate rule: the file is unique on tconst; if a duplicate appears, the first row in file
-- order is kept.

with source as (

    select
        rowid as file_row,
        {{ clean_text('tconst') }} as imdb_id,
        try_cast({{ clean_text('"averageRating"') }} as decimal(3, 1)) as imdb_rating,
        try_cast({{ clean_text('"numVotes"') }} as integer) as imdb_votes
    from {{ ref('raw_imdb_title_ratings') }}

)

select imdb_id, imdb_rating, imdb_votes
from source
qualify row_number() over (partition by imdb_id order by file_row) = 1
