from __future__ import annotations

import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from types import ModuleType
from xml.etree import ElementTree
from zipfile import ZipFile

import pandas as pd
import pytest
import yaml

from tools.build_codex_plugin import COLLECTOR_FILES, COLLECTOR_TOOL, build, runtime_member, write_zip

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


@pytest.mark.integration
def test_installed_market_research_reads_prices_and_a_real_strategy_run(tmp_path: Path) -> None:
    from app.offline_smoke_service import offline_smoke_environment

    release = tmp_path / "release"
    build(release, {})
    plugin = tmp_path / "plugin"
    kit = tmp_path / "kit"
    for name, destination in (("jshs-strategy-research.zip", plugin), ("jshs-v1-workspace-kit.zip", kit)):
        with ZipFile(release / name) as archive:
            archive.extractall(destination)
    install = runpy.run_path(str(kit / "scripts/setup_workspace.py"))["install_workspace"]
    workspace = install(kit / "runtime", tmp_path)
    scripts = plugin / "skills/jshs-market-research/scripts"

    def run_installed(*args: str | Path) -> str:
        env = {key: value for key, value in os.environ.items() if key.upper() != "PYTHONPATH"}
        completed = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", *args],
            cwd=workspace,
            env={**env, "PYTHONUTF8": "1"},
            capture_output=True,
            encoding="utf-8",
            timeout=150,
        )
        assert completed.returncode == 0, completed.stderr + completed.stdout
        return completed.stdout

    sample = json.loads(run_installed(kit / "scripts/sample_backtest.py", workspace).splitlines()[-1])
    panel = Path(sample["panel"])
    run_dir = workspace / "output/acceptance"
    with offline_smoke_environment(panel.parent, panel_path=panel):
        screen = dedent(
            """\
            import runpy, sys
            from pathlib import Path
            sys.path.insert(0, str(Path.cwd()))
            from backtest.runners.batch_support import resolve_backtest_universe
            from config import get_config
            from data import read_price_panel_from_parquet
            cfg = get_config()
            codes = resolve_backtest_universe(cfg=cfg).stock_code_list
            bars = read_price_panel_from_parquet(codes, start_date="20250102", end_date="20250106", cfg=cfg)
            breakout = runpy.run_path(sys.argv[1])["volume_breakouts"]
            hits = breakout(bars, "20250106", price_days=2, volume_days=2, volume_multiple=1.01)
            print(hits[["stock_code", "prior_high", "prior_mean_volume"]].to_json(orient="records"))
            """
        )
        matches = json.loads(run_installed("-c", screen, scripts / "screening.py").splitlines()[-1])
        assert matches == [{"stock_code": "300001.SZ", "prior_high": 12.513, "prior_mean_volume": 1_006_000}]
        run_installed(
            "tools/codex_strategy.py",
            "backtest",
            "--module",
            "strategy_library.builtin.offline_smoke",
            "--allow-outside-generated",
            "--start-time",
            "20250102",
            "--end-time",
            "20250331",
            "--panel-path",
            panel,
            "--override",
            "run.run_mode=curve",
            "--override",
            "panel.daily_fields=[]",
            "--output-dir",
            run_dir,
            "--worker-timeout",
            "120",
        )
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    rate = json.loads(run_installed(scripts / "win_rate.py", run_dir))
    assert summary["run_valid"] is True
    assert rate["run_id"] == summary["run_id"] and rate["source_sha256"] == summary["source_snapshot"]["sha256"]
    assert (rate["start_time"], rate["end_time"]) == ("20250102", "20250331")
    assert (rate["status"], rate["trade_count"], rate["win_rate"]) == ("available", 1, 1.0)


def test_reference_skeleton_emits_no_signals_or_indicator_preferences() -> None:
    from tests.support.panel_native_fixtures import run_panel_strategy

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
