from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.strategy_loader import load_strategy
from strategies.spec import get_strategy_spec
from tests_support.panel_native_fixtures import run_panel_strategy


def _build_sample_df(stock_code: str) -> pd.DataFrame:
    idx = pd.date_range("2024-01-02", periods=220, freq="B")
    base = np.linspace(100.0, 145.0, len(idx))
    wave = np.sin(np.linspace(0.0, 14.0 * np.pi, len(idx))) * 4.0
    shock = np.sin(np.linspace(0.0, 6.0 * np.pi, len(idx))) * 2.5
    close = base + wave + shock
    open_ = close + np.cos(np.linspace(0.0, 10.0 * np.pi, len(idx))) * 0.6
    high = np.maximum(open_, close) + 1.2
    low = np.minimum(open_, close) - 1.0
    volume = 1_000_000.0 * (1.0 + 0.8 * (1.0 + np.sin(np.linspace(0.0, 8.0 * np.pi, len(idx)))))
    return pd.DataFrame(
        {
            "trade_date": idx,
            "stock_code": stock_code,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }
    )


def _assert_cluster_column(module_path: str, stock_code: str) -> None:
    strategy = load_strategy(module_path)
    panel = _build_sample_df(stock_code)
    out = run_panel_strategy(
        strategy,
        panel,
        spec=get_strategy_spec(module=strategy),
    ).signal_frame()
    assert "cluster_id" in out.columns
    assert out["cluster_id"].astype(str).str.strip().ne("").all()
    assert out["cluster_id"].nunique(dropna=False) >= 2
    assert not callable(getattr(strategy, "build_single_signals", None))


def test_focus_medium_frontier_clustered_strategy_emits_cluster_id() -> None:
    _assert_cluster_column("strategy_library.custom.focus_medium_frontier_i6_clustered", "300001.SZ")


def test_ai_iterative_momentum_clustered_strategy_emits_cluster_id() -> None:
    _assert_cluster_column("strategy_library.custom.ai_iterative_momentum_clustered", "688001.SH")
