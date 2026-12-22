{#
  Generic test: fails rows whose rating is outside [1, 10] (constitution II, research R-13).
  NULL passes unless allow_null is false (use allow_null: false in marts that depend on the rating).
#}
{% test rating_between_1_and_10(model, column_name, allow_null=true) %}

select {{ column_name }} as failing_value
from {{ model }}
where ({{ column_name }} is not null and ({{ column_name }} < 1 or {{ column_name }} > 10))
{%- if not allow_null %}
   or {{ column_name }} is null
{%- endif %}

{% endtest %}
