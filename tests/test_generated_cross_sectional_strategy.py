from __future__ import annotations

import pandas as pd

from strategies.api import load_strategy
from strategies.spec import get_strategy_spec
from tests_support.panel_native_fixtures import run_panel_strategy

MODULE_NAME = "strategy_library.generated.codex_2024_2026_qualified_reclaim_chase"


def _sample_price_frame(stock_code: str = "000001.SZ", periods: int = 150) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=periods)
    close = [10.0 + idx * 0.05 for idx in range(periods)]
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": [stock_code] * periods,
            "open": close,
            "high": [value * 1.02 for value in close],
            "low": [value * 0.98 for value in close],
            "close": close,
            "volume": [1_000_000.0] * periods,
        }
    )


def test_qualified_reclaim_chase_strategy_contract() -> None:
    strategy = load_strategy(MODULE_NAME)
    df = _sample_price_frame()

    spec = get_strategy_spec(module=strategy)
    run = run_panel_strategy(strategy, df, spec=spec)
    feature_df = run.feature_frame()
    out = run.signal_frame()

    assert strategy.STRATEGY_META["sort_spec"] == ["-score"]
    assert strategy.STRATEGY_META["portfolio_num_j"] >= 1
    assert strategy.STRATEGY_META["portfolio_num_i"] >= 1
    assert "ret_60" in feature_df.columns
    assert "vol_ratio20" in feature_df.columns
    assert "score" in out.columns
    assert "buy_signal_raw" in out.columns
    assert "sell_signal_raw" in out.columns
    assert "direction" in out.columns
    assert not hasattr(strategy, "trade_function")


def test_qualified_reclaim_chase_strategy_spec_contract() -> None:
    strategy = load_strategy(MODULE_NAME)
    spec = get_strategy_spec(module=strategy)

    assert spec.sort_spec == (("score", False),)
    assert spec.use_index_timing is True
    assert spec.use_board_timing is False
    assert spec.use_market_features is False
    assert spec.market_rank_specs == ()
