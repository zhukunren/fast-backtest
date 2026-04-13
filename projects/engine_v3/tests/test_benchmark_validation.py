from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.benchmarks import export_validation_payload

from .test_benchmark_promotion import _build_promotion_report


def test_export_validation_payload_writes_artifacts_and_enriches_provenance(tmp_path: Path) -> None:
    promotion_report = _build_promotion_report(tmp_path, top_n=1)

    report = export_validation_payload(
        promotion_report.artifact_paths.promotion_candidates_json,
        tmp_path / "validation_output",
    )

    assert report.bridge == "engine_v3_promotion_to_validation_placeholder"
    assert report.status == "not_executed"
    assert report.candidate_count == 1
    assert report.selected_batch_ids == ("benchmark_batch_alpha", "benchmark_batch_beta", "benchmark_batch_gamma")
    item = report.items[0]
    assert item.workload_id == "fixture_workload_a"
    assert item.dataset_id == "fixture_panel"
    assert item.run_id == "fixture_workload_a"
    assert item.top_result_summary.strategy_id == "alpha_top1"
    assert item.top_result_summary.template_ref == "alpha_top1.json"
    assert Path(item.run_artifact_paths.run_record_json).exists()
    assert Path(item.run_artifact_paths.top_results_json).exists()
    assert Path(report.artifact_paths.validation_payload_json).exists()
    assert Path(report.artifact_paths.summary_md).exists()


def test_export_validation_payload_rejects_candidate_without_leaderboard_match(tmp_path: Path) -> None:
    promotion_report = _build_promotion_report(tmp_path, top_n=1)
    payload_path = Path(promotion_report.artifact_paths.promotion_candidates_json)
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["items"][0]["workload_id"] = "missing_workload"
    payload_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")

    with pytest.raises(ValueError, match="validation payload cannot match leaderboard item"):
        export_validation_payload(
            payload_path,
            tmp_path / "validation_output_invalid",
        )
