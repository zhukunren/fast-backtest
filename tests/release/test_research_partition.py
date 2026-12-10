"""Regression checks for development-only research and shipped strategy ownership."""

from __future__ import annotations

from pathlib import Path

from app import agent_backtest_service
from core.research_identity import resolve_strategy_source, strategy_source_identity
from core.strategy_catalog import publication_directories, published_source
from strategies.authoring import scaffold
from tools import codex_strategy, export_full_repo
from tools.paper_q2_study import recorded_source_name, recorded_source_path


def test_public_export_excludes_research_and_legacy_tool_entries():
    for relative in (
        "research/strategies/historical.py",
        "research/papers/paper_submission/cover_letter.md",
        "research/strategy_lab/workloads/capacity/module.py",
        "research/paper_q2_study/build_jss_materials.py",
        "tools/paper_q2_study/build_jss_materials.py",
        "tools/eswa_experiments/protocol.py",
        "tools/eswa_protocol_audit.py",
    ):
        assert not export_full_repo._include(relative), relative


def test_published_strategies_resolve_inside_the_product_tree():
    root = Path(__file__).resolve().parents[2]
    library = root / "strategy_library"
    profiles = publication_directories(library / "published")
    assert profiles
    for profile in profiles:
        source = published_source(profile, library=library)
        assert source is not None and source.is_relative_to(library), profile.name


def test_archived_source_keeps_its_module_and_product_source_has_priority(tmp_path, monkeypatch):
    archive = tmp_path / "research/strategies/historical.py"
    product = tmp_path / "strategy_library/generated/historical.py"
    archive.parent.mkdir(parents=True)
    product.parent.mkdir(parents=True)
    archive.write_text("# research snapshot\n", encoding="utf-8")
    name = "strategy_library.generated.historical"
    legacy_path = "strategy_library/generated/historical.py"
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)
    monkeypatch.setattr(agent_backtest_service, "ROOT", tmp_path)
    monkeypatch.setattr(agent_backtest_service, "GENERATED_DIR", product.parent)

    for expected in (archive, product):
        if expected == product:
            product.write_text("# published snapshot\n", encoding="utf-8")
        assert resolve_strategy_source(name, repo_root=tmp_path) == expected
        assert resolve_strategy_source(legacy_path, repo_root=tmp_path) == expected
        identity = strategy_source_identity(name, repo_root=tmp_path)
        assert identity["path"] == legacy_path
        assert Path(identity["provenance_path"]) == expected
        assert codex_strategy._resolve_repo_source(module=name) == expected
        assert agent_backtest_service.resolve_strategy_target(name) == (name, expected)
        assert agent_backtest_service.build_precheck(name, expected, allow_outside_generated=False)["ok"]


def test_new_scaffold_uses_research_directory_and_keeps_the_public_module_name(tmp_path, monkeypatch):
    research = tmp_path / "research" / "strategies"
    product = tmp_path / "strategy_library" / "generated"
    research.mkdir(parents=True)
    product.mkdir(parents=True)
    monkeypatch.setattr(scaffold, "_RESEARCH_DIR", research)
    monkeypatch.setattr(scaffold, "_PRODUCT_GENERATED_DIR", product)
    monkeypatch.setattr(scaffold, "GENERATED_STRATEGY_DIR", research)
    monkeypatch.setattr(scaffold, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(codex_strategy, "ROOT", tmp_path)

    result = scaffold.scaffold_strategy(name="new_candidate", profile="rule")

    assert result["module"] == "strategy_library.generated.new_candidate"
    source = research / "new_candidate.py"
    assert Path(result["path"]) == source == codex_strategy._resolve_repo_source(module=result["module"])
    assert not (product / source.name).exists()
    explicit = scaffold.scaffold_strategy(
        name="explicit", profile="rule", output_path="research/strategies/explicit.py"
    )
    assert Path(explicit["path"]) == research / "explicit.py"


def test_frozen_paper_source_ids_resolve_in_checkout_and_portable_bundle(tmp_path):
    key = "tools/paper_q2_study/worker.py"
    research = tmp_path / "research/paper_q2_study/worker.py"
    research.parent.mkdir(parents=True)
    research.write_bytes(b"frozen implementation")
    assert recorded_source_name(research, tmp_path) == key
    assert recorded_source_path(tmp_path, key).read_bytes() == research.read_bytes()

    bundle = tmp_path / "portable"
    source = bundle / key
    source.parent.mkdir(parents=True)
    source.write_bytes(research.read_bytes())
    assert recorded_source_path(bundle, key) == source
