from __future__ import annotations

import configparser
import json
from pathlib import Path

import pytest

from core.research_identity import sha256_file
from tests.support.env import try_test_symlink
from tests.support.web_strategy_inventory import (
    all_active_v1_strategy_modules,
    assert_web_strategy_inventory,
    discover_web_strategy_cases,
    legacy_web_strategy_pairs,
)
from web.strategies.execution_trust import _deployment_entries

pytestmark = pytest.mark.unit


def test_bundled_deployment_manifest_matches_active_source_bytes(monkeypatch) -> None:
    monkeypatch.delenv("WEB_STRATEGY_DEPLOYMENT_MANIFEST", raising=False)
    stale = [
        str(path) for path, expected in _deployment_entries() if not path.is_file() or sha256_file(path) != expected
    ]
    assert stale == []


def _write_owner(root: Path, name: str, *, engine: str = "slot_broker") -> Path:
    directory = root / "strategy_library" / "published" / name
    directory.mkdir(parents=True)
    (directory / "config.ini").write_text(
        f"[strategy]\nmodule = strategy.py\n[portfolio]\nengine = {engine}\n", encoding="utf-8"
    )
    (directory / "strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    return directory


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    _write_owner(tmp_path, "legacy_signal")
    baseline = {
        "rows": [
            {
                "name": "legacy_signal",
                "web": {"path": "web/strategy_library/legacy_signal/strategy.py"},
                "canonical": {"path": "strategy_library/generated/legacy_signal.py"},
            }
        ]
    }
    config_root = tmp_path / "config"
    config_root.mkdir()
    (config_root / "web_strategy_drift_baseline.json").write_text(json.dumps(baseline), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("engine", ["slot_broker", "fixed_rebalance", "target_weight"])
def test_new_native_owner_is_discovered_without_a_legacy_source(project_root: Path, engine: str) -> None:
    frozen_pairs = legacy_web_strategy_pairs(project_root)
    _write_owner(project_root, "codex_new_owner", engine=engine)

    signal_cases = discover_web_strategy_cases(project_root)
    all_cases = discover_web_strategy_cases(project_root, include_target_weight=True)

    assert_web_strategy_inventory(signal_cases, root=project_root)
    assert_web_strategy_inventory(all_cases, root=project_root)
    assert {case.name for case in all_cases} == {"legacy_signal", "codex_new_owner"}
    assert ("codex_new_owner" in {case.name for case in signal_cases}) == (engine != "target_weight")
    assert legacy_web_strategy_pairs(project_root) == frozen_pairs
    assert "strategy_library.published.codex_new_owner.strategy" in all_active_v1_strategy_modules(project_root)
    assert not (project_root / "web/strategy_library").exists()


def test_inventory_discovery_has_stable_owner_order(project_root: Path) -> None:
    _write_owner(project_root, "zeta")
    _write_owner(project_root, "Alpha")

    assert [case.name for case in discover_web_strategy_cases(project_root)] == ["Alpha", "legacy_signal", "zeta"]


@pytest.mark.parametrize("module", ["", "../shared/strategy.py", "strategy_library.generated.other"])
def test_inventory_rejects_missing_or_external_module_instead_of_omitting_owner(
    project_root: Path, module: str
) -> None:
    (project_root / "strategy_library" / "published" / "legacy_signal" / "config.ini").write_text(
        f"[strategy]\nmodule = {module}\n", encoding="utf-8"
    )

    with pytest.raises(ValueError, match="strategy.module must resolve to an owned Python source"):
        discover_web_strategy_cases(project_root)


def test_inventory_rejects_missing_source_instead_of_omitting_owner(project_root: Path) -> None:
    (project_root / "strategy_library" / "published" / "legacy_signal" / "strategy.py").unlink()

    with pytest.raises(ValueError, match="strategy.module must resolve"):
        discover_web_strategy_cases(project_root)


def test_inventory_rejects_symlink_to_another_owner(project_root: Path) -> None:
    other = _write_owner(project_root, "other")
    source = project_root / "strategy_library" / "published" / "legacy_signal" / "strategy.py"
    source.unlink()
    if not try_test_symlink(source, other / "strategy.py"):
        pytest.skip("creating a symbolic link requires host permission")

    with pytest.raises(ValueError, match="strategy.module must resolve"):
        discover_web_strategy_cases(project_root)


def test_inventory_rejects_missing_strategy_class_instead_of_omitting_owner(project_root: Path) -> None:
    (project_root / "strategy_library" / "published" / "legacy_signal" / "strategy.py").write_text(
        "STRATEGY_META = {}\n", encoding="utf-8"
    )

    with pytest.raises(ValueError, match="missing Strategy class"):
        discover_web_strategy_cases(project_root)


def test_inventory_rejects_malformed_config_instead_of_omitting_owner(project_root: Path) -> None:
    (project_root / "strategy_library" / "published" / "legacy_signal" / "config.ini").write_text(
        "[strategy\nmodule = strategy.py\n", encoding="utf-8"
    )

    with pytest.raises(configparser.Error):
        discover_web_strategy_cases(project_root)


def test_inventory_still_requires_every_frozen_owner_after_additions(project_root: Path) -> None:
    _write_owner(project_root, "new_owner")
    (project_root / "strategy_library" / "published" / "legacy_signal" / "config.ini").unlink()

    with pytest.raises(AssertionError, match="historical Web owners missing.*legacy_signal"):
        assert_web_strategy_inventory(
            discover_web_strategy_cases(project_root), root=project_root, require_frozen_owners=True
        )


def test_inventory_rejects_case_colliding_owner_names(project_root: Path) -> None:
    from dataclasses import replace

    cases = discover_web_strategy_cases(project_root)
    # Exercise the inventory invariant even on filesystems that cannot create
    # two directories whose names differ only by case.
    alias = replace(cases[0], name="Legacy_Signal", module="strategy_library.published.Legacy_Signal.strategy")
    with pytest.raises(AssertionError, match="duplicate Web strategy owners"):
        assert_web_strategy_inventory((*cases, alias), root=project_root)


def test_inventory_rejects_an_empty_library(project_root: Path) -> None:
    with pytest.raises(AssertionError, match="no configured Web strategies"):
        assert_web_strategy_inventory((), root=project_root)


def test_inventory_also_discovers_new_generated_strategies(project_root: Path) -> None:
    generated_root = project_root / "strategy_library" / "generated"
    generated_root.mkdir(parents=True)
    (generated_root / "new_strategy.py").write_text("class Strategy:\n    pass\n", encoding="utf-8")
    (generated_root / "helper.py").write_text("def helper():\n    pass\n", encoding="utf-8")

    assert all_active_v1_strategy_modules(project_root) == (
        "strategy_library.generated.new_strategy",
        "strategy_library.published.legacy_signal.strategy",
    )


def test_web_session_drafts_enter_active_inventory_only_when_installed(project_root: Path) -> None:
    session_id = "a" * 32
    generated_root = project_root / "strategy_library" / "generated"
    generated_root.mkdir(parents=True)
    draft = generated_root / f"web_{session_id}.py"
    draft.write_text("class Strategy:\n    raise RuntimeError('unfinished attempt')\n", encoding="utf-8")

    assert all_active_v1_strategy_modules(project_root) == ("strategy_library.published.legacy_signal.strategy",)

    installed = _write_owner(project_root, f"codex_{session_id}")
    modules = all_active_v1_strategy_modules(project_root)

    assert modules == (
        f"strategy_library.published.codex_{session_id}.strategy",
        "strategy_library.published.legacy_signal.strategy",
    )
    (installed / "strategy.py").unlink()
    with pytest.raises(ValueError, match="strategy.module must resolve"):
        all_active_v1_strategy_modules(project_root)
