{#
  Generic test: fails rows whose value is below 0. NULL passes.
  Used for vote counts (data-model.md stg_imdb_ratings.imdb_votes, stg_tmdb_movies.tmdb_votes).
#}
{% test non_negative(model, column_name) %}

select {{ column_name }} as failing_value
from {{ model }}
where {{ column_name }} is not null and {{ column_name }} < 0

{% endtest %}
