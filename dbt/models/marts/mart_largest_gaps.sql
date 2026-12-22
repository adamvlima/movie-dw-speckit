-- The strongest disagreements in each direction (FR-019, US3 scenario 3): the top
-- var('largest_gaps_per_direction') analysed movies where IMDb rates higher (largest positive
-- signed gap first) and where TMDB rates higher (most negative first). Only movies that really
-- lean that way are listed (signed gap above 0, or below 0), so a direction may hold fewer
-- movies than the limit. Ties are ranked by imdb_id (ascending).

with analysed as (

    select * from {{ ref('int_movie_comparison') }}
    where is_analysed

),

ranked as (

    select
        'imdb_higher' as direction,
        row_number() over (order by signed_gap desc, imdb_id asc) as gap_rank,
        *
    from analysed
    where signed_gap > 0

    union all by name

    select
        'tmdb_higher' as direction,
        row_number() over (order by signed_gap asc, imdb_id asc) as gap_rank,
        *
    from analysed
    where signed_gap < 0

)

select
    direction || '|' || gap_rank as gap_rank_key,
    direction,
    gap_rank as "rank",
    imdb_id,
    title,
    release_year,
    imdb_rating,
    tmdb_rating,
    signed_gap,
    low_tmdb_votes_flag,
    snapshot_date
from ranked
where gap_rank <= {{ var('largest_gaps_per_direction') }}
