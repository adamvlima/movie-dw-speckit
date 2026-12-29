{#- The snapshot's own date, read from the raw manifest (staging may read raw only).
    Source dates are checked against it instead of the build's clock, so rebuilding a snapshot
    on a later day gives the same result (constitution III "not in the future", SC-007). -#}
{% macro snapshot_date() -%}
    (select cast({{ clean_text('snapshot_date') }} as date) from {{ ref('raw_snapshot_manifest') }})
{%- endmacro %}
