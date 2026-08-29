from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.strategy_migration_digest import freeze_snapshot
from tools.strategy_migration_evidence import record_evidence


pytestmark = pytest.mark.external_evidence


RUN_IDENTITY = {
    "data_identity": {"dataset_id": "fixture", "panel_sha256": "1" * 64},
    "window": {"start": "2024-01-01", "end": "2024-01-05"},
    "calendar_identity": "calendar",
    "universe_identity": "universe",
    "sort_spec": ["-score"],
    "thresholds": {"top_n": 1},
    "signal_timing": "after_close_next_open",
    "engine": "legacy",
}


def _snapshot() -> dict:
    row = {"trade_date": "2024-01-02", "stock_code": "000001.SZ"}
    return {
        "schema_version": 1,
        "identity": {
            "strategy_name": "demo",
            "source_sha256": "a" * 64,
            "config_sha256": "b" * 64,
            **RUN_IDENTITY,
        },
        "stages": {
            "features": [{**row, "value": 1.0}],
            "market": [{**row, "breadth": 0.5}],
            "raw_signal": [{**row, "buy_raw": True}],
            "topn": [{**row, "selected": True}],
        },
    }


def _matrix(owner: str = "a.py") -> dict:
    return {
        "schema_version": 1,
        "kind": "strategy_migration_matrix",
        "run_identity": {"scope": "per_owner"},
        "owners": [
            {
                "owner": owner,
                "source_sha256": "a" * 64,
                "config_sha256": "b" * 64,
                "run_identity": RUN_IDENTITY,
                "migration_status": "pending",
                "stage_digest": None,
                "financial_digest": None,
            }
        ],
    }


def _write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=True), encoding="utf-8")


def test_record_attaches_stage_manifest_without_promoting_equivalence(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot.json"
    _write(snapshot, _snapshot())
    stage_dir = tmp_path / "stage"
    freeze_snapshot(snapshot, stage_dir)
    matrix = tmp_path / "matrix.json"
    _write(matrix, _matrix())

    recorded = record_evidence(
        matrix,
        owner_name="a.py",
        stage_manifest_path=stage_dir / "manifest.json",
        output_path=tmp_path / "recorded.json",
    )

    owner = recorded["owners"][0]
    assert owner["migration_status"] == "captured"
    assert owner["run_identity"]["engine"] == "legacy"
    assert owner["stage_digest"] is not None
    assert owner["financial_digest"] is None
    assert recorded["evidence"]["a.py"]["stage_overall_digest"]


def test_record_rejects_stage_source_identity_drift(tmp_path: Path) -> None:
    snapshot = _snapshot()
    snapshot["identity"]["source_sha256"] = "d" * 64
    snapshot_path = tmp_path / "snapshot.json"
    _write(snapshot_path, snapshot)
    stage_dir = tmp_path / "stage"
    freeze_snapshot(snapshot_path, stage_dir)
    matrix = tmp_path / "matrix.json"
    _write(matrix, _matrix())

    with pytest.raises(ValueError, match="source_sha256"):
        record_evidence(
            matrix,
            owner_name="a.py",
            stage_manifest_path=stage_dir / "manifest.json",
            output_path=tmp_path / "recorded.json",
        )


def test_record_accepts_canonical_financial_manifest(tmp_path: Path) -> None:
    snapshot = tmp_path / "snapshot.json"
    _write(snapshot, _snapshot())
    stage_dir = tmp_path / "stage"
    freeze_snapshot(snapshot, stage_dir)
    financial = tmp_path / "financial.json"
    _write(
        financial,
        {
            "schema": "canonical_financial_digest",
            "schema_version": 1,
            "digest": "c" * 64,
            "stage_count": 1,
            "stages": [{"stage": "equity", "digest": "d" * 64}],
        },
    )
    matrix = tmp_path / "matrix.json"
    _write(matrix, _matrix())

    recorded = record_evidence(
        matrix,
        owner_name="a.py",
        stage_manifest_path=stage_dir / "manifest.json",
        financial_manifest_path=financial,
        output_path=tmp_path / "recorded.json",
    )

    assert recorded["owners"][0]["financial_digest"] == "c" * 64
