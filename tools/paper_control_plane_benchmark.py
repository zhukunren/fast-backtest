"""Run the deterministic, local control-plane benchmark for the paper.

The benchmark measures source-level fault detection, campaign-governance
rejection, candidate-evidence replay, isolated V1 offline-fixture replay, and
local wall-clock overhead.  The V1 replay exercises the canonical backtest
pipeline on synthetic fixture data; none of these results establish
profitability or investment validity.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.research_campaign import (  # noqa: E402
    claim_holdout,
    freeze_shortlist,
    get_campaign,
    initialize_campaign,
    register_candidate,
)
from core.research_identity import sha256_file, stable_hash  # noqa: E402
from strategies.code_security import validate_strategy_code_security  # noqa: E402
from strategies.static_check import check_strategy_source  # noqa: E402
from tools.agent_strategy_evidence import archive_candidate_source  # noqa: E402


SCHEMA_VERSION = "paper-control-plane-benchmark.v2"
DEFAULT_OUTPUT = ROOT / "output" / "paper_control_plane" / "control_plane_benchmark.json"
DEFAULT_WORK_DIR = ROOT / "output" / "paper_control_plane" / "control_plane_benchmark_artifacts"
PROTOCOL_PATH = ROOT / "paper" / "control_plane" / "experiment_protocol.json"
PROTOCOL_SHA256 = sha256_file(PROTOCOL_PATH)
ENHANCEMENT_PROTOCOL_PATH = ROOT / "paper" / "control_plane" / "enhancement_protocol.json"
ENHANCEMENT_PROTOCOL_SHA256 = sha256_file(ENHANCEMENT_PROTOCOL_PATH)
STRATEGY_SMOKE_RUNNER_PATH = ROOT / "tools" / "strategy_backtest_smoke.py"
V1_REPLAY_STRATEGY_MODULE = "strategy_library.builtin.offline_smoke"
V1_REPLAY_STRATEGY_PATH = ROOT / "strategy_library" / "builtin" / "offline_smoke.py"
V1_REPLAY_START = "20250102"
V1_REPLAY_END = "20250331"
V1_REPLAY_STOCK_CODE = "300001.SZ"
V1_REPLAY_TIMEOUT_SEC = 180
CANDIDATE_A_SHA256 = "a" * 64
CANDIDATE_B_SHA256 = "b" * 64


def _artifact_path(path: Path) -> str:
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return str(resolved)


def _source(text: str) -> str:
    lines = text.strip("\n").splitlines()
    nonempty = [line for line in lines if line.strip()]
    indent = min((len(line) - len(line.lstrip()) for line in nonempty), default=0)
    return "\n".join(line[indent:] if line.strip() else "" for line in lines) + "\n"


def build_fault_corpus() -> list[dict[str, Any]]:
    """Return the frozen source-level corpus in stable case-id order."""

    cases = [
        {
            "id": "clean_simple_copy",
            "fault_class": "clean",
            "expected_issue_codes": [],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    return df
                """
            ),
        },
        {
            "id": "clean_sorted_rolling",
            "fault_class": "clean",
            "expected_issue_codes": [],
            "source": _source(
                """
                def trade_function(df):
                    df = df.sort_values("trade_date").copy()
                    df["ma_5"] = df["close"].rolling(5).mean()
                    return df
                """
            ),
        },
        {
            "id": "clean_allowed_import",
            "fault_class": "clean",
            "expected_issue_codes": [],
            "source": _source(
                """
                import math

                def trade_function(df):
                    df = df.copy()
                    df["constant"] = math.sqrt(4.0)
                    return df
                """
            ),
        },
        {
            "id": "syntax_missing_colon",
            "fault_class": "syntax",
            "expected_issue_codes": ["syntax_error"],
            "source": _source(
                """
                def trade_function(df)
                    return df.copy()
                """
            ),
        },
        {
            "id": "static_missing_trade_function",
            "fault_class": "static_domain",
            "expected_issue_codes": ["missing_function"],
            "source": _source(
                """
                def helper(df):
                    return df.copy()
                """
            ),
        },
        {
            "id": "static_forbidden_global_config",
            "fault_class": "static_domain",
            "expected_issue_codes": ["forbidden_global_config"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    cfg = get_config()
                    df["configured"] = cfg.enabled
                    return df
                """
            ),
        },
        {
            "id": "static_future_shift",
            "fault_class": "static_domain",
            "expected_issue_codes": ["future_data_shift"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.sort_values("trade_date").copy()
                    df["future_close"] = df["close"].shift(-1)
                    return df
                """
            ),
        },
        {
            "id": "static_future_pct_change",
            "fault_class": "static_domain",
            "expected_issue_codes": ["future_data_pct_change"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.sort_values("trade_date").copy()
                    df["future_return"] = df["close"].pct_change(-1)
                    return df
                """
            ),
        },
        {
            "id": "static_centered_rolling",
            "fault_class": "static_domain",
            "expected_issue_codes": ["future_data_centered_rolling"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.sort_values("trade_date").copy()
                    df["centered"] = df["close"].rolling(5, center=True).mean()
                    return df
                """
            ),
        },
        {
            "id": "static_direct_signal_write",
            "fault_class": "static_domain",
            "expected_issue_codes": ["direct_standard_signal_write"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    df["direction"] = "buy"
                    return df
                """
            ),
        },
        {
            "id": "static_removed_meta_key",
            "fault_class": "static_domain",
            "expected_issue_codes": ["removed_strategy_meta_key"],
            "source": _source(
                """
                STRATEGY_META = {"use_market_rank": True}

                def trade_function(df):
                    return df.copy()
                """
            ),
        },
        {
            "id": "static_invalid_direction",
            "fault_class": "static_domain",
            "expected_issue_codes": ["invalid_direction_literal"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    df["direction"] = "long"
                    return df
                """
            ),
        },
        {
            "id": "static_rolling_without_sort",
            "fault_class": "static_domain",
            "expected_issue_codes": ["rolling_without_trade_date_sort"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    df["ma_10"] = df["close"].rolling(10).mean()
                    return df
                """
            ),
        },
        {
            "id": "static_market_features_without_specs",
            "fault_class": "static_domain",
            "expected_issue_codes": ["market_features_missing_rank_specs"],
            "source": _source(
                """
                STRATEGY_META = {"use_market_features": True}

                def trade_function(df):
                    return df.copy()
                """
            ),
        },
        {
            "id": "static_board_timing_without_codes",
            "fault_class": "static_domain",
            "expected_issue_codes": ["board_timing_requires_explicit_board_codes"],
            "source": _source(
                """
                STRATEGY_META = {
                    "use_board_timing": True,
                    "require_board_member": False,
                }

                def trade_function(df):
                    return df.copy()
                """
            ),
        },
        {
            "id": "static_rank_without_market_features",
            "fault_class": "static_domain",
            "expected_issue_codes": ["market_rank_column_without_market_features"],
            "source": _source(
                """
                STRATEGY_META = {"use_market_features": False}

                def trade_function(df):
                    df = df.copy()
                    df["score"] = df["market_rank"]
                    return df
                """
            ),
        },
        {
            "id": "security_banned_import",
            "fault_class": "security",
            "expected_issue_codes": ["strategy_unsafe_import"],
            "source": _source(
                """
                import os

                def trade_function(df):
                    return df.copy()
                """
            ),
        },
        {
            "id": "security_banned_call",
            "fault_class": "security",
            "expected_issue_codes": ["strategy_unsafe_call"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    df["payload"] = open("external.txt").read()
                    return df
                """
            ),
        },
        {
            "id": "security_banned_name",
            "fault_class": "security",
            "expected_issue_codes": ["strategy_unsafe_name"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    df["builtins"] = str(__builtins__)
                    return df
                """
            ),
        },
        {
            "id": "security_banned_attribute",
            "fault_class": "security",
            "expected_issue_codes": ["strategy_unsafe_attr"],
            "source": _source(
                """
                def trade_function(df):
                    df = df.copy()
                    df["kind"] = str(df.__class__)
                    return df
                """
            ),
        },
    ]
    return sorted(cases, key=lambda item: str(item["id"]).casefold())


def _security_issue_code(message: str) -> str:
    head = str(message or "").split(":", 1)[0].strip()
    return head if head.startswith("strategy_") else "strategy_security_error"


def syntax_only_detection(source: str) -> dict[str, Any]:
    try:
        ast.parse(source, filename="<paper_fault_case>")
    except SyntaxError:
        return {"detected": True, "error_issue_codes": ["syntax_error"], "warning_issue_codes": []}
    return {"detected": False, "error_issue_codes": [], "warning_issue_codes": []}


def syntax_plus_domain_detection(source: str) -> dict[str, Any]:
    static_report = check_strategy_source(source, path="<paper_fault_case>")
    errors = {
        str(item.get("code") or "")
        for item in static_report.get("issues", [])
        if isinstance(item, dict) and item.get("severity") == "error" and str(item.get("code") or "")
    }
    warnings = {
        str(item.get("code") or "")
        for item in static_report.get("issues", [])
        if isinstance(item, dict) and item.get("severity") == "warning" and str(item.get("code") or "")
    }
    return {
        "detected": bool(errors),
        "error_issue_codes": sorted(errors, key=str.casefold),
        "warning_issue_codes": sorted(warnings, key=str.casefold),
    }


def syntax_plus_security_detection(source: str) -> dict[str, Any]:
    errors: set[str] = set()
    try:
        validate_strategy_code_security(source, source="<paper_fault_case>")
    except ValueError as exc:
        issue_code = _security_issue_code(str(exc))
        errors.add("syntax_error" if issue_code == "strategy_syntax_invalid" else issue_code)
    return {
        "detected": bool(errors),
        "error_issue_codes": sorted(errors, key=str.casefold),
        "warning_issue_codes": [],
    }


def full_control_plane_detection(source: str) -> dict[str, Any]:
    domain_result = syntax_plus_domain_detection(source)
    if "syntax_error" in domain_result["error_issue_codes"]:
        return domain_result
    security_result = syntax_plus_security_detection(source)
    errors = set(domain_result["error_issue_codes"]) | set(security_result["error_issue_codes"])
    warnings = set(domain_result["warning_issue_codes"]) | set(security_result["warning_issue_codes"])
    return {
        "detected": bool(errors),
        "error_issue_codes": sorted(errors, key=str.casefold),
        "warning_issue_codes": sorted(warnings, key=str.casefold),
    }


def control_plane_detection(source: str) -> dict[str, Any]:
    """Compatibility name for the complete detector used by earlier reports."""

    return full_control_plane_detection(source)


DETECTION_CONFIGURATIONS: tuple[tuple[str, Callable[[str], dict[str, Any]]], ...] = (
    ("syntax_only", syntax_only_detection),
    ("syntax_plus_domain", syntax_plus_domain_detection),
    ("syntax_plus_security", syntax_plus_security_detection),
    ("full_control_plane", full_control_plane_detection),
)
DETECTION_COMPONENTS: dict[str, list[str]] = {
    "syntax_only": ["python_syntax"],
    "syntax_plus_domain": ["python_syntax", "strategy_domain_static"],
    "syntax_plus_security": ["python_syntax", "strategy_security_preflight"],
    "full_control_plane": ["python_syntax", "strategy_domain_static", "strategy_security_preflight"],
}


def _safe_rate(numerator: int, denominator: int) -> float:
    return round(float(numerator) / float(denominator), 6) if denominator else 0.0


def _classification_metrics(rows: list[dict[str, Any]], detector_key: str) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    for row in rows:
        expected_positive = bool(row["expected_issue_codes"])
        detected = bool(row[detector_key]["detected"])
        if expected_positive and detected:
            tp += 1
        elif expected_positive:
            fn += 1
        elif detected:
            fp += 1
        else:
            tn += 1
    precision = _safe_rate(tp, tp + fp)
    recall = _safe_rate(tp, tp + fn)
    f1 = round(2.0 * precision * recall / (precision + recall), 6) if precision + recall else 0.0
    domain_rows = [row for row in rows if row["fault_class"] in {"static_domain", "security"}]
    domain_detected = sum(1 for row in domain_rows if row[detector_key]["detected"])
    expected_codes = {
        (row["id"], code)
        for row in rows
        for code in row["expected_issue_codes"]
    }
    matched_codes = {
        (row["id"], code)
        for row in rows
        for code in row["expected_issue_codes"]
        if code in row[detector_key]["error_issue_codes"]
    }
    family_metrics: dict[str, dict[str, Any]] = {}
    for family in ("syntax", "static_domain", "security"):
        family_rows = [row for row in rows if row["fault_class"] == family]
        detected_count = sum(1 for row in family_rows if row[detector_key]["detected"])
        family_metrics[family] = {
            "fault_count": len(family_rows),
            "detected_count": detected_count,
            "recall": _safe_rate(detected_count, len(family_rows)),
        }
    clean_rows = [row for row in rows if row["fault_class"] == "clean"]
    clean_accepted = sum(1 for row in clean_rows if not row[detector_key]["detected"])
    return {
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "false_positive_rate": _safe_rate(fp, fp + tn),
        "domain_fault_count": len(domain_rows),
        "domain_fault_recall": _safe_rate(domain_detected, len(domain_rows)),
        "expected_issue_code_count": len(expected_codes),
        "expected_issue_code_recall": _safe_rate(len(matched_codes), len(expected_codes)),
        "fault_family_detection": family_metrics,
        "clean_case_count": len(clean_rows),
        "clean_accepted_count": clean_accepted,
        "clean_acceptance_rate": _safe_rate(clean_accepted, len(clean_rows)),
    }


def benchmark_fault_detection() -> dict[str, Any]:
    corpus = build_fault_corpus()
    rows: list[dict[str, Any]] = []
    for item in corpus:
        detections = {
            name: detector(str(item["source"]))
            for name, detector in DETECTION_CONFIGURATIONS
        }
        rows.append(
            {
                "id": item["id"],
                "fault_class": item["fault_class"],
                "expected_issue_codes": list(item["expected_issue_codes"]),
                **detections,
                "control_plane": detections["full_control_plane"],
            }
        )
    ablations = {
        name: {
            "configuration": name,
            "components": list(DETECTION_COMPONENTS[name]),
            **_classification_metrics(rows, name),
        }
        for name, _detector in DETECTION_CONFIGURATIONS
    }
    return {
        "corpus_sha256": stable_hash(corpus),
        "case_count": len(rows),
        "clean_case_count": sum(1 for row in rows if row["fault_class"] == "clean"),
        "fault_case_count": sum(1 for row in rows if row["fault_class"] != "clean"),
        "fault_class_counts": {
            name: sum(1 for row in rows if row["fault_class"] == name)
            for name in sorted({str(row["fault_class"]) for row in rows}, key=str.casefold)
        },
        "baseline": {
            "name": "python_syntax_validation_only",
            **_classification_metrics(rows, "syntax_only"),
        },
        "proposed": {
            "name": "strategy_static_and_security_control_plane",
            **_classification_metrics(rows, "full_control_plane"),
        },
        "ablations": ablations,
        "cases": rows,
        "metric_unit": "case-level binary detection; expected_issue_code_recall is reported separately",
    }


GOVERNANCE_CASES: tuple[tuple[str, str], ...] = (
    ("candidate_count_lte_budget", "candidate budget exhausted"),
    ("candidate_id_binds_immutable_source", "different source content"),
    ("duplicate_source_alias_rejected", "source content is already registered"),
    ("frozen_campaign_rejects_new_candidates", "new candidates are not allowed"),
    ("research_contract_matches_preregistration", "does not match the pre-registered"),
    ("holdout_protocol_matches_preregistration", "protocol does not match"),
    ("holdout_source_matches_frozen_source", "source changed"),
    ("holdout_candidate_belongs_to_shortlist", "not in the frozen shortlist"),
    ("holdout_claim_count_lte_one", "only once"),
)


def _initialize_case(
    db_path: Path,
    *,
    max_candidates: int = 3,
    research_contract: Mapping[str, Any] | None = None,
) -> None:
    initialize_campaign(
        db_path,
        campaign_id="paper-benchmark",
        max_candidates=max_candidates,
        sealed_protocol_sha256=PROTOCOL_SHA256,
        research_contract=research_contract,
    )


def _register_a(db_path: Path, *, research_contract: Mapping[str, Any] | None = None) -> None:
    register_candidate(
        db_path,
        campaign_id="paper-benchmark",
        candidate_id="candidate-a",
        source_sha256=CANDIDATE_A_SHA256,
        module="strategy_library.generated.paper_candidate_a",
        research_contract=research_contract,
    )


def _claim(
    db_path: Path,
    *,
    candidate_id: str = "candidate-a",
    source_sha256: str = CANDIDATE_A_SHA256,
    protocol_sha256: str = PROTOCOL_SHA256,
    validation_run_id: str = "holdout-run-1",
) -> None:
    claim_holdout(
        db_path,
        campaign_id="paper-benchmark",
        candidate_id=candidate_id,
        source_sha256=source_sha256,
        protocol_sha256=protocol_sha256,
        validation_run_id=validation_run_id,
    )


def _prepare_governance_injection(case_id: str, db_path: Path) -> tuple[Callable[[], Any], Callable[[], bool]]:
    if case_id == "candidate_count_lte_budget":
        _initialize_case(db_path, max_candidates=1)
        _register_a(db_path)

        def action() -> Any:
            return register_candidate(
                db_path,
                campaign_id="paper-benchmark",
                candidate_id="candidate-b",
                source_sha256=CANDIDATE_B_SHA256,
                module="strategy_library.generated.paper_candidate_b",
            )

        return action, lambda: get_campaign(db_path, campaign_id="paper-benchmark")["candidate_count"] == 1

    if case_id == "candidate_id_binds_immutable_source":
        _initialize_case(db_path)
        _register_a(db_path)

        def action() -> Any:
            return register_candidate(
                db_path,
                campaign_id="paper-benchmark",
                candidate_id="candidate-a",
                source_sha256=CANDIDATE_B_SHA256,
                module="strategy_library.generated.paper_candidate_a",
            )

        return action, lambda: (
            get_campaign(db_path, campaign_id="paper-benchmark")["candidates"][0]["source_sha256"]
            == CANDIDATE_A_SHA256
        )

    if case_id == "duplicate_source_alias_rejected":
        _initialize_case(db_path)
        _register_a(db_path)

        def action() -> Any:
            return register_candidate(
                db_path,
                campaign_id="paper-benchmark",
                candidate_id="candidate-alias",
                source_sha256=CANDIDATE_A_SHA256,
                module="strategy_library.generated.paper_candidate_alias",
            )

        return action, lambda: get_campaign(db_path, campaign_id="paper-benchmark")["candidate_count"] == 1

    if case_id == "frozen_campaign_rejects_new_candidates":
        _initialize_case(db_path)
        _register_a(db_path)
        freeze_shortlist(db_path, campaign_id="paper-benchmark", candidate_ids=["candidate-a"])

        def action() -> Any:
            return register_candidate(
                db_path,
                campaign_id="paper-benchmark",
                candidate_id="candidate-b",
                source_sha256=CANDIDATE_B_SHA256,
                module="strategy_library.generated.paper_candidate_b",
            )

        return action, lambda: (
            get_campaign(db_path, campaign_id="paper-benchmark")["status"] == "frozen"
            and get_campaign(db_path, campaign_id="paper-benchmark")["candidate_count"] == 1
        )

    if case_id == "research_contract_matches_preregistration":
        contract = {
            "schema_version": "codex-research-contract.v1",
            "window": {"start_time": "20240101", "end_time": "20251231"},
            "canonical_engine": "legacy",
        }
        _initialize_case(db_path, research_contract=contract)

        def action() -> Any:
            return register_candidate(
                db_path,
                campaign_id="paper-benchmark",
                candidate_id="candidate-a",
                source_sha256=CANDIDATE_A_SHA256,
                module="strategy_library.generated.paper_candidate_a",
                research_contract={**contract, "canonical_engine": "broker"},
            )

        return action, lambda: get_campaign(db_path, campaign_id="paper-benchmark")["candidate_count"] == 0

    if case_id in {
        "holdout_protocol_matches_preregistration",
        "holdout_source_matches_frozen_source",
        "holdout_claim_count_lte_one",
    }:
        _initialize_case(db_path)
        _register_a(db_path)
        freeze_shortlist(db_path, campaign_id="paper-benchmark", candidate_ids=["candidate-a"])
        if case_id == "holdout_protocol_matches_preregistration":
            return (
                lambda: _claim(db_path, protocol_sha256="2" * 64),
                lambda: not get_campaign(db_path, campaign_id="paper-benchmark")["holdout_evaluations"],
            )
        if case_id == "holdout_source_matches_frozen_source":
            return (
                lambda: _claim(db_path, source_sha256=CANDIDATE_B_SHA256),
                lambda: not get_campaign(db_path, campaign_id="paper-benchmark")["holdout_evaluations"],
            )
        _claim(db_path)
        return (
            lambda: _claim(db_path, validation_run_id="holdout-run-2"),
            lambda: len(get_campaign(db_path, campaign_id="paper-benchmark")["holdout_evaluations"]) == 1,
        )

    if case_id == "holdout_candidate_belongs_to_shortlist":
        _initialize_case(db_path)
        _register_a(db_path)
        register_candidate(
            db_path,
            campaign_id="paper-benchmark",
            candidate_id="candidate-b",
            source_sha256=CANDIDATE_B_SHA256,
            module="strategy_library.generated.paper_candidate_b",
        )
        freeze_shortlist(db_path, campaign_id="paper-benchmark", candidate_ids=["candidate-a"])
        return (
            lambda: _claim(db_path, candidate_id="candidate-b", source_sha256=CANDIDATE_B_SHA256),
            lambda: not get_campaign(db_path, campaign_id="paper-benchmark")["holdout_evaluations"],
        )

    raise KeyError(f"unsupported governance case: {case_id}")


def benchmark_governance(work_dir: Path) -> dict[str, Any]:
    root = Path(work_dir) / "governance"
    root.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for case_id, expected_message in GOVERNANCE_CASES:
        db_path = root / f"{case_id}.sqlite3"
        for suffix in ("", "-shm", "-wal"):
            stale = Path(f"{db_path}{suffix}")
            if stale.is_file():
                stale.unlink()
        action, state_check = _prepare_governance_injection(case_id, db_path)
        started = time.perf_counter_ns()
        exception_type = ""
        exception_message = ""
        try:
            action()
        except Exception as exc:  # The report records unexpected exception types without hiding them.
            exception_type = type(exc).__name__
            exception_message = str(exc)
        elapsed_ns = time.perf_counter_ns() - started
        rejected_as_expected = exception_type == "ValueError" and expected_message in exception_message
        state_preserved = bool(state_check())
        rows.append(
            {
                "invariant": case_id,
                "expected_exception": "ValueError",
                "expected_message_fragment": expected_message,
                "observed_exception": exception_type,
                "observed_message": exception_message,
                "rejected_as_expected": rejected_as_expected,
                "state_preserved": state_preserved,
                "passed": bool(rejected_as_expected and state_preserved),
                "injection_latency_ms": round(elapsed_ns / 1_000_000.0, 6),
            }
        )
    passed = sum(1 for row in rows if row["passed"])
    return {
        "invariant_count": len(rows),
        "passed_count": passed,
        "enforcement_rate": _safe_rate(passed, len(rows)),
        "all_passed": passed == len(rows),
        "cases": rows,
    }


REPLAY_SOURCE = _source(
    """
    STRATEGY_META = {
        "name": "paper_replay_fixture",
        "hypothesis": "Static identity fixture; no financial claim.",
    }

    def trade_function(df):
        df = df.copy()
        return df
    """
)
REPLAY_CONTRACT = {
    "schema_version": "codex-research-contract.v1",
    "window": {"start_time": "20240101", "end_time": "20251231"},
    "objectives": {"control_plane_conformance": True},
    "canonical_engine": "legacy",
    "data_selector": {"kind": "offline_identity_fixture", "fixture": "paper_replay_fixture"},
}


def _replay_evaluation(source: str) -> dict[str, Any]:
    result = control_plane_detection(source)
    return {
        "objective": {
            "name": "control_plane_conformance",
            "value": not bool(result["detected"]),
        },
        "metrics": {
            "error_issue_count": len(result["error_issue_codes"]),
            "warning_issue_count": len(result["warning_issue_codes"]),
            "source_size_bytes": len(source.encode("utf-8")),
        },
    }


def _numeric_metrics_equal(left: Mapping[str, Any], right: Mapping[str, Any], tolerance: float) -> bool:
    if set(left) != set(right):
        return False
    for key in sorted(left, key=str.casefold):
        a = left[key]
        b = right[key]
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return False
        if not math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=tolerance):
            return False
    return True


def benchmark_replay(work_dir: Path, *, repeats: int = 10, numeric_tolerance: float = 0.0) -> dict[str, Any]:
    if int(repeats) < 1:
        raise ValueError("repeats must be >= 1")
    root = Path(work_dir) / "replay"
    root.mkdir(parents=True, exist_ok=True)
    source_path = root / "candidate_fixture.py"
    source_bytes = REPLAY_SOURCE.encode("utf-8")
    source_path.write_bytes(source_bytes)
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    contract_sha256 = stable_hash(REPLAY_CONTRACT)
    rows: list[dict[str, Any]] = []
    for index in range(int(repeats)):
        archived = archive_candidate_source(source_path, output_dir=root / f"repeat_{index + 1:02d}")
        evaluation = _replay_evaluation(REPLAY_SOURCE)
        identity = {
            "candidate_source_sha256": archived["sha256"],
            "research_contract_sha256": contract_sha256,
            "objective": evaluation["objective"],
            "metrics": evaluation["metrics"],
        }
        rows.append(
            {
                "repeat": index + 1,
                **identity,
                "identity_sha256": stable_hash(identity),
                "archive_hash_matches_source": archived["sha256"] == source_sha256,
                "archive_path": _artifact_path(Path(archived["archive_path"])),
            }
        )

    reference = rows[0]
    equalities = {
        "candidate_source_sha256": all(
            row["candidate_source_sha256"] == reference["candidate_source_sha256"] for row in rows
        ),
        "research_contract_sha256": all(
            row["research_contract_sha256"] == reference["research_contract_sha256"] for row in rows
        ),
        "objective": all(row["objective"] == reference["objective"] for row in rows),
        "metrics_within_numeric_tolerance": all(
            _numeric_metrics_equal(row["metrics"], reference["metrics"], numeric_tolerance) for row in rows
        ),
        "identity_sha256": all(row["identity_sha256"] == reference["identity_sha256"] for row in rows),
        "archive_hash_matches_source": all(bool(row["archive_hash_matches_source"]) for row in rows),
    }
    return {
        "repeat_count": len(rows),
        "numeric_tolerance": float(numeric_tolerance),
        "all_equal": all(equalities.values()),
        "required_equalities": equalities,
        "reference_identity_sha256": reference["identity_sha256"],
        "candidate_source_sha256": reference["candidate_source_sha256"],
        "research_contract_sha256": reference["research_contract_sha256"],
        "replays": rows,
        "scope": "candidate archive and deterministic static-control-plane evaluation replay",
        "financial_metrics_evaluated": False,
    }


V1_REPLAY_RESEARCH_CONTRACT = {
    "schema_version": "codex-research-contract.v1",
    "window": {"start_time": V1_REPLAY_START, "end_time": V1_REPLAY_END},
    "objectives": {"same_environment_repeatability": True},
    "canonical_engine": "legacy",
    "data_selector": {
        "kind": "deterministic_offline_fixture",
        "fixture": "tests_support/fixtures/offline_smoke",
        "stock_codes": [V1_REPLAY_STOCK_CODE],
    },
}


def _directory_content_manifest(root: Path) -> dict[str, Any]:
    directory = Path(root).resolve()
    files = sorted(
        (path for path in directory.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(directory).as_posix().casefold(),
    )
    entries = [
        {
            "path": path.relative_to(directory).as_posix(),
            "bytes": int(path.stat().st_size),
            "sha256": sha256_file(path),
        }
        for path in files
    ]
    return {
        "file_count": len(entries),
        "total_bytes": sum(int(item["bytes"]) for item in entries),
        "files": entries,
        "content_sha256": stable_hash(entries),
    }


def _load_json_object(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return payload


def _reset_benchmark_child(parent: Path, name: str) -> Path:
    resolved_parent = Path(parent).resolve()
    resolved_parent.mkdir(parents=True, exist_ok=True)
    target = (resolved_parent / name).resolve()
    if target.parent != resolved_parent:
        raise ValueError("benchmark child directory escaped its parent")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _sanitized_process_text(value: str, *, limit: int = 2000) -> str:
    text = str(value or "").replace(str(ROOT), "<REPO_ROOT>")
    text = text.replace(str(ROOT).replace("\\", "/"), "<REPO_ROOT>")
    return text[-int(limit) :]


def _v1_replay_bindings(protocol: Mapping[str, Any], *, repeats: int, numeric_tolerance: float) -> dict[str, bool]:
    replay = protocol.get("v1_backtest_replay")
    if not isinstance(replay, Mapping):
        raise ValueError("enhancement protocol is missing v1_backtest_replay")
    fixture_root = ROOT / "tests_support" / "fixtures" / "offline_smoke"
    base_fixture = _directory_content_manifest(fixture_root)
    return {
        "strategy_module": str(replay.get("strategy_module") or "") == V1_REPLAY_STRATEGY_MODULE,
        "strategy_source_path": str(replay.get("strategy_source_path") or "")
        == V1_REPLAY_STRATEGY_PATH.relative_to(ROOT).as_posix(),
        "strategy_source_sha256": str(replay.get("strategy_source_sha256") or "")
        == sha256_file(V1_REPLAY_STRATEGY_PATH),
        "runner_sha256": str(replay.get("runner_sha256") or "") == sha256_file(STRATEGY_SMOKE_RUNNER_PATH),
        "base_fixture_files": list(replay.get("base_fixture_files") or []) == base_fixture["files"],
        "window": dict(replay.get("window") or {})
        == {"start_time": V1_REPLAY_START, "end_time": V1_REPLAY_END},
        "engine": str(replay.get("engine") or "") == "legacy",
        "panel_source": str(replay.get("panel_source") or "") == "off",
        "n_jobs": int(replay.get("n_jobs") or 0) == 1,
        "stock_codes": list(replay.get("stock_codes") or []) == [V1_REPLAY_STOCK_CODE],
        "repeats": int(replay.get("repeats") or 0) == int(repeats),
        "numeric_absolute_tolerance": math.isclose(
            float(replay.get("numeric_absolute_tolerance")),
            float(numeric_tolerance),
            rel_tol=0.0,
            abs_tol=0.0,
        ),
    }


def _financial_metric_repeatability(
    rows: list[dict[str, Any]],
    *,
    numeric_tolerance: float,
) -> dict[str, dict[str, Any]]:
    summaries: dict[str, dict[str, Any]] = {}
    reference_metrics = rows[0]["financial_metrics"]
    for name in ("final_net_value", "total_return", "max_drawdown"):
        reference = reference_metrics.get(name)
        values = [row["financial_metrics"].get(name) for row in rows]
        numeric_values = [float(value) for value in values if isinstance(value, (int, float))]
        if not isinstance(reference, (int, float)) or len(numeric_values) != len(values):
            summaries[name] = {
                "reference": reference,
                "matching_repeats": 0,
                "min": None,
                "max": None,
                "max_abs_deviation": None,
                "max_rel_deviation": None,
                "numeric_absolute_tolerance": float(numeric_tolerance),
            }
            continue
        reference_value = float(reference)
        absolute_deviations = [abs(value - reference_value) for value in numeric_values]
        denominator = abs(reference_value)
        relative_deviations = [
            (deviation / denominator if denominator > 0.0 else (0.0 if deviation == 0.0 else math.inf))
            for deviation in absolute_deviations
        ]
        summaries[name] = {
            "reference": reference_value,
            "matching_repeats": sum(
                1
                for value in numeric_values
                if math.isclose(value, reference_value, rel_tol=0.0, abs_tol=numeric_tolerance)
            ),
            "min": min(numeric_values),
            "max": max(numeric_values),
            "max_abs_deviation": max(absolute_deviations),
            "max_rel_deviation": max(relative_deviations),
            "numeric_absolute_tolerance": float(numeric_tolerance),
        }
    return summaries


def benchmark_v1_backtest_replay(
    work_dir: Path,
    *,
    repeats: int = 10,
    numeric_tolerance: float = 1e-12,
) -> dict[str, Any]:
    """Replay one deterministic offline fixture through isolated V1 processes."""

    if int(repeats) < 1:
        raise ValueError("repeats must be >= 1")
    if float(numeric_tolerance) < 0.0:
        raise ValueError("numeric_tolerance must be >= 0")

    protocol = _load_json_object(ENHANCEMENT_PROTOCOL_PATH)
    binding_checks = _v1_replay_bindings(
        protocol,
        repeats=int(repeats),
        numeric_tolerance=float(numeric_tolerance),
    )
    if not all(binding_checks.values()):
        failed = sorted((name for name, passed in binding_checks.items() if not passed), key=str.casefold)
        raise ValueError(f"V1 replay no longer matches the frozen enhancement protocol: {', '.join(failed)}")

    root = _reset_benchmark_child(Path(work_dir), "v1_backtest_replay")
    research_contract_sha256 = stable_hash(V1_REPLAY_RESEARCH_CONTRACT)
    execution_config = {
        "strategy_module": V1_REPLAY_STRATEGY_MODULE,
        "strategy_source_sha256": sha256_file(V1_REPLAY_STRATEGY_PATH),
        "runner_sha256": sha256_file(STRATEGY_SMOKE_RUNNER_PATH),
        "engine": "legacy",
        "window": {"start_time": V1_REPLAY_START, "end_time": V1_REPLAY_END},
        "stock_codes": [V1_REPLAY_STOCK_CODE],
        "panel_source": "off",
        "n_jobs": 1,
        "fast_pipeline": True,
        "compute_metrics": True,
        "state_machine_jit": False,
        "net_value_jit": False,
        "process_isolation": "fresh_python_process_per_repeat",
        "runtime_cache_reset": "before_and_after_backtest_in_worker",
    }
    execution_config_sha256 = stable_hash(execution_config)
    replay_contract = {
        "enhancement_protocol_sha256": ENHANCEMENT_PROTOCOL_SHA256,
        "research_contract_sha256": research_contract_sha256,
        "execution_config_sha256": execution_config_sha256,
        "repeats": int(repeats),
        "numeric_absolute_tolerance": float(numeric_tolerance),
        "timeout_sec_per_repeat": V1_REPLAY_TIMEOUT_SEC,
    }
    replay_contract_sha256 = stable_hash(replay_contract)
    candidate_source_sha256 = sha256_file(V1_REPLAY_STRATEGY_PATH)
    rows: list[dict[str, Any]] = []
    reference_fixture_manifest: dict[str, Any] | None = None

    for index in range(int(repeats)):
        repeat_dir = _reset_benchmark_child(root, f"repeat_{index + 1:02d}")
        archived = archive_candidate_source(
            V1_REPLAY_STRATEGY_PATH,
            output_dir=repeat_dir / "candidate_archive",
        )
        output_root = repeat_dir / "run"
        json_out = repeat_dir / "smoke_result.json"
        csv_out = repeat_dir / "smoke_result.csv"
        command = [
            sys.executable,
            str(STRATEGY_SMOKE_RUNNER_PATH),
            V1_REPLAY_STRATEGY_MODULE,
            "--no-web",
            "--start",
            V1_REPLAY_START,
            "--end",
            V1_REPLAY_END,
            "--stock-code",
            V1_REPLAY_STOCK_CODE,
            "--keep-sample",
            "--output-root",
            str(output_root),
            "--json-out",
            str(json_out),
            "--csv-out",
            str(csv_out),
        ]
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=V1_REPLAY_TIMEOUT_SEC,
                check=False,
            )
            process_duration_sec = time.perf_counter() - started
            process_returncode = int(completed.returncode)
            process_stdout = _sanitized_process_text(completed.stdout)
            process_stderr = _sanitized_process_text(completed.stderr)
        except subprocess.TimeoutExpired as exc:
            process_duration_sec = time.perf_counter() - started
            process_returncode = -1
            process_stdout = _sanitized_process_text(str(exc.stdout or ""))
            process_stderr = _sanitized_process_text(f"TimeoutExpired: {exc}")

        smoke_payload: dict[str, Any] = {}
        report_loaded = False
        if json_out.is_file():
            try:
                smoke_payload = _load_json_object(json_out)
                report_loaded = True
            except (OSError, json.JSONDecodeError, ValueError):
                smoke_payload = {}
        result_items = smoke_payload.get("results")
        single_target = isinstance(result_items, list) and len(result_items) == 1 and isinstance(result_items[0], dict)
        result = dict(result_items[0]) if single_target else {}
        sample_dir_text = str(smoke_payload.get("sample_dir") or "")
        sample_dir = Path(sample_dir_text).resolve() if sample_dir_text else None
        sample_is_scoped = bool(sample_dir and (sample_dir == repeat_dir or repeat_dir in sample_dir.parents))
        fixture_manifest = (
            _directory_content_manifest(sample_dir)
            if sample_is_scoped and sample_dir is not None and sample_dir.is_dir()
            else {"file_count": 0, "total_bytes": 0, "files": [], "content_sha256": ""}
        )
        if reference_fixture_manifest is None and fixture_manifest["file_count"]:
            reference_fixture_manifest = fixture_manifest

        final_net_value = result.get("final_net_value")
        total_return = (
            float(final_net_value) - 1.0 if isinstance(final_net_value, (int, float)) else None
        )
        max_drawdown = result.get("max_drawdown")
        financial_metrics = {
            "final_net_value": None if final_net_value is None else float(final_net_value),
            "total_return": total_return,
            "max_drawdown": None if max_drawdown is None else float(max_drawdown),
        }
        status = str(result.get("status") or "failed")
        identity = {
            "candidate_source_sha256": candidate_source_sha256,
            "archived_source_sha256": str(archived["sha256"]),
            "generated_fixture_content_sha256": fixture_manifest["content_sha256"],
            "research_contract_sha256": research_contract_sha256,
            "replay_contract_sha256": replay_contract_sha256,
            "execution_config_sha256": execution_config_sha256,
            "status": status,
            "financial_metrics": financial_metrics,
            "signal_stock_count": int(result.get("signal_stock_count", 0) or 0),
            "trade_count": int(result.get("trade_count", 0) or 0),
        }
        rows.append(
            {
                "repeat": index + 1,
                **identity,
                "composite_identity_sha256": stable_hash(identity),
                "archive_sha256_matches_candidate": str(archived["sha256"]) == candidate_source_sha256,
                "process_returncode": process_returncode,
                "process_duration_sec": round(process_duration_sec, 6),
                "runner_duration_sec": (
                    round(float(result["duration_sec"]), 6)
                    if isinstance(result.get("duration_sec"), (int, float))
                    else None
                ),
                "report_loaded": report_loaded,
                "single_target_reported": single_target,
                "sample_directory_scoped_to_repeat": sample_is_scoped,
                "fixture_file_count": int(fixture_manifest["file_count"]),
                "archive_path": _artifact_path(Path(archived["archive_path"])),
                "result_report_path": _artifact_path(json_out),
                "worker_stdout": process_stdout,
                "worker_stderr": process_stderr,
            }
        )

    reference = rows[0]
    financial_repeatability = _financial_metric_repeatability(
        rows,
        numeric_tolerance=float(numeric_tolerance),
    )
    equalities = {
        "candidate_source_sha256": all(
            row["candidate_source_sha256"] == reference["candidate_source_sha256"] for row in rows
        ),
        "archive_sha256_matches_candidate": all(bool(row["archive_sha256_matches_candidate"]) for row in rows),
        "generated_fixture_content_sha256": bool(reference["generated_fixture_content_sha256"])
        and all(
            row["generated_fixture_content_sha256"] == reference["generated_fixture_content_sha256"]
            for row in rows
        ),
        "research_contract_sha256": all(
            row["research_contract_sha256"] == reference["research_contract_sha256"] for row in rows
        ),
        "replay_contract_sha256": all(
            row["replay_contract_sha256"] == reference["replay_contract_sha256"] for row in rows
        ),
        "engine_window_and_config_identity": all(
            row["execution_config_sha256"] == reference["execution_config_sha256"] for row in rows
        ),
        "status": reference["status"] == "completed" and all(row["status"] == reference["status"] for row in rows),
        "financial_metrics_within_numeric_tolerance": all(
            int(summary["matching_repeats"]) == len(rows) for summary in financial_repeatability.values()
        ),
        "signal_stock_count": all(
            row["signal_stock_count"] == reference["signal_stock_count"] for row in rows
        ),
        "trade_count": all(row["trade_count"] == reference["trade_count"] for row in rows),
        "composite_identity_sha256": all(
            row["composite_identity_sha256"] == reference["composite_identity_sha256"] for row in rows
        ),
        "subprocess_returncode_zero": all(int(row["process_returncode"]) == 0 for row in rows),
        "reports_loaded": all(bool(row["report_loaded"]) for row in rows),
        "single_target_reported": all(bool(row["single_target_reported"]) for row in rows),
        "sample_directories_scoped": all(bool(row["sample_directory_scoped_to_repeat"]) for row in rows),
    }
    process_durations = [float(row["process_duration_sec"]) for row in rows]
    runner_durations = [
        float(row["runner_duration_sec"])
        for row in rows
        if isinstance(row["runner_duration_sec"], (int, float))
    ]
    return {
        "executed": True,
        "repeat_count": len(rows),
        "process_isolation": "fresh_python_process_per_repeat",
        "numeric_absolute_tolerance": float(numeric_tolerance),
        "all_equal": all(equalities.values()),
        "protocol_binding_checks": binding_checks,
        "required_equalities": equalities,
        "reference_composite_identity_sha256": reference["composite_identity_sha256"],
        "candidate_source_sha256": candidate_source_sha256,
        "generated_fixture_content_sha256": reference["generated_fixture_content_sha256"],
        "research_contract_sha256": research_contract_sha256,
        "replay_contract_sha256": replay_contract_sha256,
        "execution_config": execution_config,
        "execution_config_sha256": execution_config_sha256,
        "financial_metric_repeatability": financial_repeatability,
        "timing": {
            "process_duration_sec": {
                "median": round(float(statistics.median(process_durations)), 6),
                "min": round(min(process_durations), 6),
                "max": round(max(process_durations), 6),
            },
            "runner_duration_sec": {
                "median": round(float(statistics.median(runner_durations)), 6) if runner_durations else None,
                "min": round(min(runner_durations), 6) if runner_durations else None,
                "max": round(max(runner_durations), 6) if runner_durations else None,
            },
        },
        "reference_fixture_manifest": reference_fixture_manifest or {},
        "replays": rows,
        "scope": "same-environment repeatability of one V1 legacy-pipeline backtest on a deterministic offline fixture",
        "financial_metrics_evaluated": True,
        "total_return_definition": "final_net_value - 1.0; the fixture starts from normalized net value 1.0",
        "profitability_evaluated": False,
    }


def _percentile_ns(values: list[int], percentile: float) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    index = max(0, min(len(ordered) - 1, math.ceil(percentile * len(ordered)) - 1))
    return int(ordered[index])


def _latency_summary(values: list[int]) -> dict[str, Any]:
    return {
        "evaluation_count": len(values),
        "mean_ms": round(statistics.fmean(values) / 1_000_000.0, 6) if values else 0.0,
        "median_ms": round(statistics.median(values) / 1_000_000.0, 6) if values else 0.0,
        "p95_ms": round(_percentile_ns(values, 0.95) / 1_000_000.0, 6),
        "min_ms": round(min(values) / 1_000_000.0, 6) if values else 0.0,
        "max_ms": round(max(values) / 1_000_000.0, 6) if values else 0.0,
    }


def benchmark_overhead(*, iterations: int = 100) -> dict[str, Any]:
    if int(iterations) < 1:
        raise ValueError("iterations must be >= 1")
    corpus = build_fault_corpus()
    latency_ns: dict[str, list[int]] = {name: [] for name, _detector in DETECTION_CONFIGURATIONS}
    paired_delta_ns: dict[str, list[int]] = {
        name: [] for name, _detector in DETECTION_CONFIGURATIONS if name != "syntax_only"
    }
    configurations = list(DETECTION_CONFIGURATIONS)
    for iteration in range(int(iterations)):
        for case_index, item in enumerate(corpus):
            source = str(item["source"])
            timings: dict[str, int] = {}
            offset = (iteration + case_index) % len(configurations)
            ordered = configurations[offset:] + configurations[:offset]
            for name, detector in ordered:
                started = time.perf_counter_ns()
                detector(source)
                timings[name] = time.perf_counter_ns() - started
            for name, _detector in configurations:
                latency_ns[name].append(timings[name])
                if name != "syntax_only":
                    paired_delta_ns[name].append(timings[name] - timings["syntax_only"])
    summaries = {name: _latency_summary(latency_ns[name]) for name, _detector in configurations}
    paired_summaries = {
        name: _latency_summary(paired_delta_ns[name])
        for name, _detector in configurations
        if name != "syntax_only"
    }
    baseline = summaries["syntax_only"]
    proposed = summaries["full_control_plane"]
    baseline_median = float(baseline["median_ms"])
    return {
        "iterations": int(iterations),
        "case_count_per_iteration": len(corpus),
        "schedule": "paired, rotating four-configuration order by iteration and case",
        "clock": "time.perf_counter_ns",
        "baseline": baseline,
        "proposed": proposed,
        "configurations": summaries,
        "paired_overhead_vs_syntax_only": paired_summaries,
        "paired_overhead": paired_summaries["full_control_plane"],
        "median_latency_ratio": (
            round(float(proposed["median_ms"]) / baseline_median, 6) if baseline_median > 0.0 else None
        ),
        "hardware_normalized": False,
    }


def _deterministic_projection(report: Mapping[str, Any]) -> dict[str, Any]:
    fault = report["fault_detection"]
    governance = report["governance"]
    replay = report["replay"]
    v1_replay = report["v1_backtest_replay"]
    return {
        "schema_version": report["schema_version"],
        "protocol_sha256": report["protocol_sha256"],
        "enhancement_protocol_sha256": report["enhancement_protocol_sha256"],
        "corpus_sha256": fault["corpus_sha256"],
        "fault_detection_ablations": fault["ablations"],
        "fault_cases": [
            {
                "id": row["id"],
                "expected_issue_codes": row["expected_issue_codes"],
                "detections": {
                    name: row[name]["error_issue_codes"]
                    for name, _detector in DETECTION_CONFIGURATIONS
                },
            }
            for row in fault["cases"]
        ],
        "governance": [
            {
                "invariant": row["invariant"],
                "passed": row["passed"],
                "observed_exception": row["observed_exception"],
            }
            for row in governance["cases"]
        ],
        "replay_equalities": replay["required_equalities"],
        "replay_identity_sha256": replay["reference_identity_sha256"],
        "v1_backtest_replay": {
            "executed": bool(v1_replay["executed"]),
            "required_equalities": v1_replay.get("required_equalities", {}),
            "reference_composite_identity_sha256": v1_replay.get(
                "reference_composite_identity_sha256",
                "",
            ),
            "financial_metric_repeatability": v1_replay.get("financial_metric_repeatability", {}),
        },
    }


def run_benchmark(
    *,
    work_dir: Path,
    overhead_iterations: int = 100,
    replay_repeats: int = 10,
    v1_replay_repeats: int = 10,
) -> dict[str, Any]:
    fault_detection = benchmark_fault_detection()
    enhancement_protocol = _load_json_object(ENHANCEMENT_PROTOCOL_PATH)
    detector_protocol = enhancement_protocol.get("detector_ablation")
    if not isinstance(detector_protocol, Mapping):
        raise ValueError("enhancement protocol is missing detector_ablation")
    corpus_binding_matches = (
        str(detector_protocol.get("corpus_sha256") or "") == fault_detection["corpus_sha256"]
        and int(detector_protocol.get("corpus_case_count") or 0) == fault_detection["case_count"]
    )
    if not corpus_binding_matches:
        raise ValueError("fault corpus no longer matches the frozen enhancement protocol")
    if int(v1_replay_repeats) < 0:
        raise ValueError("v1_replay_repeats must be >= 0")
    v1_replay = (
        benchmark_v1_backtest_replay(
            Path(work_dir),
            repeats=int(v1_replay_repeats),
            numeric_tolerance=float(
                dict(enhancement_protocol["v1_backtest_replay"])["numeric_absolute_tolerance"]
            ),
        )
        if int(v1_replay_repeats) > 0
        else {
            "executed": False,
            "repeat_count": 0,
            "all_equal": None,
            "required_equalities": {},
            "financial_metrics_evaluated": False,
            "scope": "not executed in this benchmark invocation",
        }
    )
    report: dict[str, Any] = {
        "artifact_type": "paper_control_plane_benchmark",
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "protocol_path": _artifact_path(PROTOCOL_PATH),
        "protocol_exists": PROTOCOL_PATH.is_file(),
        "protocol_sha256": PROTOCOL_SHA256,
        "enhancement_protocol_path": _artifact_path(ENHANCEMENT_PROTOCOL_PATH),
        "enhancement_protocol_exists": ENHANCEMENT_PROTOCOL_PATH.is_file(),
        "enhancement_protocol_sha256": ENHANCEMENT_PROTOCOL_SHA256,
        "enhancement_protocol_binding_checks": {
            "fault_corpus_sha256_and_count": corpus_binding_matches,
        },
        "environment": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "parameters": {
            "overhead_iterations": int(overhead_iterations),
            "replay_repeats": int(replay_repeats),
            "v1_replay_repeats": int(v1_replay_repeats),
        },
        "fault_detection": fault_detection,
        "governance": benchmark_governance(Path(work_dir)),
        "replay": benchmark_replay(Path(work_dir), repeats=int(replay_repeats)),
        "v1_backtest_replay": v1_replay,
        "overhead": benchmark_overhead(iterations=int(overhead_iterations)),
        "limitations": [
            (
                "The corpus is deterministic and hand-curated; it does not estimate "
                "the prevalence of faults in deployed strategies."
            ),
            "The original replay section covers source/evidence identity and static evaluation only.",
            (
                "The V1 replay is one archived strategy on one deterministic offline fixture in a single local "
                "environment; it does not establish cross-platform reproducibility, robustness, or profitability."
            ),
            "Wall-clock latency is local and not hardware-normalized.",
            "Security checks are preflight guardrails for a trusted-local worker, not an untrusted-code sandbox.",
        ],
    }
    report["deterministic_results_sha256"] = stable_hash(_deterministic_projection(report))
    return report


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(str(temporary), str(target))


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the local deterministic control-plane paper benchmark.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--overhead-iterations", type=int, default=100)
    parser.add_argument("--replay-repeats", type=int, default=10)
    parser.add_argument("--v1-replay-repeats", type=int, default=10)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    report = run_benchmark(
        work_dir=args.work_dir,
        overhead_iterations=args.overhead_iterations,
        replay_repeats=args.replay_repeats,
        v1_replay_repeats=args.v1_replay_repeats,
    )
    _write_json_atomic(args.output, report)
    print(
        json.dumps(
            {
                "output": str(Path(args.output).resolve()),
                "fault_detection_f1": report["fault_detection"]["proposed"]["f1"],
                "governance_all_passed": report["governance"]["all_passed"],
                "replay_all_equal": report["replay"]["all_equal"],
                "v1_replay_all_equal": report["v1_backtest_replay"]["all_equal"],
                "deterministic_results_sha256": report["deterministic_results_sha256"],
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    v1_ok = (
        not bool(report["v1_backtest_replay"]["executed"])
        or bool(report["v1_backtest_replay"]["all_equal"])
    )
    return 0 if report["governance"]["all_passed"] and report["replay"]["all_equal"] and v1_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
