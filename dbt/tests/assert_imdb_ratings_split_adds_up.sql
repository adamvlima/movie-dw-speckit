-- Every distinct rating ID in the raw file is in exactly one of stg_imdb_ratings (title found)
-- or stg_imdb_ratings_without_title (title missing): nothing is lost or counted twice.
-- Returns a row when the counts differ.

with raw_ids as (
    select count(distinct {{ clean_text('tconst') }}) as n
    from {{ ref('raw_imdb_title_ratings') }}
),

kept as (select count(*) as n from {{ ref('stg_imdb_ratings') }}),

dropped as (select count(*) as n from {{ ref('stg_imdb_ratings_without_title') }}),

overlap as (
    select count(*) as n
    from {{ ref('stg_imdb_ratings') }}
    semi join {{ ref('stg_imdb_ratings_without_title') }} using (imdb_id)
)

select raw_ids.n as raw_count, kept.n as kept_count, dropped.n as dropped_count, overlap.n as overlap_count
from raw_ids, kept, dropped, overlap
where raw_ids.n <> kept.n + dropped.n or overlap.n > 0
