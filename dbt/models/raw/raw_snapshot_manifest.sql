-- Raw copy of the snapshot manifest.json: one row, scalars as text, nested values as JSON.
select *
from read_json(
    {{ source('snapshot_files', 'snapshot_manifest') }},
    format = 'auto',
    columns = {
        snapshot_date: 'VARCHAR', imdb_downloaded_at: 'JSON', scope_size: 'VARCHAR',
        tmdb_attempted: 'VARCHAR', tmdb_failed: 'VARCHAR', tmdb_failure_share: 'VARCHAR',
        runs: 'JSON'
    }
)
