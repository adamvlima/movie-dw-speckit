<!--
Sync Impact Report
- Version change: 2.2.0 → 2.3.0 (MINOR: Principle I gains one narrow, stated exception to the
  layer order; every model that met 2.2.0 still meets it, so the change is backward compatible)
- Modified principles:
  - I. Layered Models and Naming: "staging reads only from raw" now allows a staging model and
    its companion model (Principle III) to read one other staging model, only to decide which
    rows are kept and which are left out. They take no other columns or logic from it, and the
    reads form no cycle (example: stg_imdb_ratings and stg_imdb_ratings_without_title semi /
    anti join stg_imdb_movies on imdb_id)
- Added sections: none
- Removed sections: none
- Reason: approved by the user on 2026-12-29. The code review that day found that both models
  have read stg_imdb_movies since 2026-12-27. The 2.1.0 companion-model amendment needed this in
  practice, but Principle I did not allow it. Reading raw_imdb_title_basics instead would repeat
  the ID cleaning and de-duplication in a second place
- Earlier amendments: 2.1.0 → 2.2.0 (2026-12-28) explicit text-cleaning rule; 2.0.0 → 2.1.0
  (2026-12-27) companion staging model for rows that can never be matched; 1.1.0 → 2.0.0
  (2026-12-22) raw models carry no data tests; 1.0.0 → 1.1.0 (2026-12-21) null staging titles
  allowed for looked-up records that were not found
- Follow-up TODOs: none
-->

# movie-dw-speckit Constitution

## Core Principles

### I. Layered Models and Naming

The warehouse is a dbt project organized into four layers, each with a fixed model prefix:

- `raw_` (raw), `stg_` (staging), `int_` (intermediate), `mart_` (marts).
- Dependencies MUST flow one way: staging reads only from raw; intermediate reads only from
  staging; marts read only from intermediate or staging. No model may read from a layer at or
  above its own, except intermediate models reading other intermediate models, and the one
  staging exception below.
- A staging model and its companion model (Principle III) MAY read one other staging model,
  only to decide which rows are kept and which are left out (for example `stg_imdb_ratings` and
  `stg_imdb_ratings_without_title` join `stg_imdb_movies` on `imdb_id`). They MUST NOT take any
  other column or logic from it, and these reads MUST NOT form a cycle.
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

- Every string field MUST be cleaned in this order:
  1. zero-width characters (U+200B to U+200D, U+FEFF) are removed;
  2. control characters (U+0000 to U+001F, including tab, newline and carriage return, and
     U+007F) and the non-breaking space (U+00A0) are each replaced by a space, a run of them
     becoming a single space;
  3. the result is trimmed on both sides;
  4. `\N` and empty results become NULL.
- Title fields MUST carry a flag marking the rows whose title needed steps 1 or 2 (ordinary
  leading or trailing spaces do not count). The number of flagged rows MUST be reported in the
  data-quality mart, and a test MUST prove that no cleaned title field still contains any of
  the characters in steps 1 and 2.
- Each source ID (IMDb ID or TMDB ID) MUST have exactly one row in its staging model or, where
  the model documents one, in that model's companion model for rows it leaves out (for example
  `stg_imdb_ratings` and `stg_imdb_ratings_without_title`). Duplicates are removed by a rule
  documented in the model's description.
- A companion model is allowed only for rows that can never be matched (for example an IMDb
  rating whose ID is not in `title.basics`). It MUST come with:
  - a singular test proving that raw distinct IDs = kept + left out, with no overlap;
  - the left-out count reported in a mart;
  - a configurable maximum share of left-out IDs that fails the build when exceeded.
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
Trimming alone would leave tabs, newlines and invisible characters inside names.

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

**Version**: 2.3.0 | **Ratified**: 2026-12-18 | **Last Amended**: 2026-12-29
