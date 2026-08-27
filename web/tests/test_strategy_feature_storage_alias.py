from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.panel_native import ColumnStore, PanelView, PricePanel


_STRATEGY_PATH = (
    Path(__file__).resolve().parents[1]
    / "strategy_library"
    / "codex_2021_now_breadth_thrust_leaders_3x2"
    / "strategy.py"
)
_SPEC = importlib.util.spec_from_file_location("web_breadth_thrust_strategy", _STRATEGY_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
Strategy = _MODULE.Strategy


def _panel() -> pd.DataFrame:
    periods = 40
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2021-01-04", periods=periods),
            "stock_code": ["300001.SZ"] * periods,
            "open": np.linspace(10.0, 12.0, periods),
            "high": np.linspace(10.5, 12.5, periods),
            "low": np.linspace(9.5, 11.5, periods),
            "close": np.linspace(10.2, 12.2, periods),
            "volume": np.full(periods, 1000.0),
            "amount": np.full(periods, 100000.0),
        }
    )


def test_breadth_thrust_features_register_without_shared_storage() -> None:
    panel = PricePanel.from_frame(_panel())
    store = ColumnStore(panel)
    batch = Strategy().compute_features(PanelView(panel, store))

    store.register_features(batch)

    assert not np.shares_memory(batch.columns["gap_pct"], batch.columns["mf_gap"])
