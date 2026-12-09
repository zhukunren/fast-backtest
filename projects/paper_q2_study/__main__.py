"""Run the JSS paper's offline review material workflow."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    recompute = commands.add_parser("recompute", help="Recompute statistics from extracted review materials")
    recompute.add_argument("--directory", type=Path, required=True)
    assets = commands.add_parser("assets", help="Render tables and figures from recomputed.json")
    assets.add_argument("--directory", type=Path, required=True)
    review_bundle = commands.add_parser("review-bundle", help="Build the JSS review materials ZIP")
    review_bundle.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "review-bundle":
        from tools.paper_q2_study.build_jss_materials import build

        build(args.output.resolve())
        return 0

    directory = args.directory.resolve()
    if args.command == "recompute":
        from tools.paper_q2_study.review_statistics import reproduce

        reproduce(directory)
    else:
        from tools.paper_q2_study.common import read_json
        from tools.paper_q2_study.review_tables import render_figures, render_tables

        result = read_json(directory / "recomputed.json")
        protocol = read_json(directory / "protocols/replication.json")
        render_tables(result, directory / "tables")
        render_figures(result, protocol, directory)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
