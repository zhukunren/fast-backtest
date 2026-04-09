from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw.runtime import (
    build_health_report,
    emit_json,
    parse_override_items,
    run_backtest,
    run_validation,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Minimal OpenClaw CLI bridge for this backtest repo.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health", help="Return adapter and template health in JSON.")

    validate_parser = subparsers.add_parser("validate", help="Validate one strategy module.")
    validate_parser.add_argument("--module", required=True, help="Strategy module path or file path.")
    validate_parser.add_argument("--protocol", default="", help="Optional protocol JSON path.")
    validate_parser.add_argument("--output-root", default="", help="Optional validation output root.")

    backtest_parser = subparsers.add_parser("backtest", help="Run one backtest session and return JSON.")
    backtest_parser.add_argument("--module", required=True, help="Strategy module path or file path.")
    backtest_parser.add_argument("--start-time", required=True, help="Backtest start date, for example 20240101.")
    backtest_parser.add_argument("--end-time", required=True, help="Backtest end date, for example 20241231.")
    backtest_parser.add_argument(
        "--override",
        action="append",
        default=[],
        help="Optional config override in key=value form. Repeat to provide multiple overrides.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "health":
        emit_json(build_health_report())
        return 0

    if args.command == "validate":
        result = run_validation(
            args.module,
            protocol_path=(args.protocol or None),
            output_root=(args.output_root or None),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    if args.command == "backtest":
        result = run_backtest(
            args.module,
            start_time=args.start_time,
            end_time=args.end_time,
            overrides=parse_override_items(list(args.override or [])),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
