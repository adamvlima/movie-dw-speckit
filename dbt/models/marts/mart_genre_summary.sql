-- One row per IMDb genre (FR-017, FR-020, FR-014). A movie counts once in each of its genres,
-- so movie counts sum to more than the number of analysed movies. Movies without a genre are
-- grouped as 'Unknown'. Small groups are flagged.

with genre_stats as (

    select
        genre,
        {{ gap_summary_columns() }}
    from {{ ref('int_movie_genres') }}
    group by genre

)

select
    genre_stats.*,
    snapshot.snapshot_date
from genre_stats
cross join {{ ref('stg_snapshot') }} as snapshot
