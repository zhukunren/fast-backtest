from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .common import (
    canonical_json_bytes,
    environment_identity,
    git_identity,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json,
)
from .final_strategy_replay import normalized_summary


ROOT = Path(__file__).resolve().parents[2]
REPORT_SCHEMA_VERSION = 1
VARIANTS = (
    {
        "id": "baseline_close_5bp_tax",
        "description": "Original after-hours fixed-price close execution assumption and 5 bp sell tax.",
        "overrides": {},
    },
    {
        "id": "next_open_5bp_tax",
        "description": "All exit signals execute at the following open; 5 bp sell tax.",
        "overrides": {"run.exec_sell_timing": "next_open"},
    },
    {
        "id": "close_10bp_tax",
        "description": "Original close execution assumption with a fixed 10 bp sell tax as a conservative bound.",
        "overrides": {"transaction_cost.stamp_duty_rate": 0.001},
    },
    {
        "id": "next_open_10bp_tax",
        "description": "Following-open exits and fixed 10 bp sell tax combined.",
        "overrides": {
            "run.exec_sell_timing": "next_open",
            "transaction_cost.stamp_duty_rate": 0.001,
        },
    },
)


def _run_variant(
    *,
    base_protocol: Mapping[str, Any],
    base_protocol_path: Path,
    source_path: Path,
    variant: Mapping[str, Any],
    output_dir: Path,
    timeout_sec: float,
) -> dict[str, Any]:
    variant_dir = output_dir / str(variant["id"])
    variant_dir.mkdir(parents=True, exist_ok=False)
    protocol = copy.deepcopy(dict(base_protocol))
    protocol["experiment_id"] = (
        f"jshs_trading_sensitivity_20260813_{variant['id']}"
    )
    protocol["sensitivity_parent"] = {
        "path": str(base_protocol_path),
        "sha256": sha256_file(base_protocol_path),
    }
    measurement = protocol.get("measurement_contract")
    if not isinstance(measurement, dict):
        raise ValueError("base protocol has no measurement_contract")
    fixed_overrides = measurement.get("fixed_overrides")
    if not isinstance(fixed_overrides, dict):
        raise ValueError("base protocol has no fixed_overrides")
    raw_overrides = variant.get("overrides")
    if not isinstance(raw_overrides, Mapping):
        raise ValueError("variant overrides must be an object")
    fixed_overrides.update(raw_overrides)
    protocol["sensitivity_variant"] = dict(variant)
    derived_protocol_path = variant_dir / "protocol.json"
    write_json(derived_protocol_path, protocol)

    command = [
        sys.executable,
        "-m",
        "tools.paper_experiments.workflow_comparison_worker",
        "--protocol",
        str(derived_protocol_path),
        "--source",
        str(source_path),
        "--output-dir",
        str(variant_dir / "run_output"),
    ]
    started = time.perf_counter()
    completed = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=timeout_sec,
    )
    wall_sec = time.perf_counter() - started
    (variant_dir / "stdout.txt").write_text(completed.stdout, encoding="utf-8")
    (variant_dir / "stderr.txt").write_text(completed.stderr, encoding="utf-8")
    summary_path = variant_dir / "run_output" / "summary.json"
    if not summary_path.is_file():
        raise RuntimeError(
            f"variant {variant['id']} exited {completed.returncode} without summary.json"
        )
    summary = read_json(summary_path)
    if completed.returncode != 0 or not bool(summary.get("ok")):
        raise RuntimeError(
            f"variant {variant['id']} failed: {summary.get('status')} {summary.get('reason')}"
        )
    normalized = normalized_summary(summary)
    result = {
        "variant": dict(variant),
        "return_code": int(completed.returncode),
        "wall_sec": wall_sec,
        "derived_protocol_sha256": sha256_file(derived_protocol_path),
        "summary_sha256": sha256_file(summary_path),
        "normalized_digest": sha256_bytes(canonical_json_bytes(normalized)),
        "metrics": summary.get("metrics", {}),
        "objective": summary.get("objective", {}),
        "universe": {
            "stock_count": (summary.get("universe", {}).get("metadata", {}) or {}).get(
                "resolved_count"
            ),
            "stock_code_hash": summary.get("universe", {}).get("stock_code_hash"),
        },
        "execution": {
            "sell_timing": fixed_overrides.get("run.exec_sell_timing"),
            "stamp_duty_rate": fixed_overrides.get(
                "transaction_cost.stamp_duty_rate"
            ),
        },
        "normalized_summary": normalized,
    }
    write_json(variant_dir / "result.json", result)
    return result


def run_trading_sensitivity(
    *,
    base_protocol_path: Path,
    source_path: Path,
    output_dir: Path,
    timeout_sec: float = 300.0,
) -> dict[str, Any]:
    base_protocol_path = base_protocol_path.resolve()
    source_path = source_path.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(output_dir)
    if sha256_file(source_path) != "c8458d33913e553cc54a1930a6606172cd443c5f294ae496d14342bb7ace62f3":
        raise ValueError("final strategy source hash differs from the frozen strategy")
    base_protocol = read_json(base_protocol_path)
    output_dir.mkdir(parents=True)
    results: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for variant in VARIANTS:
        try:
            results.append(
                _run_variant(
                    base_protocol=base_protocol,
                    base_protocol_path=base_protocol_path,
                    source_path=source_path,
                    variant=variant,
                    output_dir=output_dir,
                    timeout_sec=timeout_sec,
                )
            )
        except Exception as exc:
            failures.append(
                {
                    "variant": str(variant["id"]),
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
            )
            break
    baseline = next(
        (item for item in results if item["variant"]["id"] == "baseline_close_5bp_tax"),
        None,
    )
    baseline_metrics = baseline.get("metrics", {}) if isinstance(baseline, dict) else {}
    comparisons = []
    for result in results:
        metrics = result.get("metrics", {})
        comparisons.append(
            {
                "variant_id": result["variant"]["id"],
                "cum_return": metrics.get("cum_return"),
                "max_drawdown": metrics.get("max_drawdown"),
                "actual_segment_win_rate": metrics.get("actual_segment_win_rate"),
                "cum_return_difference_from_baseline": (
                    float(metrics["cum_return"]) - float(baseline_metrics["cum_return"])
                    if "cum_return" in metrics and "cum_return" in baseline_metrics
                    else None
                ),
                "objective_passed": result.get("objective", {}).get("passed"),
            }
        )
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "experiment_id": "jshs_trading_sensitivity_20260813",
        "valid": not failures and len(results) == len(VARIANTS),
        "base_protocol_path": str(base_protocol_path),
        "base_protocol_sha256": sha256_file(base_protocol_path),
        "strategy_path": str(source_path),
        "strategy_sha256": sha256_file(source_path),
        "tax_interpretation": (
            "The engine supports one fixed sell stamp-duty rate per run. The 10 bp run "
            "is a conservative bound: China reduced securities transaction stamp duty "
            "from 10 bp to 5 bp on 2023-08-28; this experiment does not claim an exact "
            "date-segmented historical tax replay."
        ),
        "close_execution_interpretation": (
            "signal_close is interpreted as participation in the growth boards' "
            "after-hours fixed-price mechanism at the official close. This avoids "
            "price foreknowledge only under that mechanism and assumes fill availability; "
            "after-hours liquidity and partial fills are not modeled."
        ),
        "comparisons": comparisons,
        "results": results,
        "failures": failures,
        "environment": environment_identity(),
        "git": git_identity(ROOT),
    }
    write_json(output_dir / "report.json", report)
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--protocol",
        type=Path,
        default=Path("tools/paper_experiments/protocol_workflow_comparison_20260813.json"),
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(
            "strategy_library/generated/codex_paper_2021_2025_target_search.py"
        ),
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--timeout-sec", type=float, default=300.0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(list(argv) if argv is not None else None)
    report = run_trading_sensitivity(
        base_protocol_path=args.protocol,
        source_path=args.source,
        output_dir=args.output_dir,
        timeout_sec=args.timeout_sec,
    )
    print(
        json.dumps(
            {
                "valid": report["valid"],
                "comparisons": report["comparisons"],
                "report": str(args.output_dir.resolve() / "report.json"),
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
