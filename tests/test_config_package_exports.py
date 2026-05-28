from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
import config.models as config_models


pytestmark = pytest.mark.unit


def test_config_package_reexports_model_symbols() -> None:
    assert tuple(config_models.__all__) == (
        "AIConfig",
        "AppConfig",
        "BacktestConfig",
        "DiagnosticsConfig",
        "FactorsConfig",
        "JoblibConfig",
        "MysqlConfig",
        "PanelConfig",
        "PathConfig",
        "PerformanceConfig",
        "PortfolioConfig",
        "RunConfig",
        "StrategyConfig",
        "TradeConstraintConfig",
        "TransactionCostConfig",
        "TushareConfig",
    )

    for name in config_models.__all__:
        assert getattr(config, name) is getattr(config_models, name)
        assert name in config.__all__


def test_config_package_exports_runtime_entrypoints() -> None:
    for name in ("get_config", "load_config", "apply_config_overrides"):
        assert hasattr(config, name)
        assert name in config.__all__
