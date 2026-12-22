-- One row proving the counts add up (FR-022, SC-001, SC-002): scope size, analysed and
-- excluded counts, one count per exclusion reason, and reconciles = true when
-- analysed + excluded = scope size and the per-reason counts sum to the excluded total.

with scope as (

    select count(*) as scope_size from {{ ref('int_movie_scope') }}

),

outcomes as (

    select
        count(*) filter (where is_analysed) as analysed_count,
        count(*) filter (where not is_analysed) as excluded_count,
        count(*) filter (where exclusion_reason = 'no_imdb_rating') as excluded_no_imdb_rating,
        count(*) filter (where exclusion_reason = 'missing_release_year') as excluded_missing_release_year,
        count(*) filter (where exclusion_reason = 'tmdb_lookup_failed') as excluded_tmdb_lookup_failed,
        count(*) filter (where exclusion_reason = 'no_tmdb_match') as excluded_no_tmdb_match,
        count(*) filter (where exclusion_reason = 'no_tmdb_rating') as excluded_no_tmdb_rating,
        count(*) filter (where exclusion_reason = 'too_few_tmdb_votes') as excluded_too_few_tmdb_votes
    from {{ ref('int_movie_comparison') }}

)

select
    snapshot.snapshot_date,
    scope.scope_size,
    outcomes.analysed_count,
    outcomes.excluded_count,
    outcomes.excluded_no_imdb_rating,
    outcomes.excluded_missing_release_year,
    outcomes.excluded_tmdb_lookup_failed,
    outcomes.excluded_no_tmdb_match,
    outcomes.excluded_no_tmdb_rating,
    outcomes.excluded_too_few_tmdb_votes,
    (
        outcomes.analysed_count + outcomes.excluded_count = scope.scope_size
        and outcomes.excluded_no_imdb_rating + outcomes.excluded_missing_release_year
            + outcomes.excluded_tmdb_lookup_failed + outcomes.excluded_no_tmdb_match
            + outcomes.excluded_no_tmdb_rating + outcomes.excluded_too_few_tmdb_votes
            = outcomes.excluded_count
    ) as reconciles
from {{ ref('stg_snapshot') }} as snapshot
cross join scope
cross join outcomes
