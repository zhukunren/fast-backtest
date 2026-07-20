from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.strategy_spec import get_strategy_spec, validate_strategy_contract
from strategies import load_strategy
from strategy_library.generated import codex_weekly_2024_win65 as weekly


pytestmark = pytest.mark.unit

MODULE_NAME = "strategy_library.generated.codex_weekly_2024_win65"


def _weekly_fixture() -> pd.DataFrame:
    close = pd.Series([10.0, 9.6, 9.1, 8.6, 8.1, 7.0, 7.8], dtype=float)
    open_ = pd.Series([10.0, 9.9, 9.5, 9.0, 8.5, 8.0, 7.7], dtype=float)
    low = pd.Series([9.8, 9.4, 8.9, 8.4, 7.9, 6.3, 7.6], dtype=float)
    high = pd.concat([open_, close], axis=1).max(axis=1) * 1.02
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-05", periods=len(close), freq="W-FRI"),
            "stock_code": ["000001.SZ"] * len(close),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": [100.0, 100.0, 100.0, 100.0, 100.0, 200.0, 100.0],
            "market_dispersion": [0.07] * len(close),
            "market_tail_down_ratio": [0.03] * len(close),
        }
    )


def test_weekly_strategy_contract_exposes_market_stress_aggregates() -> None:
    strategy = load_strategy(MODULE_NAME)
    spec = get_strategy_spec(module=strategy)

    assert spec.portfolio_num_j == 1
    assert spec.portfolio_num_i == 8
    assert spec.use_market_features is True
    assert [item.to_dict() for item in spec.market_aggregate_specs] == [
        {"source_col": "mf_ret_1", "output_col": "market_dispersion", "agg": "std"},
        {
            "source_col": "mf_tail_down",
            "output_col": "market_tail_down_ratio",
            "agg": "mean",
        },
    ]
    assert validate_strategy_contract(spec, strict=True)["status"] == "pass"
    assert strategy.STRATEGY_SEMANTICS["timeframe"] == "weekly"
    assert strategy.STRATEGY_SEMANTICS["holding_period"] == "fixed_one_week"


def test_weekly_strategy_uses_causal_features_and_sells_one_bar_after_buy() -> None:
    frame = _weekly_fixture()
    buy_cond, sell_cond, out = weekly.build_strategy_signals(frame.copy())

    assert buy_cond.tolist() == [False, False, False, False, False, True, False]
    assert sell_cond.tolist() == [False, False, False, False, False, False, True]
    assert out.loc[5, "score"] == pytest.approx(float(frame.loc[5, "high"]))
    assert out.loc[6, "score"] == pytest.approx(-1e9)

    feature_cols = ["ret_1", "ret_3", "volume_ratio_5", "lower_shadow_pct"]
    base = weekly.feature_engine(frame.copy())
    future = frame.iloc[[-1]].copy()
    future["trade_date"] = future["trade_date"] + pd.Timedelta(days=7)
    future[["open", "high", "low", "close", "volume"]] = [1000.0, 1200.0, 1.0, 1100.0, 1e12]
    extended = weekly.feature_engine(pd.concat([frame, future], ignore_index=True))

    for column in feature_cols:
        np.testing.assert_allclose(
            base[column].to_numpy(dtype=float),
            extended.loc[: len(base) - 1, column].to_numpy(dtype=float),
            rtol=0.0,
            atol=0.0,
            equal_nan=True,
        )
