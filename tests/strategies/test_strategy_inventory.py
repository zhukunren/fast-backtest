"""Catalog churn must not turn a source trust allowlist into a fixed test roster."""

from __future__ import annotations

import configparser
import json
from pathlib import Path

from tests.support.strategy_inventory import active_web_strategy_names


def test_repository_cli_configs_do_not_reference_removed_strategies() -> None:
    root = Path(__file__).resolve().parents[2]
    for name in ("config/config.ini", "config/config.example.ini"):
        parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
        parser.read(root / name, encoding="utf-8")
        module = parser.get("strategy", "module")
        path = Path(module) if module.endswith(".py") else Path(*module.split(".")).with_suffix(".py")
        assert (root / path).is_file(), f"{name}: configured strategy source missing: {module}"


def test_catalog_discovery_handles_empty_add_remove_and_stale_trust(tmp_path: Path) -> None:
    assert active_web_strategy_names(tmp_path) == set()
    config = tmp_path / "config/strategy-deployment.json"
    config.parent.mkdir()
    config.write_text(
        json.dumps(
            {
                "version": 1,
                "trusted_sources": [{"path": "strategy_library/published/retired/strategy.py", "sha256": "a" * 64}],
            }
        ),
        encoding="utf-8",
    )
    assert active_web_strategy_names(tmp_path) == set()
    directory = tmp_path / "strategy_library/published/new_owner"
    directory.mkdir(parents=True)
    declaration = directory / "config.ini"
    declaration.write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    # A missing source must stay visible to the catalog's source validation.
    assert active_web_strategy_names(tmp_path) == {"new_owner"}
    (directory / "strategy.py").write_text("class Strategy: pass\n", encoding="utf-8")
    assert active_web_strategy_names(tmp_path) == {"new_owner"}
    declaration.unlink()
    assert active_web_strategy_names(tmp_path) == set()
