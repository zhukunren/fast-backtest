from __future__ import annotations

import json
import re
import runpy
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pandas as pd
import pytest
import yaml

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
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    skills_dir = PLUGIN_ROOT / manifest["skills"]
    names = set()
    for skill_root in sorted(skills_dir.iterdir(), key=lambda p: p.name.casefold()):
        if not skill_root.is_dir():
            continue
        skill_path = skill_root / "SKILL.md"
        contents = skill_path.read_text(encoding="utf-8")
        frontmatter = re.match(r"\A---\n(.+?)\n---(?:\n|$)", contents, re.DOTALL)
        assert frontmatter, skill_path
        metadata = yaml.safe_load(frontmatter.group(1))
        name = metadata["name"]
        assert name == skill_root.name and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name), skill_path
        assert name not in names, skill_path
        names.add(name)
        assert isinstance(metadata["description"], str) and metadata["description"].strip(), skill_path
        interface = yaml.safe_load((skill_root / "agents/openai.yaml").read_text(encoding="utf-8"))["interface"]
        assert interface["display_name"].strip() and interface["short_description"].strip(), skill_root
        for target in re.findall(r"\[[^\]]*\]\(([^)\s]+)\)", contents):
            if not target.startswith(("#", "http://", "https://")):
                path = (skill_root / target.split("#")[0]).resolve()
                assert path.is_relative_to(PLUGIN_ROOT) and path.is_file(), (skill_path, target)

    assert {"jshs-workspace-setup", "strategy-research"} <= names
    onboarding = PLUGIN_ROOT / manifest["extensions"]["com.openai"]["onboardingSkill"]
    assert onboarding.parent.parent == skills_dir and onboarding.parent.name in names


def test_reference_skeleton_explains_the_interface_without_shipping_a_strategy() -> None:
    source = REFERENCE_SKELETON.read_text(encoding="utf-8")

    assert "class Strategy" in source
    assert "compute_feature_batch" in source
    assert "compute_signal_batch" in source
    assert "strategy_library.generated" not in source
    assert "benchmark result" in source


def test_screen_uses_only_complete_prior_bars_for_each_stock() -> None:
    script = PLUGIN_ROOT / "skills/jshs-market-research/scripts/screening.py"
    breakout = runpy.run_path(str(script))["volume_breakouts"]
    rows = []
    for code, highs, closes, volumes in (
        ("000001.SZ", [10, 12, 15, 30], [10, 11, 13, 29], [100, 200, 300, 900]),
        ("000002.SZ", [8, 12, 16, 20], [8, 11, 12, 20], [50, 50, 500, 900]),
        ("000003.SZ", [7, 8, 10, 20], [7, 8, 9, 20], [200, 200, 300, 900]),
    ):
        for date, high, close, volume in zip(("20250102", "20250103", "20250106", "20250107"), highs, closes, volumes):
            rows.append(dict(stock_code=code, trade_date=date, high=high, close=close, volume=volume))
    frame = pd.DataFrame(rows[::-1])
    matches = breakout(frame, "2025-01-06", price_days=2, volume_days=2, volume_multiple=2)
    assert matches["stock_code"].tolist() == ["000001.SZ"]
    assert matches.iloc[0][["prior_high", "prior_mean_volume", "volume_ratio"]].tolist() == [12, 150, 2]
    assert breakout(frame, "2025-01-03", price_days=2, volume_days=2, volume_multiple=2).empty


@pytest.mark.parametrize(
    ("valid", "metrics", "status", "expected_rate"),
    [
        (True, {"actual_segment_trade_count": 3, "actual_segment_win_rate": 2 / 3}, "available", 2 / 3),
        (True, {"actual_segment_trade_count": 3, "actual_segment_win_rate": 0}, "available", 0),
        (True, {"actual_segment_trade_count": 0, "actual_segment_win_rate": 0}, "no_sample", None),
        (True, {}, "unavailable", None),
        (False, {"actual_segment_trade_count": 1, "actual_segment_win_rate": 1}, "invalid_run", None),
    ],
)
def test_win_rate_reports_only_a_valid_run_and_a_matching_denominator(tmp_path, valid, metrics, status, expected_rate):
    script = PLUGIN_ROOT / "skills/jshs-market-research/scripts/win_rate.py"
    read_rate = runpy.run_path(str(script))["read_win_rate"]
    record = {
        "module": "strategy_library.generated.sample",
        "run_id": "test-run",
        "request": {"start_time": "20250102", "end_time": "20250110"},
        "run_valid": valid,
        "metrics": metrics,
    }
    (tmp_path / "summary.json").write_text(json.dumps(record), encoding="utf-8")
    result = read_rate(tmp_path)
    assert (result["status"], result["win_rate"]) == (status, expected_rate)
    assert (result["module"], result["run_id"]) == ("strategy_library.generated.sample", "test-run")
    if status == "available":
        assert result["trade_count"] == 3


def test_win_rate_uses_sibling_artifacts_for_a_valid_summary_with_separate_metrics(tmp_path):
    read_rate = runpy.run_path(str(PLUGIN_ROOT / "skills/jshs-market-research/scripts/win_rate.py"))["read_win_rate"]
    for name, content in (
        ("summary", {"run_valid": True, "run_id": "older-run", "metrics": {}}),
        ("request", {"module": "sample", "start_time": "20250102", "end_time": "20250110"}),
        ("metrics", {"actual_segment_trade_count": 4, "actual_segment_win_rate": 0.25}),
    ):
        (tmp_path / f"{name}.json").write_text(json.dumps(content), encoding="utf-8")
    result = read_rate(tmp_path)
    assert (result["module"], result["start_time"], result["end_time"]) == ("sample", "20250102", "20250110")
    assert (result["trade_count"], result["win_rate"]) == (4, 0.25)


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
