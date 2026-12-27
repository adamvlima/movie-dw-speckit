-- Guard (constitution III): fails the build when the share of IMDb ratings whose ID is not in
-- title.basics is above var('max_ratings_without_title_share'). A large share means a broken
-- or mismatched IMDb download, not a few removed titles. Runs in rebuild step 3, before any
-- TMDB request. Returns one row (with the numbers) when the limit is exceeded.

with raw_ids as (
    select count(distinct {{ clean_text('tconst') }}) as n
    from {{ ref('raw_imdb_title_ratings') }}
),

left_out as (
    select count(*) as n from {{ ref('stg_imdb_ratings_without_title') }}
)

select
    left_out.n as ratings_without_title,
    raw_ids.n as distinct_rating_ids,
    left_out.n / nullif(raw_ids.n, 0) as share,
    {{ var('max_ratings_without_title_share') }} as max_share
from raw_ids, left_out
where left_out.n / nullif(raw_ids.n, 0) > {{ var('max_ratings_without_title_share') }}
