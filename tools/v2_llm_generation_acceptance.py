"""Batch acceptance for LLM-generated V2 signal + rule pairs."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.v2_acceptance_support import iso_now, json_safe, parse_engines, parse_windows, slugify, write_json  # noqa: E402
from tools.v2_strategy_rule_validation_pipeline import (  # noqa: E402
    run_strategy_rule_validation_pipeline,
)


DEFAULT_CASES = ROOT / "docs" / "validation" / "v2_llm_generation_cases.json"
DEFAULT_OUTPUT_DIR = ROOT / "output" / "tools" / "v2_llm_generation_acceptance"
DEFAULT_JSON_OUT = DEFAULT_OUTPUT_DIR / "matrix.json"
DEFAULT_WINDOWS = (("20250401", "20250430"),)
DEFAULT_MIN_SUCCESS_RATE = 1.0


def run_llm_generation_acceptance(
    *,
    cases_path: Path = DEFAULT_CASES,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    windows: tuple[tuple[str, str], ...] = DEFAULT_WINDOWS,
    engines: tuple[str, ...] = ("v2",),
    skip_real: bool = True,
    case_ids: tuple[str, ...] = (),
    min_success_rate: float = DEFAULT_MIN_SUCCESS_RATE,
    verbose_real: bool = False,
) -> dict[str, Any]:
    case_document = _load_cases(cases_path)
    selected = _select_cases(case_document["cases"], case_ids=case_ids)
    output_dir = Path(output_dir)
    records: list[dict[str, Any]] = []
    for index, case in enumerate(selected, start=1):
        case_id = str(case.get("case_id") or f"case_{index}")
        case_slug = slugify(case_id)
        case_output_dir = output_dir / case_slug
        print(f"[v2-llm-generation] case={case_id} index={index}/{len(selected)}")
        records.append(
            _run_one_case(
                case=case,
                case_output_dir=case_output_dir,
                windows=windows,
                engines=engines,
                skip_real=skip_real,
                verbose_real=verbose_real,
            )
        )
        print(f"[v2-llm-generation] done case={case_id} status={records[-1]['status']}")

    summary = _summarize_records(records, min_success_rate=min_success_rate)
    return {
        "artifact_type": "v2_llm_generation_acceptance",
        "schema_version": 1,
        "generated_at": iso_now(),
        "cases_path": str(cases_path),
        "skip_real": bool(skip_real),
        "engines": list(engines),
        "windows": [{"start_time": start, "end_time": end} for start, end in windows],
        "quality_gate": {
            "min_success_rate": float(min_success_rate),
            "passed": bool(summary["quality_gate_passed"]),
        },
        "summary": summary,
        "cases": records,
    }


def acceptance_exit_code(summary: Mapping[str, Any]) -> int:
    return 0 if bool(summary.get("quality_gate_passed", False)) else 1


def _run_one_case(
    *,
    case: Mapping[str, Any],
    case_output_dir: Path,
    windows: tuple[tuple[str, str], ...],
    engines: tuple[str, ...],
    skip_real: bool,
    verbose_real: bool,
) -> dict[str, Any]:
    case_id = str(case.get("case_id") or case_output_dir.name)
    signal_request = str(case.get("signal_request") or "").strip()
    rule_request = str(case.get("rule_request") or "").strip()
    if not signal_request or not rule_request:
        return {
            "case_id": case_id,
            "status": "failed",
            "error_type": "ValueError",
            "error": "case requires non-empty signal_request and rule_request",
            "expected": json_safe(case.get("expected", {})),
        }
    try:
        report_path = case_output_dir / "pipeline.json"
        signal_path = case_output_dir / "signal_strategy.py"
        rule_path = case_output_dir / "rule_profile.py"
        payload = run_strategy_rule_validation_pipeline(
            signal_request=signal_request,
            rule_request=rule_request,
            output_signal=signal_path,
            output_rule=rule_path,
            name=case_id,
            rule_template_id=str(case.get("rule_template_id") or "cn_a_share_cash_v1"),
            windows=windows,
            engines=engines,
            output_dir=case_output_dir,
            skip_real=skip_real,
            verbose_real=verbose_real,
        )
        write_json(report_path, json_safe(payload))
        phase_statuses = {
            name: phase.get("status", "")
            for name, phase in payload.get("phases", {}).items()
            if isinstance(phase, Mapping)
        }
        return {
            "case_id": case_id,
            "status": str(payload.get("status", "failed")),
            "description": str(case.get("description", "")),
            "expected": json_safe(case.get("expected", {})),
            "strategy_reference": payload.get("strategy_reference", ""),
            "rule_reference": payload.get("rule_reference", ""),
            "phase_statuses": phase_statuses,
            "pipeline_report": str(report_path),
            "pipeline_summary": _compact_pipeline_summary(payload),
        }
    except Exception as exc:
        return {
            "case_id": case_id,
            "status": "failed",
            "description": str(case.get("description", "")),
            "expected": json_safe(case.get("expected", {})),
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback_tail": "\n".join(traceback.format_exc().splitlines()[-40:]),
        }


def _compact_pipeline_summary(payload: Mapping[str, Any]) -> dict[str, Any]:
    phases = payload.get("phases", {})
    out: dict[str, Any] = {}
    if not isinstance(phases, Mapping):
        return out
    signal = phases.get("signal_synthetic_acceptance", {})
    if isinstance(signal, Mapping):
        out["signal"] = json_safe(signal.get("summary", {}))
    rule = phases.get("rule_synthetic_acceptance", {})
    if isinstance(rule, Mapping):
        out["rule"] = json_safe(rule.get("summary", {}))
    combo = phases.get("real_combo_acceptance", {})
    if isinstance(combo, Mapping):
        out["combo"] = json_safe(combo.get("summary", {"status": combo.get("status", "")}))
    return out


def _summarize_records(records: list[dict[str, Any]], *, min_success_rate: float) -> dict[str, Any]:
    total = len(records)
    completed = sum(1 for record in records if record.get("status") == "completed")
    failed = total - completed
    success_rate = (completed / total) if total else 0.0
    phase_failures: dict[str, int] = {}
    for record in records:
        phases = record.get("phase_statuses", {})
        if not isinstance(phases, Mapping):
            continue
        for phase, status in phases.items():
            if status == "failed":
                phase_failures[str(phase)] = phase_failures.get(str(phase), 0) + 1
    return {
        "case_count": total,
        "completed": completed,
        "failed": failed,
        "success_rate": success_rate,
        "min_success_rate": float(min_success_rate),
        "quality_gate_passed": bool(total > 0 and failed == 0 and success_rate >= float(min_success_rate)),
        "failed_case_ids": [str(record.get("case_id", "")) for record in records if record.get("status") != "completed"],
        "phase_failures": phase_failures,
    }


def _load_cases(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"V2 LLM generation cases file has no cases: {path}")
    normalized = [case for case in cases if isinstance(case, Mapping)]
    if len(normalized) != len(cases):
        raise ValueError(f"V2 LLM generation cases must be JSON objects: {path}")
    return {"schema_version": payload.get("schema_version", 1), "cases": normalized}


def _select_cases(cases: list[Mapping[str, Any]], *, case_ids: tuple[str, ...]) -> list[Mapping[str, Any]]:
    if not case_ids:
        return list(cases)
    wanted = {case_id.strip() for case_id in case_ids if case_id.strip()}
    selected = [case for case in cases if str(case.get("case_id", "")) in wanted]
    missing = sorted(wanted - {str(case.get("case_id", "")) for case in selected}, key=str.casefold)
    if missing:
        raise ValueError(f"Unknown V2 LLM generation case id(s): {missing}")
    return selected


def _parse_case_ids(raw: list[str]) -> tuple[str, ...]:
    values: list[str] = []
    for item in raw:
        values.extend(part.strip() for part in str(item).split(",") if part.strip())
    return tuple(dict.fromkeys(values))


def _parse_windows(raw_windows: list[str]) -> tuple[tuple[str, str], ...]:
    return parse_windows(raw_windows) if raw_windows else DEFAULT_WINDOWS


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Batch-validate LLM-generated V2 signal+rule cases.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES, help="V2 LLM generation cases JSON.")
    parser.add_argument("--case-id", action="append", default=[], help="Repeatable or comma-separated case id filter.")
    parser.add_argument("--window", action="append", default=[], help="Real combo window in YYYYMMDD:YYYYMMDD form.")
    parser.add_argument("--engines", default="v2", help="Real combo engines.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Output directory.")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT, help="Matrix JSON output path.")
    parser.add_argument("--real", action="store_true", help="Run real V2 combo acceptance after synthetic gates.")
    parser.add_argument("--verbose-real", action="store_true", help="Allow underlying real acceptance console output.")
    parser.add_argument("--min-success-rate", type=float, default=DEFAULT_MIN_SUCCESS_RATE)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = run_llm_generation_acceptance(
            cases_path=Path(args.cases),
            output_dir=Path(args.output_dir),
            windows=_parse_windows(args.window),
            engines=parse_engines(args.engines),
            skip_real=not bool(args.real),
            case_ids=_parse_case_ids(args.case_id),
            min_success_rate=float(args.min_success_rate),
            verbose_real=bool(args.verbose_real),
        )
    except Exception as exc:
        payload = {
            "artifact_type": "v2_llm_generation_acceptance",
            "schema_version": 1,
            "generated_at": iso_now(),
            "summary": {
                "case_count": 0,
                "completed": 0,
                "failed": 1,
                "success_rate": 0.0,
                "quality_gate_passed": False,
            },
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback_tail": "\n".join(traceback.format_exc().splitlines()[-40:]),
        }
        write_json(Path(args.json_out), json_safe(payload))
        print(f"[v2-llm-generation] failed report={args.json_out}")
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}, ensure_ascii=True, sort_keys=True))
        return 1

    write_json(Path(args.json_out), json_safe(payload))
    print(f"[v2-llm-generation] report={args.json_out}")
    print(json.dumps(payload["summary"], ensure_ascii=True, sort_keys=True))
    return acceptance_exit_code(payload["summary"])


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["run_llm_generation_acceptance", "acceptance_exit_code"]
