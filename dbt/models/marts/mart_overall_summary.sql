-- One row: how closely IMDb and TMDB ratings match across all analysed movies (FR-016).
-- Gaps are exact decimals; averages, spread and correlation are rounded to 4 decimal places.
-- Shares are fractions from 0 to 1; "equal" means a signed gap of exactly 0.0 after rounding.

with analysed as (

    select * from {{ ref('int_movie_comparison') }}
    where is_analysed

),

stats as (

    select
        count(*) as movie_count,
        round(avg(signed_gap), 4) as avg_signed_gap,
        median(signed_gap) as median_signed_gap,
        round(avg(absolute_gap), 4) as avg_absolute_gap,
        round(stddev_samp(signed_gap), 4) as stddev_signed_gap,
        min(signed_gap) as min_signed_gap,
        max(signed_gap) as max_signed_gap,
        corr(cast(imdb_rating as double), cast(tmdb_rating as double)) as rating_correlation_raw,
        round(avg(case when signed_gap > 0 then 1.0 else 0.0 end), 4) as share_imdb_higher,
        round(avg(case when signed_gap < 0 then 1.0 else 0.0 end), 4) as share_tmdb_higher,
        round(avg(case when signed_gap = 0 then 1.0 else 0.0 end), 4) as share_equal,
        round(avg(case when absolute_gap <= 0.5 then 1.0 else 0.0 end), 4) as share_within_0_5,
        round(avg(case when absolute_gap <= 1.0 then 1.0 else 0.0 end), 4) as share_within_1_0,
        count(*) filter (where low_tmdb_votes_flag) as low_tmdb_votes_count
    from analysed

)

select
    snapshot.snapshot_date,
    stats.movie_count,
    stats.avg_signed_gap,
    stats.median_signed_gap,
    stats.avg_absolute_gap,
    stats.stddev_signed_gap,
    stats.min_signed_gap,
    stats.max_signed_gap,
    -- NULL instead of NaN when it can't be computed (fewer than 2 movies, or no variation)
    case
        when not isnan(stats.rating_correlation_raw) then round(stats.rating_correlation_raw, 4)
    end as rating_correlation,
    stats.share_imdb_higher,
    stats.share_tmdb_higher,
    stats.share_equal,
    stats.share_within_0_5,
    stats.share_within_1_0,
    stats.low_tmdb_votes_count
from {{ ref('stg_snapshot') }} as snapshot
cross join stats
