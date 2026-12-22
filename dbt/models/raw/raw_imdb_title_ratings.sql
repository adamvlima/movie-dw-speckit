-- Raw copy of IMDb title.ratings: every row and column as received, as text.
-- No quoting and no escapes (research R-01); no renames or filtering.
select *
from read_csv(
    {{ source('snapshot_files', 'imdb_title_ratings') }},
    delim = '\t', header = true, quote = '', escape = '', all_varchar = true
)
