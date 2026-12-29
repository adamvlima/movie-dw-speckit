-- One row per in-scope movie, with its outcome: analysed (with both ratings and the gap) or
-- excluded (with exactly one reason).
-- Matching is on imdb_id only (constitution III). IMDb title and year win; disagreements with
-- TMDB are flagged. The TMDB rating is rounded to one decimal place (half away from zero) before
-- the gap is calculated, so the gap is exact (FR-011, research R-08).
-- A scope movie with no lookup record at all is treated as 'tmdb_lookup_failed': its lookup
-- never completed.

with scope as (

    select * from {{ ref('int_movie_scope') }}

),

tmdb as (

    select * from {{ ref('stg_tmdb_movies') }}

),

joined as (

    select
        scope.imdb_id,
        scope.scope_rank,
        tmdb.tmdb_id,
        scope.primary_title as title,
        scope.original_title,
        scope.start_year as release_year,
        tmdb.tmdb_title,
        tmdb.tmdb_release_year,
        scope.title_special_chars_flag or coalesce(tmdb.tmdb_title_special_chars_flag, false)
            as title_special_chars_flag,
        scope.genres_raw,
        scope.runtime_minutes,
        scope.imdb_rating,
        scope.imdb_votes,
        tmdb.lookup_status,
        tmdb.tmdb_rating_raw,
        cast(round(tmdb.tmdb_rating_raw, 1) as decimal(3, 1)) as tmdb_rating,
        tmdb.tmdb_votes,
        scope.start_year_invalid_flag,
        tmdb.tmdb_result_count,
        tmdb.release_date_invalid_flag
    from scope
    left join tmdb
        on tmdb.imdb_id = scope.imdb_id

),

outcome as (

    select
        *,
        case
            when imdb_rating is null then 'no_imdb_rating'
            when release_year is null then 'missing_release_year'
            when lookup_status is null or lookup_status = 'failed' then 'tmdb_lookup_failed'
            when lookup_status = 'not_found' then 'no_tmdb_match'
            when tmdb_rating_raw is null then 'no_tmdb_rating'
            when tmdb_votes is null or tmdb_votes < {{ var('tmdb_exclude_below_votes') }} then 'too_few_tmdb_votes'
        end as exclusion_reason
    from joined

)

select
    outcome.imdb_id,
    outcome.scope_rank,
    outcome.tmdb_id,
    outcome.title,
    outcome.release_year,
    cast(outcome.release_year // 10 * 10 as varchar) || 's' as decade,
    outcome.tmdb_title,
    outcome.tmdb_release_year,
    coalesce(
        outcome.tmdb_title is not null
        and lower(trim(outcome.tmdb_title)) <> lower(trim(outcome.title))
        and lower(trim(outcome.tmdb_title)) <> lower(trim(outcome.original_title)),
        false
    ) as title_mismatch_flag,
    coalesce(outcome.title_special_chars_flag, false) as title_special_chars_flag,
    coalesce(outcome.tmdb_release_year <> outcome.release_year, false) as year_mismatch_flag,
    outcome.genres_raw,
    outcome.runtime_minutes,
    outcome.imdb_rating,
    outcome.imdb_votes,
    outcome.tmdb_rating,
    outcome.tmdb_votes,
    coalesce(outcome.tmdb_votes < {{ var('tmdb_low_votes_below') }}, false) as low_tmdb_votes_flag,
    outcome.genres_raw is null as missing_genre_flag,
    outcome.release_year is null as missing_year_flag,
    outcome.start_year_invalid_flag,
    outcome.tmdb_result_count,
    outcome.release_date_invalid_flag,
    outcome.exclusion_reason,
    outcome.exclusion_reason is null as is_analysed,
    case
        when outcome.exclusion_reason is null
            then cast(outcome.imdb_rating - outcome.tmdb_rating as decimal(3, 1))
    end as signed_gap,
    case
        when outcome.exclusion_reason is null
            then cast(abs(outcome.imdb_rating - outcome.tmdb_rating) as decimal(3, 1))
    end as absolute_gap,
    {{ band_label('outcome.imdb_rating', 'rating_bands') }} as imdb_rating_band,
    {{ band_label('outcome.imdb_votes', 'imdb_votes_bands') }} as imdb_votes_band,
    {{ band_label('outcome.tmdb_votes', 'tmdb_votes_bands') }} as tmdb_votes_band,
    {{ band_label('outcome.runtime_minutes', 'runtime_bands', unknown_label='Unknown') }} as runtime_band,
    snapshot.snapshot_date
from outcome
cross join {{ ref('stg_snapshot') }} as snapshot
