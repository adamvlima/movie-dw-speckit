{#
  Generic test: fails rows whose value still contains a special character (tab, newline or other
  control character, non-breaking space, zero-width character) after cleaning. Used on the
  staging title columns (constitution III).
#}
{% test no_control_characters(model, column_name) %}

select {{ column_name }}
from {{ model }}
where regexp_matches({{ column_name }}, {{ special_text_chars_pattern() }})

{% endtest %}
