"""Batch acceptance for LLM-generated V2 signal + rule pairs."""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import traceback
from pathlib import Path
from types import ModuleType
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
ENGINE_V2_SRC = ROOT / "projects" / "engine_v2" / "src"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ENGINE_V2_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_V2_SRC))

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
        expectation_check = _check_case_expectations(case=case, payload=payload)
        phase_statuses = {
            name: phase.get("status", "")
            for name, phase in payload.get("phases", {}).items()
            if isinstance(phase, Mapping)
        }
        phase_statuses["expectation_check"] = expectation_check["status"]
        status = str(payload.get("status", "failed"))
        if expectation_check["status"] == "failed":
            status = "failed"
        return {
            "case_id": case_id,
            "status": status,
            "description": str(case.get("description", "")),
            "expected": json_safe(case.get("expected", {})),
            "strategy_reference": payload.get("strategy_reference", ""),
            "rule_reference": payload.get("rule_reference", ""),
            "phase_statuses": phase_statuses,
            "expectation_check": expectation_check,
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


def _check_case_expectations(*, case: Mapping[str, Any], payload: Mapping[str, Any]) -> dict[str, Any]:
    expected = case.get("expected", {})
    if not isinstance(expected, Mapping) or not expected:
        return {"status": "completed", "issues": [], "actual": {}}

    issues: list[str] = []
    actual: dict[str, Any] = {}
    rule_expected = {
        str(key): value
        for key, value in expected.items()
        if str(key) not in {"requires_cross_section"}
    }
    if rule_expected:
        try:
            profile = _load_rule_profile_from_pipeline_payload(payload)
            portfolio = dict(getattr(profile, "portfolio", {}) or {})
            for key, expected_value in rule_expected.items():
                field = "policy" if key == "portfolio_policy" else key
                actual_value = portfolio.get(field)
                actual[key] = json_safe(actual_value)
                if not _expected_value_matches(actual_value, expected_value):
                    issues.append(
                        f"expected {key}={expected_value!r}, got {actual_value!r}"
                    )
        except Exception as exc:
            issues.append(f"rule_profile_expectation_error: {type(exc).__name__}: {exc}")

    if bool(expected.get("requires_cross_section", False)):
        signal_path = _pipeline_artifact_path(payload, "signal_module_path")
        if signal_path is None:
            issues.append("expected cross-sectional signal code but signal_module_path is missing")
        else:
            try:
                code = signal_path.read_text(encoding="utf-8")
                is_cross_sectional = _signal_code_looks_cross_sectional(code)
                actual["requires_cross_section"] = is_cross_sectional
                if not is_cross_sectional:
                    issues.append(
                        "expected cross-sectional signal code using trade_date groupby/rank features"
                    )
            except Exception as exc:
                issues.append(f"signal_expectation_error: {type(exc).__name__}: {exc}")

    return {
        "status": "completed" if not issues else "failed",
        "issues": issues,
        "actual": json_safe(actual),
    }


def _load_rule_profile_from_pipeline_payload(payload: Mapping[str, Any]) -> Any:
    reference = _pipeline_artifact_path(payload, "rule_module_path")
    if reference is not None:
        return _load_rule_profile_from_path(reference)
    raw_reference = str(payload.get("rule_reference") or "").strip()
    if not raw_reference:
        raise ValueError("pipeline payload has no rule_reference or rule_module_path")
    if _looks_like_path(raw_reference):
        return _load_rule_profile_from_path(Path(raw_reference))
    from app.engine_v2_rule_loader import load_engine_v2_rule_profile

    return load_engine_v2_rule_profile(raw_reference, repo_root=ROOT)


def _pipeline_artifact_path(payload: Mapping[str, Any], key: str) -> Path | None:
    artifacts = payload.get("artifacts", {})
    if not isinstance(artifacts, Mapping):
        return None
    raw = str(artifacts.get(key) or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path


def _load_rule_profile_from_path(path: Path) -> Any:
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(str(resolved))
    module_name = f"_v2_llm_rule_expectation_{abs(hash(resolved))}"
    spec = importlib.util.spec_from_file_location(module_name, resolved)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import rule module: {resolved}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return _resolve_rule_profile(module, reference=str(resolved))


def _resolve_rule_profile(module: ModuleType, *, reference: str) -> Any:
    builder = getattr(module, "build_rule_profile", None)
    if callable(builder):
        return builder()
    for attr_name in ("RuleProfile", "RULE_PROFILE"):
        if hasattr(module, attr_name):
            return getattr(module, attr_name)
    raise ValueError(f"rule module {reference!r} has no build_rule_profile(), RuleProfile, or RULE_PROFILE")


def _looks_like_path(reference: str) -> bool:
    return reference.endswith(".py") or "/" in reference or "\\" in reference


def _expected_value_matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, float):
        try:
            return abs(float(actual) - expected) <= 1e-9
        except (TypeError, ValueError):
            return False
    return actual == expected


def _signal_code_looks_cross_sectional(code: str) -> bool:
    normalized = "".join(str(code or "").lower().split())
    return "groupby(\"trade_date\")" in normalized or "groupby('trade_date')" in normalized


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
