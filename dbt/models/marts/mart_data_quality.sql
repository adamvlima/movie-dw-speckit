-- One row per data-quality check (FR-023, FR-024), counting in-scope movies only (never all
-- IMDb titles), except rating_without_title, which counts IMDb ratings whose ID is not in
-- title.basics (such titles cannot be in scope), and duplicate_imdb_rows, which counts duplicate
-- rows in the IMDb files. Reads int_movie_comparison, stg_snapshot and, for those two checks, the
-- IMDb staging models. Each row says how the problem was
-- handled: excluded, flagged, grouped as Unknown, IMDb value used, cleaned, dropped, or kept.

with movies as (

    select * from {{ ref('int_movie_comparison') }}

),

shared_tmdb_ids as (

    select tmdb_id
    from movies
    where tmdb_id is not null
    group by tmdb_id
    having count(*) > 1

),

checks as (

    select 'missing_genre' as check_name,
        count(*) filter (where is_analysed and missing_genre_flag) as affected_count,
        'analysed movies kept; grouped as Unknown in the genre summary' as handling
    from movies

    union all
    select 'shared_tmdb_id',
        count(*) filter (where is_analysed and tmdb_id in (select tmdb_id from shared_tmdb_ids)),
        'analysed movies whose TMDB ID is also matched to another in-scope IMDb ID; kept and reported'
    from movies

    union all
    select 'missing_year',
        count(*) filter (where missing_year_flag),
        'excluded as missing_release_year (includes years made NULL as invalid)'
    from movies

    union all
    select 'invalid_imdb_year',
        count(*) filter (where start_year_invalid_flag),
        'IMDb year was invalid and set to NULL; excluded as missing_release_year (subset of missing_year)'
    from movies

    union all
    select 'title_mismatch',
        count(*) filter (where title_mismatch_flag),
        'flagged; IMDb title used'
    from movies

    union all
    select 'year_mismatch',
        count(*) filter (where year_mismatch_flag),
        'flagged; IMDb year used'
    from movies

    union all
    select 'low_tmdb_votes',
        count(*) filter (where is_analysed and low_tmdb_votes_flag),
        'flagged; kept in the analysis'
    from movies

    union all
    select 'multiple_tmdb_results',
        count(*) filter (where tmdb_result_count > 1),
        'one TMDB movie kept: most votes, then lowest tmdb_id'
    from movies

    union all
    select 'tmdb_lookup_failed',
        count(*) filter (where exclusion_reason = 'tmdb_lookup_failed'),
        'excluded as tmdb_lookup_failed'
    from movies

    union all
    select 'invalid_tmdb_release_date',
        count(*) filter (where release_date_invalid_flag),
        'TMDB date invalid or in the future; set to NULL, so no year mismatch is checked'
    from movies

    union all
    select 'title_special_characters',
        count(*) filter (where title_special_chars_flag),
        'tabs, newlines, other control characters, zero-width characters or non-breaking spaces in '
            || 'the IMDb or TMDB title; replaced or removed in staging (ordinary spaces not counted)'
    from movies

    union all
    select 'duplicate_imdb_rows',
        cast(
            (select coalesce(sum(duplicate_rows_removed), 0) from {{ ref('stg_imdb_movies') }})
            + (select coalesce(sum(duplicate_rows_removed), 0) from {{ ref('stg_imdb_ratings') }})
            + (select coalesce(sum(duplicate_rows_removed), 0) from {{ ref('stg_imdb_ratings_without_title') }})
            as bigint
        ),
        'IMDb rows whose ID already appeared earlier in the same file (all IMDb titles, not only '
            || 'in-scope); first row in file order kept, the rest removed in staging'

    union all
    select 'rating_without_title',
        count(*),
        'IMDb ratings whose ID is not in title.basics (all IMDb titles, not only in-scope); '
            || 'dropped in staging, cannot be in scope'
    from {{ ref('stg_imdb_ratings_without_title') }}

)

select
    checks.check_name,
    checks.affected_count,
    checks.handling,
    snapshot.snapshot_date
from checks
cross join {{ ref('stg_snapshot') }} as snapshot
