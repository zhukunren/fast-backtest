"""Report aggregation for Web rewrite acceptance."""

from __future__ import annotations

import json
import math
import shutil
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tools._support.rewrite_acceptance_capture_common import (
    WEB_CASES,
    WEB_FATAL_SAMPLE_STATUSES,
    WEB_INCOMPLETE_SAMPLE_STATUSES,
    _write_json,
)
from tools._support.rewrite_acceptance_capture_web_protocol import (
    _protocol_data_paths,
    _sha256_file,
    load_web_protocol,
    select_web_protocol_owners,
    verify_measurement_driver,
    verify_source_snapshot,
)
from tools._support.rewrite_acceptance_capture_web_runner import _run_web_sample
from tools._support.rewrite_acceptance_compare import WEB_REPORT_KIND, WEB_REPORT_SCHEMA_VERSION


def _append_web_sample(side_report: dict[str, Any], sample: Mapping[str, Any]) -> None:
    owner_id = str(sample.get("owner") or "")
    case = str(sample.get("case") or "")
    owner = side_report["owners"].setdefault(owner_id, {"owner": owner_id, "cases": {}})
    case_record = owner["cases"].setdefault(case, {"samples": []})
    case_record["samples"].append(dict(sample))


def _finalize_web_side_report(
    side_report: dict[str, Any], *, financial_only: bool, resource_paused: bool = False
) -> None:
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
            if not statuses and resource_paused:
                status = "deferred_resource"
                incomplete = True
            elif statuses and any(item in WEB_FATAL_SAMPLE_STATUSES for item in statuses):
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
        if not owner_statuses and resource_paused:
            incomplete = True
        elif not owner_statuses or any(item in WEB_FATAL_SAMPLE_STATUSES for item in owner_statuses):
            failed = True
        elif any(item in WEB_INCOMPLETE_SAMPLE_STATUSES for item in owner_statuses):
            incomplete = True
        owner["status"] = (
            "failed"
            if any(item in WEB_FATAL_SAMPLE_STATUSES for item in owner_statuses)
            else "deferred_resource"
            if resource_paused
            and not owner_statuses
            or any(item in WEB_INCOMPLETE_SAMPLE_STATUSES for item in owner_statuses)
            else "no_signal"
            if owner_statuses and all(item == "no_signal" for item in owner_statuses)
            else "completed"
            if owner_statuses and all(item in {"completed", "no_signal"} for item in owner_statuses)
            else "failed"
        )
    side_report["status"] = "failed" if failed else "inconclusive" if incomplete else "captured"


def _preserve_resource_attempt(sample_path: Path, experiment_root: Path) -> None:
    """Keep rejected/aborted attempts separately; valid paired samples stay put."""
    source = sample_path.parent.resolve()
    root = experiment_root.resolve()
    relative = source.relative_to(root)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = (root / "resource_attempts" / stamp / relative).resolve()
    if not source.is_relative_to(root) or not target.is_relative_to(root):
        raise ValueError("resource attempt archive escapes experiment root")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))


def _resume_report_counts(
    counts: dict[str, dict[str, int]], output_path: Path, *, protocol_digest: str, effective_runs: int
) -> None:
    """Retain aggregate-report sample counts when resuming the same protocol."""
    if not output_path.exists():
        return
    previous = json.loads(output_path.read_text(encoding="utf-8"))
    if previous.get("baseline", {}).get("comparison_identity", {}).get("protocol_sha256") != protocol_digest:
        raise ValueError("existing report belongs to another protocol")
    workload = previous.get("baseline", {}).get("workload", {})
    previous_runs = int(workload.get("paired_runs", effective_runs))
    for owner_counts in counts.values():
        for case in owner_counts:
            owner_counts[case] = max(owner_counts[case], previous_runs)
    for owner, cases_count in workload.get("paired_runs_by_case", {}).items():
        if owner in counts:
            for case, count in cases_count.items():
                if case in counts[owner]:
                    counts[owner][case] = max(counts[owner][case], int(count))


def _resume_raw_sample_counts(
    counts: dict[str, dict[str, int]],
    owners: Sequence[Mapping[str, Any]],
    experiment_root: Path,
    *,
    protocol_digest: str,
    effective_runs: int,
) -> None:
    """Recover complete raw samples written before an interrupted report publish."""
    for owner in owners:
        owner_id = str(owner["id"])
        for case in counts[owner_id]:
            case_root = experiment_root / case / str(owner["name"])
            for saved in sorted(case_root.glob("pair_*/*/sample.json*"), key=lambda path: str(path).casefold()):
                if saved.name not in {"sample.json", "sample.json.tmp"}:
                    continue
                if saved.name.endswith(".tmp") and saved.with_name("sample.json").exists():
                    continue
                record = json.loads(saved.read_text(encoding="utf-8"))
                if record.get("protocol_sha256") != protocol_digest:
                    raise ValueError("raw sample belongs to another protocol")
                declared = int(record.get("required_paired_runs_for_case", int(record["pair_index"]) + 1))
                if declared > effective_runs:
                    counts[owner_id][case] = max(counts[owner_id][case], declared, 7 if declared > 3 else declared)


def _restore_web_sample(
    sample_path: Path,
    experiment_root: Path,
    *,
    slot: tuple[str, str, str, int],
    protocol_digest: str,
    financial_only: bool,
) -> dict[str, Any] | None:
    """Validate saved/pending identity, archiving only resource-deferred attempts."""
    pending_path = sample_path.with_name(sample_path.name + ".tmp")
    fields = ("owner", "case", "side", "pair_index")
    if not sample_path.exists() and pending_path.exists():
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
        if tuple(pending.get(field) for field in (*fields, "protocol_sha256")) != (*slot, protocol_digest):
            raise ValueError("pending sample identity does not match its slot")
        pending_path.replace(sample_path)
    if not sample_path.exists():
        return None
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    if sample.get("protocol_sha256") != protocol_digest:
        raise ValueError("saved sample belongs to another protocol; refusing to replace it")
    if not financial_only and sample.get("measurement_class") != "paired_performance":
        raise ValueError("financial-only samples cannot stand in for performance samples")
    if tuple(sample.get(field) for field in fields) != slot:
        raise ValueError("saved sample identity does not match its slot")
    if sample.get("status") == "deferred_resource":
        _preserve_resource_attempt(sample_path, experiment_root)
        return None
    return sample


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
    extended_cases: Sequence[str] = (),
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
    verify_measurement_driver(protocol)
    owners = select_web_protocol_owners(protocol, requested_owners)
    contract = protocol.get("acceptance", {})
    if contract and not financial_only:
        if {owner["id"] for owner in owners} != {owner["id"] for owner in protocol["owners"]}:
            raise ValueError("formal acceptance cannot omit declared owners")
        required_cases = set(contract["required_cases"])
        if not required_cases.issubset(normalized_cases):
            raise ValueError("formal acceptance requires every cold/warm case")
        if int(paired_runs) < int(contract["required_paired_runs"]):
            raise ValueError("formal acceptance cannot reduce paired sample count")
    baseline_root = Path(baseline_root).resolve()
    candidate_root = Path(candidate_root).resolve()
    verify_source_snapshot(protocol, "baseline", baseline_root)
    verify_source_snapshot(protocol, "candidate", candidate_root)
    data_paths = _protocol_data_paths(protocol, protocol_path, candidate_root)
    output_path = Path(output_path)
    experiment_root = output_path.parent / f"{output_path.stem}_samples"
    experiment_root.mkdir(parents=True, exist_ok=True)
    effective_runs = 1 if financial_only else int(paired_runs)
    counts = {str(owner["id"]): {case: effective_runs for case in normalized_cases} for owner in owners}
    protocol_digest = _sha256_file(protocol_path)
    _resume_report_counts(counts, output_path, protocol_digest=protocol_digest, effective_runs=effective_runs)
    for token in extended_cases:
        owner, separator, case = str(token).rpartition(":")
        if not separator or owner not in counts or case not in normalized_cases or financial_only:
            raise ValueError("extension must name a selected owner and case, e.g. web:alpha:cold")
        counts[owner][case] = max(effective_runs, int(contract.get("noise_extension_paired_runs", 7)))
    _resume_raw_sample_counts(
        counts, owners, experiment_root, protocol_digest=protocol_digest, effective_runs=effective_runs
    )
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
        "paired_runs_by_case": counts,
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
    resource_paused = False
    for owner in owners:
        owner_id = str(owner["id"])
        for case_index, case in enumerate(normalized_cases):
            for pair_index in range(counts[str(owner["id"])][case]):
                order = ("baseline", "candidate") if (pair_index + case_index) % 2 == 0 else ("candidate", "baseline")
                for side in order:
                    if resource_paused:
                        continue
                    source_root = baseline_root if side == "baseline" else candidate_root
                    sample_path = (
                        experiment_root / case / str(owner["name"]) / f"pair_{pair_index:03d}" / side / "sample.json"
                    )
                    sample = _restore_web_sample(
                        sample_path,
                        experiment_root,
                        slot=(owner_id, case, side, pair_index),
                        protocol_digest=common_identity["protocol_sha256"],
                        financial_only=financial_only,
                    )
                    if sample is None:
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
                        sample["protocol_sha256"] = common_identity["protocol_sha256"]
                        sample["measurement_class"] = "financial_only" if financial_only else "paired_performance"
                        sample["required_paired_runs_for_case"] = counts[owner_id][case]
                    _append_web_sample(side_reports[side], sample)
                    _write_json(sample_path, sample)
                    print(
                        f"[SAMPLE] {owner['id']} {case} pair={pair_index + 1}/{counts[str(owner['id'])][case]} {side} {sample.get('status')} wall={sample.get('wall_sec', 0):.3f}s",
                        flush=True,
                    )
                    if sample.get("status") == "deferred_resource":
                        resource_paused = True
    for side_report in side_reports.values():
        _finalize_web_side_report(side_report, financial_only=financial_only, resource_paused=resource_paused)
    verify_source_snapshot(protocol, "baseline", baseline_root)
    verify_source_snapshot(protocol, "candidate", candidate_root)
    verify_measurement_driver(protocol)

    from tools._support.rewrite_acceptance_compare import compare_reports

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
        "resource_paused": resource_paused,
        "baseline": side_reports["baseline"],
        "candidate": side_reports["candidate"],
        "comparison": comparison,
    }
    _write_json(output_path, result)
    return result
