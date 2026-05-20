from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v3.data import DatasetCatalog, InvalidDatasetCatalogError


def test_load_default_dataset_catalog_from_repo_manifest() -> None:
    catalog = DatasetCatalog.load_default()

    assert catalog.version == "2026-04-11.phase0a"
    assert "d1_offline_smoke_single_symbol_fixture" in catalog.ids()
    assert "d2_ashare_growth_pool_mysql_logical_20240101_20251231" in catalog.ids()
    assert "d8_ashare_signal_panel_sample_20240219_20240221" in catalog.ids()


def test_find_by_status_returns_pending_export_dataset() -> None:
    catalog = DatasetCatalog.load_default()

    pending = catalog.find_by_status("logical_snapshot_pending_export")

    assert len(pending) == 1
    assert pending[0].dataset_id == "d2_ashare_growth_pool_mysql_logical_20240101_20251231"
    sample = pending[0].payload.get("sample_snapshot")
    assert isinstance(sample, dict)
    assert sample["status"] == "available_csv_sample_snapshot"
    assert sample["row_count"] == 440


def test_require_raises_for_missing_dataset() -> None:
    catalog = DatasetCatalog.load_default()

    with pytest.raises(KeyError):
        catalog.require("missing_dataset")


def test_duplicate_dataset_ids_are_rejected(tmp_path: Path) -> None:
    manifest = {
        "version": "2026-04-12.test",
        "status": "test",
        "datasets": [
            {"id": "dup", "name": "A", "status": "ok", "source_type": "fixture"},
            {"id": "dup", "name": "B", "status": "ok", "source_type": "fixture"},
        ],
    }
    path = tmp_path / "datasets.json"
    path.write_text(json.dumps(manifest, ensure_ascii=True), encoding="utf-8")

    with pytest.raises(InvalidDatasetCatalogError):
        DatasetCatalog.from_manifest_path(path)
