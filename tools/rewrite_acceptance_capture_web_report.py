"""Report aggregation for Web rewrite acceptance."""

from __future__ import annotations

import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .rewrite_acceptance_capture_common import (
    WEB_CASES,
    WEB_FATAL_SAMPLE_STATUSES,
    WEB_INCOMPLETE_SAMPLE_STATUSES,
    _write_json,
)
from .rewrite_acceptance_capture_web_protocol import (
    _protocol_data_paths,
    _sha256_file,
    load_web_protocol,
    select_web_protocol_owners,
)
from .rewrite_acceptance_capture_web_runner import _run_web_sample
from .rewrite_acceptance_compare import WEB_REPORT_KIND, WEB_REPORT_SCHEMA_VERSION


def _append_web_sample(side_report: dict[str, Any], sample: Mapping[str, Any]) -> None:
    owner_id = str(sample.get("owner") or "")
    case = str(sample.get("case") or "")
    owner = side_report["owners"].setdefault(owner_id, {"owner": owner_id, "cases": {}})
    case_record = owner["cases"].setdefault(case, {"samples": []})
    case_record["samples"].append(dict(sample))


def _finalize_web_side_report(side_report: dict[str, Any], *, financial_only: bool) -> None:
    failed = False
    incomplete = False
    for owner in side_report["owners"].values():
        owner_statuses: list[str] = []
        for case_record in owner["cases"].values():
            samples = list(case_record.pop("samples", []))
            case_record["raw_samples"] = samples
            statuses = [str(item.get("status") or "failed") for item in samples]
            owner_statuses.extend(statuses)
            digests = [str(item.get("financial_digest") or "") for item in samples]
            non_empty_digests = [item for item in digests if item]
            status = "failed"
            if statuses and any(item in WEB_FATAL_SAMPLE_STATUSES for item in statuses):
                status = next(item for item in statuses if item in WEB_FATAL_SAMPLE_STATUSES)
                failed = True
            elif statuses and any(item in WEB_INCOMPLETE_SAMPLE_STATUSES for item in statuses):
                status = next(item for item in statuses if item in WEB_INCOMPLETE_SAMPLE_STATUSES)
                incomplete = True
            elif statuses and all(item == "no_signal" for item in statuses):
                status = "no_signal"
            elif statuses and all(item in {"completed", "no_signal"} for item in statuses):
                status = "completed"
            case_record["status"] = status
            case_record["error"] = next((item["error"] for item in samples if item.get("error")), None)
            case_record["financial_digest"] = non_empty_digests[0] if non_empty_digests else ""
            case_record["financial_digest_samples"] = non_empty_digests
            case_record["digest_stable"] = bool(non_empty_digests) and len(set(non_empty_digests)) == 1
            payload_paths = [str(item.get("financial_payload_path") or "") for item in samples]
            case_record["financial_payload_paths"] = [item for item in payload_paths if item]
            case_record["financial_payload_path"] = next((item for item in payload_paths if item), "")
            if not case_record["digest_stable"] and status not in WEB_INCOMPLETE_SAMPLE_STATUSES:
                failed = True
            if not financial_only:
                for field in (
                    "wall_sec",
                    "core_wall_sec",
                    "peak_rss_bytes",
                    "peak_working_set_bytes",
                    "peak_uss_bytes",
                    "minimum_available_bytes",
                ):
                    values = [item[field] for item in samples if isinstance(item.get(field), (int, float))]
                    if values:
                        case_record.setdefault("performance", {})[f"{field}_samples"] = values
                performance = case_record.setdefault("performance", {})
                core_values = [
                    item["core_wall_sec"] for item in samples if isinstance(item.get("core_wall_sec"), (int, float))
                ]
                if core_values:
                    performance["backtest_wall_sec_samples"] = core_values
                stage_timings: dict[str, list[float | None]] = {}
                stage_names: set[str] = set()
                for item in samples:
                    values = item.get("stage_timings_sec")
                    if isinstance(values, Mapping):
                        stage_names.update(str(name) for name in values)
                # Keep pair positions even when a stage was not measured.
                for name in sorted(stage_names, key=str.casefold):
                    aligned_values: list[float | None] = []
                    for item in samples:
                        values = item.get("stage_timings_sec")
                        value = values.get(name) if isinstance(values, Mapping) else None
                        valid = (
                            not isinstance(value, bool)
                            and isinstance(value, (int, float))
                            and math.isfinite(float(value))
                            and value >= 0
                        )
                        aligned_values.append(float(value) if valid else None)
                    stage_timings[name] = aligned_values
                if stage_timings:
                    performance["stage_timings_sec_samples"] = {
                        name: values
                        for name, values in sorted(stage_timings.items(), key=lambda item: item[0].casefold())
                    }
                case_record.setdefault("performance", {})["sample_order"] = [
                    {"side": item.get("side"), "pair_index": item.get("pair_index")} for item in samples
                ]
        if not owner_statuses or any(item in WEB_FATAL_SAMPLE_STATUSES for item in owner_statuses):
            failed = True
        elif any(item in WEB_INCOMPLETE_SAMPLE_STATUSES for item in owner_statuses):
            incomplete = True
        owner["status"] = (
            "failed"
            if any(item in WEB_FATAL_SAMPLE_STATUSES for item in owner_statuses)
            else "no_signal"
            if owner_statuses and all(item == "no_signal" for item in owner_statuses)
            else "completed"
            if owner_statuses and all(item in {"completed", "no_signal"} for item in owner_statuses)
            else "failed"
        )
    side_report["status"] = "failed" if failed else "inconclusive" if incomplete else "captured"


def capture_web_protocol_pair(
    output_path: Path,
    *,
    protocol_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    requested_owners: Sequence[str] | None = None,
    cases: Sequence[str] = ("warm",),
    paired_runs: int = 3,
    financial_only: bool = False,
    run_sample: Any | None = None,
) -> dict[str, Any]:
    """Run interleaved baseline/candidate Web samples under the frozen protocol."""

    runner = _run_web_sample if run_sample is None else run_sample
    if int(paired_runs) < 1:
        raise ValueError("paired_runs must be >= 1")
    normalized_cases = tuple(dict.fromkeys(str(case).strip().casefold() for case in cases if str(case).strip()))
    if not normalized_cases or any(case not in WEB_CASES for case in normalized_cases):
        raise ValueError(f"cases must be a subset of {WEB_CASES}")
    protocol_path = Path(protocol_path).resolve()
    protocol = load_web_protocol(protocol_path)
    owners = select_web_protocol_owners(protocol, requested_owners)
    baseline_root = Path(baseline_root).resolve()
    candidate_root = Path(candidate_root).resolve()
    data_paths = _protocol_data_paths(protocol, protocol_path, candidate_root)
    output_path = Path(output_path)
    experiment_root = output_path.parent / f"{output_path.stem}_samples"
    experiment_root.mkdir(parents=True, exist_ok=True)
    effective_runs = 1 if financial_only else int(paired_runs)
    common_identity = {
        "protocol_id": protocol.get("protocol", {}).get("id", "")
        if isinstance(protocol.get("protocol"), Mapping)
        else "",
        "protocol_schema_version": int(protocol.get("schema_version", 0)),
        "protocol_sha256": _sha256_file(protocol_path),
        "frozen_inputs": protocol.get("inputs", {}),
        "numeric_semantics": protocol.get("numeric_semantics", {}),
        "output_policy": protocol.get("output_policy", {}),
        "selected_owner_ids": [str(owner.get("id") or "") for owner in owners],
    }
    workload = {
        "cases": list(normalized_cases),
        "paired_runs": effective_runs,
        "financial_only": bool(financial_only),
        "windows": {
            str(owner.get("id") or ""): {
                side: owner.get(side, {}).get("effective_window", {}) for side in ("baseline", "candidate")
            }
            for owner in owners
        },
        "measurement_environment": protocol.get("resource_budget", {}).get("measurement_environment", {})
        if isinstance(protocol.get("resource_budget"), Mapping)
        else {},
    }
    side_reports = {
        side: {
            "report_kind": WEB_REPORT_KIND,
            "schema_version": WEB_REPORT_SCHEMA_VERSION,
            "status": "capturing",
            "side": side,
            "comparison_identity": common_identity,
            "identity": {
                "side": side,
                "source_root": str((baseline_root if side == "baseline" else candidate_root).resolve()),
                "python": sys.version.split()[0],
                "platform": sys.platform,
            },
            "workload": workload,
            "owners": {},
        }
        for side in ("baseline", "candidate")
    }
    for owner in owners:
        owner_id = str(owner.get("id") or "")
        for side_report in side_reports.values():
            side_report["owners"][owner_id] = {
                "owner": owner_id,
                "name": str(owner.get("name") or ""),
                "cases": {case: {"samples": []} for case in normalized_cases},
            }
    for owner in owners:
        for case_index, case in enumerate(normalized_cases):
            for pair_index in range(effective_runs):
                order = ("baseline", "candidate") if (pair_index + case_index) % 2 == 0 else ("candidate", "baseline")
                for side in order:
                    source_root = baseline_root if side == "baseline" else candidate_root
                    sample = runner(
                        protocol=protocol,
                        protocol_path=protocol_path,
                        owner=owner,
                        side=side,
                        case=case,
                        pair_index=pair_index,
                        source_root=source_root,
                        candidate_root=candidate_root,
                        data_paths=data_paths,
                        experiment_root=experiment_root,
                        financial_only=financial_only,
                    )
                    _append_web_sample(side_reports[side], sample)
                    _write_json(
                        experiment_root / case / str(owner["name"]) / f"pair_{pair_index:03d}" / side / "sample.json",
                        sample,
                    )
    for side_report in side_reports.values():
        _finalize_web_side_report(side_report, financial_only=financial_only)

    from .rewrite_acceptance_compare import compare_reports

    comparison = compare_reports(
        side_reports["baseline"],
        side_reports["candidate"],
        paired_runs=effective_runs,
        require_all_owners=True,
        expected_owners=[str(owner.get("id") or "") for owner in owners],
    )
    result = {
        "report_kind": WEB_REPORT_KIND,
        "schema_version": WEB_REPORT_SCHEMA_VERSION,
        "status": comparison["status"],
        "ok": comparison["ok"],
        "protocol_path": str(protocol_path),
        "experiment_root": str(experiment_root.resolve()),
        "selected_owner_ids": [str(owner.get("id") or "") for owner in owners],
        "cases": list(normalized_cases),
        "financial_only": bool(financial_only),
        "baseline": side_reports["baseline"],
        "candidate": side_reports["candidate"],
        "comparison": comparison,
    }
    _write_json(output_path, result)
    return result
