from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.strategy_migration_web_pair import (
    STAR_OVERRIDE,
    _candidate_dir,
    _legacy_path,
    _module_name,
    _paired_manifest,
    _web_names,
)
from strategies.runtime_resolver import clear_loaded_strategy_cache, load_strategy_descriptor_cached


pytestmark = pytest.mark.unit


def test_web_pair_inventory_maps_all_web_owners_to_one_root_source() -> None:
    names = _web_names()

    assert len(names) == 27
    assert all(_legacy_path(name).is_file() for name in names)
    assert _legacy_path(STAR_OVERRIDE).name == f"{STAR_OVERRIDE}.py"


def test_web_pair_candidate_directory_is_deterministic(tmp_path: Path) -> None:
    capture_root = tmp_path / "capture"
    expected = capture_root / "captures" / "003_web_strategy_library_demo_strategy"
    expected.mkdir(parents=True)

    assert _candidate_dir(capture_root, 3, "demo") == expected


def test_web_pair_rewrites_only_baseline_strategy_identity(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline"
    stage_dir = baseline / "stage_evidence"
    stage_dir.mkdir(parents=True)
    manifest = {
        "schema_version": 1,
        "kind": "strategy_migration_digest",
        "identity": {
            "strategy_name": "baseline.root",
            "source_sha256": "a" * 64,
        },
        "stages": {"features": {"path": "stages/features.json"}},
    }
    candidate_manifest = tmp_path / "candidate.json"
    candidate_manifest.write_text(
        json.dumps({"identity": {"strategy_name": "web.canonical"}}),
        encoding="utf-8",
    )
    (stage_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    output = _paired_manifest(baseline, candidate_manifest)
    rewritten = json.loads(output.read_text(encoding="utf-8"))

    assert rewritten["identity"]["strategy_name"] == "web.canonical"
    assert rewritten["identity"]["source_sha256"] == "a" * 64


def test_web_pair_module_name_is_repository_relative() -> None:
    path = Path("strategy_library/generated/demo.py")

    assert _module_name(Path(__file__).resolve().parents[1] / path) == "strategy_library.generated.demo"


def test_web_descriptor_owns_typed_feature_and_decision_contracts() -> None:
    clear_loaded_strategy_cache()
    web = load_strategy_descriptor_cached("web.strategy_library.bulk_0215_rsi_reclaim.strategy")
    root = load_strategy_descriptor_cached("strategy_library.generated.bulk_0215_rsi_reclaim")

    assert web.feature_plan is not None
    assert web.decision_program is not None
    assert web.feature_plan.to_dict()["contract"] == "feature_plan_v1"
    assert web.decision_program.to_dict()["contract"] == "decision_program_v1"
    assert root.feature_plan is None
    assert root.decision_program is None
