-- One row per calendar decade of the IMDb release year (FR-018, FR-020, FR-014), over analysed
-- movies. decade_start (e.g. 1990) is for sorting. Small groups are flagged.

with decade_stats as (

    select
        decade,
        min(release_year // 10 * 10) as decade_start,
        {{ gap_summary_columns() }}
    from {{ ref('int_movie_comparison') }}
    where is_analysed
    group by decade

)

select
    decade_stats.*,
    snapshot.snapshot_date
from decade_stats
cross join {{ ref('stg_snapshot') }} as snapshot
