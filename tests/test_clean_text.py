"""The text-cleaning macros (constitution III).

Renders the real ``clean_text`` and ``has_special_text_chars`` macros with ``dbt compile --inline``
and runs the SQL in an in-memory DuckDB, so these tests check the code dbt actually uses.

Special characters: tabs, newlines and other control characters, zero-width characters and
non-breaking spaces. Ordinary spaces are not special: trimming them is routine and is never
counted.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

DBT_DIR = Path(__file__).resolve().parent.parent / "dbt"

CASES = [
    # (raw value, cleaned value, has special characters)
    ("Alien", "Alien", False),
    ("  Alien  ", "Alien", False),                 # ordinary spaces: trimmed, not counted
    ("Old  Film", "Old  Film", False),             # an inner double space is left alone
    ("\tAlien\t", "Alien", True),                  # tab at the ends
    ("Alien\n", "Alien", True),                    # newline at the end
    ("The\tThing", "The Thing", True),             # tab inside -> one space
    ("The\r\n\tThing", "The Thing", True),         # a run of them -> one space
    ("\u00a0Amélie\u00a0", "Amélie", True),        # non-breaking spaces
    ("Ran\u00a0Ran", "Ran Ran", True),             # non-breaking space inside -> space
    ("\u200bHer", "Her", True),                    # zero-width space removed
    ("Up\u200dside", "Upside", True),              # zero-width joiner inside removed
    ("\ufeffHeat", "Heat", True),                  # byte-order mark removed
    ("Bell\x07", "Bell", True),                    # other control character
    ("\t", None, True),                            # only a tab -> NULL
    ("\u200b", None, True),                        # only a zero-width space -> NULL
    ("   ", None, False),                          # only spaces -> NULL, not counted
    ("\\N", None, False),                          # IMDb's NULL marker
    ("", None, False),
    (None, None, False),
]


def _dbt() -> str:
    candidate = Path(sys.executable).parent / "dbt"
    return str(candidate) if candidate.exists() else (shutil.which("dbt") or "dbt")


@pytest.fixture(scope="module")
def compiled_sql(tmp_path_factory: pytest.TempPathFactory) -> str:
    work = tmp_path_factory.mktemp("clean_text")
    env = {**os.environ, "MOVIE_DW_SNAPSHOT_DIR": str(work)}
    result = subprocess.run(
        [_dbt(), "compile", "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
         "--target-path", str(work / "target"), "--quiet", "--inline",
         "select v, {{ clean_text('v') }} as cleaned, {{ has_special_text_chars('v') }} as special "
         "from cases"],
        env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()  # --quiet prints only the compiled SQL


@pytest.fixture(scope="module")
def results(compiled_sql: str) -> dict:
    con = duckdb.connect()
    con.execute("create table cases (i integer, v varchar)")
    con.executemany("insert into cases values (?, ?)", list(enumerate(raw for raw, _, _ in CASES)))
    rows = con.execute(f"with q as ({compiled_sql}) select v, cleaned, special from q").fetchall()
    return {v: (cleaned, special) for v, cleaned, special in rows}


@pytest.mark.parametrize(("raw", "cleaned", "special"), CASES, ids=[repr(c[0]) for c in CASES])
def test_clean_text_and_special_flag(results, raw, cleaned, special):
    assert results[raw] == (cleaned, special)
