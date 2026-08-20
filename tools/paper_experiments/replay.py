from __future__ import annotations

import gc
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from tools.benchmark_v1_financial_digest import (
    compare_financial_snapshots,
    write_financial_snapshot,
)

from .common import (
    PaperExperimentError,
    canonical_json_bytes,
    environment_identity,
    git_identity,
    load_protocol,
    read_json,
    sha256_bytes,
    write_json,
)
from core.local_artifact_paths import comparison_workspace_root
from .contracts import run_contract_experiment
from .performance import execute_case, prepare_case
from .synthetic import build_synthetic_panel, generator_identity


REPLAY_REPORT_SCHEMA_VERSION = 1


def _kernel_snapshot(
    *,
    case: Mapping[str, object],
    panel_config: Mapping[str, object],
    mode: str,
    output_dir: Path,
    include_input: bool,
) -> dict[str, object]:
    frame = build_synthetic_panel(case, panel_config)
    input_digest: str | None = None
    if include_input:
        input_manifest = write_financial_snapshot(
            {"synthetic_input": frame},
            output_dir / "input",
        )
        input_digest = str(input_manifest["digest"])
    prepared = prepare_case(frame, case, mode=mode)
    output = execute_case(prepared, case, mode=mode)
    output_manifest = write_financial_snapshot(
        output,
        output_dir / "output",
    )
    result = {
        "mode": mode,
        "input_digest": input_digest,
        "output_digest": str(output_manifest["digest"]),
        "output_manifest": str(output_dir / "output" / "manifest.json"),
    }
    del output, prepared, frame
    gc.collect()
    return result


def _run_kernel_case(
    *,
    case: Mapping[str, object],
    panel_config: Mapping[str, object],
    scratch_root: Path,
) -> dict[str, object]:
    case_id = str(case["id"])
    reference = _kernel_snapshot(
        case=case,
        panel_config=panel_config,
        mode="reference",
        output_dir=scratch_root / case_id / "reference",
        include_input=True,
    )
    panel_native = _kernel_snapshot(
        case=case,
        panel_config=panel_config,
        mode="panel_native",
        output_dir=scratch_root / case_id / "panel_native",
        include_input=False,
    )
    comparison = compare_financial_snapshots(
        Path(str(reference["output_manifest"])),
        Path(str(panel_native["output_manifest"])),
    )
    return {
        "case": case_id,
        "kind": str(case["kind"]),
        "input_rows": int(case["stocks"]) * int(case["dates"]),
        "generator_identity": generator_identity(case, panel_config),
        "input_digest": reference["input_digest"],
        "reference_output_digest": reference["output_digest"],
        "panel_native_output_digest": panel_native["output_digest"],
        "output_equal": bool(comparison["equal"]),
        "first_difference": comparison["first_difference"],
    }


def _normalized_contract_payload(report: Mapping[str, object]) -> dict[str, object]:
    samples = report.get("samples")
    if not isinstance(samples, list):
        raise PaperExperimentError("contract replay report has no sample list")
    normalized_samples: list[dict[str, object]] = []
    for sample in samples:
        if not isinstance(sample, Mapping):
            raise PaperExperimentError("contract replay sample is not an object")
        normalized_samples.append(
            {
                "sample_id": sample["sample_id"],
                "sample_sha256": sample["sample_sha256"],
                "family": sample["family"],
                "label": sample["label"],
                "expected_detected": sample["expected_detected"],
                "variant": sample["variant"],
                "baseline": sample["baseline"],
                "treatment": sample["treatment"],
                "completed": sample["completed"],
            }
        )
    return {
        "valid": report["valid"],
        "completed_sample_count": report["completed_sample_count"],
        "samples": normalized_samples,
        "summary": report["summary"],
    }


def run_replay_once(
    *,
    protocol_path: Path | None,
    output_dir: Path,
    environment_label: str,
    case_ids: Sequence[str] | None = None,
) -> dict[str, object]:
    protocol, resolved_protocol, protocol_sha256 = load_protocol(protocol_path)
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    configured_cases = [dict(item) for item in protocol["performance"]["cases"]]
    requested = {str(item) for item in case_ids or ()}
    cases = [case for case in configured_cases if not requested or str(case["id"]) in requested]
    unknown = requested - {str(case["id"]) for case in configured_cases}
    if unknown:
        raise PaperExperimentError(f"unknown replay cases: {sorted(unknown)}")
    if not cases:
        raise PaperExperimentError("no replay cases selected")

    kernel_cases: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
    scratch_parent = comparison_workspace_root()
    scratch_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="paper_replay_",
        dir=str(scratch_parent),
    ) as scratch:
        scratch_root = Path(scratch)
        for case in cases:
            try:
                kernel_cases.append(
                    _run_kernel_case(
                        case=case,
                        panel_config=protocol["synthetic_panel"],
                        scratch_root=scratch_root,
                    )
                )
            except Exception as exc:
                failures.append(
                    {
                        "case": str(case["id"]),
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    }
                )

    contract_report = run_contract_experiment(
        protocol_path=resolved_protocol,
        output_dir=output_dir / "contracts",
    )
    payload: dict[str, object] = {
        "schema_version": REPLAY_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "protocol_sha256": protocol_sha256,
        "kernel_cases": kernel_cases,
        "contracts": _normalized_contract_payload(contract_report),
    }
    payload_digest = sha256_bytes(canonical_json_bytes(payload))
    write_json(output_dir / "normalized_payload.json", payload)
    valid = (
        len(kernel_cases) == len(cases)
        and not failures
        and all(bool(item["output_equal"]) for item in kernel_cases)
        and bool(contract_report["valid"])
    )
    report: dict[str, object] = {
        "schema_version": REPLAY_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "protocol": str(resolved_protocol),
        "protocol_sha256": protocol_sha256,
        "environment_label": str(environment_label),
        "selected_cases": [str(case["id"]) for case in cases],
        "normalized_payload": str(output_dir / "normalized_payload.json"),
        "normalized_digest": payload_digest,
        "valid": valid,
        "failures": failures,
        "environment": environment_identity(),
        "git": git_identity(),
    }
    write_json(output_dir / "report.json", report)
    return report


def run_replay_series(
    *,
    protocol_path: Path | None,
    output_dir: Path,
    environment_label: str,
    repeats_override: int | None = None,
    case_ids: Sequence[str] | None = None,
) -> dict[str, object]:
    protocol, resolved_protocol, protocol_sha256 = load_protocol(protocol_path)
    configured_repeats = int(protocol["replay"]["repeats_per_environment"])
    repeat_count = int(repeats_override or configured_repeats)
    if repeat_count <= 0:
        raise PaperExperimentError("replay repeats must be positive")
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    runs: list[dict[str, object]] = []
    for repeat in range(1, repeat_count + 1):
        run = run_replay_once(
            protocol_path=resolved_protocol,
            output_dir=output_dir / f"repeat_{repeat:02d}",
            environment_label=environment_label,
            case_ids=case_ids,
        )
        runs.append(
            {
                "repeat": repeat,
                "valid": run["valid"],
                "normalized_digest": run["normalized_digest"],
                "report": str(output_dir / f"repeat_{repeat:02d}" / "report.json"),
            }
        )
    digests = {str(run["normalized_digest"]) for run in runs}
    valid = all(bool(run["valid"]) for run in runs) and len(digests) == 1
    report: dict[str, object] = {
        "schema_version": REPLAY_REPORT_SCHEMA_VERSION,
        "experiment_id": protocol["experiment_id"],
        "protocol": str(resolved_protocol),
        "protocol_sha256": protocol_sha256,
        "environment_label": str(environment_label),
        "mode": "formal" if repeat_count == configured_repeats and not case_ids else "pilot",
        "repeat_count": repeat_count,
        "valid": valid,
        "exact_digest_count": len(digests),
        "normalized_digest": runs[0]["normalized_digest"] if valid else None,
        "runs": runs,
    }
    write_json(output_dir / "series_report.json", report)
    return report


def compare_replay_series(
    *,
    left_report_path: Path,
    right_report_path: Path,
    output_path: Path,
) -> dict[str, object]:
    left = read_json(left_report_path)
    right = read_json(right_report_path)
    equal = (
        bool(left.get("valid"))
        and bool(right.get("valid"))
        and left.get("protocol_sha256") == right.get("protocol_sha256")
        and left.get("normalized_digest") == right.get("normalized_digest")
    )
    report = {
        "schema_version": REPLAY_REPORT_SCHEMA_VERSION,
        "equal": equal,
        "protocol_sha256_equal": left.get("protocol_sha256") == right.get("protocol_sha256"),
        "normalized_digest_equal": left.get("normalized_digest") == right.get("normalized_digest"),
        "left": {
            "environment_label": left.get("environment_label"),
            "valid": left.get("valid"),
            "normalized_digest": left.get("normalized_digest"),
        },
        "right": {
            "environment_label": right.get("environment_label"),
            "valid": right.get("valid"),
            "normalized_digest": right.get("normalized_digest"),
        },
    }
    write_json(output_path, report)
    return report


__all__ = [
    "REPLAY_REPORT_SCHEMA_VERSION",
    "compare_replay_series",
    "run_replay_once",
    "run_replay_series",
]
