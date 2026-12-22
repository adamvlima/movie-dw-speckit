# Build notes

## Questions the project should answer
- Do IMDb voters and TMDB voters agree? Where do they diverge most, by genre or decade?
- Budget vs. revenue vs. audience rating: does spending buy good reviews?
- Directors with the most consistent ratings across their careers
- Top movies and actors for each platform (define "top": rating? votes? minimum votes?)
- How do the top movies relate to Academy Awards?
  - Second feature, via Wikidata (joins on IMDb/TMDB ID), not Wikipedia scraping

## Constitution draft

- Layers and naming:
  - Layers are raw, staging, intermediate and marts, with prefixes raw_, stg_, int_ and mart_
  - Dependencies flow one way: staging reads only from raw, intermediate only from staging, marts only from intermediate (or staging)
  - Every model has a description, and every column a description, in its schema.yml

- Testing:
  - Every model has a tested primary key (unique and not_null)
  - Foreign keys between models are tested with relationships
  - Ratings must be between 1 and 10
  - Titles must not be null in staging; dates and ratings may be null in staging but are required where a mart needs them
  - The agent never weakens, skips or deletes a test to make it pass

- Messy data (\N, blanks, dates, duplicates):
  - Staging: \N and empty strings become NULL; string fields are trimmed on both sides
  - Staging: exactly one row per source ID (IMDb ID or TMDB ID); duplicates are removed with a documented rule
  - Staging: dates and years must be valid and not in the future; invalid values become NULL and are flagged, not silently dropped
  - Staging: a TMDB rating of 0 with no votes means "no rating" and becomes NULL
  - Intermediate: movies from different sources are matched on IMDb ID, never on title
  - IMDb is the source of truth for title and release year; when IMDb and TMDB disagree, IMDb wins and the disagreement is flagged
  - Rows that fail to match are reported in an unmatched model or count, never dropped silently

- Reproducibility:
  - DuckDB only, no cloud services
  - Python and dbt versions are pinned with uv
  - One documented command rebuilds the whole project from scratch
  - Raw data lives in a gitignored folder and is fetched by scripts
  - API keys (TMDB) come from environment variables and are never committed

- Data and licensing:
  - Sources are IMDb non-commercial datasets, TMDB and Wikidata
  - Raw data is never committed; the repo contains download and ingestion scripts only
  - Every source is credited in the README (TMDB attribution is required; IMDb data is for personal, non-commercial use)

- Agent rules (what it must never do without asking):
  - Never commit or push without asking
  - Never delete or overwrite raw data files or the DuckDB database file without asking
  - Never add a new dependency without asking
  - Never load a full raw IMDb file into the conversation; use samples
  - Stay within the scope of the current spec

## Build log
### 2026-12-18 - Day 0
- Ran specify init in the wrong folder twice before finding the right one (cd failed because the clone hadn't happened)
- Commands are skills with hyphens: /speckit-constitution, not the dotted form in older docs
- Only .claude/ and .specify/ were added; nothing dbt-related
- Decided awards will be a second feature, sourced from Wikidata instead of scraping Wikipedia

### 2026-12-18 - Decisions before the first spec
- Constitution v1.0.0 was generated from my notes without me passing any input; the agent found NOTES.md on its own
- Dropped MovieLens: IMDb + TMDB only, joined on IMDb ID (not title)
- IMDb is the source of truth when sources disagree
- First spec = thin slice (IMDb vs TMDB ratings, genres, decades); actors, directors and awards come as later specs
- Movie scope (type + minimum votes) is defined once and reused by every later spec

### 2026-12-21 - Constitution v1.1.0
- Changed: staging titles may be null if the source record was looked up but not found, as long as the row has an IMDb ID
- Why: TMDB lookups with no match have no title, and I wanted one TMDB staging model, not two
- Why 1.1.0 (minor): one rule narrowed with an exception; no principle removed or redefined

### 2026-12-22 - Constitution v2.0.0
- Changed: raw models are a plain copy of the source with no data tests; testing (keys, relationships, 1-10 ratings) starts at staging
- Why: raw should mirror what arrives; our work and checks begin in staging (came from /speckit-analyze findings C1, C2)
- Why 2.0.0 (major): Principle II redefined; raw tests that v1.1.0 required are now forbidden, so not backward compatible
