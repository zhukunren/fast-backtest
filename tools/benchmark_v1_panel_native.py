"""Reproducible candidate and paired A/B benchmark for the V1 panel-native runtime."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

if __package__:
    from . import benchmark_v1_input_contracts as input_contracts
    from .benchmark_v1_financial_digest import (
        BenchmarkError,
        _json_safe,
        _read_json,
        _write_json,
        compare_financial_snapshots,
        sha256_file,
        write_financial_snapshot,
    )
    from .benchmark_v1_panel_native_reports import (
        _candidate_report,
        _correctness_report,
        _mini_report,
        _paired_report,
        _ratio_stats,
    )
    from .benchmark_v1_panel_native_worker import (
        BOOTSTRAP_SEED,
        _build_case_overrides,
        _fixed_worker_env,
        _run_worker,
        _selected_cases,
        _worker_run,
        code_identity,
        environment_identity,
        financial_stages_from_result,
    )
else:
    import benchmark_v1_input_contracts as input_contracts
    from benchmark_v1_financial_digest import (
        BenchmarkError,
        _json_safe,
        _read_json,
        _write_json,
        compare_financial_snapshots,
        sha256_file,
        write_financial_snapshot,
    )
    from benchmark_v1_panel_native_reports import (
        _candidate_report,
        _correctness_report,
        _mini_report,
        _paired_report,
        _ratio_stats,
    )
    from benchmark_v1_panel_native_worker import (
        BOOTSTRAP_SEED,
        _build_case_overrides,
        _fixed_worker_env,
        _run_worker,
        _selected_cases,
        _worker_run,
        code_identity,
        environment_identity,
        financial_stages_from_result,
    )

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# Re-export helpers for existing callers/tests.
__all__ = [
    "financial_stages_from_result",
    "code_identity",
    "environment_identity",
    "_build_case_overrides",
    "_fixed_worker_env",
    "_run_worker",
    "_worker_run",
    "write_financial_snapshot",
    "compare_financial_snapshots",
    "sha256_file",
    "_ratio_stats",
    "BOOTSTRAP_SEED",
]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    verify = subparsers.add_parser("verify-inputs", help="Verify every fixed input and source hash.")
    verify.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    verify.add_argument("--panel-path", default="")

    freeze = subparsers.add_parser(
        "freeze-inputs",
        help="Explicitly freeze inputs and update the versioned S0 benchmark spec.",
    )
    freeze.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    freeze.add_argument("--source-compiled-plan", required=True)
    freeze.add_argument("--panel-path", required=True)

    compare = subparsers.add_parser("compare-digests", help="Compare two canonical digest snapshots.")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)

    candidate = subparsers.add_parser("candidate", help="Run local candidate-only samples.")
    candidate.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    candidate.add_argument("--repo-root", default=str(ROOT))
    candidate.add_argument("--panel-path", default="")
    candidate.add_argument("--cases", default="P0")
    candidate.add_argument("--warmups", type=int, default=0)
    candidate.add_argument("--repeats", type=int, default=1)
    candidate.add_argument("--output-dir", default="output/tools/v1_panel_native_candidate")
    candidate.add_argument("--json-out", default="")

    correctness = subparsers.add_parser(
        "correctness",
        help="Run one clean-worktree P1/P4 digest-only DecisionBatch correctness audit.",
    )
    correctness.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    correctness.add_argument("--baseline-worktree", required=True)
    correctness.add_argument("--candidate-worktree", required=True)
    correctness.add_argument("--panel-path", default="")
    correctness.add_argument("--cases", default=",".join(("P1", "P4")))
    correctness.add_argument("--output-dir", default="output/tools/v1_panel_native_correctness")
    correctness.add_argument("--json-out", default="")

    mini = subparsers.add_parser(
        "mini-performance",
        help="Run the bounded clean-worktree P1/P4 no-regression protocol.",
    )
    mini.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    mini.add_argument("--baseline-worktree", required=True)
    mini.add_argument("--candidate-worktree", required=True)
    mini.add_argument("--panel-path", default="")
    mini.add_argument("--cases", default=",".join(("P1", "P4")))
    mini.add_argument("--warmups", type=int, default=1)
    mini.add_argument("--pairs", type=int, default=3)
    mini.add_argument("--output-dir", default="output/tools/v1_panel_native_mini_performance")
    mini.add_argument("--json-out", default="")

    paired = subparsers.add_parser("paired", help="Run the formal clean-worktree paired A/B protocol.")
    paired.add_argument("--spec", default=str(input_contracts.DEFAULT_SPEC))
    paired.add_argument("--baseline-worktree", required=True)
    paired.add_argument("--candidate-worktree", required=True)
    paired.add_argument("--panel-path", default="")
    paired.add_argument("--cases", default="P1,P2,P3,P4,P5")
    paired.add_argument("--warmups", type=int, default=3)
    paired.add_argument("--pairs", type=int, default=15)
    paired.add_argument("--output-dir", default="output/tools/v1_panel_native_paired")
    paired.add_argument("--json-out", default="")

    worker = subparsers.add_parser("worker", help=argparse.SUPPRESS)
    worker.add_argument("--repo-root", required=True)
    worker.add_argument("--spec", required=True)
    worker.add_argument("--case", required=True)
    worker.add_argument("--panel-path", required=True)
    worker.add_argument("--output-dir", required=True)
    worker.add_argument("--result-json", required=True)
    worker.add_argument("--marker", required=True)
    worker.add_argument("--baseline-legacy-contract", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify-inputs":
            spec_path = input_contracts._spec_path(args.spec)
            report = input_contracts.verify_inputs(
                spec_path,
                panel_path_override=Path(args.panel_path).resolve() if args.panel_path else None,
            )
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["ok"] else 1
        if args.command == "freeze-inputs":
            report = input_contracts.freeze_inputs(
                input_contracts._spec_path(args.spec),
                source_compiled_plan=Path(args.source_compiled_plan),
                panel_path=Path(args.panel_path),
            )
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["ok"] else 1
        if args.command == "compare-digests":
            report = compare_financial_snapshots(Path(args.baseline), Path(args.candidate))
            print(json.dumps(_json_safe(report), ensure_ascii=True, sort_keys=True))
            return 0 if report["equal"] else 1
        if args.command == "worker":
            _worker_run(args)
            return 0

        spec_path = input_contracts._spec_path(args.spec).resolve()
        spec = _read_json(spec_path)
        panel_record = spec["inputs"]["panel"]  # type: ignore[index]
        panel_path = (
            Path(args.panel_path).resolve()
            if args.panel_path
            else input_contracts._resolve_input_path(spec_path, panel_record["path"])
        )
        verified = input_contracts.verify_inputs(spec_path, panel_path_override=panel_path)
        if not verified["ok"]:
            raise BenchmarkError("fixed input verification failed: " + " | ".join(verified["errors"]))
        cases = _selected_cases(spec, args.cases)
        output_dir = Path(args.output_dir)
        if not output_dir.is_absolute():
            output_dir = ROOT / output_dir
        output_dir = output_dir.resolve()
        if args.command == "candidate":
            report = _candidate_report(
                spec_path=spec_path,
                repo_root=Path(args.repo_root),
                panel_path=panel_path,
                cases=cases,
                warmups=max(0, int(args.warmups)),
                repeats=max(1, int(args.repeats)),
                output_dir=output_dir,
            )
        elif args.command == "correctness":
            report = _correctness_report(
                spec_path=spec_path,
                baseline_root=Path(args.baseline_worktree),
                candidate_root=Path(args.candidate_worktree),
                panel_path=panel_path,
                cases=cases,
                output_dir=output_dir,
            )
        elif args.command == "mini-performance":
            report = _mini_report(
                spec_path=spec_path,
                baseline_root=Path(args.baseline_worktree),
                candidate_root=Path(args.candidate_worktree),
                panel_path=panel_path,
                cases=cases,
                warmups=int(args.warmups),
                pair_count=int(args.pairs),
                output_dir=output_dir,
            )
        else:
            report = _paired_report(
                spec_path=spec_path,
                baseline_root=Path(args.baseline_worktree),
                candidate_root=Path(args.candidate_worktree),
                panel_path=panel_path,
                cases=cases,
                warmups=max(0, int(args.warmups)),
                pair_count=max(1, int(args.pairs)),
                output_dir=output_dir,
            )
        json_out = Path(args.json_out) if args.json_out else output_dir / "report.json"
        if not json_out.is_absolute():
            json_out = ROOT / json_out
        _write_json(json_out, report)
        success = bool(report["passed"]) if args.command in {"correctness", "mini-performance"} else bool(report["valid"])
        print(
            json.dumps(
                {
                    "ok": success,
                    "report": str(json_out),
                    "mode": report["mode"],
                    "correctness_equal": report.get("correctness_equal"),
                    "performance_no_regression": report.get("performance_no_regression"),
                    "valid": report["valid"],
                    "passed": report.get("passed", report["valid"]),
                },
                ensure_ascii=True,
                sort_keys=True,
            )
        )
        return 0 if success else 1
    except BenchmarkError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
