"""Capture and compare paired reports for the destructive runtime rewrite."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

if __package__ in {None, ""}:
    _ROOT = Path(__file__).resolve().parents[1]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from tools.rewrite_acceptance_capture import (
        WEB_CASES,
        capture_offline_report,
        capture_owner_report,
        capture_web_protocol_pair,
    )
    from tools.rewrite_acceptance_compare import compare_reports
    from tools.rewrite_acceptance_projection import financial_digest_from_result  # noqa: F401
else:
    from .rewrite_acceptance_capture import (
        WEB_CASES,
        capture_offline_report,
        capture_owner_report,
        capture_web_protocol_pair,
    )
    from .rewrite_acceptance_compare import compare_reports
    from .rewrite_acceptance_projection import financial_digest_from_result  # noqa: F401


REPORT_SCHEMA_VERSION = 1


def _load_report(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read acceptance report {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"acceptance report must be an object: {path}")
    if payload.get("schema_version") != REPORT_SCHEMA_VERSION:
        raise ValueError(f"acceptance report schema must be {REPORT_SCHEMA_VERSION}: {path}")
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")


def _print_architecture_decision(result: Mapping[str, Any]) -> None:
    decision = result.get("architecture_decision", {})
    print(f"[ARCHITECTURE {decision.get('status', 'DEFER')}] {decision.get('reason', 'evidence_missing')}")
    for item in decision.get("investigation_priorities", ())[:5]:
        print(
            f"[STAGE] {item['owner']} {item['case']} {item['stage']} "
            f"{item['baseline_median_sec']:.6f} -> {item['candidate_median_sec']:.6f}s "
            f"delta={item['median_delta_sec']:+.6f}s"
        )


def _comparison_exit_code(result: Mapping[str, Any], *, require_architecture_evidence: bool) -> int:
    if result["status"] == "FAIL":
        return 1
    if result["status"] == "INCONCLUSIVE" or (
        require_architecture_evidence and result.get("architecture_decision", {}).get("status") != "ACCEPT"
    ):
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare exact financial digests and paired rewrite wall/RSS reports.")
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--candidate", type=Path, default=None)
    parser.add_argument("--web-protocol", type=Path, default=None)
    parser.add_argument("--baseline-root", type=Path, default=None)
    parser.add_argument("--candidate-root", type=Path, default=None)
    parser.add_argument("--owners", nargs="*", default=None)
    parser.add_argument("--cases", nargs="+", choices=WEB_CASES, default=None)
    parser.add_argument("--financial-only", action="store_true")
    parser.add_argument(
        "--final-returns-only",
        action="store_true",
        help="User-selected lightweight scope: compare only final cumulative returns for all 29 owners; no performance acceptance.",
    )
    parser.add_argument(
        "--reuse-runs",
        action="append",
        type=Path,
        default=[],
        help="Reuse verified completed backtests from a prior matching paired-run sample directory (final-returns-only).",
    )
    parser.add_argument(
        "--extend-case",
        action="append",
        default=[],
        help="Retain existing samples and extend one owner/case to seven pairs, e.g. web:alpha:cold.",
    )
    parser.add_argument(
        "--capture-offline", action="store_true", help="Capture the fixed token-free offline workload into --json-out."
    )
    parser.add_argument(
        "--capture-owners",
        action="store_true",
        help="Capture every active strategy owner on the deterministic local fixture.",
    )
    parser.add_argument("--no-web", action="store_true", help="Exclude Web strategy owners from owner capture.")
    parser.add_argument("--start", default="20250102")
    parser.add_argument("--end", default="20250331")
    parser.add_argument("--paired-runs", type=int, default=15)
    parser.add_argument("--all-owners", action="store_true")
    parser.add_argument(
        "--require-architecture-evidence",
        action="store_true",
        help="Return 2 unless overall acceptance and complete paired stage evidence allow ACCEPT.",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        if args.final_returns_only and args.web_protocol is None:
            parser.error("--final-returns-only requires --web-protocol")
        if args.reuse_runs and not args.final_returns_only:
            parser.error("--reuse-runs requires --final-returns-only")
        if args.web_protocol is not None:
            if args.baseline_root is None or args.candidate_root is None:
                parser.error("--web-protocol requires --baseline-root and --candidate-root")
            if args.json_out is None:
                parser.error("--web-protocol requires --json-out")
            if args.final_returns_only:
                if args.require_architecture_evidence or args.financial_only or args.owners or args.extend_case:
                    parser.error(
                        "final-returns-only is a separate lightweight scope; it cannot assert architecture/performance acceptance or omit owners"
                    )
                if __package__ in {None, ""}:
                    from tools.rewrite_acceptance_final_returns import capture_final_returns
                else:
                    from .rewrite_acceptance_final_returns import capture_final_returns
                report = capture_final_returns(
                    args.json_out,
                    protocol_path=args.web_protocol,
                    baseline_root=args.baseline_root,
                    candidate_root=args.candidate_root,
                    reuse_roots=args.reuse_runs,
                )
                print(
                    f"[{report['status']}] final-return-only acceptance: {report['summary']['exact_equal']}/29 exact; performance not evaluated"
                )
                return 0 if report["status"] == "PASS" else 1 if report["status"] == "FAIL" else 2
            report = capture_web_protocol_pair(
                args.json_out,
                protocol_path=args.web_protocol,
                baseline_root=args.baseline_root,
                candidate_root=args.candidate_root,
                requested_owners=args.owners,
                cases=tuple(args.cases or ("warm",)),
                paired_runs=int(args.paired_runs),
                financial_only=bool(args.financial_only),
                extended_cases=args.extend_case,
            )
            comparison = report.get("comparison", {})
            print(
                f"[{report['status']}] web27 rewrite_acceptance "
                f"owners={len(report.get('selected_owner_ids', ()))} "
                f"cases={','.join(report.get('cases', ()))}"
            )
            for finding in comparison.get("findings", ()) if isinstance(comparison, Mapping) else ():
                print(json.dumps(finding, ensure_ascii=True, sort_keys=True))
            _print_architecture_decision(comparison)
            return _comparison_exit_code(comparison, require_architecture_evidence=args.require_architecture_evidence)
        if args.capture_offline:
            if args.require_architecture_evidence:
                parser.error("--require-architecture-evidence requires comparison or --web-protocol")
            if args.json_out is None:
                parser.error("--capture-offline requires --json-out")
            report = capture_offline_report(args.json_out, paired_runs=int(args.paired_runs))
            print(f"[CAPTURED] rewrite_acceptance paired_runs={args.paired_runs} output={args.json_out}")
            return 0 if report.get("status") == "captured" else 1
        if args.capture_owners:
            if args.require_architecture_evidence:
                parser.error("--require-architecture-evidence requires comparison or --web-protocol")
            if args.json_out is None:
                parser.error("--capture-owners requires --json-out")
            report = capture_owner_report(
                args.json_out, include_web=not bool(args.no_web), start=str(args.start), end=str(args.end)
            )
            print(f"[CAPTURED] rewrite_acceptance owners output={args.json_out}")
            return 0 if report.get("status") == "captured" else 1
        if args.baseline is None or args.candidate is None:
            parser.error("--baseline and --candidate are required unless a capture option is used")
        result = compare_reports(
            _load_report(args.baseline),
            _load_report(args.candidate),
            paired_runs=int(args.paired_runs),
            require_all_owners=bool(args.all_owners),
        )
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
        return 2
    if args.json_out is not None:
        _write_json(args.json_out, result)
    print(
        f"[{result['status']}] rewrite_acceptance paired_runs={result['paired_runs']} "
        f"owners={len(result['performance']['owners'])}"
    )
    for finding in result["findings"]:
        print(json.dumps(finding, ensure_ascii=True, sort_keys=True))
    _print_architecture_decision(result)
    return _comparison_exit_code(result, require_architecture_evidence=args.require_architecture_evidence)


if __name__ == "__main__":
    raise SystemExit(main())
