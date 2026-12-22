{#
  gap_summary_columns(): the shared group-summary columns (contracts/marts.md, FR-020, FR-014),
  computed over the rows of one group. Averages and shares are rounded to 4 decimal places;
  shares are fractions from 0 to 1. A group with fewer than var('small_group_below') movies is
  flagged as small, because its averages rest on few movies.
#}
{% macro gap_summary_columns() -%}
    count(*) as movie_count,
    round(avg(signed_gap), 4) as avg_signed_gap,
    median(signed_gap) as median_signed_gap,
    round(avg(absolute_gap), 4) as avg_absolute_gap,
    round(avg(case when signed_gap > 0 then 1.0 else 0.0 end), 4) as share_imdb_higher,
    round(avg(case when signed_gap < 0 then 1.0 else 0.0 end), 4) as share_tmdb_higher,
    count(*) < {{ var('small_group_below') }} as is_small_group
{%- endmacro %}
