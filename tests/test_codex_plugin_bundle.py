from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = ROOT / "plugins" / "jshs-strategy-research"
MANIFEST_PATH = PLUGIN_ROOT / ".codex-plugin" / "plugin.json"
MARKETPLACE_PATH = ROOT / "marketplace.json"
CONVENTIONAL_MARKETPLACE_PATH = ROOT / ".agents" / "plugins" / "marketplace.json"
REFERENCE_SKELETON = PLUGIN_ROOT / "skills" / "strategy-research" / "references" / "panel_strategy_skeleton.py"

FORBIDDEN_PARTS = {
    ".env",
    ".git",
    "data",
    "output",
    "credentials",
    "secrets",
    "mcp",
}


def test_manifest_has_a_supported_skills_only_shape() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    assert manifest["name"] == PLUGIN_ROOT.name
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+].*)?", manifest["version"])
    assert manifest["skills"] == "./skills/"
    assert "mcpServers" not in manifest
    assert "apps" not in manifest
    assert "hooks" not in manifest
    assert manifest["interface"]["defaultPrompt"]


def test_marketplace_entry_points_to_the_plugin() -> None:
    marketplace = json.loads(MARKETPLACE_PATH.read_text(encoding="utf-8"))
    conventional = json.loads(CONVENTIONAL_MARKETPLACE_PATH.read_text(encoding="utf-8"))
    assert conventional == marketplace
    assert marketplace["name"] == "jshs-local"
    assert marketplace["plugins"][0]["name"] == PLUGIN_ROOT.name
    assert marketplace["plugins"][0]["source"] == {
        "source": "local",
        "path": "./plugins/jshs-strategy-research",
    }
    assert marketplace["plugins"][0]["policy"] == {
        "installation": "AVAILABLE",
        "authentication": "ON_INSTALL",
    }


def test_skill_bundle_is_self_contained_and_documented() -> None:
    skill_roots = sorted(
        path for path in (PLUGIN_ROOT / "skills").iterdir() if path.is_dir()
    )
    assert [path.name for path in skill_roots] == [
        "jshs-workspace-setup",
        "strategy-research",
    ]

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


def test_bundle_has_no_runtime_or_sensitive_payloads() -> None:
    bundle_paths = sorted(
        path.relative_to(PLUGIN_ROOT).as_posix()
        for path in PLUGIN_ROOT.rglob("*")
        if path.is_file()
    )
    assert bundle_paths
    for relative in bundle_paths:
        parts = set(Path(relative).parts)
        assert not parts.intersection(FORBIDDEN_PARTS), relative
        assert not relative.endswith((".csv", ".parquet", ".sqlite3", ".db"))
