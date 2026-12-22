<!--
Sync Impact Report
- Version change: 1.1.0 → 2.0.0 (MAJOR: Principle II redefined; three rules no longer apply to
  raw models, and raw models are now forbidden from carrying data tests, which is backward
  incompatible with raw tests that v1.1.0 required)
- Modified principles:
  - II. Test Integrity (NON-NEGOTIABLE):
    - added: raw models are a copy of the source with no data tests; testing starts at staging;
      raw models still need descriptions (Principle I)
    - primary-key rule now covers staging, intermediate and mart models only
    - relationships rule now covers foreign keys between staging, intermediate and mart models
    - rating 1–10 rule now covers staging, intermediate and mart models only
    - wording fix: joined a broken line in the dates/ratings rule (no change in meaning)
- Added sections: none
- Removed sections: none
- Reason: approved by the user on 2026-12-22 after /speckit-analyze findings C1 and C2 for feature
  001-imdb-tmdb-rating-gap
- Earlier amendment: 1.0.0 → 1.1.0 (2026-12-21) allowed null staging titles for looked-up records
  that were not found, provided the row has an IMDb ID
- Follow-up TODOs: none
-->

# movie-dw-speckit Constitution

## Core Principles

### I. Layered Models and Naming

The warehouse is a dbt project organized into four layers, each with a fixed model prefix:

- `raw_` (raw), `stg_` (staging), `int_` (intermediate), `mart_` (marts).
- Dependencies MUST flow one way: staging reads only from raw; intermediate reads only from
  staging; marts read only from intermediate or staging. No model may read from a layer at or
  above its own, except intermediate models reading other intermediate models.
- Every model MUST have a description, and every column MUST have a description, in its
  `schema.yml`.

Rationale: a strict layer order keeps cleaning logic in one place and makes lineage readable.

### II. Test Integrity (NON-NEGOTIABLE)

- Raw models are a copy of the source as received and carry no data tests; data testing starts
  at staging. Raw models still need descriptions (Principle I).
- Every staging, intermediate and mart model MUST have a tested primary key (`unique` and
  `not_null`).
- Foreign keys between staging, intermediate and mart models MUST be tested with
  `relationships`.
- Every rating column in staging, intermediate and mart models MUST be tested to lie between 1
  and 10 (NULL allowed where Principle III permits it).
- Titles MUST NOT be null in staging, except in rows for a source record that was looked up but
  not found; those rows MUST have a non-null IMDb ID. Dates and ratings MAY be null in staging,
  but MUST be `not_null` in any mart that depends on them.
- The agent MUST NEVER weaken, skip, disable or delete a test to make it pass. A failing test is
  fixed in the data logic, or the test change is proposed to the user with a reason and waits for
  approval.

Rationale: tests are the only evidence that the warehouse is correct; loosening them hides bugs.

### III. Explicit Handling of Messy Data

Staging:

- `\N` and empty strings MUST become NULL; string fields MUST be trimmed on both sides.
- Each staging model MUST have exactly one row per source ID (IMDb ID or TMDB ID). Duplicates are
  removed by a rule documented in the model's description.
- Dates and years MUST be valid and not in the future. Invalid values become NULL and are flagged
  in a column; rows are not silently dropped.
- A TMDB rating of 0 with no votes means "no rating" and MUST become NULL.

Intermediate:

- Movies from different sources MUST be matched on IMDb ID, never on title.
- IMDb is the source of truth for title and release year. When IMDb and TMDB disagree, the IMDb
  value wins and the disagreement MUST be flagged.
- Rows that fail to match MUST be reported in an unmatched model or count; they are never dropped
  silently.

Rationale: every cleaning decision is visible and auditable, so analyses can account for it.

### IV. Local, Reproducible Builds

- The warehouse runs on DuckDB only; no cloud services.
- Python and dbt versions MUST be pinned with `uv`.
- One documented command MUST rebuild the whole project from scratch (fetch, ingest, build, test).
- Raw data lives in a gitignored folder and is fetched by scripts in the repo.
- API keys (e.g. TMDB) MUST come from environment variables and MUST NEVER be committed.

Rationale: anyone with the repo and an API key can reproduce the same warehouse on a laptop.

### V. Data Licensing and Attribution

- Data sources are the IMDb non-commercial datasets, TMDB and Wikidata. Adding a source requires
  a constitution amendment.
- Raw data MUST NEVER be committed; the repo contains download and ingestion scripts only.
- Every source MUST be credited in the README, including the attribution TMDB requires and a note
  that IMDb data is for personal, non-commercial use.

Rationale: the project stays within the terms of each data provider.

## Agent Operating Rules

The coding agent MUST ask the user before it:

- commits or pushes to git;
- deletes or overwrites raw data files or the DuckDB database file;
- adds a new dependency.

The agent also MUST:

- never load a full raw IMDb file into the conversation, and work from samples (e.g. `head`)
  instead;
- stay within the scope of the current spec, and raise out-of-scope work as a suggestion rather
  than doing it.

## Development Workflow and Quality Gates

- Work proceeds through Spec Kit: specify → plan → tasks → implement. Each plan MUST include a
  Constitution Check against Principles I–V and the Agent Operating Rules.
- A feature is done only when `dbt build` (models and tests) passes from a clean rebuild using the
  single documented command.
- New models MUST ship with their `schema.yml` descriptions and tests in the same change.
- Any deviation from a principle MUST be written down in the plan with its justification and
  approved by the user before implementation.

## Governance

- This constitution supersedes other practices in the repo. Where a spec, plan or task conflicts
  with it, the constitution wins until amended.
- Amendments are made with `/speckit-constitution`, approved by the user, and recorded with a
  version bump and an updated Last Amended date.
- Versioning follows semantic versioning: MAJOR for removing or redefining a principle, MINOR for
  adding a principle or section or materially expanding guidance, PATCH for clarifications and
  wording.
- Compliance is checked at the plan stage (Constitution Check) and again during review of each
  change; `/speckit-analyze` flags conflicts with the constitution as critical.

**Version**: 2.0.0 | **Ratified**: 2026-12-18 | **Last Amended**: 2026-12-22
