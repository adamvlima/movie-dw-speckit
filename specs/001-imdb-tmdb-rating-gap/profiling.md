# Profiling: IMDb data (T023) and TMDB data (T051)

**Snapshot**: `data/next`, snapshot date 2026-12-22 (IMDb files downloaded 2026-12-22 09:23 UTC).
**Built**: `dbt build --select +stg_imdb_movies +stg_imdb_ratings +stg_snapshot --indirect-selection cautious`.
All 18 models and tests passed on the real files. No TMDB data yet; the TMDB side is profiled in T051.

Every result below comes from a DuckDB aggregate query against `data/next/warehouse.duckdb`; no file
or row dump was loaded (agent rule). "scope" is the `int_movie_scope` rule applied to staging:
`title_type = 'movie'`, `imdb_votes >= 1000`, ranked by `imdb_votes` descending then `imdb_id`
ascending; "top_1000" is `scope_rank <= 1000`.

## Summary

- **Nothing lost**: raw = file lines and staging = raw for both files (FR-025, SC-008).
- **Scope**: 49,822 eligible movies. Rank 1,000 has 261,706 votes and no tie at the boundary.
  Rank 5,000 has 45,881 votes, so the scope can grow to 5,000 (SC-006).
- **The top 1,000 is clean**: no missing or invalid year, no missing genre or runtime, no adult
  titles. So the `missing_release_year` exclusion and the "Unknown" genre group should be empty in
  the default run (they still matter for larger scopes).
- **Multi-genre is the norm**: 739 of 1,000 movies have 3 genres, 208 have 2, 53 have 1.
- **Small groups (under 30)**: 7 genres (War 26, History 19, Music 13, Sport 13, Western 8,
  Musical 7, Film-Noir 1) and 5 decades (1930s–1970s, 48 movies together).
- **IMDb vote bands from R-10 don't fit**: `<100k` and `100k–249k` are empty at scope 1,000,
  because every in-scope movie has over 261k votes.
- **IMDb rating bands from R-10**: `<6.0` holds only 25 movies, so it would be a flagged small
  group.

## Decisions for the user

1. **Multi-genre rule (FR-017)**: keep counting a movie once in each of its genres?
   *Suggestion*: keep it. It is the norm in the data (74% have 3 genres), and splitting a movie
   across genres would hide most of the signal. Genre counts then sum to 2,686 for 1,000 movies,
   which the genre summary must state.
2. **IMDb band edges (R-10)**: see "Band options" below.
   *Suggestion*: votes **option B** (`<350k`, `350k–499k`, `500k–749k`, `750k–999k`, `1M+`: 335 /
   270 / 201 / 102 / 92 at scope 1,000), and rating **option A** (`<6.5`, `6.5–6.9`, `7.0–7.4`,
   `7.5–7.9`, `8.0+`: 89 / 178 / 249 / 257 / 227). Every band then has at least 89 movies at the
   default scope. Runtime bands from R-10 already work (40 / 454 / 396 / 110; no Unknown).
   Note: at scope 5,000 the lowest vote band holds most movies (4,335 with option B), so the
   vote bands would need another look if the default scope changes.
3. **Small-group threshold (`small_group_below = 30`)**: keep 30?
   *Suggestion*: keep 30. It flags 7 of 21 genres and the 5 oldest decades, which are exactly the
   groups whose averages rest on few movies. Merging decades or genres is not needed: the flag
   already tells the analyst to read them with care.

### Decided (user, 2026-12-22)

All three suggestions were accepted:

1. The multi-genre rule (FR-017) stands: a movie counts once in each of its genres.
2. IMDb bands changed in `dbt/dbt_project.yml`: votes option B (`<350k`, `350k-499k`,
   `500k-749k`, `750k-999k`, `1M+`) and rating option A (`<6.5`, `6.5-6.9`, `7.0-7.4`,
   `7.5-7.9`, `8.0+`). Runtime bands unchanged. TMDB votes bands are reviewed in T051.
3. `small_group_below` stays at 30.

## Queries and results

### Row counts: file vs raw vs staging

`file_lines_minus_header` comes from `gzip -dc <file> | wc -l` minus 1.

```sql
select 'title.basics' as file, 13089310 as file_lines_minus_header,
  (select count(*) from raw_imdb_title_basics) as raw_rows, (select count(*) from stg_imdb_movies) as staging_rows
union all
select 'title.ratings', 1746178, (select count(*) from raw_imdb_title_ratings), (select count(*) from stg_imdb_ratings)
```

| file | file_lines_minus_header | raw_rows | staging_rows |
|---|---|---|---|
| title.basics | 13,089,310 | 13,089,310 | 13,089,310 |
| title.ratings | 1,746,178 | 1,746,178 | 1,746,178 |

### Titles by title_type

```sql
select title_type, count(*) as titles from stg_imdb_movies group by 1 order by 2 desc
```

| title_type | titles |
|---|---|
| tvEpisode | 10,140,588 |
| short | 1,177,063 |
| movie | 764,563 |
| video | 335,373 |
| tvSeries | 310,873 |
| tvMovie | 157,558 |
| tvMiniSeries | 75,203 |
| tvSpecial | 63,705 |
| videoGame | 53,210 |
| tvShort | 11,173 |
| tvPilot | 1 |

### Share of \N / empty per raw column (title.basics, all titles)

```sql
select round(avg(case when nullif(nullif(trim("tconst"), '\N'), '') is null then 1 else 0 end), 4) as "tconst", round(avg(case when nullif(nullif(trim("titleType"), '\N'), '') is null then 1 else 0 end), 4) as "titleType", round(avg(case when nullif(nullif(trim("primaryTitle"), '\N'), '') is null then 1 else 0 end), 4) as "primaryTitle", round(avg(case when nullif(nullif(trim("originalTitle"), '\N'), '') is null then 1 else 0 end), 4) as "originalTitle", round(avg(case when nullif(nullif(trim("isAdult"), '\N'), '') is null then 1 else 0 end), 4) as "isAdult", round(avg(case when nullif(nullif(trim("startYear"), '\N'), '') is null then 1 else 0 end), 4) as "startYear", round(avg(case when nullif(nullif(trim("endYear"), '\N'), '') is null then 1 else 0 end), 4) as "endYear", round(avg(case when nullif(nullif(trim("runtimeMinutes"), '\N'), '') is null then 1 else 0 end), 4) as "runtimeMinutes", round(avg(case when nullif(nullif(trim("genres"), '\N'), '') is null then 1 else 0 end), 4) as "genres" from raw_imdb_title_basics
```

| tconst | titleType | primaryTitle | originalTitle | isAdult | startYear | endYear | runtimeMinutes | genres |
|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | 0 | 0.1142 | 0.9873 | 0.6223 | 0.0423 |

### Share of \N / empty per raw column (title.ratings)

```sql
select round(avg(case when nullif(nullif(trim("tconst"), '\N'), '') is null then 1 else 0 end), 4) as "tconst", round(avg(case when nullif(nullif(trim("averageRating"), '\N'), '') is null then 1 else 0 end), 4) as "averageRating", round(avg(case when nullif(nullif(trim("numVotes"), '\N'), '') is null then 1 else 0 end), 4) as "numVotes" from raw_imdb_title_ratings
```

| tconst | averageRating | numVotes |
|---|---|---|
| 0 | 0 | 0 |

### Release years: NULL and invalid

```sql
select case when title_type = 'movie' then 'movie' else 'other types' end as titles,
  count(*) as total, count(*) filter (where start_year is null) as null_year,
  count(*) filter (where start_year_invalid_flag) as invalid_year_flagged
from stg_imdb_movies group by 1 order by 1
```

| titles | total | null_year | invalid_year_flagged |
|---|---|---|---|
| movie | 764,563 | 115827 | 2569 |
| other types | 12,324,747 | 1390265 | 8385 |

### IMDb ratings and votes: all rated titles vs eligible movies

```sql
select 'all rated titles' as population, count(*) as titles, min(imdb_rating) as min_rating,
  quantile_cont(imdb_rating, 0.5) as median_rating, max(imdb_rating) as max_rating,
  quantile_cont(imdb_votes, 0.5)::bigint as median_votes, max(imdb_votes) as max_votes
from stg_imdb_ratings
union all
select 'movies with >= 1,000 votes', count(*), min(imdb_rating), quantile_cont(imdb_rating, 0.5), max(imdb_rating),
  quantile_cont(imdb_votes, 0.5)::bigint, max(imdb_votes)
from scope
```

| population | titles | min_rating | median_rating | max_rating | median_votes | max_votes |
|---|---|---|---|---|---|---|
| all rated titles | 1,746,178 | 1.0 | 7.2 | 10.0 | 26 | 3,276,543 |
| movies with >= 1,000 votes | 49,822 | 1.0 | 6.4 | 10.0 | 3,319 | 3,276,543 |

### Eligible movies and the boundary at rank 1,000

Ties are broken by `imdb_id` ascending (FR-003); a tie only matters if it spans rank 1,000.

```sql
with b as (select imdb_votes from scope where scope_rank = 1000)
select (select count(*) from scope) as eligible_movies,
  (select imdb_votes from b) as votes_at_rank_1000,
  (select count(*) from scope where imdb_votes = (select imdb_votes from b)) as movies_with_that_vote_count,
  (select min(scope_rank) from scope where imdb_votes = (select imdb_votes from b)) as first_rank_with_it,
  (select max(scope_rank) from scope where imdb_votes = (select imdb_votes from b)) as last_rank_with_it,
  (select imdb_votes from scope where scope_rank = 5000) as votes_at_rank_5000
```

| eligible_movies | votes_at_rank_1000 | movies_with_that_vote_count | first_rank_with_it | last_rank_with_it | votes_at_rank_5000 |
|---|---|---|---|---|---|
| 49,822 | 261,706 | 1 | 1,000 | 1,000 | 45,881 |

### Top 1,000 candidates: data gaps

```sql
select count(*) as movies,
  count(*) filter (where start_year is null) as missing_year,
  count(*) filter (where start_year_invalid_flag) as invalid_year,
  count(*) filter (where genres_raw is null) as missing_genre,
  count(*) filter (where runtime_minutes is null) as missing_runtime,
  count(*) filter (where is_adult) as adult,
  min(start_year) as earliest_year, max(start_year) as latest_year,
  min(runtime_minutes) as min_runtime, max(runtime_minutes) as max_runtime
from (select * from scope where scope_rank <= 1000)
```

| movies | missing_year | invalid_year | missing_genre | missing_runtime | adult | earliest_year | latest_year | min_runtime | max_runtime |
|---|---|---|---|---|---|---|---|---|---|
| 1,000 | 0 | 0 | 0 | 0 | 0 | 1936 | 2026 | 76 | 242 |

### Top 1,000: genres per movie

```sql
select coalesce(len(string_split(genres_raw, ',')), 0) as genres_per_movie, count(*) as movies
from (select * from scope where scope_rank <= 1000) group by 1 order by 1
```

| genres_per_movie | movies |
|---|---|
| 1 | 53 |
| 2 | 208 |
| 3 | 739 |

### Top 1,000: movies per genre (a movie counts in each of its genres)

```sql
select coalesce(g, 'Unknown') as genre, count(*) as movies, count(*) < 30 as below_30
from (select unnest(coalesce(string_split(genres_raw, ','), [null])) as g from (select * from scope where scope_rank <= 1000))
group by 1 order by 2 desc, 1
```

| genre | movies | below_30 |
|---|---|---|
| Drama | 443 | 0 |
| Action | 392 | 0 |
| Adventure | 350 | 0 |
| Comedy | 274 | 0 |
| Thriller | 189 | 0 |
| Crime | 180 | 0 |
| Sci-Fi | 177 | 0 |
| Fantasy | 118 | 0 |
| Mystery | 111 | 0 |
| Romance | 96 | 0 |
| Horror | 92 | 0 |
| Animation | 74 | 0 |
| Biography | 58 | 0 |
| Family | 45 | 0 |
| War | 26 | 1 |
| History | 19 | 1 |
| Music | 13 | 1 |
| Sport | 13 | 1 |
| Western | 8 | 1 |
| Musical | 7 | 1 |
| Film-Noir | 1 | 1 |

### Top 1,000: movies per decade

```sql
select coalesce((start_year // 10 * 10)::varchar || 's', 'missing year') as decade, count(*) as movies, count(*) < 30 as below_30
from (select * from scope where scope_rank <= 1000) group by 1 order by 1
```

| decade | movies | below_30 |
|---|---|---|
| 1930s | 3 | 1 |
| 1940s | 4 | 1 |
| 1950s | 9 | 1 |
| 1960s | 12 | 1 |
| 1970s | 20 | 1 |
| 1980s | 49 | 0 |
| 1990s | 133 | 0 |
| 2000s | 306 | 0 |
| 2010s | 374 | 0 |
| 2020s | 90 | 0 |

### Top 1,000: starting IMDb bands (research R-10)

Band labels are prefixed with their display order. TMDB votes bands are profiled in T051.

```sql
select 'imdb_rating' as dimension, band, count(*) as movies from (
  select case when imdb_rating < 6.0 then '1 <6.0' when imdb_rating < 7.0 then '2 6.0-6.9'
              when imdb_rating < 8.0 then '3 7.0-7.9' else '4 8.0+' end as band from (select * from scope where scope_rank <= 1000)) group by all
union all
select 'imdb_votes', band, count(*) from (
  select case when imdb_votes < 100000 then '1 <100k' when imdb_votes < 250000 then '2 100k-249k'
              when imdb_votes < 500000 then '3 250k-499k' when imdb_votes < 1000000 then '4 500k-999k'
              else '5 1M+' end as band from (select * from scope where scope_rank <= 1000)) group by all
union all
select 'runtime', band, count(*) from (
  select case when runtime_minutes is null then '5 Unknown' when runtime_minutes < 90 then '1 <90'
              when runtime_minutes < 120 then '2 90-119' when runtime_minutes < 150 then '3 120-149'
              else '4 150+' end as band from (select * from scope where scope_rank <= 1000)) group by all
order by 1, 2
```

| dimension | band | movies |
|---|---|---|
| imdb_rating | 1 <6.0 | 25 |
| imdb_rating | 2 6.0-6.9 | 242 |
| imdb_rating | 3 7.0-7.9 | 506 |
| imdb_rating | 4 8.0+ | 227 |
| imdb_votes | 3 250k-499k | 605 |
| imdb_votes | 4 500k-999k | 303 |
| imdb_votes | 5 1M+ | 92 |
| runtime | 1 <90 | 40 |
| runtime | 2 90-119 | 454 |
| runtime | 3 120-149 | 396 |
| runtime | 4 150+ | 110 |

### Top 1,000: IMDb rating and votes percentiles (to help choose band edges)

```sql
select unnest([0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]) as percentile,
  unnest(quantile_cont(imdb_rating, [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])) as imdb_rating,
  unnest(quantile_disc(imdb_votes, [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])) as imdb_votes,
  unnest(quantile_disc(runtime_minutes, [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])) as runtime_minutes
from (select * from scope where scope_rank <= 1000)
```

| percentile | imdb_rating | imdb_votes | runtime_minutes |
|---|---|---|---|
| 0.00 | 2.2 | 261,706 | 76 |
| 0.10 | 6.5 | 280,992 | 95 |
| 0.25 | 6.9 | 319,952 | 107 |
| 0.50 | 7.4 | 430,444 | 120 |
| 0.75 | 7.9 | 658,530 | 135 |
| 0.90 | 8.2 | 980,678 | 151 |
| 1.00 | 9.3 | 3,276,543 | 242 |

### Band options compared at scope 1,000 and 5,000

Bands with no movies are not listed. One query per option, built like this (shown for IMDb votes, option A):

```sql
select 'imdb_votes' as dimension, 'A' as option, case when imdb_votes < 300000 then '1 <300k' when imdb_votes < 500000 then '2 300k-499k' when imdb_votes < 1000000 then '3 500k-999k' else '4 1M+' end as band, count(*) filter (where scope_rank <= 1000) as scope_1000, count(*) filter (where scope_rank <= 5000) as scope_5000 from scope where scope_rank <= 5000 group by all
```

| dimension | option | band | scope_1000 | scope_5000 |
|---|---|---|---|---|
| imdb_rating | A | 1 <6.5 | 89 | 1,676 |
| imdb_rating | A | 2 6.5-6.9 | 178 | 1,058 |
| imdb_rating | A | 3 7.0-7.4 | 249 | 1,046 |
| imdb_rating | A | 4 7.5-7.9 | 257 | 775 |
| imdb_rating | A | 5 8.0+ | 227 | 445 |
| imdb_rating | B | 1 <6.5 | 89 | 1,676 |
| imdb_rating | B | 2 6.5-7.4 | 427 | 2,104 |
| imdb_rating | B | 3 7.5-8.4 | 434 | 1,155 |
| imdb_rating | B | 4 8.5+ | 50 | 65 |
| imdb_rating | R-10 start | 1 <6.0 | 25 | 799 |
| imdb_rating | R-10 start | 2 6.0-6.9 | 242 | 1,935 |
| imdb_rating | R-10 start | 3 7.0-7.9 | 506 | 1,821 |
| imdb_rating | R-10 start | 4 8.0+ | 227 | 445 |
| imdb_votes | A | 1 <300k | 172 | 4,172 |
| imdb_votes | A | 2 300k-499k | 433 | 433 |
| imdb_votes | A | 3 500k-999k | 303 | 303 |
| imdb_votes | A | 4 1M+ | 92 | 92 |
| imdb_votes | B | 1 <350k | 335 | 4,335 |
| imdb_votes | B | 2 350k-499k | 270 | 270 |
| imdb_votes | B | 3 500k-749k | 201 | 201 |
| imdb_votes | B | 4 750k-999k | 102 | 102 |
| imdb_votes | B | 5 1M+ | 92 | 92 |
| imdb_votes | R-10 start | 1 <100k | 0 | 2,221 |
| imdb_votes | R-10 start | 2 100k-249k | 0 | 1,716 |
| imdb_votes | R-10 start | 3 250k-499k | 605 | 668 |
| imdb_votes | R-10 start | 4 500k-999k | 303 | 303 |
| imdb_votes | R-10 start | 5 1M+ | 92 | 92 |


---

# Profiling: TMDB data (T051)

**Snapshot**: `data/current`, snapshot date 2026-12-27, from the full `rebuild --fresh` of
2026-12-27 (steps 1–9 including CSV export and report; exit 0 in 8 min 40 s; 1,000 TMDB lookups,
0 failed; dbt 24/24 at step 3 and 191/191 at step 6).

Every result below comes from a DuckDB aggregate query against `data/current/warehouse.duckdb`,
over the 1,000 in-scope movies (`int_movie_comparison`), joined to `stg_tmdb_movies` where
needed. The only row lists are the one movie under 1,000 TMDB votes and 10 title examples.

## Summary

- **Lookups are clean**: all 1,000 found, each with exactly 1 TMDB movie result; no errors, no
  missing TMDB rating, no invalid release date. So `no_tmdb_match`, `no_tmdb_rating`,
  `tmdb_lookup_failed` and `multiple_tmdb_results` are all 0 in the default run.
- **TMDB votes are high**: median 8,669, 1st percentile 3,101. Only one movie is under 1,000:
  *The Kashmir Files* (2022) with 116 TMDB votes against 580,634 IMDb votes, and a signed gap of
  +1.2.
- **The thresholds never trigger at scope 1,000**: nothing is below the exclusion minimum (1)
  or the low-votes threshold (100); the lowest count, 116, sits just above it.
- **The TMDB votes band `<1k` holds 1 movie**, so it is always a flagged small group with a
  one-movie average (1.2). Option A (`<2.5k`) only raises it to 3.
- **Title mismatches (21) are naming differences, not wrong matches**: matching is by IMDb ID,
  and the differences are subtitles ("Star Wars: Episode V - The Empire Strikes Back" vs "The
  Empire Strikes Back"), regional titles ("Sorcerer's Stone" vs "Philosopher's Stone") and
  punctuation. 5 differ only in case or punctuation.
- **Year mismatches (20) are release-date differences**: 19 movies are one year later on TMDB, 1
  is two years later.
- **TMDB rounding (FR-011)**: 963 of 1,000 raw TMDB ratings have more than one decimal; rounding
  moves them by 0.024 on average and at most 0.05.

## Proposals for the user (defaults unchanged until approved)

1. **TMDB votes bands**: replace `<1k, 1k-4.9k, 5k-9.9k, 10k+` with option B,
   `<5k, 5k-9.9k, 10k-19.9k, 20k+` (141 / 458 / 319 / 82 movies). No band is a small group, and
   the bands split the busy upper range, which the current default lumps into one `10k+` band of
   401. **Recommended.**
2. **Low-votes threshold (FR-012, default 100)**: keep 100. Raising it to 500 would flag exactly
   one movie (*The Kashmir Files*) at scope 1,000, but the spec fixes the default at 100, and
   at larger scopes the flag already does its job. The movie stays visible in the largest-gaps
   list either way.
3. **Exclusion minimum (FR-013, default 1)**: keep 1. Nothing is near it.
4. **Title and year mismatch rules**: keep as they are (flag, IMDb value wins). The 41 flags are
   expected naming and release-date differences.

### Decided (user, 2026-12-27)

- TMDB votes bands: option B, `<5k, 5k-9.9k, 10k-19.9k, 20k+`, is now the default in
  `dbt/dbt_project.yml`.
- Low-votes threshold 100, exclusion minimum 1 and the mismatch rules are kept.

## Queries and results (TMDB)
### Lookup status and number of TMDB results (in scope)

```sql
select t.lookup_status, t.tmdb_result_count, count(*) as movies from int_movie_comparison c join stg_tmdb_movies t using (imdb_id) group by all order by all
```

| lookup_status | tmdb_result_count | movies |
|---|---|---|
| found | 1 | 1000 |

### Lookup errors recorded (in scope)

```sql
select count(*) filter (where t.error is not null) as with_error, count(*) filter (where t.tmdb_rating_raw is null) as no_tmdb_rating, count(*) filter (where t.release_date_invalid_flag) as invalid_release_date from int_movie_comparison c join stg_tmdb_movies t using (imdb_id)
```

| with_error | no_tmdb_rating | invalid_release_date |
|---|---|---|
| 0 | 0 | 0 |

### TMDB votes: percentiles (analysed movies)

```sql
select min(tmdb_votes) as min, quantile_disc(tmdb_votes, 0.01) as p01, quantile_disc(tmdb_votes, 0.05) as p05, quantile_disc(tmdb_votes, 0.10) as p10, quantile_disc(tmdb_votes, 0.25) as p25, quantile_disc(tmdb_votes, 0.50) as median, quantile_disc(tmdb_votes, 0.75) as p75, quantile_disc(tmdb_votes, 0.90) as p90, max(tmdb_votes) as max from int_movie_comparison where is_analysed
```

| min | p01 | p05 | p10 | p25 | median | p75 | p90 | max |
|---|---|---|---|---|---|---|---|---|
| 116 | 3101 | 4071 | 4581 | 6121 | 8669 | 13020 | 18858 | 42438 |

### TMDB votes near the exclusion (1) and low-votes (100) limits

```sql
select count(*) filter (where tmdb_votes < 1) as below_1, count(*) filter (where tmdb_votes < 100) as below_100, count(*) filter (where tmdb_votes < 250) as below_250, count(*) filter (where tmdb_votes < 500) as below_500, count(*) filter (where tmdb_votes < 1000) as below_1000, count(*) filter (where tmdb_votes < 2000) as below_2000 from int_movie_comparison where is_analysed
```

| below_1 | below_100 | below_250 | below_500 | below_1000 | below_2000 |
|---|---|---|---|---|---|
| 0 | 0 | 1 | 1 | 1 | 2 |

### Movies with fewer than 1,000 TMDB votes

```sql
select imdb_id, title, release_year, imdb_votes, tmdb_votes, imdb_rating, tmdb_rating, signed_gap from int_movie_comparison where is_analysed and tmdb_votes < 1000 order by tmdb_votes
```

| imdb_id | title | release_year | imdb_votes | tmdb_votes | imdb_rating | tmdb_rating | signed_gap |
|---|---|---|---|---|---|---|---|
| tt10811166 | The Kashmir Files | 2022 | 580634 | 116 | 8.4 | 7.2 | 1.2 |

### TMDB votes bands: current default and options

```sql
with a as (select tmdb_votes v, absolute_gap g from int_movie_comparison where is_analysed), opts as ( select 'current' as opt, case when v < 1000 then '1 <1k' when v < 5000 then '2 1k-4.9k' when v < 10000 then '3 5k-9.9k' else '4 10k+' end as band, g from a union all select 'A', case when v < 2500 then '1 <2.5k' when v < 5000 then '2 2.5k-4.9k' when v < 10000 then '3 5k-9.9k' else '4 10k+' end, g from a union all select 'B', case when v < 5000 then '1 <5k' when v < 10000 then '2 5k-9.9k' when v < 20000 then '3 10k-19.9k' else '4 20k+' end, g from a ) select opt, band, count(*) as movies, round(avg(g), 4) as avg_absolute_gap from opts group by all order by opt, band
```

| opt | band | movies | avg_absolute_gap |
|---|---|---|---|
| A | 1 <2.5k | 3 | 1.2 |
| A | 2 2.5k-4.9k | 138 | 0.2362 |
| A | 3 5k-9.9k | 458 | 0.1996 |
| A | 4 10k+ | 401 | 0.2204 |
| B | 1 <5k | 141 | 0.2567 |
| B | 2 5k-9.9k | 458 | 0.1996 |
| B | 3 10k-19.9k | 319 | 0.2191 |
| B | 4 20k+ | 82 | 0.2256 |
| current | 1 <1k | 1 | 1.2 |
| current | 2 1k-4.9k | 140 | 0.25 |
| current | 3 5k-9.9k | 458 | 0.1996 |
| current | 4 10k+ | 401 | 0.2204 |

### Title mismatches: kind of difference

```sql
with m as ( select title, tmdb_title, regexp_replace(lower(title), '[^a-z0-9]', '', 'g') as a, regexp_replace(lower(tmdb_title), '[^a-z0-9]', '', 'g') as b from int_movie_comparison where title_mismatch_flag) select case when a = b then 'case or punctuation only' when contains(a, b) or contains(b, a) then 'one title contains the other' else 'different wording' end as kind, count(*) as movies from m group by all order by movies desc
```

| kind | movies |
|---|---|
| one title contains the other | 9 |
| different wording | 7 |
| case or punctuation only | 5 |

### Title mismatches: examples (10 of them)

```sql
select title as imdb_title, tmdb_title from int_movie_comparison where title_mismatch_flag order by scope_rank limit 10
```

| imdb_title | tmdb_title |
|---|---|
| Star Wars: Episode V - The Empire Strikes Back | The Empire Strikes Back |
| Star Wars: Episode VI - Return of the Jedi | Return of the Jedi |
| Star Wars: Episode VII - The Force Awakens | Star Wars: The Force Awakens |
| Harry Potter and the Sorcerer's Stone | Harry Potter and the Philosopher's Stone |
| Guardians of the Galaxy: Vol. 2 | Guardians of the Galaxy Vol. 2 |
| Star Wars: Episode VIII - The Last Jedi | Star Wars: The Last Jedi |
| Star Wars: Episode IX - The Rise of Skywalker | Star Wars: The Rise of Skywalker |
| Glass Onion | Glass Onion: A Knives Out Mystery |
| The 40-Year-Old Virgin | The 40 Year-Old Virgin |
| Die Hard with a Vengeance | Die Hard: With a Vengeance |

### Year mismatches: TMDB year minus IMDb year

```sql
select tmdb_release_year - release_year as difference, count(*) as movies from int_movie_comparison where year_mismatch_flag group by all order by all
```

| difference | movies |
|---|---|
| 1 | 19 |
| 2 | 1 |

### TMDB rating rounding (FR-011): raw decimals and effect

```sql
select count(*) as analysed, count(*) filter (where tmdb_rating_raw <> round(tmdb_rating_raw, 1)) as raw_has_more_than_1_decimal, round(avg(abs(tmdb_rating_raw - tmdb_rating)), 4) as avg_rounding_shift, max(abs(tmdb_rating_raw - tmdb_rating)) as max_rounding_shift from int_movie_comparison c join stg_tmdb_movies t using (imdb_id) where c.is_analysed
```

| analysed | raw_has_more_than_1_decimal | avg_rounding_shift | max_rounding_shift |
|---|---|---|---|
| 1000 | 963 | 0.0244 | 0.050000000 |
