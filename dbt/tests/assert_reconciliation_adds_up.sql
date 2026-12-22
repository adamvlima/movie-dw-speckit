-- SC-001, SC-002: analysed + excluded = scope size, and the per-reason counts sum to the
-- excluded total. Counted independently from the marts the analyst receives, then compared
-- with mart_reconciliation. Returns one row per problem.

with counted as (

    select
        (select count(*) from {{ ref('int_movie_scope') }}) as scope_size,
        (select count(*) from {{ ref('mart_movie_gap') }}) as analysed_count,
        (select count(*) from {{ ref('mart_excluded_movies') }}) as excluded_count

)

select 'analysed ' || analysed_count || ' + excluded ' || excluded_count
       || ' <> scope ' || scope_size as problem
from counted
where analysed_count + excluded_count <> scope_size

union all

select 'mart_reconciliation does not match the counted marts'
from {{ ref('mart_reconciliation') }} as r, counted as c
where r.scope_size <> c.scope_size
   or r.analysed_count <> c.analysed_count
   or r.excluded_count <> c.excluded_count

union all

select 'per-reason counts sum to ' || (
           excluded_no_imdb_rating + excluded_missing_release_year + excluded_tmdb_lookup_failed
           + excluded_no_tmdb_match + excluded_no_tmdb_rating + excluded_too_few_tmdb_votes
       ) || ', not the excluded total ' || excluded_count
from {{ ref('mart_reconciliation') }}
where excluded_no_imdb_rating + excluded_missing_release_year + excluded_tmdb_lookup_failed
      + excluded_no_tmdb_match + excluded_no_tmdb_rating + excluded_too_few_tmdb_votes
      <> excluded_count

union all

select 'reason ' || exclusion_reason || ' has ' || count(*) || ' excluded movies in the report'
       || ' but a different count in mart_reconciliation'
from {{ ref('mart_excluded_movies') }}, {{ ref('mart_reconciliation') }} as r
group by exclusion_reason, r.excluded_no_imdb_rating, r.excluded_missing_release_year,
         r.excluded_tmdb_lookup_failed, r.excluded_no_tmdb_match, r.excluded_no_tmdb_rating,
         r.excluded_too_few_tmdb_votes
having count(*) <> case exclusion_reason
    when 'no_imdb_rating' then r.excluded_no_imdb_rating
    when 'missing_release_year' then r.excluded_missing_release_year
    when 'tmdb_lookup_failed' then r.excluded_tmdb_lookup_failed
    when 'no_tmdb_match' then r.excluded_no_tmdb_match
    when 'no_tmdb_rating' then r.excluded_no_tmdb_rating
    when 'too_few_tmdb_votes' then r.excluded_too_few_tmdb_votes
end
