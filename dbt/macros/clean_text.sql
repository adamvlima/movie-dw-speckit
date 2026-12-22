{#
  clean_text(col): trim both sides, then turn IMDb's \N marker and empty strings into NULL
  (constitution III). Used on every text column read in staging.
#}
{% macro clean_text(col) -%}
    nullif(nullif(trim({{ col }}), '\N'), '')
{%- endmacro %}
