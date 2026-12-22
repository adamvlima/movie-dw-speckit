-- Raw copy of TMDB lookups.jsonl: one row per lookup attempt, every field as received.
-- Scalars are read as text; find_response and details_responses are kept as JSON (FR-025).
select *
from read_json(
    {{ source('snapshot_files', 'tmdb_lookups') }},
    format = 'newline_delimited',
    columns = {
        attempt_id: 'VARCHAR', imdb_id: 'VARCHAR', fetched_at: 'VARCHAR', status: 'VARCHAR',
        http_status: 'VARCHAR', error: 'VARCHAR', find_response: 'JSON', details_responses: 'JSON'
    }
)
