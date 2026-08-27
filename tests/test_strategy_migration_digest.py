import json
from pathlib import Path

import pytest

from tools.strategy_migration_digest import MigrationDigestError, compare_manifests, freeze_snapshot


def _snapshot(*, config_sha256: str = "b" * 64, value: float = 1.0) -> dict:
    row = {"trade_date": "2024-01-02", "stock_code": "000001.SZ"}
    return {
        "schema_version": 1,
        "identity": {
            "strategy_name": "fixture_strategy",
            "source_sha256": "a" * 64,
            "config_sha256": config_sha256,
            "data_identity": {"dataset_id": "fixture-panel", "panel_sha256": "c" * 64},
            "window": {"start": "2024-01-01", "end": "2024-01-05"},
            "engine": "legacy",
            "sort_spec": ["-score", "stock_code"],
            "signal_timing": "after_close_next_open",
        },
        "stages": {
            "features": [{**row, "feature_value": value}],
            "market": [{**row, "breadth": 0.5}],
            "raw_signal": [{**row, "buy_raw": True, "sell_raw": False}],
            "topn": [{**row, "selected": True, "score": value}],
        },
    }


def _write_snapshot(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")


def test_freeze_is_deterministic_and_records_all_required_stages(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot.json"
    _write_snapshot(snapshot, _snapshot())
    first = freeze_snapshot(snapshot, tmp_path / "first")
    second = freeze_snapshot(snapshot, tmp_path / "second")

    assert first["overall_digest"] == second["overall_digest"]
    assert tuple(first["stages"]) == ("features", "market", "raw_signal", "topn")
    assert all((tmp_path / "first" / first["stages"][stage]["path"]).is_file() for stage in first["stages"])


def test_compare_ignores_source_hash_but_requires_contract_identity(tmp_path: Path) -> None:
    baseline_snapshot = _snapshot()
    candidate_snapshot = _snapshot()
    candidate_snapshot["identity"]["source_sha256"] = "d" * 64
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    _write_snapshot(baseline_path, baseline_snapshot)
    _write_snapshot(candidate_path, candidate_snapshot)
    freeze_snapshot(baseline_path, tmp_path / "baseline")
    freeze_snapshot(candidate_path, tmp_path / "candidate")

    comparison = compare_manifests(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is True
    assert comparison["first_difference"] is None
    assert comparison["source_identity"]["baseline"] != comparison["source_identity"]["candidate"]


def test_compare_reports_first_stage_row_and_key_difference(tmp_path: Path) -> None:
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    _write_snapshot(baseline_path, _snapshot())
    _write_snapshot(candidate_path, _snapshot(value=1.25))
    freeze_snapshot(baseline_path, tmp_path / "baseline")
    freeze_snapshot(candidate_path, tmp_path / "candidate")

    comparison = compare_manifests(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"] == {
        "kind": "value",
        "path": "[0].feature_value",
        "baseline": 1.0,
        "candidate": 1.25,
        "stage": "features",
        "row": 0,
    }


def test_compare_rejects_config_identity_mismatch_before_stage_comparison(tmp_path: Path) -> None:
    baseline_path = tmp_path / "baseline.json"
    candidate_path = tmp_path / "candidate.json"
    _write_snapshot(baseline_path, _snapshot())
    _write_snapshot(candidate_path, _snapshot(config_sha256="e" * 64))
    freeze_snapshot(baseline_path, tmp_path / "baseline")
    freeze_snapshot(candidate_path, tmp_path / "candidate")

    comparison = compare_manifests(
        tmp_path / "baseline" / "manifest.json",
        tmp_path / "candidate" / "manifest.json",
    )

    assert comparison["equal"] is False
    assert comparison["first_difference"]["kind"] == "identity"
    assert comparison["first_difference"]["field"] == "config_sha256"


def test_freeze_rejects_missing_stage_row_identity(tmp_path: Path) -> None:
    snapshot = _snapshot()
    snapshot["stages"]["topn"] = [{"selected": True}]
    path = tmp_path / "snapshot.json"
    _write_snapshot(path, snapshot)

    with pytest.raises(MigrationDigestError, match="trade_date/stock_code or row_position"):
        freeze_snapshot(path, tmp_path / "evidence")


def test_compare_rejects_tampered_manifest_digest(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot.json"
    _write_snapshot(snapshot, _snapshot())
    freeze_snapshot(snapshot, tmp_path / "evidence")
    manifest_path = tmp_path / "evidence" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["overall_digest"] = "f" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(MigrationDigestError, match="overall_digest"):
        compare_manifests(manifest_path, manifest_path)
