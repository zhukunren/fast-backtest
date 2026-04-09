from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.openclaw.runtime import (
    emit_json,
    parse_override_items,
    run_backtest,
    run_full_workflow,
    run_validation,
    scaffold_strategy_module,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="OpenClaw workflow helper: scaffold, validate, and backtest generated strategies."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Scaffold a generated strategy file from a repo template.")
    init_parser.add_argument("--strategy-name", required=True, help="Logical strategy name, for example mean_reversion.")
    init_parser.add_argument("--template", choices=["basic", "factor"], default="basic")
    init_parser.add_argument("--overwrite", action="store_true", help="Overwrite an existing generated file.")

    run_parser = subparsers.add_parser("run", help="Validate then backtest an existing strategy module.")
    run_parser.add_argument("--module", required=True, help="Strategy module path or file path.")
    run_parser.add_argument("--start-time", required=True)
    run_parser.add_argument("--end-time", required=True)
    run_parser.add_argument("--protocol", default="")
    run_parser.add_argument("--validation-output-root", default="")
    run_parser.add_argument("--override", action="append", default=[])

    full_parser = subparsers.add_parser(
        "full",
        help="Scaffold if needed, then validate and backtest the generated strategy in one call.",
    )
    full_parser.add_argument("--strategy-name", required=True, help="Logical strategy name, for example mean_reversion.")
    full_parser.add_argument("--template", choices=["basic", "factor"], default="basic")
    full_parser.add_argument("--overwrite", action="store_true", help="Overwrite an existing generated file.")
    full_parser.add_argument("--protocol", default="")
    full_parser.add_argument("--validation-output-root", default="")
    full_parser.add_argument("--start-time", required=True)
    full_parser.add_argument("--end-time", required=True)
    full_parser.add_argument("--override", action="append", default=[])
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "init":
        result = scaffold_strategy_module(
            args.strategy_name,
            template_name=args.template,
            overwrite=bool(args.overwrite),
        )
        emit_json(result)
        return 0

    if args.command == "run":
        validation = run_validation(
            args.module,
            protocol_path=(args.protocol or None),
            output_root=(args.validation_output_root or None),
        )
        if validation.get("ok"):
            backtest = run_backtest(
                args.module,
                start_time=args.start_time,
                end_time=args.end_time,
                overrides=parse_override_items(list(args.override or [])),
            )
        else:
            backtest = {"ok": False, "status": "skipped", "reason": "validation_failed"}
        result = {
            "ok": bool(validation.get("ok") and backtest.get("ok")),
            "module": args.module,
            "validation": validation,
            "backtest": backtest,
        }
        emit_json(result)
        return 0 if result.get("ok") else 1

    if args.command == "full":
        result = run_full_workflow(
            args.strategy_name,
            template_name=args.template,
            overwrite=bool(args.overwrite),
            protocol_path=(args.protocol or None),
            validation_output_root=(args.validation_output_root or None),
            start_time=args.start_time,
            end_time=args.end_time,
            backtest_overrides=parse_override_items(list(args.override or [])),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
