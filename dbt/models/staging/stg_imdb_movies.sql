-- One row per IMDb title (all types): cleaned and typed (constitution III).
-- Duplicate rule: IMDb files are unique on tconst; if a duplicate appears, the first row in
-- file order is kept (rowid follows file order in the raw table); duplicate_rows_removed records
-- how many extra rows were dropped for the ID, counted in mart_data_quality (FR-024).
-- Years outside 1870 to the snapshot's year (not the build's) are made NULL and flagged.

with source as (

    select
        rowid as file_row,
        {{ clean_text('tconst') }} as imdb_id,
        {{ clean_text('"titleType"') }} as title_type,
        {{ clean_text('"primaryTitle"') }} as primary_title,
        {{ clean_text('"originalTitle"') }} as original_title,
        (
            {{ has_special_text_chars('"primaryTitle"') }}
            or {{ has_special_text_chars('"originalTitle"') }}
        ) as title_special_chars_flag,
        {{ clean_text('"isAdult"') }} as is_adult_text,
        {{ clean_text('"startYear"') }} as start_year_text,
        {{ clean_text('"runtimeMinutes"') }} as runtime_text,
        {{ clean_text('genres') }} as genres_raw
    from {{ ref('raw_imdb_title_basics') }}

),

typed as (

    select
        *,
        count(*) over (partition by imdb_id) - 1 as duplicate_rows_removed,
        try_cast(start_year_text as integer) as start_year_candidate,
        try_cast(runtime_text as integer) as runtime_candidate
    from source

),

deduplicated as (

    select *
    from typed
    qualify row_number() over (partition by imdb_id order by file_row) = 1

)

select
    imdb_id,
    title_type,
    primary_title,
    original_title,
    title_special_chars_flag,
    duplicate_rows_removed,
    case is_adult_text when '1' then true when '0' then false end as is_adult,
    case
        when start_year_candidate between 1870 and year({{ snapshot_date() }}) then start_year_candidate
    end as start_year,
    (
        start_year_text is not null
        and coalesce(start_year_candidate not between 1870 and year({{ snapshot_date() }}), true)
    ) as start_year_invalid_flag,
    case when runtime_candidate > 0 then runtime_candidate end as runtime_minutes,
    genres_raw
from deduplicated
