-- Gap summaries for the other dimensions (FR-019, FR-020, FR-014): IMDb rating band, IMDb votes
-- band, TMDB votes band and runtime band, over analysed movies. The four band columns of
-- int_movie_comparison are unpivoted into dimension / band rows. band_order is the band's
-- position in its setting (dbt_project.yml), with 'Unknown' last. Small groups are flagged.

{%- set dimensions = [
    ('imdb_rating_band', 'rating_bands'),
    ('imdb_votes_band', 'imdb_votes_bands'),
    ('tmdb_votes_band', 'tmdb_votes_bands'),
    ('runtime_band', 'runtime_bands'),
] %}

with analysed as (

    select * from {{ ref('int_movie_comparison') }}
    where is_analysed

),

unpivoted as (

    {%- for column, _ in dimensions %}
    select '{{ column }}' as dimension, {{ column }} as band, signed_gap, absolute_gap
    from analysed
    {%- if not loop.last %}
    union all
    {%- endif %}
    {%- endfor %}

),

band_orders as (

    select * from (values
        {%- for column, bands_var in dimensions %}
        {%- set outer_last = loop.last %}
        {%- set bands = var(bands_var) %}
        {%- for band in bands %}
        ('{{ column }}', '{{ band['label'] }}', {{ loop.index }}){{ ',' }}
        {%- endfor %}
        ('{{ column }}', 'Unknown', {{ bands | length + 1 }}){{ ',' if not outer_last }}
        {%- endfor %}
    ) as t(dimension, band, band_order)

),

dimension_stats as (

    select
        dimension,
        band,
        {{ gap_summary_columns() }}
    from unpivoted
    group by dimension, band

)

select
    stats.dimension || '|' || stats.band as dimension_group_key,
    stats.dimension,
    stats.band,
    band_orders.band_order,
    stats.movie_count,
    stats.avg_signed_gap,
    stats.median_signed_gap,
    stats.avg_absolute_gap,
    stats.share_imdb_higher,
    stats.share_tmdb_higher,
    stats.is_small_group,
    snapshot.snapshot_date
from dimension_stats as stats
left join band_orders
    on band_orders.dimension = stats.dimension
   and band_orders.band = stats.band
cross join {{ ref('stg_snapshot') }} as snapshot
