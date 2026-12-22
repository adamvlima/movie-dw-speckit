-- Raw copy of IMDb title.basics: every row and all 9 columns as received, as text.
-- No quoting and no escapes (IMDb files have none; research R-01); no renames or filtering.
select *
from read_csv(
    {{ source('snapshot_files', 'imdb_title_basics') }},
    delim = '\t', header = true, quote = '', escape = '', all_varchar = true
)
