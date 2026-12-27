# Feature Specification: IMDb vs TMDB Rating Gap

**Feature Branch**: `001-imdb-tmdb-rating-gap`

**Created**: 2026-12-21

**Status**: Draft

**Input**: User description: "Goal: understand whether IMDb voters and TMDB voters agree on how good a movie is, and if not, how big the gap is. Who uses it: Business Analyst. Scope: movies only; IMDb is the master list (movies with at least 1,000 IMDb votes); from those, the 1,000 with the most IMDb votes (configurable); each matched to TMDB, TMDB vote count kept and low-vote movies flagged; unmatched movies excluded and reported; ratings are a dated snapshot. Gap = IMDb rating minus TMDB rating, signed and absolute. Questions: overall agreement; divergence by genre and decade; other patterns. Multi-genre movies count in each genre; decade from IMDb release year; small groups flagged. Exclusions and missing genre/year reported; IMDb wins on disagreements. Complete source data retained for later specs (directors, actors, awards, budget, revenue — not delivered here). Success: every in-scope movie is in the result or the excluded report, and counts reconcile."

## Clarifications

### Session 2026-12-21

- Q: Should matched movies with few TMDB votes be dropped from the analysis or kept with a flag? → A: Two separate limits. Movies with no TMDB votes are excluded. Movies with fewer than 100 TMDB votes stay in the analysis and are flagged.
- Q: Below how many movies is a summary group flagged as small? → A: Below 30 movies.
- Q: What does "movies only" mean? → A: IMDb's feature-film type only. TV movies, videos and shorts are left out.
- Q: How are ties at the scope limit (position 1,000) broken? → A: By IMDb ID (ascending), and nothing else.
- Q: How are analysed movies with a missing genre or year handled? → A: Missing genre: the movie stays in the analysis and is grouped as "Unknown" in the genre summary. Missing year: revised during planning (see below).
- Q: Should the TMDB rating be rounded to one decimal place before the gap is calculated? → A: Yes. TMDB is rounded to one decimal place (as IMDb shows its rating), so the gap has one decimal place.
- Q: What happens if the TMDB lookup itself fails for a movie? → A: Retry; if it still fails, exclude the movie with reason "TMDB lookup failed" and let the run finish, but stop the run with an error if more than 5% of lookups fail.
- Q: How will the Business Analyst open and read the results? → A: All three: tables in the local database, a CSV copy of each result and report, and one generated report document with summaries and charts, all produced on every run.
- Q: When the data is fetched again later, should the new snapshot replace the previous one or be kept alongside it? → A: Replace. Only the latest snapshot is kept, and its date is recorded.
- Q: (Planning) How are in-scope movies with a missing or invalid release year handled? → A: The year may be empty in staging, but such movies are filtered out in intermediate: they are excluded with reason "missing release year" and reported, never dropped silently. This replaces the earlier "Unknown decade" answer.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Overall agreement between IMDb and TMDB (Priority: P1)

A Business Analyst wants to know, for the most-voted movies on IMDb, how closely IMDb and TMDB
ratings match. They look at one summary of the rating gap across all analysed movies and can drill
into the per-movie list to see each movie's two ratings, the signed gap and the absolute gap.

**Why this priority**: This is the core question of the feature. Without the matched movie list
and the overall gap summary, none of the other questions can be answered.

**Independent Test**: Build the movie scope, match it to TMDB, and check that the analyst can read
an overall summary (number of movies, average signed gap, average absolute gap, spread of the gap,
correlation of the two ratings, share of movies within ±0.5 and ±1.0 points) and a per-movie list
with both ratings and both gaps.

**Acceptance Scenarios**:

1. **Given** a movie rated 8.0 on IMDb and 7.5 on TMDB, **When** the analyst looks it up in the
   per-movie result, **Then** its signed gap is +0.5 (IMDb rates higher) and its absolute gap is 0.5.
2. **Given** a movie rated 6.8 on IMDb and 7.3 on TMDB, **When** the analyst looks it up, **Then**
   its signed gap is −0.5 (TMDB rates higher) and its absolute gap is 0.5.
3. **Given** the full analysed set, **When** the analyst opens the overall summary, **Then** they
   see the movie count, average and median of the signed gap, average absolute gap, the spread of
   the gap, the correlation between the two ratings, the share of movies where each platform rates
   higher, and the snapshot date of the ratings.
4. **Given** a movie with few TMDB votes, **When** the analyst views it in the per-movie result,
   **Then** it carries a visible low-TMDB-votes flag and its TMDB vote count.

---

### User Story 2 - Divergence by genre and by decade (Priority: P2)

The analyst wants to see where the two platforms disagree most: which genres and which decades
show the largest gaps, and in which direction.

**Why this priority**: This is the second explicit question and the main business insight beyond
the headline number. It depends on Story 1's matched data.

**Independent Test**: Using the analysed movie set, produce one summary per genre and one per
decade, each with movie count, average signed gap, average absolute gap and a small-group flag;
verify that genres and decades can be ranked by gap.

**Acceptance Scenarios**:

1. **Given** a movie tagged Action, Comedy and Drama, **When** the genre summary is built, **Then**
   the movie counts once in each of those three genres.
2. **Given** a movie with IMDb release year 1994, **When** the decade summary is built, **Then** it
   counts in the 1990s.
3. **Given** a genre or decade with fewer movies than the small-group threshold, **When** the
   analyst reads its summary row, **Then** the row is flagged as a small group whose averages are
   noisy.
4. **Given** the genre and decade summaries, **When** the analyst sorts by average absolute gap,
   **Then** the groups with the largest disagreement appear first, with their signed gap showing
   which platform rates higher.

---

### User Story 3 - Other divergence patterns (Priority: P3)

The analyst wants to check whether the gap follows other patterns in the in-scope data, beyond
genre and decade.

**Why this priority**: Useful exploratory insight, but the feature delivers its main value without
it.

**Independent Test**: Produce gap summaries for each additional dimension listed in FR-019 and
verify each has counts, signed and absolute averages, and small-group flags.

**Acceptance Scenarios**:

1. **Given** the analysed set, **When** the analyst views the gap by IMDb rating band, **Then** they
   can see whether highly rated and poorly rated movies show different gaps.
2. **Given** the analysed set, **When** the analyst views the gap by IMDb vote-count band and by
   TMDB vote-count band, **Then** they can see whether popularity on either platform relates to the
   gap.
3. **Given** the analysed set, **When** the analyst views the movies with the largest positive and
   largest negative gaps, **Then** they see a ranked list of the strongest disagreements in each
   direction.

---

### User Story 4 - Exclusion and reconciliation report (Priority: P1)

The analyst needs to trust the numbers. They want to see every movie that was in scope but left
out of the analysis, with the reason, and confirm that the counts add up.

**Why this priority**: The success criterion of the feature is reconciliation. A result that
silently drops movies cannot be trusted, so this ships together with Story 1.

**Independent Test**: For a scope of N movies, check that analysed + excluded = N, that every
excluded movie has exactly one primary reason, and that counts per reason are shown.

**Acceptance Scenarios**:

1. **Given** an in-scope IMDb movie with no TMDB match, **When** the run completes, **Then** the
   movie appears in the excluded report with reason "no TMDB match" and not in the analysis.
2. **Given** an in-scope movie matched to TMDB but with no TMDB rating, **When** the run completes,
   **Then** it appears in the excluded report with reason "no TMDB rating".
3. **Given** a completed run, **When** the analyst opens the reconciliation summary, **Then** it
   shows the scope size, the analysed count, the excluded count by reason, and confirms
   analysed + excluded = scope size.
4. **Given** a run in which a few TMDB lookups fail after retries (5% of the scope or fewer),
   **When** the run completes, **Then** those movies appear in the excluded report with reason
   "TMDB lookup failed"; **and given** more than 5% fail, **Then** the run stops with an error.
5. **Given** an in-scope movie with no valid IMDb release year, **When** the run completes, **Then**
   it appears in the excluded report with reason "missing release year".
6. **Given** analysed movies with no genre, **When** the run completes, **Then** the report shows
   how many movies are affected and that they are grouped as "Unknown".

---

### Edge Cases

- **No TMDB match**: the movie is excluded with reason "no TMDB match"; the final analysed count may
  be below the scope limit.
- **Several TMDB records point to the same IMDb movie**: one TMDB record is kept by a documented
  rule; the duplicate is reported.
- **TMDB rating missing, or zero with no votes**: treated as "no rating"; the movie is excluded
  with reason "no TMDB rating".
- **TMDB votes below the exclusion minimum**: excluded with reason "too few TMDB votes". This
  reason only applies when the exclusion minimum is set above 1. With the default of 1, a movie
  with no TMDB votes also has a TMDB rating of 0, which counts as "no rating", so it is excluded
  with reason "no TMDB rating" (earlier in the reason order).
- **TMDB votes above the exclusion minimum but below the low-votes threshold**: kept in the
  analysis and flagged as low-TMDB-votes.
- **IMDb rating missing**: cannot occur for in-scope movies (scope requires ≥1,000 IMDb votes), but
  if it does the movie is excluded with reason "no IMDb rating".
- **Missing genre**: the movie stays in the overall analysis and is counted under an "Unknown"
  genre group in the genre summary; the count is reported.
- **Missing or invalid release year**: the movie is excluded with reason "missing release year";
  the count is reported.
- **IMDb rating without an IMDb title** (an ID in the ratings file that is not in the titles
  file, e.g. a removed or merged title, or the two files refreshed out of step): the rating is
  kept in the raw data but left out of the cleaned ratings, because such a title can never be in
  scope; the count is reported in the data-quality report. If more than 0.5% of ratings
  (configurable) have no title, the download is treated as broken and the run stops before any
  TMDB request. Found on 2026-12-22: 9 such ratings, each with at most 92 votes; on 2026-12-27:
  52 (about 0.003%).
- **Special characters in a title** (tabs, newlines, other control characters, zero-width
  characters or non-breaking spaces): removed at the ends; inside a title, zero-width characters
  are removed and each run of the others becomes one space. The number of in-scope movies whose
  title needed this is reported in the data-quality report; ordinary leading or trailing spaces
  are trimmed without being counted. None were found on 2026-12-27.
- **Title or year differs between IMDb and TMDB**: the IMDb value is used and the disagreement is
  flagged on the movie.
- **Ties at the scope boundary** (several movies with the same IMDb vote count at position 1,000):
  ties are broken by IMDb identifier (ascending) only, so the scope is exactly the
  configured size.
- **Fewer eligible movies than the scope limit**: the scope contains all eligible movies and the
  report shows the actual scope size.
- **A movie with multiple exclusion reasons**: it is reported once, under the first reason in a
  fixed order (no IMDb rating → missing release year → TMDB lookup failed → no TMDB match → no TMDB
  rating → too few TMDB votes).
- **TMDB lookup fails** (service unavailable or retries exhausted): the movie is excluded with reason
  "TMDB lookup failed", not "no TMDB match". If more than 5% of lookups fail, the run stops with
  an error and no results are published.

## Requirements *(mandatory)*

### Functional Requirements

**Scope**

- **FR-001**: The system MUST treat the IMDb datasets as the master list and include only titles
  that IMDb classifies as feature films (TV series, episodes, TV movies, shorts, videos and video
  games are out of scope).
- **FR-002**: The system MUST keep only movies with at least 1,000 IMDb votes as eligible.
- **FR-003**: From the eligible movies, the system MUST select the movies with the most IMDb votes,
  up to a configurable limit (default 1,000). Ties at the limit are broken by IMDb identifier
  (ascending) only.
- **FR-004**: The scope definition (movie type, minimum IMDb votes, limit) MUST be defined once and
  be reusable by later features.
- **FR-005**: The system MUST record the date of the ratings snapshot and show it with every result
  and report. Only one snapshot is kept: a new fetch replaces the previous snapshot's source data
  and results.

**Matching**

- **FR-006**: Each in-scope movie MUST be matched to TMDB by IMDb identifier, never by title.
- **FR-007**: The system MUST keep each matched movie's TMDB rating and TMDB vote count.
- **FR-008**: When IMDb and TMDB disagree on title or release year, the IMDb value MUST be used and
  the disagreement MUST be flagged.
- **FR-026**: A TMDB lookup that fails after retries (service unavailable or retries exhausted)
  MUST be kept separate from "no TMDB match": the movie is excluded with reason "TMDB lookup
  failed". If the share of failed lookups exceeds a configurable limit (default: 5% of the scope),
  the run MUST stop with an error and publish no results.

**Gap calculation**

- **FR-009**: For each analysed movie the system MUST calculate the signed gap as IMDb rating minus
  TMDB rating, so a positive value means IMDb rates higher and a negative value means TMDB rates
  higher.
- **FR-010**: For each analysed movie the system MUST also provide the absolute gap.
- **FR-011**: Both ratings MUST be compared on their native 0–10 / 1–10 scale without rescaling.
  The TMDB rating MUST be rounded to one decimal place (half away from zero) before the gap is
  calculated, so signed and absolute gaps have one decimal place. The unrounded TMDB rating is
  kept in the retained source data.

**Flags and thresholds**

- **FR-012**: The system MUST flag analysed movies whose TMDB vote count is below a configurable
  low-votes threshold (default: 100 votes).
- **FR-013**: The system MUST exclude movies whose TMDB vote count is below a configurable exclusion
  minimum (default: 1 vote, i.e. only movies with no TMDB votes are excluded). With this default,
  those movies are reported under "no TMDB rating" (see Edge Cases); "too few TMDB votes" applies
  only when the minimum is raised above 1.
- **FR-014**: The system MUST flag any summary group (genre, decade or other dimension) with fewer
  movies than a configurable small-group threshold (default: 30 movies).

**Analysis outputs**

- **FR-015**: The system MUST provide a per-movie result containing, at least: IMDb identifier,
  title and release year (from IMDb), decade, genres, IMDb rating and vote count, TMDB rating and
  vote count, signed gap, absolute gap, and all flags.
- **FR-016**: The system MUST provide an overall summary with: movie count, average and median
  signed gap, average absolute gap, spread of the signed gap (standard deviation and range),
  correlation between the two ratings, share of movies where IMDb rates higher / TMDB rates higher /
  they are equal, share of movies within ±0.5 and ±1.0 points, and the snapshot date.
- **FR-017**: The system MUST provide a summary per genre, in which a movie with several genres
  counts in each of them, using IMDb genres.
- **FR-018**: The system MUST provide a summary per decade, with the decade derived from the IMDb
  release year.
- **FR-019**: The system MUST provide gap summaries for at least these additional dimensions: IMDb
  rating band, IMDb vote-count band, TMDB vote-count band, and runtime band; and a ranked list of
  the movies with the largest positive and largest negative gaps.
- **FR-020**: Every summary (FR-016 to FR-019) MUST include, per group: movie count, average signed
  gap, average absolute gap, and the small-group flag where relevant.

**Exclusions and data quality**

- **FR-021**: Every in-scope movie not analysed MUST appear in an excluded report with exactly one
  primary reason from a fixed list: no IMDb rating, missing release year, TMDB lookup failed, no
  TMDB match, no TMDB rating, too few TMDB votes.
- **FR-022**: The system MUST provide a reconciliation summary showing scope size, analysed count,
  excluded count per reason, and a check that analysed + excluded = scope size.
- **FR-023**: Analysed movies with a missing genre MUST stay in the overall analysis, be grouped as
  "Unknown" in the genre summary, and be counted in the data-quality report. In-scope movies with a
  missing or invalid IMDb release year MUST be excluded with reason "missing release year" (see
  FR-021) and counted in the data-quality report.
- **FR-024**: Duplicate or conflicting source records (e.g. several TMDB records for one IMDb
  movie) MUST be resolved by a documented rule and counted in the data-quality report.

**Delivery**

- **FR-027**: Every run MUST deliver the results in three forms, all from the same snapshot:
  (1) tables in the local database that the analyst can query; (2) a CSV copy of each result and
  report (per-movie result, overall summary, genre, decade and other-dimension summaries, largest
  gaps, excluded report, reconciliation and data-quality report); (3) one generated report
  document that presents the overall summary, the genre and decade summaries, the other-dimension
  summaries, the largest gaps in each direction and the reconciliation, with charts for the gap
  distribution and for the genre and decade gaps. Small groups and the snapshot date MUST be
  visible in every form.

**Retention**

- **FR-025**: The system MUST keep the complete source data as received (all rows and all
  columns of the IMDb datasets used, and all fields returned by TMDB for each fetched movie), and
  MUST NOT discard rows or columns before the analysis step, so later features can add directors,
  actors and awards without fetching the data again.

### Key Entities

- **Scope movie**: an IMDb movie selected by the scope rules (type, ≥1,000 votes, top-N by votes).
  Attributes: IMDb identifier, title, release year, genres, runtime, IMDb rating, IMDb vote count,
  scope rank.
- **TMDB match**: the TMDB record linked to a scope movie by IMDb identifier. Attributes: TMDB
  identifier, TMDB rating, TMDB vote count, TMDB title and year (for disagreement flags), plus all
  other TMDB fields retained for later use.
- **Rating comparison**: one row per analysed movie with both ratings, signed gap, absolute gap,
  decade and flags (low TMDB votes, title/year disagreement, missing genre).
- **Excluded movie**: a scope movie that is not analysed, with its exclusion reason.
- **Gap summary**: aggregated gap statistics for a group (overall, genre, decade, or other
  dimension), with movie count and small-group flag.
- **Snapshot**: the date the source ratings were captured, attached to every output.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of in-scope movies appear in exactly one of the analysed result or the excluded
  report; analysed + excluded equals the scope size in every run.
- **SC-002**: Every excluded movie has a reason, and the excluded counts per reason sum to the total
  excluded count.
- **SC-003**: A Business Analyst can answer "how closely do IMDb and TMDB ratings match overall?"
  from the overall summary alone, without further calculation.
- **SC-004**: A Business Analyst can name the three genres and three decades with the largest
  average absolute gap, and the direction of each, within 5 minutes of opening the results.
- **SC-005**: Every genre, decade and other-dimension group with fewer movies than the small-group
  threshold is flagged (0 unflagged small groups).
- **SC-006**: Changing the scope limit (for example from 1,000 to 5,000) requires changing one
  setting only, and the reconciliation still holds for the new scope.
- **SC-007**: Rebuilding from the same snapshot produces identical results (same movies, same gaps,
  same exclusions).
- **SC-008**: No source rows or columns are lost: the retained source data contains every row and
  column received for the snapshot.
- **SC-009**: The CSV copies and the generated report show the same numbers as the database tables
  for the same run (0 mismatches).

## Assumptions

- "Movies only" means IMDb's feature-film type; TV movies, videos and shorts are excluded. This
  can be widened later through the shared scope definition.
- IMDb ratings (1–10) and TMDB ratings (0–10) are already on comparable 10-point scales, so no
  rescaling is applied; a TMDB rating of 0 with no votes means "no rating". "Equal" ratings
  means a signed gap of exactly 0.0 after rounding.
- The phrase "without … enough votes are excluded" refers to TMDB votes, since every in-scope movie
  already has ≥1,000 IMDb votes. Two separate, configurable thresholds are used: an exclusion
  minimum (no votes → excluded) and a low-votes flag (below 100 votes → kept but flagged). Both
  were confirmed on 2026-12-21; the values may be tuned after data profiling.
- The small-group threshold is 30 movies (confirmed 2026-12-21); it may be tuned after data
  profiling.
- Genre and release year come from IMDb (source of truth). The multi-genre counting rule may be
  revisited after data profiling.
- Decades are calendar decades (1990–1999 = "1990s").
- Bands for the additional dimensions (rating, vote count, runtime) are fixed, documented ranges
  chosen after data profiling.
- The snapshot date is the date the source data was fetched; IMDb and TMDB data are fetched in the
  same run, so one snapshot date applies to both.
- Comparing snapshots over time is out of scope; a later spec can add snapshot history. Under the
  constitution, the coding agent still asks before it overwrites raw data files, even though a
  new fetch replaces the previous snapshot.
- Directors, actors, awards, budget and revenue are out of scope for this feature and will be added
  by later specs using the retained source data.
- Data sources are limited to the IMDb non-commercial datasets and TMDB, used under their terms.
