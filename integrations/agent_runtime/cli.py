from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.agent_runtime.runtime import (
    build_health_report,
    build_preflight_report,
    compare_runs,
    emit_json,
    parse_override_items,
    run_backtest,
    run_offline_smoke,
    run_validation,
    scaffold_strategy_module,
)
from integrations.agent_runtime.promote import (
    parse_evidence_items,
    parse_evidence_ref_items,
    promote_candidate,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Project-specific agent runtime CLI (transition skeleton backed by OpenClaw runtime)."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health", help="Return runtime health and transition status in JSON.")
    subparsers.add_parser("preflight", help="Check offline fixture and runtime prerequisites in JSON.")

    init_parser = subparsers.add_parser("init-strategy", help="Scaffold one generated strategy module.")
    init_parser.add_argument("--name", required=True, help="Logical strategy name, for example demo_alpha.")
    init_parser.add_argument("--template", choices=["basic", "factor"], default="basic")
    init_parser.add_argument("--overwrite", action="store_true", help="Overwrite an existing generated file.")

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
    backtest_parser.add_argument(
        "--pack",
        action="store_true",
        help="Write an agent-friendly run pack under output/agent_runs.",
    )
    backtest_parser.add_argument(
        "--record-memory",
        action="store_true",
        help="Append this run to output/agent_memory/experiments.jsonl and refresh best_candidates.json.",
    )

    offline_parser = subparsers.add_parser(
        "offline-smoke",
        help="Run the controlled offline smoke fixture and optionally pack or record the result.",
    )
    offline_parser.add_argument(
        "--profile-timing",
        action="store_true",
        help="Enable per-stage timing while running the offline smoke fixture.",
    )
    offline_parser.add_argument(
        "--pack",
        action="store_true",
        help="Write an agent-friendly run pack under output/agent_runs.",
    )
    offline_parser.add_argument(
        "--record-memory",
        action="store_true",
        help="Append this run to output/agent_memory/experiments.jsonl and refresh best_candidates.json.",
    )

    compare_parser = subparsers.add_parser(
        "compare-runs",
        help="Compare two run packs under output/agent_runs and return structured deltas in JSON.",
    )
    compare_parser.add_argument(
        "--run-id",
        action="append",
        default=[],
        help="Run id or run-pack directory. Provide exactly two values: baseline first, candidate second.",
    )
    compare_parser.add_argument(
        "--runs-root",
        default="",
        help="Optional alternate root for agent run packs.",
    )

    promote_parser = subparsers.add_parser(
        "promote",
        help="Assess or execute a guarded promotion from generated to validated.",
    )
    promote_parser.add_argument("--module", required=True, help="Source strategy module path or file path.")
    promote_parser.add_argument(
        "--run-ref",
        default="",
        help="Run id or run-pack directory carrying the validation summary used as promotion evidence.",
    )
    promote_parser.add_argument(
        "--runs-root",
        default="",
        help="Optional alternate root for agent run packs.",
    )
    promote_parser.add_argument(
        "--target",
        choices=["validated", "builtin"],
        default="validated",
        help="Promotion destination. builtin is assessment-only during the current phase.",
    )
    promote_parser.add_argument(
        "--approved",
        action="store_true",
        help="Explicit human-approval flag required before execute mode writes a validated copy.",
    )
    promote_parser.add_argument(
        "--evidence",
        action="append",
        default=[],
        help="Promotion evidence in name=status form. Supported names: smoke, topn_slice, regression.",
    )
    promote_parser.add_argument(
        "--evidence-ref",
        action="append",
        default=[],
        help="Promotion evidence ref in name=ref form. Example: smoke=run:offline_smoke_20260422_124547.",
    )
    promote_parser.add_argument(
        "--require-evidence",
        action="append",
        default=[],
        help="Mark one evidence item as required in addition to the defaults.",
    )
    promote_parser.add_argument(
        "--no-auto-evidence",
        action="store_false",
        dest="auto_discover_evidence",
        help="Disable default artifact discovery and only use explicit evidence/evidence-ref inputs.",
    )
    promote_parser.set_defaults(auto_discover_evidence=True)
    promote_parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually copy the strategy when the promotion plan is eligible.",
    )
    promote_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow replacing an existing validated target while executing promotion.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "health":
        emit_json(build_health_report())
        return 0

    if args.command == "preflight":
        result = build_preflight_report()
        emit_json(result)
        return 0 if result.get("ok") else 1

    if args.command == "init-strategy":
        result = scaffold_strategy_module(
            args.name,
            template_name=args.template,
            overwrite=bool(args.overwrite),
        )
        emit_json(result)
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
        request_payload = {
            "command": "backtest",
            "module": args.module,
            "start_time": args.start_time,
            "end_time": args.end_time,
            "overrides": parse_override_items(list(args.override or [])),
        }
        result = run_backtest(
            args.module,
            start_time=args.start_time,
            end_time=args.end_time,
            overrides=request_payload["overrides"],
            pack=bool(args.pack),
            request=request_payload,
            record_memory=bool(args.record_memory),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    if args.command == "offline-smoke":
        request_payload = {
            "command": "offline-smoke",
            "module": "strategies.builtin.offline_smoke",
            "start_time": "20250102",
            "end_time": "20250331",
            "profile_timing": bool(args.profile_timing),
        }
        result = run_offline_smoke(
            profile_timing=bool(args.profile_timing),
            pack=bool(args.pack),
            request=request_payload,
            record_memory=bool(args.record_memory),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    if args.command == "compare-runs":
        run_ids = list(args.run_id or [])
        if len(run_ids) != 2:
            parser.error("compare-runs requires exactly two --run-id values: baseline first, candidate second")
        result = compare_runs(
            run_ids[0],
            run_ids[1],
            runs_root=(args.runs_root or None),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    if args.command == "promote":
        evidence = parse_evidence_items(list(args.evidence or []))
        evidence_refs = parse_evidence_ref_items(list(args.evidence_ref or []))
        result = promote_candidate(
            args.module,
            run_ref=(args.run_ref or None),
            runs_root=(args.runs_root or None),
            target=args.target,
            evidence=evidence,
            evidence_refs=evidence_refs,
            required_evidence=list(args.require_evidence or []),
            auto_discover_evidence=bool(args.auto_discover_evidence),
            approved=bool(args.approved),
            execute=bool(args.execute),
            overwrite=bool(args.overwrite),
        )
        emit_json(result)
        return 0 if result.get("ok") else 1

    parser.error(f"unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
