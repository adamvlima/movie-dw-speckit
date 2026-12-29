-- One row per IMDb ID looked up on TMDB (amended Principle II: TMDB columns, title included,
-- are NULL when the lookup found nothing; imdb_id is never NULL).
-- Duplicate rules:
--   1. The latest attempt per imdb_id wins (fetched_at, then attempt_id).
--   2. When TMDB returns several movies for one IMDb ID, the TMDB columns come from the one
--      with the most votes, then the lowest tmdb_id. tmdb_result_count > 1 is reported in
--      mart_data_quality.
-- Release dates after the snapshot date (not the build date) are made NULL and flagged.
-- vote_average is read from the JSON as text and cast to DECIMAL(18,9), so the cast never
-- rounds before the one-decimal rounding in int_movie_comparison (research R-08).

with attempts as (

    select
        {{ clean_text('imdb_id') }} as imdb_id,
        {{ clean_text('attempt_id') }} as attempt_id,
        try_cast({{ clean_text('fetched_at') }} as timestamptz) as fetched_at_tz,
        {{ clean_text('status') }} as lookup_status,
        {{ clean_text('error') }} as error,
        find_response,
        details_responses
    from {{ ref('raw_tmdb_lookups') }}

),

latest as (

    select *
    from attempts
    qualify row_number() over (
        partition by imdb_id order by fetched_at_tz desc nulls last, attempt_id desc
    ) = 1

),

details as (

    select
        imdb_id,
        unnest(cast(json_extract(details_responses, '$[*]') as json[])) as movie
    from latest
    where lookup_status = 'found'

),

details_typed as (

    select
        imdb_id,
        try_cast(movie ->> 'id' as integer) as tmdb_id,
        {{ clean_text("movie ->> 'title'") }} as tmdb_title,
        {{ has_special_text_chars("movie ->> 'title'") }} as tmdb_title_special_chars_flag,
        {{ clean_text("movie ->> 'release_date'") }} as release_date_text,
        try_cast(movie ->> 'vote_average' as decimal(18, 9)) as vote_average,
        try_cast(movie ->> 'vote_count' as integer) as tmdb_votes
    from details

),

primary_movie as (

    select *
    from details_typed
    qualify row_number() over (
        partition by imdb_id order by tmdb_votes desc nulls last, tmdb_id asc nulls last
    ) = 1

),

dated as (

    select
        *,
        try_cast(release_date_text as date) as release_date_candidate
    from primary_movie

)

select
    latest.imdb_id,
    latest.lookup_status,
    cast(json_array_length(latest.find_response -> 'movie_results') as integer) as tmdb_result_count,
    dated.tmdb_id,
    dated.tmdb_title,
    dated.tmdb_title_special_chars_flag,
    case
        when dated.release_date_candidate <= {{ snapshot_date() }} then dated.release_date_candidate
    end as tmdb_release_date,
    (
        dated.release_date_text is not null
        and coalesce(dated.release_date_candidate > {{ snapshot_date() }}, true)
    ) as release_date_invalid_flag,
    case
        when dated.release_date_candidate <= {{ snapshot_date() }} then year(dated.release_date_candidate)
    end as tmdb_release_year,
    case
        when dated.vote_average = 0 and coalesce(dated.tmdb_votes, 0) = 0 then null
        else dated.vote_average
    end as tmdb_rating_raw,
    dated.tmdb_votes,
    cast(latest.fetched_at_tz at time zone 'UTC' as timestamp) as fetched_at,
    latest.error
from latest
left join dated on dated.imdb_id = latest.imdb_id
