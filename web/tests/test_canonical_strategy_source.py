from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import web.library_cache as library_cache
import web.library_cache_identity as library_cache_identity
import web.library_catalog as library_catalog
import web.library_metadata as library_metadata
import web.library_runtime as library_runtime
from web.domains.library import catalog_views
from web.tools import check_strategy_library_health as health_tool


def _local_fixture(tmp_path: Path, *, source: str = "STRATEGY_META = {}\n") -> tuple[Path, Path]:
    project_root = tmp_path / "project"
    strategy_dir = project_root / "strategy_library" / "published" / "demo_strategy"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "strategy.py").write_text(source, encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    return project_root, strategy_dir


def _patch_library_roots(monkeypatch, project_root: Path, library_root: Path) -> None:
    monkeypatch.setattr(library_metadata, "_project_root", project_root)
    monkeypatch.setattr(library_metadata, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_catalog, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", library_root)
    monkeypatch.setattr(library_cache_identity, "_project_root", project_root)
    monkeypatch.setattr(library_runtime, "LIBRARY_ROOT", library_root)


def test_web_library_resolves_only_an_existing_shared_strategy(tmp_path: Path) -> None:
    project_root, strategy_dir = _local_fixture(tmp_path)
    module = "strategy_library.generated.demo_strategy"
    assert library_metadata._resolve_library_strategy_file(strategy_dir, module) is None
    assert library_metadata._library_strategy_source_issue(strategy_dir, module) == "strategy_file_not_found"
    source = project_root / "strategy_library/generated/demo_strategy.py"
    source.parent.mkdir()
    source.write_text("class Strategy: pass\n", encoding="utf-8")
    assert library_metadata._resolve_library_strategy_file(strategy_dir, module) == source
    assert library_metadata._library_strategy_source_issue(strategy_dir, "web.server") == "external_module_reference"


def test_catalog_reports_local_source_and_invalidates_when_it_changes(tmp_path: Path, monkeypatch) -> None:
    project_root, strategy_dir = _local_fixture(tmp_path)
    _patch_library_roots(monkeypatch, project_root, strategy_dir.parent)
    library_catalog.invalidate_library_catalog_cache()

    first = library_catalog.get_library_catalog()["items"][0]
    assert first["module"] == "strategy.py"
    assert first["source_file"] == "strategy_library/published/demo_strategy/strategy.py"
    assert first["local_source_file"] == "strategy.py"
    source_path = strategy_dir / "strategy.py"
    assert first["source_sha256"] == hashlib.sha256(source_path.read_bytes()).hexdigest()

    source_path.write_text("STRATEGY_META = {'top_n': 2}\n", encoding="utf-8")
    second = library_catalog.get_library_catalog()["items"][0]
    assert second["source_sha256"] == hashlib.sha256(source_path.read_bytes()).hexdigest()
    assert second["source_sha256"] != first["source_sha256"]

    alternate = strategy_dir / "renamed.py"
    alternate.write_text("STRATEGY_META = {'top_n': 3}\n", encoding="utf-8")
    (strategy_dir / "config.ini").write_text("[strategy]\nmodule = renamed.py\n", encoding="utf-8")
    assert library_catalog.get_library_catalog_summary()["items"][0]["local_source_file"] == "renamed.py"


def test_summary_cache_hit_reuses_configuration_and_projection(tmp_path: Path, monkeypatch) -> None:
    project_root, strategy_dir = _local_fixture(tmp_path)
    _patch_library_roots(monkeypatch, project_root, strategy_dir.parent)
    monkeypatch.setattr(library_catalog, "time", SimpleNamespace(monotonic=lambda: 1.0))
    library_catalog.invalidate_library_catalog_cache()
    first = library_catalog.get_library_catalog_summary()
    assert first["items"][0]["name"] == strategy_dir.name
    first["items"][0]["name"] = "caller mutation"

    def unexpected_work(*args, **kwargs):
        raise AssertionError("warm summary performed cold catalog work")

    monkeypatch.setattr(library_catalog, "_read_strategy_config_snapshot", unexpected_work)
    monkeypatch.setattr(catalog_views, "build_catalog_evaluation", unexpected_work)
    monkeypatch.setattr(library_catalog, "get_library_catalog", unexpected_work)
    monkeypatch.setattr(library_catalog, "json", SimpleNamespace(dumps=unexpected_work))
    assert library_catalog.get_library_catalog_summary()["items"][0]["name"] == strategy_dir.name


def test_fixed_rebalance_cache_policy_applies_to_inherited_engine(monkeypatch) -> None:
    monkeypatch.setattr(
        library_cache_identity,
        "get_config",
        lambda: SimpleNamespace(portfolio=SimpleNamespace(engine="fixed_rebalance")),
    )
    inherited = library_cache_identity._cache_static_signature({"portfolio.allow_partial_fill": "0"})
    assert inherited["fixed_rebalance"]["partial_fill_policy"] == "portfolio.allow_partial_fill"
    explicitly_overridden = library_cache_identity._cache_static_signature({"portfolio.engine": "slot"})
    assert "fixed_rebalance" not in explicitly_overridden


def test_runtime_executes_resolved_local_strategy_path(tmp_path: Path, monkeypatch) -> None:
    project_root, strategy_dir = _local_fixture(tmp_path)
    _patch_library_roots(monkeypatch, project_root, strategy_dir.parent)
    monkeypatch.setattr(
        library_runtime,
        "_resolve_effective_backtest_window",
        lambda *args, **kwargs: {"start_time": "20240101", "end_time": "20240102"},
    )
    monkeypatch.setattr(library_runtime, "get_config", lambda reload=True: object())
    monkeypatch.setattr(
        library_runtime.library_evaluation_identity, "_resolved_execution_config", lambda *args, **kwargs: {}
    )
    monkeypatch.setattr(library_runtime.library_cache_publication, "_write_failure_cache", lambda *args, **kwargs: None)
    captured: dict[str, object] = {}

    def _execute(*, base_cfg, overrides):
        captured.update(overrides)
        return SimpleNamespace(status="config_failed", error="fixture stop", meta={})

    monkeypatch.setattr(library_runtime, "execute_web_backtest", _execute)

    result = library_runtime._run_single("demo_strategy")

    assert result["status"] == "config_failed"
    assert captured["strategy.module"] == str((strategy_dir / "strategy.py").resolve())


def test_health_check_uses_local_source_fingerprint(tmp_path: Path, monkeypatch) -> None:
    project_root, strategy_dir = _local_fixture(tmp_path)
    _patch_library_roots(monkeypatch, project_root, strategy_dir.parent)
    monkeypatch.setattr(health_tool, "LIBRARY_ROOT", strategy_dir.parent)

    entries = health_tool.check_strategy_library_health()

    assert len(entries) == 1
    assert entries[0].module == "strategy.py"
    assert "strategy_file_not_found" not in entries[0].issues
    assert entries[0].source_sha256 == hashlib.sha256((strategy_dir / "strategy.py").read_bytes()).hexdigest()
