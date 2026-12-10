from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from core import strategy_catalog
from core.research_identity import resolve_strategy_source
from core.strategy_catalog import (
    bind_profile_module,
    library_sources,
    publication_directories,
    published_source,
    resolve_profile_source,
)
from tests.web.test_strategy_admin_service import SAFE_STRATEGY, _description_manifest
from tests_support.web_cache import publish_web_cache_fixture
from tools import multi_strategy_backtest
from tools import stage_strategy_migration as strategy_migration
from tools._support.strategies.strategy_publish_package import build_strategy_upload
from tools.audit_web_strategy_drift import build_drift_report
from tools.multi_strategy_backtest import _module_slug
from web.cache.generation import resolve_current_web_cache, web_cache_current_pointer_path
from web.domains.library.results import get_library_net_value, get_library_trades
from web.library import cache as library_cache
from web.operations.common import MaintenanceRequestError
from web.strategies import admin_service as strategy_admin_service
from web.tools.migrate_strategy_library import migrate_library


def test_whole_library_batch_keeps_same_named_outputs_separate():
    modules = (
        "strategy_library.generated.alpha",
        "strategy_library.validated.alpha",
        "strategy_library.published.first.strategy",
        "strategy_library.published.second.strategy",
    )
    assert len({_module_slug(module) for module in modules}) == len(modules)


def test_shared_source_is_edited_once_and_only_configured_profiles_are_published(tmp_path):
    library = tmp_path / "strategy_library"
    source = library / "generated/alpha.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(SAFE_STRATEGY)
    source.with_name("private.py").write_bytes(b"# CLI only")
    directory = library / "published/public_name"
    directory.mkdir(parents=True)
    module = "strategy_library.generated.alpha"
    (directory / "config.ini").write_text(f"# title\n[strategy]\nmodule = {module}\n", encoding="utf-8")
    manifest = _description_manifest(SAFE_STRATEGY)
    manifest["source"]["file"] = "strategy_library/generated/alpha.py"
    (directory / "strategy_description.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert publication_directories(library / "published") == [directory]
    assert library_sources(library) == [source, source.with_name("private.py")]
    assert published_source(directory, library=library) == source
    for ref in (
        module,
        "web.strategy_library.public_name.strategy",
        "web/strategy_library/public_name/strategy.py",
        "strategy_library.published.public_name.strategy",
    ):
        assert resolve_strategy_source(ref, repo_root=tmp_path) == source
    portable = build_strategy_upload(directory)
    with zipfile.ZipFile(io.BytesIO(portable.content)) as archive:
        assert archive.read("strategy.py") == source.read_bytes()
        assert archive.read("config.ini") == (directory / "config.ini").read_bytes().replace(
            module.encode(), b"strategy.py"
        )
        assert json.loads(archive.read("strategy_description.json"))["source"]["file"] == "strategy.py"
    assert not (directory / "strategy.py").exists()
    for forbidden in ("../generated/private.py", "strategy_library.generated.__init__", "web.server", str(source)):
        assert resolve_profile_source(directory, forbidden, library=library) is None
    assert resolve_profile_source(tmp_path / "upload", module, library=library) is None


def _published_migration_fixture(library: Path, name: str, content: bytes) -> Path:
    source = library / "generated" / f"{name}.py"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(content)
    profile = library / "published" / name
    profile.mkdir(parents=True)
    (profile / "config.ini").write_text(
        f"# original\n[strategy]\nmodule = strategy_library.generated.{name}\n", encoding="utf-8"
    )
    description = _description_manifest(content)
    description["source"]["file"] = f"strategy_library/generated/{name}.py"
    (profile / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
    return profile


def test_catalog_audit_requires_a_shared_binding_for_a_verified_migration_copy(tmp_path):
    library = tmp_path / "strategy_library"
    profile = _published_migration_fixture(library, "migrated", SAFE_STRATEGY)
    config = profile / "config.ini"
    shared_config = config.read_bytes()
    local_source = profile / "strategy.py"
    description_file = profile / "strategy_description.json"
    shared_description = json.loads(description_file.read_bytes())
    local_description = _description_manifest(SAFE_STRATEGY)
    config.write_bytes(shared_config.replace(b"strategy_library.generated.migrated", b"strategy.py"))
    local_source.write_bytes(SAFE_STRATEGY)
    description_file.write_text(json.dumps(local_description), encoding="utf-8")
    assert build_drift_report(tmp_path, current_catalog=True)["status"] == "ok"

    local_description["source"]["original_file"] = shared_description["source"]["file"]
    description_file.write_text(json.dumps(local_description), encoding="utf-8")
    report = build_drift_report(tmp_path, current_catalog=True)
    assert report["catalog_failures"] == [
        "migrated: migration copy must bind to shared source strategy_library/generated/migrated.py"
    ]

    local_source.unlink()
    config.write_bytes(shared_config)
    description_file.write_text(json.dumps(shared_description), encoding="utf-8")
    report = build_drift_report(tmp_path, current_catalog=True)
    assert report["status"] == "ok"
    assert report["rows"][0]["source"] == "strategy_library/generated/migrated.py"


def test_library_batch_skips_only_verified_copies_of_a_generated_source(tmp_path, monkeypatch):
    library = tmp_path / "strategy_library"
    migrated = _published_migration_fixture(library, "migrated", SAFE_STRATEGY)
    original = library / "generated/migrated.py"
    independent = library / "published/independent"
    independent.mkdir(parents=True)
    for profile in (migrated, independent):
        (profile / "strategy.py").write_bytes(SAFE_STRATEGY)
        (profile / "config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
        description = _description_manifest(SAFE_STRATEGY)
        if profile == migrated:
            description["source"]["original_file"] = "strategy_library/generated/migrated.py"
        (profile / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")

    assert published_source(migrated) == migrated / "strategy.py"
    discovered = library_sources(library)
    assert set(discovered) == {original, independent / "strategy.py"}
    monkeypatch.setattr(strategy_catalog, "STRATEGY_LIBRARY", library)
    monkeypatch.setattr(strategy_catalog, "PUBLISHED_STRATEGIES", library / "published")
    monkeypatch.setattr(multi_strategy_backtest, "ROOT", tmp_path)
    alias = "strategy_library.published.migrated.strategy"
    assert multi_strategy_backtest._select_targets_in_dir(["migrated", alias], library, discovered) == [alias]

    original.write_bytes(SAFE_STRATEGY + b"\n# separate historical revision\n")
    assert set(library_sources(library)) == {original, independent / "strategy.py", migrated / "strategy.py"}


def test_migration_batch_stages_only_approved_profiles_and_preserves_rollback(tmp_path):
    library = tmp_path / "strategy_library"
    approved = _published_migration_fixture(library, "approved", SAFE_STRATEGY)
    _published_migration_fixture(library, "blocked", b"import os\n" + SAFE_STRATEGY)
    original_config = (approved / "config.ini").read_bytes()
    output = tmp_path / "output"

    batch, manifest = strategy_migration.stage_published_strategies(library, output)
    (record,) = manifest["ready"]
    assert record["profile"] == "approved"
    assert [item["profile"] for item in manifest["rejected"]] == ["blocked"]
    assert "strategy_unsafe_import" in manifest["rejected"][0]["reason"]
    portable = batch / record["portable_profile"]
    assert published_source(portable) == portable / "strategy.py"
    assert build_strategy_upload(portable).summary()["sha256"] == record["portable_archive_sha256"]
    assert (batch / record["rollback_source"]).read_bytes() == SAFE_STRATEGY
    assert (batch / record["rollback_bindings"] / "config.ini").read_bytes() == original_config
    assert (approved / "config.ini").read_bytes() == original_config
    assert not (portable.parent / "blocked").exists()

    again, repeated = strategy_migration.stage_published_strategies(library, output)
    assert (again, repeated) == (batch, manifest)
    (portable / "strategy.py").write_bytes(b"different local contents")
    with pytest.raises(FileExistsError, match="内容不同"):
        strategy_migration.stage_published_strategies(library, output)
    assert (portable / "strategy.py").read_bytes() == b"different local contents"


def test_migration_rejects_a_profile_changed_during_packaging(tmp_path, monkeypatch):
    library = tmp_path / "strategy_library"
    profile = _published_migration_fixture(library, "racing_profile", SAFE_STRATEGY)
    config = profile / "config.ini"
    original = config.read_bytes()

    def update_while_building(directory):
        config.write_bytes(original + b"\n# changed during packaging\n")
        return build_strategy_upload(directory)

    monkeypatch.setattr(strategy_migration, "build_strategy_upload", update_while_building)
    batch, manifest = strategy_migration.stage_published_strategies(library, tmp_path / "output")
    assert not manifest["ready"]
    assert manifest["rejected"][0]["profile"] == profile.name
    assert "发生变化" in manifest["rejected"][0]["reason"]
    assert not (batch / "strategy_library").exists()
    assert not (batch / "rollback").exists()


def test_upload_reuses_identical_source_and_never_replaces_a_different_module(tmp_path, monkeypatch):
    library = tmp_path / "strategy_library"
    source = library / "generated/alpha.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(SAFE_STRATEGY)
    monkeypatch.setattr(strategy_admin_service, "LIBRARY_ROOT", library / "published")
    monkeypatch.setattr(strategy_admin_service, "_UPLOAD_TEMP_ROOT", tmp_path / "uploads")
    monkeypatch.setattr(strategy_admin_service, "_DELETED_ROOT", tmp_path / "archive")
    monkeypatch.setattr(strategy_admin_service, "log_event", lambda *args, **kwargs: None)

    def install(name, code):
        return strategy_admin_service.install_generated_strategy(
            name, code, "[strategy]\nmodule = strategy.py\n", json.dumps(_description_manifest(code))
        )

    result = install("visible", SAFE_STRATEGY)
    profile = library / "published/visible"
    assert result["module"] == "strategy_library.generated.alpha"
    assert published_source(profile, library=library) == source
    assert not (profile / "strategy.py").exists()
    with pytest.raises(MaintenanceRequestError, match="同名"):
        install("alpha", SAFE_STRATEGY + b"\n# different\n")
    assert source.read_bytes() == SAFE_STRATEGY
    strategy_admin_service.delete_strategy("visible")
    assert source.is_file() and not profile.exists()
    install("new_strategy", SAFE_STRATEGY + b"\n# different\n")
    assert resolve_strategy_source("strategy_library.published.new_strategy.strategy", repo_root=tmp_path) == (
        library / "published/new_strategy/strategy.py"
    )
    assert set(library_sources(library)) == {source, library / "published/new_strategy/strategy.py"}


def test_cached_artifacts_do_not_publish_a_backend_strategy(tmp_path, monkeypatch):
    from web import server

    root = tmp_path / "strategy_library"
    (root / "generated").mkdir(parents=True)
    (root / "generated/private.py").write_bytes(SAFE_STRATEGY)
    (root / "published/private/web_cache").mkdir(parents=True)
    monkeypatch.setattr(server, "LIBRARY_ROOT", root / "published")
    monkeypatch.setattr(server, "get_library_detail", lambda *_: pytest.fail("unpublished result was read"))
    assert publication_directories(root / "published") == []
    with server.app.test_client() as client:
        assert client.get("/api/strategies/private/detail").status_code == 404
        assert client.get("/api/strategies/private/generations").status_code == 404


def test_daily_refresh_fingerprint_follows_the_shared_file(tmp_path, monkeypatch):
    from web import daily_refresh
    from web.library import metadata as library_metadata

    library = tmp_path / "strategy_library"
    source = library / "custom/alpha.py"
    profile = library / "published/demo"
    source.parent.mkdir(parents=True)
    profile.mkdir(parents=True)
    source.write_bytes(b"version = 1")
    (profile / "config.ini").write_text("[strategy]\nmodule=strategy_library.custom.alpha\n", encoding="utf-8")
    monkeypatch.setattr(library_metadata, "LIBRARY_ROOT", profile.parent)
    before = daily_refresh.strategy_versions(["demo"])
    source.write_bytes(b"version = 2")
    assert daily_refresh.strategy_versions(["demo"]) != before


def test_deployment_migration_is_preflighted_and_repeatable(tmp_path):
    old = tmp_path / "web/strategy_library"
    new = tmp_path / "strategy_library/published"
    (old / "existing/web_cache").mkdir(parents=True)
    (old / "existing/web_cache/result").write_bytes(b"history")
    (old / "uploaded").mkdir()
    (old / "uploaded/config.ini").write_bytes(b"[strategy]\nmodule = strategy.py\n")
    (old / "uploaded/strategy.py").write_bytes(SAFE_STRATEGY)
    (new / "existing").mkdir(parents=True)
    (new / "existing/config.ini").write_bytes(b"new config")
    (new / "existing/web_cache").mkdir()
    with pytest.raises(ValueError, match="未覆盖"):
        migrate_library(tmp_path, apply=True)
    assert (old / "uploaded/strategy.py").is_file()
    (new / "existing/web_cache").rmdir()
    assert migrate_library(tmp_path) == 2 and not (new / "uploaded").exists()
    assert migrate_library(tmp_path, apply=True) == 2
    assert (new / "existing/web_cache/result").read_bytes() == b"history"
    assert (new / "uploaded/strategy.py").read_bytes() == SAFE_STRATEGY
    assert not old.exists() and migrate_library(tmp_path, apply=True) == 0


@pytest.mark.parametrize("interrupted", [False, True])
def test_server_only_publication_reuses_shared_source_even_after_interruption(tmp_path, interrupted):
    library = tmp_path / "strategy_library"
    canonical = library / "generated/original.py"
    canonical.parent.mkdir(parents=True)
    canonical.write_bytes(SAFE_STRATEGY)
    owner = tmp_path / "web/strategy_library/local-name"
    owner.mkdir(parents=True)
    module = "strategy_library.generated.original" if interrupted else "strategy.py"
    (owner / "config.ini").write_text(f"[strategy]\nmodule = {module}\n", encoding="utf-8")
    if not interrupted:
        (owner / "strategy.py").write_bytes(SAFE_STRATEGY)
    (owner / "strategy_description.json").write_text(json.dumps(_description_manifest(SAFE_STRATEGY)), encoding="utf-8")
    assert migrate_library(tmp_path, apply=True) == 1
    moved = library / "published/local-name"
    assert published_source(moved, library=library) == canonical
    assert not (moved / "strategy.py").exists()
    assert json.loads((moved / "strategy_description.json").read_text(encoding="utf-8"))["source"]["file"] == (
        "strategy_library/generated/original.py"
    )


def test_deployment_migration_reopens_same_historical_generation(tmp_path, monkeypatch):
    library = tmp_path / "strategy_library"
    source = library / "generated/candidate.py"
    source.parent.mkdir(parents=True)
    source.write_bytes(SAFE_STRATEGY)

    legacy = tmp_path / "web/strategy_library/demo"
    legacy.mkdir(parents=True)
    old_config = b"[strategy]\nmodule = strategy.py\n[backtest]\nstart_time = 20250102\nend_time = 20250103\n"
    (legacy / "config.ini").write_bytes(old_config)
    (legacy / "strategy.py").write_bytes(SAFE_STRATEGY)
    (legacy / "strategy_description.json").write_text(
        json.dumps(_description_manifest(SAFE_STRATEGY)), encoding="utf-8"
    )
    flat = tmp_path / "flat-cache"
    flat.mkdir()
    (flat / "net_value.json").write_text(
        json.dumps({"dates": ["2025-01-02", "2025-01-03"], "net_value": [1.0, 1.02]}), encoding="utf-8"
    )
    (flat / "trades.json").write_text(json.dumps({"records": [{"stock_code": "300001.SZ"}]}), encoding="utf-8")
    publish_web_cache_fixture(legacy, flat_cache_dir=flat, generation_id="historic-run")

    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", legacy.parent)
    baseline_value = get_library_net_value("demo")
    baseline_trades = get_library_trades("demo")
    assert baseline_value is not None and baseline_trades is not None
    before = resolve_current_web_cache(legacy)
    pointer = web_cache_current_pointer_path(legacy).read_bytes()
    artifact_names = ("meta.json", "net_value.json", "trades.json")
    original_artifacts = {name: before.artifact_path(name).read_bytes() for name in artifact_names}

    assert migrate_library(tmp_path) == 1
    assert web_cache_current_pointer_path(legacy).read_bytes() == pointer
    assert migrate_library(tmp_path, apply=True) == 1
    assert migrate_library(tmp_path, apply=True) == 0

    published = library / "published/demo"
    assert (published / "config.ini").read_bytes() == bind_profile_module(
        old_config, "strategy_library.generated.candidate"
    )
    assert published_source(published, library=library) == source
    assert resolve_strategy_source("web.strategy_library.demo.strategy", repo_root=tmp_path) == source
    assert web_cache_current_pointer_path(published).read_bytes() == pointer
    after = resolve_current_web_cache(published)
    assert after.generation_id == before.generation_id == "historic-run"
    assert {name: after.artifact_path(name).read_bytes() for name in artifact_names} == original_artifacts
    monkeypatch.setattr(library_cache, "LIBRARY_ROOT", published.parent)
    assert get_library_net_value("demo") == baseline_value
    assert get_library_trades("demo") == baseline_trades
