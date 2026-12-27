{#
  Text cleaning for staging (constitution III).

  special_text_chars_pattern(): the characters that never belong in a name - tabs, newlines and
  other control characters, non-breaking spaces, and zero-width characters (zero-width space,
  non-joiner, joiner, and the byte-order mark). Ordinary spaces are not in the list.

  clean_text(col): remove zero-width characters; replace each run of control characters or
  non-breaking spaces with one space; trim spaces at both ends; then turn IMDb's \N marker and
  empty strings into NULL. Used on every text column read in staging.

  has_special_text_chars(col): true when the raw value contains any special character, so the
  cleaning changed more than ordinary leading or trailing spaces. False for NULL.
#}

{% macro special_text_chars_pattern() -%}
    '[\x00-\x1f\x7f\x{00a0}\x{200b}-\x{200d}\x{feff}]'
{%- endmacro %}

{% macro clean_text(col) -%}
    nullif(nullif(trim(regexp_replace(regexp_replace({{ col }},
        '[\x{200b}-\x{200d}\x{feff}]', '', 'g'),
        '[\x00-\x1f\x7f\x{00a0}]+', ' ', 'g')), '\N'), '')
{%- endmacro %}

{% macro has_special_text_chars(col) -%}
    coalesce(regexp_matches({{ col }}, {{ special_text_chars_pattern() }}), false)
{%- endmacro %}
