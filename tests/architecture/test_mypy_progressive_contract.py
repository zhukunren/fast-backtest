from __future__ import annotations

import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config/mypy-v1-progressive.ini"


def _read_progressive_config() -> configparser.SectionProxy:
    parser = configparser.ConfigParser()
    assert parser.read(CONFIG_PATH, encoding="utf-8") == [str(CONFIG_PATH)]
    return parser["mypy"]


def test_progressive_mypy_settings_are_enforced() -> None:
    config = _read_progressive_config()
    assert config.getboolean("check_untyped_defs") is True
    assert config.getboolean("disallow_untyped_defs") is False
    assert config.getboolean("ignore_missing_imports") is True
    assert "ignore_errors" not in config
    assert "disable_error_code" not in config


def test_progressive_mypy_manifest_references_existing_sources_without_escape_hatches() -> None:
    config = _read_progressive_config()
    paths = [Path(item.strip()) for item in config["files"].split(",") if item.strip()]
    assert paths, "Progressive Mypy needs an explicit source scope"
    assert Path("src/backtest/costs.py") in paths
    assert Path("src/backtest/constraints.py") in paths
    assert Path("src/backtest/broker/engine_primitives.py") in paths
    assert len({path.as_posix().casefold() for path in paths}) == len(paths)
    for path in paths:
        assert not path.is_absolute() and ".." not in path.parts and path.suffix == ".py", path
        source_path = ROOT / path
        assert source_path.is_file(), path
        assert "type: ignore" not in source_path.read_text(encoding="utf-8"), path
