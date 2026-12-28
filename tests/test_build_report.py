"""The HTML report (tasks.md T046, research R-11, FR-027, SC-009).

Renders the report from a tiny warehouse and checks that it shows the snapshot date, the
overall-summary figures and the small-group markers exactly as in the tables, works offline,
and escapes text.
"""

from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

import duckdb
import pytest

from marts_contract import MART_COLUMNS, build_tiny_warehouse
from pipeline import build_report


@pytest.fixture
def snapshot_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "current"
    build_tiny_warehouse(directory)
    return directory


@pytest.fixture
def html(snapshot_dir: Path) -> str:
    path = build_report.build(snapshot_dir)
    assert path == snapshot_dir / "output" / "report.html"
    return path.read_text(encoding="utf-8")


def text_values(snapshot_dir: Path, sql: str) -> list[tuple]:
    with duckdb.connect(str(snapshot_dir / "warehouse.duckdb"), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_snapshot_date_in_the_header(html):
    header = re.search(r"<header>(.*?)</header>", html, re.S).group(1)
    assert "2026-12-22" in header


def test_overall_summary_figures_exactly_as_in_the_table(snapshot_dir, html):
    section = re.search(r'<section id="overall">(.*?)</section>', html, re.S).group(1)
    (row,) = text_values(snapshot_dir, "select columns(*)::varchar from mart_overall_summary")
    for column, value in zip(MART_COLUMNS["mart_overall_summary"], row):
        if column == "snapshot_date":
            continue
        assert f"<td>{value}</td>" in section, f"{column} = {value} not shown as in the table"


def test_small_groups_marked_exactly_as_in_the_tables(snapshot_dir, html):
    for mart, section_id, key in [
        ("mart_genre_summary", "genres", "genre"),
        ("mart_decade_summary", "decades", "decade"),
        ("mart_dimension_summary", "dimensions", "band"),
    ]:
        section = re.search(rf'<section id="{section_id}">(.*?)</section>', html, re.S).group(1)
        small = {r[0] for r in text_values(snapshot_dir, f"select {key} from {mart} where is_small_group")}
        large = {r[0] for r in text_values(snapshot_dir, f"select {key} from {mart} where not is_small_group")}
        marked = {html_lib.unescape(v) for v in re.findall(r'<tr class="small-group"><td>(.*?)</td>', section)}
        assert marked == small, section_id
        assert not (marked & large)


def test_charts_are_embedded_and_nothing_is_fetched(html):
    assert html.count('src="data:image/png;base64,') >= 4  # histogram, genre, decade, dimensions
    assert not re.search(r'(src|href)="https?://', html)
    assert "<script" not in html
    assert "<link" not in html


def test_every_chart_has_alt_text(html):
    images = re.findall(r"<img [^>]*>", html)
    assert images and all(re.search(r'alt="[^"]{10,}"', img) for img in images)


def test_largest_gaps_reconciliation_and_quality_are_shown(html):
    assert "Hello, &quot;World&quot;" in html or "Hello, \"World\"" in html
    reconciliation = re.search(r'<section id="reconciliation">(.*?)</section>', html, re.S).group(1)
    assert "<td>true</td>" in reconciliation
    assert "missing_release_year" in reconciliation
    quality = re.search(r'<section id="quality">(.*?)</section>', html, re.S).group(1)
    assert "title_mismatch" in quality and "flagged; IMDb title used" in quality


def test_text_is_escaped(html):
    assert "Old &lt;Film&gt; &amp; Co" in html
    assert "<Film>" not in html


def test_no_excluded_movies_message(snapshot_dir):
    with duckdb.connect(str(snapshot_dir / "warehouse.duckdb")) as con:
        con.execute("delete from mart_excluded_movies")
    html = build_report.build(snapshot_dir).read_text(encoding="utf-8")
    assert "No in-scope movie was excluded" in html


def test_missing_warehouse_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_report.build(tmp_path / "empty")


# Presentation decision (2026-12-22): the absolute gap is the headline measure; the signed gap
# comes second and is always labelled in words.

def test_overall_leads_with_the_absolute_gap(html):
    section = re.search(r'<section id="overall">(.*?)</section>', html, re.S).group(1)
    headline = re.search(r'<p class="headline">(.*?)</p>', section, re.S).group(1)
    assert "0.55" in headline
    direction = re.search(r'<p class="direction">(.*?)</p>', section, re.S).group(1)
    assert "IMDb higher by +0.05 on average" in direction
    assert "positive = IMDb higher" in direction
    assert section.index('class="headline"') < section.index('class="direction"')
    assert section.index("Average absolute gap") < section.index("Average signed gap")
    assert "Average signed gap (positive = IMDb higher)" in section


def test_group_tables_put_absolute_before_signed_with_direction_in_words(html):
    for section_id in ("genres", "decades", "dimensions"):
        section = re.search(rf'<section id="{section_id}">(.*?)</section>', html, re.S).group(1)
        assert section.index("Avg absolute gap") < section.index("Avg signed gap"), section_id
        assert "Avg signed gap (positive = IMDb higher)" in section, section_id
    genres = re.search(r'<section id="genres">(.*?)</section>', html, re.S).group(1)
    assert "<td>TMDB higher by 0.5</td>" in genres      # Unknown: −0.5
    assert "<td>IMDb higher by +0.14</td>" in genres    # Drama: 0.14


def test_quality_note_names_the_checks_that_count_all_imdb_titles(html):
    quality = re.search(r'<section id="quality">(.*?)</section>', html, re.S).group(1)
    assert "Counts are for in-scope movies only." not in quality
    assert ">Movies</th>" not in quality
    assert ">Affected count</th>" in quality
    note = re.search(r'<p class="note">(.*?)</p>', quality, re.S).group(1)
    assert "in-scope movies" in note
    assert "rating_without_title" in note and "duplicate_imdb_rows" in note
    assert "all IMDb titles" in note
