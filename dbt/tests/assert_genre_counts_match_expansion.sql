-- The genre summary counts every movie-genre row once (sum of movie_count = rows of
-- int_movie_genres), and the decade summary counts every analysed movie once (sum of
-- movie_count = analysed count). Returns one row per problem.

select
    'genre summary counts ' || (select sum(movie_count) from {{ ref('mart_genre_summary') }})
    || ' but int_movie_genres has ' || (select count(*) from {{ ref('int_movie_genres') }}) || ' rows'
    as problem
where coalesce((select sum(movie_count) from {{ ref('mart_genre_summary') }}), 0)
      <> (select count(*) from {{ ref('int_movie_genres') }})

union all

select
    'decade summary counts ' || (select sum(movie_count) from {{ ref('mart_decade_summary') }})
    || ' but there are ' || (select count(*) from {{ ref('int_movie_comparison') }} where is_analysed)
    || ' analysed movies'
where coalesce((select sum(movie_count) from {{ ref('mart_decade_summary') }}), 0)
      <> (select count(*) from {{ ref('int_movie_comparison') }} where is_analysed)
