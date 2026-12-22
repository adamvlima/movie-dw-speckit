-- mart_movie_gap must hold exactly the analysed movies, with gaps that match the ratings
-- (FR-009, FR-010). Returns one row per problem; the test passes when it returns nothing.

with analysed as (

    select count(*) as n from {{ ref('int_movie_comparison') }} where is_analysed

),

mart as (

    select count(*) as n from {{ ref('mart_movie_gap') }}

)

select
    'row count ' || mart.n || ' differs from analysed count ' || analysed.n as problem
from mart, analysed
where mart.n <> analysed.n

union all

select 'signed_gap is not imdb_rating - tmdb_rating for ' || imdb_id
from {{ ref('mart_movie_gap') }}
where signed_gap <> imdb_rating - tmdb_rating

union all

select 'absolute_gap is not abs(signed_gap) for ' || imdb_id
from {{ ref('mart_movie_gap') }}
where absolute_gap <> abs(signed_gap)
