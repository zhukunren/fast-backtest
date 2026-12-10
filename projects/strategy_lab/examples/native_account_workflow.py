"""Reproducible native -> accounts -> screening -> representative replay workflow.

Run from the repository's installed development environment. Default inputs are
synthetic. --compare-paths compares identical candidates against direct framework
execution; screening task reduction is reported separately from that comparison.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from strategy_lab.candidates import open_candidates
from strategy_lab.cli import fixture
from strategy_lab.engine import EngineSession, bind_program_config, load_profile, preflight_descriptor
from strategy_lab.executor import run_batch
from strategy_lab.identity import file_sha256, write_json
from strategy_lab.measurement import directory_bytes, resource_measurement
from strategy_lab.native_resources import supervise_native
from strategy_lab.reporting import report_run
from strategy_lab.similarity import read_selection, screen_run


def demo_profile(root):
    from app.offline_smoke_service import build_offline_smoke_panel

    profile = Path(fixture(root)["profile"])
    original = pd.read_csv(root / "prices" / "300001.SZ.csv", dtype={"stock_code": str})
    codes = ["300001.SZ"]
    for index in range(1, 4):
        code = f"30000{index + 1}.SZ"
        codes.append(code)
        frame = original.copy()
        frame["stock_code"] = code
        scale = 1 + index * 0.1 + np.arange(len(frame)) * 0.0005 * (index + 1)
        for column in ("open", "high", "low", "close"):
            frame[column] *= scale
        frame["volume"] *= 1 + index * 0.4
        frame.to_csv(root / "prices" / f"{code}.csv", index=False)
    pd.DataFrame({"stock_code": codes, "stock_name": ["FIXTURE"] * len(codes)}).to_csv(
        root / "stock_basic.csv", index=False
    )
    build_offline_smoke_panel(root, root / "panel.parquet")
    return profile


def compare_paths(batch, profile, output):
    # The optional oracle belongs to the repository, outside the installed package.
    repository = Path(__file__).resolve().parents[3]
    if str(repository) not in sys.path:
        sys.path.insert(0, str(repository))
    from backtest.context import RunControl, prepare_backtest
    from backtest.orchestration import run_prepared_backtest
    from config.app_config import session_config_scope
    from core.contracts.execution import get_execution_policy
    from data.timing_readers import frozen_reference_inputs
    from strategies.api import LoadedStrategyDescriptor
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    catalog = open_candidates(batch)
    cfg, _ = load_profile(profile, output_root=output / "runtime")
    cfg = bind_program_config(cfg, catalog.program)
    hashes = {}
    timing_totals = {"shared_input": {}, "direct_framework": {}}
    measurements = {}
    for path in ("shared_input", "direct_framework"):
        session = EngineSession(
            cfg,
            catalog.program,
            output / path,
            feature_cache_bytes=0,
            raw_cache_bytes=64 * 1024**2,
            use_raw_cache=path == "shared_input",
        )
        try:
            with resource_measurement() as measured, catalog.snapshot() as frozen:
                for record in catalog.records(frozen):
                    if path == "shared_input":
                        summary = session.execute(
                            {"candidate_id": record.candidate_id, "parameters": record.payload}, include_result=True
                        )
                        result = summary["_run_result"]
                        timings = summary["timings_sec"]
                    else:
                        # The oracle bypasses the new native execution adapter/compiler.
                        strategy = catalog.program.module.build_strategy(
                            record.payload["selection"], record.payload["values"]
                        )
                        descriptor = LoadedStrategyDescriptor.build(
                            module_path=catalog.program.owner, strategy=strategy, module=catalog.program.module
                        )
                        requirements = preflight_descriptor(descriptor, cfg)
                        with (
                            session_config_scope(cfg),
                            frozen_reference_inputs(session.inputs_identity["reference_files"]),
                        ):
                            prepared = prepare_backtest(
                                cfg=cfg,
                                spec=descriptor.spec,
                                risk_cfg=descriptor.risk_control,
                                execution_policy=get_execution_policy(cfg),
                                execution=session.execution,
                                artifact_policy="none",
                                strategy=strategy,
                                strategy_descriptor=descriptor,
                                requirements=requirements,
                            )
                            result = run_prepared_backtest(
                                prepared, control=RunControl(), logger=session.logger, run_id=record.candidate_id
                            )
                        timings = result.timings_sec
                    value = financial_digest_from_result(result)[0]
                    hashes.setdefault(record.candidate_id, {})[path] = value
                    for key, seconds in timings.items():
                        timing_totals[path][key] = timing_totals[path].get(key, 0.0) + seconds
            measurements[path] = dict(measured)
        finally:
            session.close()
    exact = all(item["shared_input"] == item["direct_framework"] for item in hashes.values())
    result = {
        "financial_exact": exact,
        "candidates": len(hashes),
        "financial_digests": hashes,
        "paths": measurements,
        "timing_totals_sec": timing_totals,
        "scope": "identical frozen candidates and financial configuration; native features uncached; warm-up/order not randomized; no canonical performance non-regression claim",
    }
    write_json(output / "equal_workload.json", result)
    if not exact:
        raise ValueError("direct framework financial digest differs")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--count", type=int, default=4)
    parser.add_argument("--variants-per-assembly", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--worker-memory-mb", type=int, default=512)
    parser.add_argument("--memory-budget-mb", type=int, default=8192)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--enable-screen", action="store_true")
    parser.add_argument("--compare-paths", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() and not args.resume and any(sorted(output.iterdir(), key=lambda p: p.name.casefold())):
        raise ValueError("example output must be new; use --resume to retain all existing evidence")
    output.mkdir(parents=True, exist_ok=True)
    profile = args.profile.resolve() if args.profile else output / "data" / "profile.json"
    if args.profile is None and not profile.exists():
        profile = demo_profile(output / "data")
    source = (
        Path(__file__).resolve().parents[3] / "research/strategy_lab/workloads" / "native_account_demo" / "module.py"
    )
    batch = output / "candidates"
    result = {
        "scope": "synthetic engineering fixture" if args.profile is None else "user-supplied fixed profile",
        "profile": str(profile),
    }

    def finish(status):
        result["status"] = status
        result["output_bytes"] = directory_bytes(output)
        write_json(output / "workflow.json", result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if status == "completed" else 2

    result["generation"] = supervise_native(
        "generate",
        source=source,
        output=batch,
        count=args.count,
        seed=args.seed,
        variants_per_assembly=args.variants_per_assembly,
        resume=(batch / "candidates.sqlite").exists(),
        workers=args.workers,
        memory_budget_mb=args.memory_budget_mb,
    )
    if result["generation"]["status"] != "completed":
        return finish(result["generation"]["status"])
    result["audit"] = supervise_native(
        "audit", output=batch, workers=args.workers, memory_budget_mb=args.memory_budget_mb
    )
    if result["audit"]["status"] != "passed":
        return finish(result["audit"]["status"])
    candidate_hash = file_sha256(batch / "candidates.sqlite")
    options = {
        "workers": args.workers,
        "worker_memory_mb": args.worker_memory_mb,
        "feature_cache_mb": 0,
        "export_observations": True,
        "memory_budget_mb": args.memory_budget_mb,
    }
    for label, selection in (("run", None), ("representatives", output / "selection_exact")):
        if label == "representatives":
            catalog = open_candidates(batch)
            for method in ("exact", "lsh"):
                directory = output / f"selection_{method}"
                if directory.exists() and args.resume:
                    _, screen = read_selection(directory, catalog)
                    if screen["binding"]["options"]["enabled"] != args.enable_screen:
                        raise ValueError("selection options changed; use a new example directory")
                else:
                    screen = screen_run(
                        output / "run", directory, enabled=args.enable_screen, method=method, min_trades=0
                    )
                result[f"screen_{method}"] = screen
        run = output / label
        first = run_batch(
            batch, profile, run, selection=selection, resume=(run / "run.sqlite").exists(), max_tasks=2, **options
        )
        result[label + "_first"] = first
        if first["status"] == "blocked_memory":
            return finish("blocked_memory")
        done = (
            run_batch(batch, profile, run, selection=selection, resume=True, **options)
            if first["status"] == "paused_limit"
            else first
        )
        result[label] = done
        result[label + "_report"] = report_run(run, export_csv=run / "summary.csv")
        if done["counts"]["failed"] or done["counts"]["pending"]:
            return finish("incomplete_accounts")
    result["candidate_catalog_unchanged"] = file_sha256(batch / "candidates.sqlite") == candidate_hash
    result["status"] = "accounts_completed"
    write_json(output / "workflow.json", result)
    if args.compare_paths:
        result["equal_workload"] = compare_paths(batch, profile, output / "comparison")
    result["research_budget"] = {
        "full_account_tasks": result["run"]["total"],
        "representative_account_tasks": result["representatives"]["total"],
        "screening_overhead_sec": result["screen_exact"]["wall_sec"],
        "scope": "task selection changes workload; this is not an equal-workload engine speedup",
    }
    return finish("completed")


if __name__ == "__main__":
    raise SystemExit(main())
