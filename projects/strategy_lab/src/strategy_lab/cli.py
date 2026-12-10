from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from .identity import json_value, write_json

SCAFFOLD_TEMPLATES = {
    "neutral": "neutral_batch.py",
    "panel": "panel_batch.py",
    "cross_section": "cross_section_batch.py",
    "composition": "composition_batch.py",
    "native": "native_module.py",
    "native-reference": "native_reference.py",
    "native-million": "native_million.py",
}


def scaffold(template: str, output: Path) -> dict:
    if output.exists():
        raise ValueError("scaffold output already exists")
    if template not in SCAFFOLD_TEMPLATES:
        raise ValueError(f"unknown scaffold template: {template}")
    source = files("strategy_lab").joinpath("templates", SCAFFOLD_TEMPLATES[template]).read_text(encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(source, encoding="utf-8", newline="\n")
    return {"source": str(output.resolve()), "template": template, "status": "created"}


def _workload_source(value: str) -> Path:
    source = Path(value)
    if not source.exists():
        resolved = source.resolve()
        for parent in resolved.parents:
            if parent.parts[-3:] == ("projects", "strategy_lab", "workloads"):
                candidate = parent.parents[2] / "research/strategy_lab/workloads" / resolved.relative_to(parent)
                if candidate.is_file():
                    return candidate
    return source


def fixture(output: Path) -> dict:
    if output.exists() and any(sorted(output.iterdir(), key=lambda p: p.name.casefold())):
        raise ValueError("fixture output must be new/empty")
    from app.offline_smoke_service import build_offline_smoke_panel, materialize_offline_smoke_data

    output = output.resolve()
    materialize_offline_smoke_data(output)
    build_offline_smoke_panel(output, output / "panel.parquet")
    profile = {
        "schema_version": 1,
        "data_directory": ".",
        "config_overrides": {
            "panel.path": "panel.parquet",
            "panel.daily_fields": [],
            "backtest.start_time": "20250102",
            "backtest.end_time": "20250331",
            "backtest.offset_days": 0,
            "backtest.universe_prefixes": ["300"],
            "backtest.benchmark_code": "399006.SZ",
            "backtest.benchmark_source_codes": ["399006.SZ"],
            "run.run_mode": "curve",
            "portfolio.engine": "legacy",
            "run.check_trade_calendar": False,
            "run.compute_metrics": True,
            "performance.kernel_threads": 1,
            "performance.state_machine_jit": False,
            "performance.net_value_jit": False,
        },
    }
    write_json(output / "profile.json", profile)
    return {
        "profile": str(output / "profile.json"),
        "scope": "synthetic offline fixture, not market performance evidence",
    }


def parser():
    root = argparse.ArgumentParser(prog="strategy-lab", description="Reusable deterministic batch strategy tools.")
    commands = root.add_subparsers(dest="command", required=True)
    p = commands.add_parser("scaffold")
    p.add_argument("--template", choices=tuple(SCAFFOLD_TEMPLATES), default="neutral")
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser(
        "brief", help="Read the full framework catalog and prepare a method-neutral authoring task."
    )
    p.add_argument("--profile", type=Path)
    p.add_argument("--capability", action="append", default=[])
    p.add_argument("--run", action="append", type=Path, default=[])
    p.add_argument("--output", type=Path)
    p = commands.add_parser("coverage", help="Summarize configured capabilities and observed execution separately.")
    p.add_argument("--run", action="append", type=Path, required=True)
    p = commands.add_parser("fixture")
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("check")
    p.add_argument("--source", type=_workload_source, required=True)
    p.add_argument("--profile", type=Path)
    p.add_argument("--samples", type=int, default=8)
    p = commands.add_parser("contract")
    p.add_argument("--source", type=_workload_source, required=True)
    p.add_argument("--profile", type=Path, required=True)
    p = commands.add_parser("generate")
    p.add_argument("--source", type=_workload_source, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--count", type=int, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--max-proposals", type=int)
    p.add_argument(
        "--variants-per-logic",
        type=int,
        default=1,
        help="Composition mode only: parameter instances per distinct logic; --count counts structures.",
    )
    for command in ("run", "resume", "replay"):
        p = commands.add_parser(command)
        p.add_argument("--batch", type=Path, required=True)
        p.add_argument("--profile", type=Path, required=True)
        p.add_argument("--output", type=Path, required=True)
        p.add_argument(
            "--candidate-id",
            help="Execute only this frozen candidate, with an independent ledger and account.",
        )
        p.add_argument("--workers", type=int, default=1)
        p.add_argument(
            "--selection", type=Path, help="Independent screening directory; execute its retained frozen candidates."
        )
        p.add_argument("--worker-memory-mb", type=int, default=6144)
        p.add_argument(
            "--memory-budget-mb", type=int, help="Whole-job RSS budget in MiB; includes parent and shared mappings."
        )
        p.add_argument("--feature-cache-mb", type=int, default=256)
        p.add_argument(
            "--raw-cache-mb",
            type=int,
            help="Explicit immutable price+annotation budget; combined caches leave transient headroom.",
        )
        p.add_argument("--worker-max-jobs", type=int, default=256)
        p.add_argument("--market-cache-dir", type=Path, help="Reuse versioned read-only market views across runs.")
        p.add_argument("--timeout-sec", type=float, default=1800)
        p.add_argument("--retry-failed", action="store_true")
        p.add_argument("--no-panel-reuse", action="store_true")
        p.add_argument("--max-tasks", type=int)
        p.add_argument(
            "--export-observations",
            action="store_true",
            help="Persist chunked daily net returns and available actual fill events for independent screening.",
        )
    p = commands.add_parser("report")
    report_input = p.add_mutually_exclusive_group(required=True)
    report_input.add_argument("--run", type=Path)
    report_input.add_argument("--verify-receipt", type=Path)
    p.add_argument("--csv", type=Path)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--artifact-root", type=Path)
    p.add_argument("--receipt-extra", type=Path, action="append", default=[])
    p.add_argument("--bundle", type=Path)
    p = commands.add_parser(
        "screen", help="Analyze actual account observations and write an independent, reproducible selection."
    )
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--enable", action="store_true", help="Explicitly allow this selection to exclude redundant candidates."
    )
    p.add_argument("--method", choices=("exact", "lsh"), default="exact")
    p.add_argument("--metric", choices=("returns", "events"), default="returns")
    p.add_argument("--threshold", type=float, default=0.95)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--min-samples", type=int, default=20)
    p.add_argument("--min-trades", type=int, default=1)
    p.add_argument("--representative", choices=("first", "hash"), default="first")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--pair-budget", type=int, default=100000)
    p.add_argument("--retrieval-budget", type=int, default=1000000)
    p.add_argument("--audit-sample", type=int, default=32)
    p.add_argument("--audit-pair-budget", type=int, default=10000)
    p.add_argument(
        "--observation-row-budget",
        type=int,
        default=100000,
        help="Maximum return+event rows per candidate; oversized candidates remain retained and unassessed.",
    )
    p = commands.add_parser("generate-module", help="Freeze and compile distinct native MODULE_SPEC assemblies.")
    p.add_argument("--source", type=_workload_source, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--count", type=int, required=True)
    p.add_argument(
        "--variants-per-assembly",
        type=int,
        default=1,
        help="Legal parameter instances per assembly; --count still counts assemblies.",
    )
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--max-proposals", type=int)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--memory-budget-mb", type=int, default=8192)
    p.add_argument("--min-free-memory-mb", type=int, default=512)
    p = commands.add_parser("audit-module", help="Reconstruct and recompile every frozen native candidate.")
    p.add_argument("--batch", type=Path, required=True)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--memory-budget-mb", type=int, default=8192)
    p.add_argument("--min-free-memory-mb", type=int, default=512)
    return root


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "scaffold":
            result = scaffold(args.template, args.output)
        elif args.command == "brief":
            from .authoring import authoring_brief

            result = authoring_brief(profile=args.profile, selected=args.capability, runs=args.run)
            if args.output is not None:
                write_json(args.output, result)
        elif args.command == "coverage":
            from .authoring import coverage

            result = coverage(args.run)
        elif args.command == "fixture":
            result = fixture(args.output)
        elif args.command == "check":
            from .checks import check_program

            result = check_program(args.source, profile=args.profile, samples=args.samples)
        elif args.command == "contract":
            from .engine import capability_report, load_profile
            from .program import load_program

            cfg, _ = load_profile(args.profile, output_root=args.source.resolve().parent / "output" / "contract")
            result = capability_report(load_program(args.source), cfg)
        elif args.command == "generate-module":
            from .native_resources import supervise_native

            result = supervise_native(
                "generate",
                source=args.source,
                output=args.output,
                count=args.count,
                seed=args.seed,
                resume=args.resume,
                max_proposals=args.max_proposals,
                workers=args.workers,
                memory_budget_mb=args.memory_budget_mb,
                min_free_memory_mb=args.min_free_memory_mb,
                variants_per_assembly=args.variants_per_assembly,
            )
        elif args.command == "audit-module":
            from .native_resources import supervise_native

            result = supervise_native(
                "audit",
                output=args.batch,
                workers=args.workers,
                memory_budget_mb=args.memory_budget_mb,
                min_free_memory_mb=args.min_free_memory_mb,
            )
        elif args.command == "generate":
            from .checks import source_checks
            from .generation import generate

            issues = source_checks(args.source)
            if issues:
                raise ValueError(f"source check failed: {issues}")
            result = generate(
                args.source,
                args.output,
                count=args.count,
                seed=args.seed,
                resume=args.resume,
                max_proposals=args.max_proposals,
                variants_per_logic=args.variants_per_logic,
            )
        elif args.command in {"run", "resume", "replay"}:
            from .executor import run_batch

            if args.command == "replay" and args.candidate_id is None and args.selection is None:
                raise ValueError("replay requires --candidate-id or --selection")
            result = run_batch(
                args.batch,
                args.profile,
                args.output,
                workers=args.workers,
                worker_memory_mb=args.worker_memory_mb,
                feature_cache_mb=args.feature_cache_mb,
                raw_cache_mb=args.raw_cache_mb,
                market_cache_dir=args.market_cache_dir,
                worker_max_jobs=args.worker_max_jobs,
                timeout_sec=args.timeout_sec,
                resume=args.command == "resume",
                retry_failed=args.retry_failed,
                use_raw_cache=not args.no_panel_reuse,
                max_tasks=args.max_tasks,
                memory_budget_mb=args.memory_budget_mb,
                candidate_id=args.candidate_id,
                export_observations=args.export_observations,
                selection=args.selection,
            )
        elif args.command == "screen":
            from .similarity import screen_run

            result = screen_run(
                args.run,
                args.output,
                enabled=args.enable,
                method=args.method,
                metric=args.metric,
                threshold=args.threshold,
                start=args.start,
                end=args.end,
                min_samples=args.min_samples,
                min_trades=args.min_trades,
                representative=args.representative,
                seed=args.seed,
                pair_budget=args.pair_budget,
                retrieval_budget=args.retrieval_budget,
                audit_sample=args.audit_sample,
                audit_pair_budget=args.audit_pair_budget,
                observation_row_budget=args.observation_row_budget,
            )
        else:
            from .receipts import verify_receipt, write_receipt
            from .reporting import report_run

            if args.verify_receipt is not None:
                if args.artifact_root is None or args.receipt or args.csv or args.bundle or args.receipt_extra:
                    raise ValueError("verify-receipt requires artifact-root and cannot produce another export")
                result = verify_receipt(args.verify_receipt, artifact_root=args.artifact_root)
            else:
                result = report_run(args.run, export_csv=args.csv)
                if args.receipt is not None:
                    if args.artifact_root is None:
                        raise ValueError("receipt export requires an explicit artifact-root")
                    result["receipt"] = write_receipt(
                        args.run,
                        args.receipt,
                        artifact_root=args.artifact_root,
                        extras=args.receipt_extra,
                        bundle=args.bundle,
                    )
                elif args.bundle or args.receipt_extra:
                    raise ValueError("bundle and receipt-extra require receipt")
        print(json.dumps(json_value(result), ensure_ascii=False, indent=2, allow_nan=False))
        if result.get("ok") is False or result.get("counts", {}).get("failed", 0):
            return 1
        return 2 if result.get("status") == "blocked_memory" else 0
    except KeyboardInterrupt:
        print(json.dumps({"status": "interrupted"}))
        return 130
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2
