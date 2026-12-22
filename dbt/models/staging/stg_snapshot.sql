-- One row: the snapshot date (attached to every mart, FR-005) and the TMDB lookup counts.

select
    cast({{ clean_text('snapshot_date') }} as date) as snapshot_date,
    cast({{ clean_text('tmdb_attempted') }} as integer) as tmdb_attempted,
    cast({{ clean_text('tmdb_failed') }} as integer) as tmdb_failed,
    cast({{ clean_text('tmdb_failure_share') }} as double) as tmdb_failure_share
from {{ ref('raw_snapshot_manifest') }}
