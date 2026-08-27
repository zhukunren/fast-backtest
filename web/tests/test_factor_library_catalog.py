from __future__ import annotations

from pathlib import Path

from tests_support.factor_web_fixture import (
    build_factor_artifacts,
    build_factor_owner,
    publish_factor,
)
from web.domains.factors.catalog import FactorLibrary
from web.domains.factors.generation import FactorGenerationStore


def test_factor_catalog_is_bounded_and_detail_loads_heavy_resources_on_demand(tmp_path: Path) -> None:
    root = tmp_path / "factor-library"
    factor_dir = publish_factor(root)
    library = FactorLibrary(root)
    catalog = library.catalog()
    assert catalog["count"] == 1
    item = catalog["items"][0]
    assert item["name"] == "quality_factor"
    assert item["classification"] == "Passed"
    assert item["evidence_tier"] == "static_universe"
    assert item["status"] == "ready"
    assert "records" not in item
    assert "daily_ic" not in item
    detail = library.detail("quality_factor")
    assert detail is not None
    assert detail["run_contract"]["dataset_id"] == "dataset-a"
    assert detail["config_canonical_hash"] == detail["contract_identity"]["current_config_canonical_hash"]
    assert detail["contract_identity"]["run_contract_hash"] == detail["contract_identity"]["computed_run_contract_hash"]
    assert "daily_ic" not in detail
    assert library.resource("quality_factor", "daily_ic.json")["records"]
    assert library.health("quality_factor")["status"] == "healthy"
    (factor_dir / "factor.py").write_text("FACTOR_NAME = 'changed'\n", encoding="utf-8")
    assert library.item("quality_factor").status == "stale"


def test_factor_compare_refuses_incomparable_run_contracts(tmp_path: Path) -> None:
    root = tmp_path / "factor-library"
    publish_factor(root, name="factor_a", generation_id="generation-a", dataset_id="dataset-a")
    factor_dir = build_factor_owner(root, "factor_b")
    source = build_factor_artifacts(tmp_path / "factor-b", factor_dir, dataset_id="dataset-b")
    FactorGenerationStore(factor_dir).publish("generation-b", source)
    comparison = FactorLibrary(root).compare(["factor_a", "factor_b"])
    assert comparison["comparable"] is False
    assert comparison["diagnostics"] == [
        {"code": "contract_mismatch", "fields": ["dataset_id"]}
    ]
    assert "daily_ic" not in comparison


def test_factor_health_rejects_description_source_mismatch_and_external_source_config(tmp_path: Path) -> None:
    root = tmp_path / "factor-library"
    factor_dir = build_factor_owner(root)
    (factor_dir / "config.ini").write_text(
        "[factor]\nsource_file = ../outside.py\n",
        encoding="utf-8",
    )
    health = FactorLibrary(root).health("quality_factor")
    assert health["status"] == "invalid"
    assert any("non-owned factor source" in issue for issue in health["issues"])


def test_factor_config_change_invalidates_current_contract_and_catalog_result(tmp_path: Path) -> None:
    root = tmp_path / "factor-library"
    factor_dir = publish_factor(root)
    original = (factor_dir / "config.ini").read_text(encoding="utf-8")
    (factor_dir / "config.ini").write_text(
        original.replace("universe_prefixes =\n", "universe_prefixes = 600\n"),
        encoding="utf-8",
    )
    health = FactorLibrary(root).health("quality_factor")
    item = FactorLibrary(root).item("quality_factor")
    assert health["status"] == "invalid"
    assert any("canonical hash" in issue for issue in health["issues"])
    assert item is not None
    assert item.classification == "Invalid"
    assert item.config_canonical_hash != health["config_canonical_hash"]
