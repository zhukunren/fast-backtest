from __future__ import annotations

import json
import re
import runpy
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pandas as pd
import pytest

from tools.build_codex_plugin import COLLECTOR_FILES, COLLECTOR_TOOL, runtime_member, write_zip

ROOT = Path(__file__).resolve().parents[2]
PLUGIN_ROOT = ROOT / "plugins" / "jshs-strategy-research"
MANIFEST_PATH = PLUGIN_ROOT / ".codex-plugin" / "plugin.json"
MARKETPLACE_PATH = ROOT / "marketplace.json"
CONVENTIONAL_MARKETPLACE_PATH = ROOT / ".agents" / "plugins" / "marketplace.json"
REFERENCE_SKELETON = PLUGIN_ROOT / "skills" / "strategy-research" / "references" / "panel_strategy_skeleton.py"

FORBIDDEN_PARTS = {".env", ".git", "data", "output", "credentials", "secrets", "mcp"}


def test_manifest_has_a_supported_skills_only_shape() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    assert manifest["name"] == PLUGIN_ROOT.name
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+].*)?", manifest["version"])
    assert manifest["skills"] == "./skills/"
    assert "mcpServers" not in manifest
    assert "apps" not in manifest
    assert "hooks" not in manifest
    assert manifest["interface"]["defaultPrompt"]


def test_manifest_describes_a_desktop_install_with_bundled_assets() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    interface = manifest["interface"]

    assert manifest["requires_local_executor"] is True
    assert 0 < len(interface["shortDescription"]) <= 30
    assert interface["category"] == "Finance"
    assert "github.com/zhukunren/fast-backtest" not in MANIFEST_PATH.read_text(encoding="utf-8")
    setup_skill = manifest["extensions"]["com.openai"]["onboardingSkill"]
    assert setup_skill == "./skills/jshs-workspace-setup/SKILL.md"
    assert (PLUGIN_ROOT / setup_skill).is_file()
    for field in ("composerIcon", "logo"):
        icon = PLUGIN_ROOT / interface[field]
        root = ElementTree.parse(icon).getroot()
        width, height = int(root.attrib["width"]), int(root.attrib["height"])
        assert root.tag == "{http://www.w3.org/2000/svg}svg"
        assert icon.is_relative_to(PLUGIN_ROOT / "assets")
        assert width == height >= 48


def test_marketplace_entry_points_to_the_plugin() -> None:
    marketplace = json.loads(MARKETPLACE_PATH.read_text(encoding="utf-8"))
    conventional = json.loads(CONVENTIONAL_MARKETPLACE_PATH.read_text(encoding="utf-8"))
    assert conventional == marketplace
    assert marketplace["name"] == "jshs-local"
    assert marketplace["plugins"][0]["name"] == PLUGIN_ROOT.name
    assert marketplace["plugins"][0]["source"] == {"source": "local", "path": "./plugins/jshs-strategy-research"}
    assert marketplace["plugins"][0]["policy"] == {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}


def test_desktop_setup_updates_and_audits_tushare_data() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    skill_path = PLUGIN_ROOT / manifest["extensions"]["com.openai"]["onboardingSkill"]
    skill = skill_path.read_text(encoding="utf-8")
    assert "TUSHARE_TOKEN" in skill
    assert "tools/update_panel_online.py" in skill
    assert "--mode auto" in skill
    assert "tools/data_quality_audit.py --target panel-manifest" in skill
    assert "tests/test_offline_smoke.py" not in skill
    assert "synthetic" not in " ".join(manifest["interface"]["defaultPrompt"]).casefold()


def test_skill_bundle_is_self_contained_and_documented() -> None:
    skill_roots = sorted(path for path in (PLUGIN_ROOT / "skills").iterdir() if path.is_dir())
    assert [path.name for path in skill_roots] == ["jshs-workspace-setup", "strategy-research"]

    for skill_root in skill_roots:
        skill_path = skill_root / "SKILL.md"
        agent_path = skill_root / "agents" / "openai.yaml"
        contents = skill_path.read_text(encoding="utf-8")
        assert contents.startswith("---\n")
        assert "name:" in contents.split("---", 2)[1]
        assert "description:" in contents.split("---", 2)[1]
        assert agent_path.is_file()
        assert "$jshs" in contents or "$strategy-research" in contents


def test_reference_skeleton_explains_the_interface_without_shipping_a_strategy() -> None:
    source = REFERENCE_SKELETON.read_text(encoding="utf-8")

    assert "class Strategy" in source
    assert "compute_feature_batch" in source
    assert "compute_signal_batch" in source
    assert "strategy_library.generated" not in source
    assert "benchmark result" in source


def test_reference_skeleton_emits_no_signals_or_indicator_preferences() -> None:
    from tests_support.panel_native_fixtures import run_panel_strategy

    module = ModuleType("bundled_neutral_skeleton")
    exec(compile(REFERENCE_SKELETON.read_text(encoding="utf-8"), str(REFERENCE_SKELETON), "exec"), module.__dict__)
    frame = pd.DataFrame(
        {
            "trade_date": pd.bdate_range("2025-01-02", periods=4),
            "stock_code": "300001.SZ",
            "open": [10.0, 12.0, 9.0, 11.0],
            "high": [11.0, 13.0, 10.0, 12.0],
            "low": [9.0, 11.0, 8.0, 10.0],
            "close": [10.0, 12.0, 9.0, 11.0],
            "volume": 100_000.0,
        }
    )
    run = run_panel_strategy(module.Strategy(), frame)
    assert not run.buy_raw.any()
    assert not run.sell_raw.any()
    assert run.feature_names == ()
    assert (run.signal_frame()["candidate_priority"] == 0.0).all()


def test_bundle_has_no_runtime_or_sensitive_payloads() -> None:
    bundle_paths = sorted(path.relative_to(PLUGIN_ROOT).as_posix() for path in PLUGIN_ROOT.rglob("*") if path.is_file())
    assert bundle_paths
    for relative in bundle_paths:
        parts = set(Path(relative).parts)
        assert not parts.intersection(FORBIDDEN_PARTS), relative
        assert not relative.endswith((".csv", ".parquet", ".sqlite3", ".db"))


def test_public_runtime_projection_omits_paper_and_private_files() -> None:
    assert all(runtime_member(path) for path in ("backtest/context.py", "config/config.ini", "data/market_panel.py"))
    assert not any(
        runtime_member(path)
        for path in (
            "config/config.local.ini",
            "config/users.json",
            "docs/paper_submission/README.md",
            "tools/eswa_experiment_runner.py",
            "tools/paper_q2_study/revise.py",
            "data/panel_cache/stock_daily.parquet",
            *COLLECTOR_FILES,
            COLLECTOR_TOOL,
        )
    )


@pytest.mark.parametrize("path", ["tools/paper_q2_study/revise.py", "market-data/prices.parquet"])
def test_zip_rejects_paper_scripts_and_market_data(tmp_path, path) -> None:
    archive = tmp_path / "release.zip"
    with pytest.raises(ValueError, match="Unexpected release file"):
        write_zip(archive, {path: b"x"})
    assert not archive.exists()


def test_setup_reuses_the_workspace_without_overwriting_user_files(tmp_path) -> None:
    setup = ROOT / "projects/plugin_workspace/scripts/setup_workspace.py"
    install_workspace = runpy.run_path(str(setup))["install_workspace"]
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    release_file = ".jshs-release.json"
    (bundle / release_file).write_text('{"source_commit":"123456789abcdef","plugin_version":"0.2.0"}', encoding="utf-8")
    (bundle / "strategy.py").write_text("# original", encoding="utf-8")
    destination = tmp_path / "installed"
    destination.mkdir()
    workspace = install_workspace(bundle, destination)
    strategy = workspace / "strategy.py"
    strategy.write_text("# user rule", encoding="utf-8")

    assert install_workspace(bundle, destination) == workspace
    assert strategy.read_text(encoding="utf-8") == "# user rule"
    (workspace / release_file).write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="Existing directory"):
        install_workspace(bundle, destination)
    assert strategy.read_text(encoding="utf-8") == "# user rule"
