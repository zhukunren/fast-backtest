"""Capture and compare paired reports for the destructive runtime rewrite."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Mapping

if __package__ in {None, ""}:
    _ROOT = Path(__file__).resolve().parents[1]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from tools.rewrite_acceptance_capture import capture_offline_report, capture_owner_report
    from tools.rewrite_acceptance_compare import compare_reports
    from tools.rewrite_acceptance_projection import financial_digest_from_result  # noqa: F401
else:
    from .rewrite_acceptance_capture import capture_offline_report, capture_owner_report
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
        raise ValueError(
            f"acceptance report schema must be {REPORT_SCHEMA_VERSION}: {path}"
        )
    return payload


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare exact financial digests and paired rewrite wall/RSS reports."
    )
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--candidate", type=Path, default=None)
    parser.add_argument(
        "--capture-offline",
        action="store_true",
        help="Capture the fixed token-free offline workload into --json-out.",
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
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    try:
        if args.capture_offline:
            if args.json_out is None:
                parser.error("--capture-offline requires --json-out")
            report = capture_offline_report(args.json_out, paired_runs=int(args.paired_runs))
            print(
                f"[CAPTURED] rewrite_acceptance paired_runs={args.paired_runs} "
                f"output={args.json_out}"
            )
            return 0 if report.get("status") == "captured" else 1
        if args.capture_owners:
            if args.json_out is None:
                parser.error("--capture-owners requires --json-out")
            report = capture_owner_report(
                args.json_out,
                include_web=not bool(args.no_web),
                start=str(args.start),
                end=str(args.end),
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
    return 0 if result["status"] == "PASS" else (2 if result["status"] == "INCONCLUSIVE" else 1)


if __name__ == "__main__":
    raise SystemExit(main())
