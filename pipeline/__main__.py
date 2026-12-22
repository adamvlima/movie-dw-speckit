"""Command line: ``python -m pipeline <command>``.

Commands and exit codes follow specs/001-imdb-tmdb-rating-gap/contracts/cli.md.
The commands are stubs until T029/T048 and exit with code 1 ("not implemented"); ``rebuild``
already validates its ``--var`` overrides (exit 2 on a bad one).
"""

from __future__ import annotations

import argparse
import sys

from pipeline import settings
from pipeline.errors import PipelineError

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_CONFIG = 2
EXIT_FAILURE_LIMIT = 3
EXIT_DBT_FAILED = 4
EXIT_DELIVERY_FAILED = 5
EXIT_AUTH = 6


def _var(text: str) -> tuple[str, str]:
    """Parse one ``--var KEY=VALUE`` argument."""
    key, sep, value = text.partition("=")
    if not sep or not key.strip():
        raise argparse.ArgumentTypeError(f"expected KEY=VALUE, got {text!r}")
    return key.strip(), value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline",
        description="Build the IMDb vs TMDB rating-gap warehouse.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    rebuild = commands.add_parser("rebuild", help="Fetch, build, test, deliver and swap in a snapshot")
    rebuild.add_argument(
        "--fresh",
        action="store_true",
        help="Discard any unfinished data/next/ and rebuild everything from scratch",
    )
    rebuild.add_argument(
        "--var",
        dest="vars",
        action="append",
        type=_var,
        default=[],
        metavar="KEY=VALUE",
        help="Override a setting from dbt/dbt_project.yml (repeatable)",
    )

    for name, help_text in (
        ("export-csv", "Export every mart to CSV"),
        ("report", "Render the HTML report"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument(
            "--snapshot",
            choices=("next", "current"),
            default="current",
            help="Snapshot folder to read (default: current)",
        )

    commands.add_parser("status", help="Show the current snapshot and any unfinished next/")
    return parser


def _run(args: argparse.Namespace) -> int:
    if args.command == "rebuild":
        settings.load_settings(args.vars)  # bad or unknown --var → ConfigError → exit 2
    print(f"{args.command}: not implemented", file=sys.stderr)
    return EXIT_UNEXPECTED


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except PipelineError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
