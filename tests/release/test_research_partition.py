"""Regression checks for development-only research and shipped strategy ownership."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import agent_backtest_service
from core.research_identity import resolve_strategy_source, strategy_source_identity
from core.strategy_catalog import library_sources, publication_directories, published_source, research_strategy_sources
from strategies.authoring import scaffold
from tools import codex_strategy, export_full_repo, multi_strategy_backtest, strategy_backtest_smoke, syntax_check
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
    archive = tmp_path / "research/strategies/experiment_a/historical.py"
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
        if expected == archive:
            assert resolve_strategy_source("research/strategies/historical.py", repo_root=tmp_path) == archive
            assert agent_backtest_service.resolve_strategy_target(archive) == (name, archive)
        identity = strategy_source_identity(name, repo_root=tmp_path)
        assert identity["path"] == legacy_path
        assert Path(identity["provenance_path"]) == expected
        assert codex_strategy._resolve_repo_source(module=name) == expected
        assert agent_backtest_service.resolve_strategy_target(name) == (name, expected)
        assert agent_backtest_service.build_precheck(name, expected, allow_outside_generated=False)["ok"]


def test_daily_discovery_leaves_experiments_opt_in(tmp_path, monkeypatch):
    library = tmp_path / "strategy_library"
    active = tmp_path / "research/strategies/current.py"
    archived = active.parent / "experiment_a/historical.py"
    product = library / "generated/product.py"
    for path in (product, archived, active):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# source\n", encoding="utf-8")
    assert set(library_sources(library)) == {product, active}
    assert set(research_strategy_sources(library, include_experiments=True)) == {active, archived}
    monkeypatch.setattr(multi_strategy_backtest, "ROOT", tmp_path)
    assert multi_strategy_backtest._select_targets(["historical"], []) == ["strategy_library.generated.historical"]
    for token in ("historical", "strategy_library.generated.historical", "research/strategies/historical.py"):
        smoke_targets = strategy_backtest_smoke.select_targets([], [token], research_root=tmp_path)
        assert [Path(target.path) for target in smoke_targets] == [archived]
    assert strategy_backtest_smoke.select_targets([], ["historical"]) == []
    assert archived not in syntax_check.collect_python_files([Path(".")], root=tmp_path)
    assert archived in syntax_check.collect_python_files([Path("research")], root=tmp_path)
    duplicate = active.parent / "experiment_b/historical.py"
    duplicate.parent.mkdir()
    duplicate.write_bytes(archived.read_bytes())
    with pytest.raises(ValueError, match="Ambiguous research strategy module"):
        research_strategy_sources(library, include_experiments=True)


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
    grouped = scaffold.scaffold_strategy(
        name="grouped", profile="rule", output_path="research/strategies/trial_one/grouped.py"
    )
    assert Path(grouped["path"]) == research / "trial_one/grouped.py"
    assert Path(grouped["path"]) == codex_strategy._resolve_repo_source(module=grouped["module"])
    with pytest.raises(FileExistsError):
        scaffold.scaffold_strategy(name="grouped", profile="rule")
    with pytest.raises(ValueError, match="already owns"):
        scaffold.scaffold_strategy(name="grouped", profile="rule", output_path="research/strategies/other/grouped.py")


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
