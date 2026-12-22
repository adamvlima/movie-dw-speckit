-- SC-001: every in-scope movie appears in exactly one of mart_movie_gap or
-- mart_excluded_movies, and neither mart holds a movie that is not in scope.
-- Returns one row per offending imdb_id.

with appearances as (

    select imdb_id, 'analysed' as place from {{ ref('mart_movie_gap') }}
    union all
    select imdb_id, 'excluded' as place from {{ ref('mart_excluded_movies') }}

),

per_movie as (

    select
        coalesce(scope.imdb_id, appearances.imdb_id) as imdb_id,
        scope.imdb_id is not null as in_scope,
        count(appearances.imdb_id) as times_listed
    from {{ ref('int_movie_scope') }} as scope
    full outer join appearances on appearances.imdb_id = scope.imdb_id
    group by 1, 2

)

select imdb_id, in_scope, times_listed
from per_movie
where not in_scope or times_listed <> 1
