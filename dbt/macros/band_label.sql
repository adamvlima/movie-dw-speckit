{#
  band_label(column, bands_var, unknown_label=none): the label of the band a value falls in.

  Bands come from a dbt var (dbt_project.yml, research R-10): a list of {label, min, max} where
  min is inclusive, max is exclusive and null means open-ended. A NULL value gets unknown_label
  when one is given (runtime → 'Unknown'), otherwise NULL.
#}
{% macro band_label(column, bands_var, unknown_label=none) -%}
    case
        {%- if unknown_label is not none %}
        when {{ column }} is null then '{{ unknown_label }}'
        {%- endif %}
        {%- for band in var(bands_var) %}
        when {{ column }} is not null
            {%- if band['min'] is not none %} and {{ column }} >= {{ band['min'] }}{% endif %}
            {%- if band['max'] is not none %} and {{ column }} < {{ band['max'] }}{% endif %}
            then '{{ band['label'] }}'
        {%- endfor %}
    end
{%- endmacro %}
