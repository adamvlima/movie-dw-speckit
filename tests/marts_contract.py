"""Column lists of every mart, in order, from contracts/marts.md (shared by the delivery tests).

Builds tiny mart tables in a DuckDB file so the CSV export and the report can be tested
without dbt or real data.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

GROUP_COLUMNS = [
    "movie_count", "avg_signed_gap", "median_signed_gap", "avg_absolute_gap",
    "share_imdb_higher", "share_tmdb_higher", "is_small_group", "snapshot_date",
]

MART_COLUMNS: dict[str, list[str]] = {
    "mart_movie_gap": [
        "imdb_id", "tmdb_id", "title", "release_year", "decade", "genres", "runtime_minutes",
        "imdb_rating", "imdb_votes", "tmdb_rating", "tmdb_votes", "signed_gap", "absolute_gap",
        "higher_on", "low_tmdb_votes_flag", "title_mismatch_flag", "year_mismatch_flag",
        "missing_genre_flag", "release_date_invalid_flag", "title_special_chars_flag", "snapshot_date",
    ],
    "mart_overall_summary": [
        "snapshot_date", "movie_count", "avg_signed_gap", "median_signed_gap", "avg_absolute_gap",
        "stddev_signed_gap", "min_signed_gap", "max_signed_gap", "rating_correlation",
        "share_imdb_higher", "share_tmdb_higher", "share_equal", "share_within_0_5",
        "share_within_1_0", "low_tmdb_votes_count",
    ],
    "mart_genre_summary": ["genre", *GROUP_COLUMNS],
    "mart_decade_summary": ["decade", "decade_start", *GROUP_COLUMNS],
    "mart_dimension_summary": ["dimension_group_key", "dimension", "band", "band_order", *GROUP_COLUMNS],
    "mart_largest_gaps": [
        "gap_rank_key", "direction", "rank", "imdb_id", "title", "release_year", "imdb_rating",
        "tmdb_rating", "signed_gap", "low_tmdb_votes_flag", "snapshot_date",
    ],
    "mart_excluded_movies": [
        "imdb_id", "title", "release_year", "scope_rank", "imdb_votes", "exclusion_reason",
        "tmdb_id", "tmdb_votes", "snapshot_date",
    ],
    "mart_reconciliation": [
        "snapshot_date", "scope_size", "analysed_count", "excluded_count",
        "excluded_no_imdb_rating", "excluded_missing_release_year", "excluded_tmdb_lookup_failed",
        "excluded_no_tmdb_match", "excluded_no_tmdb_rating", "excluded_too_few_tmdb_votes",
        "reconciles",
    ],
    "mart_data_quality": ["check_name", "affected_count", "handling", "snapshot_date"],
}

SNAPSHOT = "DATE '2026-12-22'"

# Tiny but realistic rows for each mart: decimals, a NULL, a comma and a quote in a title,
# a small group and a large one.
TINY_ROWS: dict[str, str] = {
    "mart_movie_gap": f"""
        ('tt01', 278, 'The Movie', 1994, '1990s', 'Drama', 142, 9.3::decimal(3,1), 3000000,
         8.7::decimal(3,1), 28000, 0.6::decimal(3,1), 0.6::decimal(3,1), 'IMDb', false, false, false, false, false, false, {SNAPSHOT}),
        ('tt02', 11, 'Hello, "World"', 2010, '2010s', 'Unknown', NULL, 6.8::decimal(3,1), 5000,
         7.3::decimal(3,1), 150, -0.5::decimal(3,1), 0.5::decimal(3,1), 'TMDB', false, true, false, true, false, true, {SNAPSHOT})""",
    "mart_overall_summary": f"""
        ({SNAPSHOT}, 2, 0.05::double, 0.05::decimal(4,2), 0.55::double, 0.7778::double, -0.5::decimal(3,1),
         0.6::decimal(3,1), 1.0::double, 0.5::double, 0.5::double, 0.0::double, 1.0::double, 1.0::double, 0)""",
    "mart_genre_summary": f"""
        ('Drama', 443, 0.14::double, 0.1::decimal(4,2), 0.2203::double, 0.7607::double, 0.1::double, false, {SNAPSHOT}),
        ('Western', 8, 0.2875::double, 0.3::decimal(4,2), 0.2875::double, 1.0::double, 0.0::double, true, {SNAPSHOT}),
        ('Unknown', 1, -0.5::double, -0.5::decimal(4,2), 0.5::double, 0.0::double, 1.0::double, true, {SNAPSHOT})""",
    "mart_decade_summary": f"""
        ('1990s', 1990, 133, 0.1511::double, 0.1::decimal(4,2), 0.1947::double, 0.7::double, 0.2::double, false, {SNAPSHOT}),
        ('1930s', 1930, 3, 0.3333::double, 0.3::decimal(4,2), 0.3333::double, 1.0::double, 0.0::double, true, {SNAPSHOT})""",
    "mart_dimension_summary": f"""
        ('imdb_rating_band|<6.5', 'imdb_rating_band', '<6.5', 1, 89, -0.2528::double, -0.2::decimal(4,2), 0.3247::double, 0.2::double, 0.7::double, false, {SNAPSHOT}),
        ('runtime_band|Unknown', 'runtime_band', 'Unknown', 5, 2, 0.1::double, 0.1::decimal(4,2), 0.1::double, 1.0::double, 0.0::double, true, {SNAPSHOT})""",
    "mart_largest_gaps": f"""
        ('imdb_higher|1', 'imdb_higher', 1, 'tt01', 'The Movie', 1994, 9.3::decimal(3,1), 8.7::decimal(3,1), 0.6::decimal(3,1), false, {SNAPSHOT}),
        ('tmdb_higher|1', 'tmdb_higher', 1, 'tt02', 'Hello, "World"', 2010, 6.8::decimal(3,1), 7.3::decimal(3,1), -0.5::decimal(3,1), false, {SNAPSHOT})""",
    "mart_excluded_movies": f"""
        ('tt03', 'Old <Film> & Co', NULL, 3, 2000, 'missing_release_year', NULL, NULL, {SNAPSHOT})""",
    "mart_reconciliation": f"""
        ({SNAPSHOT}, 3, 2, 1, 0, 1, 0, 0, 0, 0, true)""",
    "mart_data_quality": f"""
        ('title_mismatch', 1, 'flagged; IMDb title used', {SNAPSHOT}),
        ('missing_year', 1, 'excluded as missing_release_year', {SNAPSHOT})""",
}


def build_tiny_warehouse(snapshot_dir: Path, with_extra_table: bool = True) -> Path:
    """Create ``<snapshot_dir>/warehouse.duckdb`` with every mart, in contract column order."""
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    path = snapshot_dir / "warehouse.duckdb"
    with duckdb.connect(str(path)) as con:
        for mart, columns in MART_COLUMNS.items():
            quoted = ", ".join(f'"{c}"' for c in columns)
            con.execute(f"create table {mart} as select * from (values {TINY_ROWS[mart]}) as t({quoted})")
        if with_extra_table:
            con.execute("create table stg_not_a_mart as select 1 as x")
    return path
