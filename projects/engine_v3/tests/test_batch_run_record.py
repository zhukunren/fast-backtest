from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.research import normalize_run_id, write_fixture_batch_run_record

from .test_batch_reporting import _build_report


def test_write_fixture_batch_run_record_creates_stable_run_dir(tmp_path: Path) -> None:
    report = _build_report(tmp_path)
    output_root = tmp_path / "runs"

    record = write_fixture_batch_run_record(
        report,
        output_root,
        run_id="fixture_run_001",
        top_n=1,
        metadata={"start_date": "20260102", "end_date": "20260106"},
    )

    run_dir = output_root / "fixture_run_001"
    run_record_path = run_dir / "run_record.json"

    assert record.run_id == "fixture_run_001"
    assert Path(record.run_dir) == run_dir.resolve()
    assert run_record_path.exists()
    assert (run_dir / "batch_report.json").exists()
    assert (run_dir / "top_results.json").exists()
    assert (run_dir / "summary.md").exists()

    payload = json.loads(run_record_path.read_text(encoding="utf-8"))
    assert payload["run_id"] == "fixture_run_001"
    assert payload["run_type"] == "fixture_batch"
    assert payload["benchmark_id"] == "fixture_batch_benchmark"
    assert payload["dataset_id"] == "fixture_panel"
    assert payload["completed_count"] == 1
    assert payload["failed_count"] == 1
    assert payload["metadata"]["top_n"] == 1
    assert payload["metadata"]["start_date"] == "20260102"
    assert payload["artifact_paths"]["run_record_json"] == str(run_record_path.resolve())
    assert payload["artifact_paths"]["batch_report_json"] == str((run_dir / "batch_report.json").resolve())


def test_normalize_run_id_rejects_path_like_values() -> None:
    with pytest.raises(ValueError, match="run_id"):
        normalize_run_id("../bad")
