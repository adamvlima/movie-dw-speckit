"""Render the marts as one self-contained HTML report (FR-027, research R-11).

A separate, removable delivery step. Writes ``<snapshot>/output/report.html``:

- a header with the snapshot date
- the overall summary, with a histogram of the signed gap
- genre and decade summaries, each with a bar chart; small groups are marked in every chart
  and table
- the other-dimension summaries (IMDb rating, IMDb votes, TMDB votes, runtime) with charts
- the largest gaps in each direction, the reconciliation, excluded movies and data quality

Every figure in a table is the value's own text from DuckDB (``::varchar``), the same text the
CSV export writes, so the report and the CSV files show the same numbers (SC-009). Charts are
matplotlib PNGs embedded as base64; nothing is fetched from the network.

Presentation (decided 2026-12-22): the absolute gap is the headline measure, meaning how much the
two platforms disagree. The signed gap comes second and is always labelled in words ("positive =
IMDb higher", "IMDb higher by +0.10 on average"). Group charts draw the average absolute gap as
the bar length and color each bar by the direction of the average signed gap. Mart columns are
unchanged; only the report's order and labels follow this rule.

Chart colors (validated with the dataviz palette checker on white): blue = IMDb rates higher,
red = TMDB rates higher, neutral gray = no difference. Small groups are drawn lighter with a
45° hatch and labelled "small", so color is never the only signal.
"""

from __future__ import annotations

import base64
import html
import io
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Iterable

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from pipeline import snapshot  # noqa: E402

BLUE = "#2370cd"  # IMDb rates higher (positive gap)
RED = "#ec4647"  # TMDB rates higher (negative gap)
NEUTRAL = "#8c8c8c"  # no difference
TEXT = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e5e5e5"

DIMENSION_TITLES = {
    "imdb_rating_band": "IMDb rating",
    "imdb_votes_band": "IMDb votes",
    "tmdb_votes_band": "TMDB votes",
    "runtime_band": "Runtime (minutes)",
}
DIMENSION_ORDER = list(DIMENSION_TITLES)

SIGN_NOTE = "positive = IMDb higher"

GROUP_HEADERS = [
    ("movie_count", "Movies"),
    ("avg_absolute_gap", "Avg absolute gap"),
    ("direction", "Direction on average"),
    ("avg_signed_gap", f"Avg signed gap ({SIGN_NOTE})"),
    ("median_signed_gap", f"Median signed gap ({SIGN_NOTE})"),
    ("share_imdb_higher", "Share IMDb higher"),
    ("share_tmdb_higher", "Share TMDB higher"),
]

OVERALL_LABELS = [
    ("movie_count", "Movies analysed"),
    ("avg_absolute_gap", "Average absolute gap (how far apart the two ratings are)"),
    ("avg_signed_gap", f"Average signed gap ({SIGN_NOTE})"),
    ("median_signed_gap", f"Median signed gap ({SIGN_NOTE})"),
    ("stddev_signed_gap", "Standard deviation of the signed gap"),
    ("min_signed_gap", "Smallest signed gap (TMDB most higher)"),
    ("max_signed_gap", "Largest signed gap (IMDb most higher)"),
    ("rating_correlation", "Correlation between the two ratings"),
    ("share_imdb_higher", "Share of movies IMDb rates higher"),
    ("share_tmdb_higher", "Share of movies TMDB rates higher"),
    ("share_equal", "Share of movies rated the same"),
    ("share_within_0_5", "Share within ±0.5 points"),
    ("share_within_1_0", "Share within ±1.0 point"),
    ("low_tmdb_votes_count", "Movies flagged for low TMDB votes"),
]

RECONCILIATION_LABELS = [
    ("scope_size", "In scope"),
    ("analysed_count", "Analysed"),
    ("excluded_count", "Excluded"),
    ("excluded_no_imdb_rating", "Excluded: no_imdb_rating"),
    ("excluded_missing_release_year", "Excluded: missing_release_year"),
    ("excluded_tmdb_lookup_failed", "Excluded: tmdb_lookup_failed"),
    ("excluded_no_tmdb_match", "Excluded: no_tmdb_match"),
    ("excluded_no_tmdb_rating", "Excluded: no_tmdb_rating"),
    ("excluded_too_few_tmdb_votes", "Excluded: too_few_tmdb_votes"),
    ("reconciles", "Reconciles (analysed + excluded = in scope)"),
]

CSS = """
body { font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; color: #191919;
       max-width: 1000px; margin: 2rem auto; padding: 0 1rem; line-height: 1.45; }
header { border-bottom: 1px solid #e5e5e5; margin-bottom: 1.5rem; }
h1 { margin-bottom: 0.25rem; } h2 { margin-top: 2.5rem; } h3 { margin-top: 1.5rem; }
.meta, .note, footer { color: #666666; }
p.headline { font-size: 1.35rem; margin: 0.5rem 0 0.25rem; }
p.direction { font-size: 1.05rem; margin: 0 0 1rem; }
table { border-collapse: collapse; margin: 0.75rem 0 1.5rem; font-size: 0.9rem; }
th, td { padding: 0.3rem 0.7rem; border-bottom: 1px solid #e5e5e5; text-align: left; }
th { font-weight: 600; border-bottom: 1px solid #b0b0b0; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tr.small-group td { color: #666666; font-style: italic; }
img { max-width: 100%; height: auto; }
footer { border-top: 1px solid #e5e5e5; margin-top: 3rem; padding-top: 1rem; font-size: 0.85rem; }
"""


# ----------------------------------------------------------------------------- data access

def _rows(con: duckdb.DuckDBPyConnection, sql: str, as_text: bool = True) -> list[dict[str, Any]]:
    """Rows as dicts. With ``as_text`` every value is DuckDB's own text for it (None for NULL)."""
    query = f"select columns(*)::varchar from ({sql})" if as_text else sql
    cursor = con.execute(query)
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


# ----------------------------------------------------------------------------- HTML pieces

def direction_words(value: str | None) -> str:
    """The signed gap in words, from its exact text: 'IMDb higher by +0.1', 'TMDB higher by 0.5'."""
    if value is None:
        return ""
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if number > 0:
        return f"IMDb higher by +{value}"
    if number < 0:
        return f"TMDB higher by {value.lstrip('-')}"
    return "No difference"


def _with_direction(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "direction": direction_words(row.get("avg_signed_gap"))} for row in rows]


def _e(value: Any) -> str:
    return "" if value is None else html.escape(str(value))


def _table(
    rows: Iterable[dict[str, Any]],
    columns: list[tuple[str, str]],
    small_key: str | None = None,
    numeric: Iterable[str] = (),
) -> str:
    numeric = set(numeric)
    head = "".join(f'<th class="num">{_e(label)}</th>' if key in numeric else f"<th>{_e(label)}</th>"
                   for key, label in columns)
    if small_key:
        head += "<th>Small group</th>"
    body = []
    for row in rows:
        small = small_key is not None and row.get(small_key) == "true"
        cells = "".join(
            f'<td class="num">{_e(row.get(key))}</td>' if key in numeric else f"<td>{_e(row.get(key))}</td>"
            for key, _ in columns
        )
        if small_key:
            cells += "<td>small group</td>" if small else "<td></td>"
        body.append(f'<tr class="small-group">{cells}</tr>' if small else f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _key_value_table(row: dict[str, Any], labels: list[tuple[str, str]]) -> str:
    body = "".join(f"<tr><th>{_e(label)}</th><td>{_e(row.get(key))}</td></tr>" for key, label in labels)
    return f"<table><tbody>{body}</tbody></table>"


def _img(png: bytes, alt: str) -> str:
    data = base64.b64encode(png).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" alt="{_e(alt)}">'


# ----------------------------------------------------------------------------- charts

def _color(value: float) -> str:
    return BLUE if value > 0 else RED if value < 0 else NEUTRAL


def _lighter(hex_color: str, amount: float = 0.55) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda c: round(c + (255 - c) * amount)  # noqa: E731
    return f"#{mix(r):02x}{mix(g):02x}{mix(b):02x}"


def _style(ax) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9, length=0)
    ax.set_axisbelow(True)


def _png(fig) -> bytes:
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=144, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buffer.getvalue()


def _legend(ax, with_small: bool, per_movie: bool = False, target=None) -> None:
    if per_movie:
        handles = [Patch(color=BLUE, label="IMDb higher"), Patch(color=NEUTRAL, label="Same rating"),
                   Patch(color=RED, label="TMDB higher")]
    else:
        handles = [Patch(color=BLUE, label="IMDb higher on average"), Patch(color=RED, label="TMDB higher on average")]
    if with_small:
        handles.append(Patch(facecolor=_lighter(NEUTRAL), edgecolor=NEUTRAL, hatch="////", linewidth=0,
                             label="Small group (few movies, noisy average)"))
    if target is not None:  # a figure: legend above every panel
        target.legend(handles=handles, frameon=False, fontsize=8.5, labelcolor=TEXT, loc="upper center",
                      bbox_to_anchor=(0.5, 1.0), ncol=len(handles))
        return
    ax.legend(handles=handles, frameon=False, fontsize=8.5, labelcolor=TEXT, loc="lower center",
              bbox_to_anchor=(0.5, 1.0), ncol=len(handles))


def _hbars(ax, labels: list[str], absolute: list[float], signed: list[float], counts: list[str],
           small: list[bool], limit: float) -> None:
    """Bars of the average absolute gap from zero, colored by the direction of the average signed
    gap and labelled with both in words; small groups lighter and hatched."""
    positions = range(len(labels))
    for y, size, direction, is_small in zip(positions, absolute, signed, small):
        color = _color(direction)
        ax.barh(y, size, height=0.6, color=_lighter(color) if is_small else color,
                edgecolor=color if is_small else "none", hatch="////" if is_small else None, linewidth=0)
        words = ("IMDb higher by " + f"{direction:+.2f}" if direction > 0
                 else f"TMDB higher by {abs(direction):.2f}" if direction < 0 else "no difference")
        ax.text(size + limit * 0.015, y, f"{size:.2f}  ({words})", va="center", ha="left", fontsize=8, color=TEXT)
    ax.set_yticks(list(positions))
    ax.set_yticklabels([f"{label} (n={n}{', small' if s else ''})" for label, n, s in zip(labels, counts, small)],
                       fontsize=8.5, color=TEXT)
    ax.invert_yaxis()
    ax.axvline(0, color=TEXT_SECONDARY, linewidth=1)
    ax.set_xlim(0, limit)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    _style(ax)


def _limit(values: Iterable[float]) -> float:
    return max([abs(v) for v in values] + [0.1]) * 1.6  # room for the label in words


def chart_histogram(gaps: list[dict[str, Any]], average: float | None) -> bytes:
    fig, ax = plt.subplots(figsize=(9, 3.6))
    xs = [float(g["signed_gap"]) for g in gaps]
    ys = [int(g["movies"]) for g in gaps]
    ax.bar(xs, ys, width=0.08, color=[_color(x) for x in xs], linewidth=0)
    if average is not None:
        ax.axvline(average, color=TEXT_SECONDARY, linewidth=1.5, linestyle=(0, (6, 4)))
        ax.text(average, max(ys or [1]) * 1.02, f"  average {average:+.2f} (IMDb higher)" if average > 0 else
                f"  average {average:+.2f} (TMDB higher)" if average < 0 else "  average 0", color=TEXT_SECONDARY,
                fontsize=8.5, ha="left", va="bottom")
    ax.set_xlabel(f"Signed gap = IMDb rating − TMDB rating, points ({SIGN_NOTE})", color=TEXT, fontsize=9)
    ax.set_ylabel("Movies", color=TEXT, fontsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    _style(ax)
    _legend(ax, with_small=False, per_movie=True)
    return _png(fig)


def chart_groups(rows: list[dict[str, Any]], key: str, title: str) -> bytes:
    absolute = [float(r["avg_absolute_gap"]) for r in rows]
    fig, ax = plt.subplots(figsize=(9, 0.32 * len(rows) + 1.4))
    _hbars(ax, [r[key] for r in rows], absolute, [float(r["avg_signed_gap"]) for r in rows],
           [r["movie_count"] for r in rows], [r["is_small_group"] == "true" for r in rows], _limit(absolute))
    ax.set_xlabel(f"{title}: average absolute gap in points (bar color = which platform rates higher on average)",
                  color=TEXT, fontsize=9)
    _legend(ax, with_small=any(r["is_small_group"] == "true" for r in rows))
    return _png(fig)


def chart_dimensions(rows: list[dict[str, Any]]) -> bytes:
    present = [d for d in DIMENSION_ORDER if any(r["dimension"] == d for r in rows)]
    limit = _limit(float(r["avg_absolute_gap"]) for r in rows)
    fig, axes = plt.subplots(len(present), 1, figsize=(9, sum(
        0.32 * sum(r["dimension"] == d for r in rows) + 0.9 for d in present)), squeeze=False)
    for ax, dimension in zip(axes[:, 0], present):
        group = sorted((r for r in rows if r["dimension"] == dimension), key=lambda r: int(r["band_order"]))
        _hbars(ax, [r["band"] for r in group], [float(r["avg_absolute_gap"]) for r in group],
               [float(r["avg_signed_gap"]) for r in group], [r["movie_count"] for r in group], [r["is_small_group"] == "true" for r in group], limit)
        ax.set_title(DIMENSION_TITLES[dimension], loc="left", fontsize=10, color=TEXT)
    axes[-1, 0].set_xlabel("Average absolute gap in points, same scale in every panel "
                           "(bar color = which platform rates higher on average)", color=TEXT, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    _legend(axes[0, 0], with_small=any(r["is_small_group"] == "true" for r in rows), target=fig)
    return _png(fig)


# ----------------------------------------------------------------------------- the report

def build(
    snapshot_dir: Path | None = None,
    log: Callable[[str], None] = lambda msg: print(msg, file=sys.stderr),
) -> Path:
    """Write ``<snapshot>/output/report.html`` and return its path."""
    snapshot_dir = snapshot_dir or snapshot.current_dir()
    warehouse = snapshot_dir / "warehouse.duckdb"
    if not warehouse.exists():
        raise FileNotFoundError(f"no warehouse to report on: {warehouse} does not exist")

    with duckdb.connect(str(warehouse), read_only=True) as con:
        overall = _rows(con, "select * from mart_overall_summary")[0]
        overall_num = _rows(con, "select avg_signed_gap from mart_overall_summary", as_text=False)[0]
        histogram = _rows(con, "select signed_gap, count(*) as movies from mart_movie_gap group by 1 order by 1")
        genres = _with_direction(_rows(con, "select * from mart_genre_summary order by avg_absolute_gap desc, genre"))
        decades = _with_direction(_rows(con, "select * from mart_decade_summary order by decade_start"))
        dimensions = _with_direction(_rows(con, "select * from mart_dimension_summary order by dimension, band_order"))
        largest = _rows(con, 'select * from mart_largest_gaps order by direction, "rank"')
        reconciliation = _rows(con, "select * from mart_reconciliation")[0]
        excluded = _rows(con, "select * from mart_excluded_movies order by scope_rank")
        quality = _rows(con, "select * from mart_data_quality order by check_name")

    snapshot_date = overall["snapshot_date"]
    group_numeric = [k for k, _ in GROUP_HEADERS if k != "direction"]
    parts: list[str] = []

    parts.append(
        "<header>"
        "<h1>IMDb vs TMDB rating gap</h1>"
        f'<p class="meta">Ratings snapshot: <strong>{_e(snapshot_date)}</strong> · '
        f"{_e(reconciliation['scope_size'])} most-voted IMDb feature films in scope, "
        f"{_e(reconciliation['analysed_count'])} analysed</p>"
        '<p class="note">The headline measure is the absolute gap: how far apart the two ratings are. '
        "The signed gap = IMDb rating − TMDB rating (TMDB rounded to one decimal place) shows the direction: "
        "positive = IMDb higher, negative = TMDB higher. "
        "Small groups have too few movies for a reliable average and are marked as such.</p>"
        "</header>"
    )

    parts.append(
        '<section id="overall"><h2>1. Overall agreement</h2>'
        f'<p class="headline">The two ratings are <strong>{_e(overall["avg_absolute_gap"])}</strong> points apart '
        "on average (average absolute gap).</p>"
        f'<p class="direction">{_e(direction_words(overall["avg_signed_gap"]))} on average '
        f"(average signed gap = IMDb − TMDB; {SIGN_NOTE}). Median signed gap: "
        f"{_e(overall['median_signed_gap'])}.</p>"
        + _key_value_table(overall, OVERALL_LABELS)
        + "<h3>Distribution of the signed gap</h3>"
        + _img(chart_histogram(histogram, overall_num["avg_signed_gap"]),
               "Histogram of the signed gap per movie: number of movies at each gap value from "
               f"{overall['min_signed_gap']} to {overall['max_signed_gap']}, average {overall['avg_signed_gap']}")
        + "</section>"
    )

    parts.append(
        '<section id="genres"><h2>2. Gap by genre</h2>'
        '<p class="note">A movie counts once in each of its genres. Table sorted by average absolute gap '
        "(largest disagreement first).</p>"
        + _img(chart_groups(genres, "genre", "Genre"),
               "Bar chart of the average absolute gap per genre, largest first, each bar colored and labelled "
               "with which platform rates higher on average; small groups are lighter and hatched")
        + _table(genres, [("genre", "Genre"), *GROUP_HEADERS], small_key="is_small_group", numeric=group_numeric)
        + "</section>"
    )

    parts.append(
        '<section id="decades"><h2>3. Gap by decade</h2>'
        '<p class="note">Decade of the IMDb release year, in time order.</p>'
        + _img(chart_groups(decades, "decade", "Decade"),
               "Bar chart of the average absolute gap per decade in time order, each bar colored and labelled "
               "with which platform rates higher on average; small groups are lighter and hatched")
        + _table(decades, [("decade", "Decade"), *GROUP_HEADERS], small_key="is_small_group", numeric=group_numeric)
        + "</section>"
    )

    dimension_tables = "".join(
        f"<h3>{_e(DIMENSION_TITLES[d])}</h3>"
        + _table([r for r in dimensions if r["dimension"] == d], [("band", "Band"), *GROUP_HEADERS],
                 small_key="is_small_group", numeric=group_numeric)
        for d in DIMENSION_ORDER
        if any(r["dimension"] == d for r in dimensions)
    )
    parts.append(
        '<section id="dimensions"><h2>4. Other patterns</h2>'
        '<p class="note">Gap by IMDb rating, IMDb votes, TMDB votes and runtime band.</p>'
        + (_img(chart_dimensions(dimensions),
                "Bar charts of the average absolute gap per band for IMDb rating, IMDb votes, TMDB votes and "
                "runtime on a shared scale, each bar colored and labelled with which platform rates higher "
                "on average; small groups are lighter and hatched") if dimensions else "")
        + dimension_tables
        + "</section>"
    )

    gap_columns = [("rank", "Rank"), ("title", "Title"), ("release_year", "Year"), ("imdb_rating", "IMDb"),
                   ("tmdb_rating", "TMDB"), ("signed_gap", f"Signed gap ({SIGN_NOTE})"), ("low_tmdb_votes_flag", "Low TMDB votes")]
    gap_numeric = ["rank", "release_year", "imdb_rating", "tmdb_rating", "signed_gap"]
    parts.append(
        '<section id="largest"><h2>5. Largest gaps</h2>'
        "<h3>IMDb rates higher</h3>"
        + _table([r for r in largest if r["direction"] == "imdb_higher"], gap_columns, numeric=gap_numeric)
        + "<h3>TMDB rates higher</h3>"
        + _table([r for r in largest if r["direction"] == "tmdb_higher"], gap_columns, numeric=gap_numeric)
        + "</section>"
    )

    excluded_part = (
        _table(excluded, [("scope_rank", "Scope rank"), ("imdb_id", "IMDb ID"), ("title", "Title"),
                          ("release_year", "Year"), ("exclusion_reason", "Reason")],
               numeric=["scope_rank", "release_year"])
        if excluded else '<p class="note">No in-scope movie was excluded.</p>'
    )
    parts.append(
        '<section id="reconciliation"><h2>6. Reconciliation and excluded movies</h2>'
        + _key_value_table(reconciliation, RECONCILIATION_LABELS)
        + "<h3>Excluded movies</h3>"
        + excluded_part
        + "</section>"
    )

    parts.append(
        '<section id="quality"><h2>7. Data quality</h2>'
        '<p class="note">Counts are in-scope movies, except rating_without_title (IMDb ratings with no title) '
        'and duplicate_imdb_rows (duplicate IMDb rows removed), which count across all IMDb titles.</p>'
        + _table(quality, [("check_name", "Check"), ("affected_count", "Affected count"), ("handling", "Handling")],
                 numeric=["affected_count"])
        + "</section>"
    )

    parts.append(
        "<footer>Sources: IMDb non-commercial datasets (for personal and non-commercial use) and TMDB. "
        "This product uses the TMDB API but is not endorsed or certified by TMDB. "
        f"The CSV files in output/csv hold the same numbers. Snapshot {_e(snapshot_date)}.</footer>"
    )

    document = (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>IMDb vs TMDB rating gap · {_e(snapshot_date)}</title>"
        f"<style>{CSS}</style></head><body>{''.join(parts)}</body></html>"
    )
    out = snapshot_dir / "output" / "report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(document, encoding="utf-8")
    log(f"Report: wrote {out}")
    return out
