import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.positions import (
    _apply_position_costs,
    _attach_cost_summary,
    _infer_exec_flags_from_trade_prices,
    add_position_and_returns,
    add_position_and_returns_cash,
)
from core.constants import DIRECTION_BUY, DIRECTION_SELL


pytestmark = pytest.mark.unit


def _make_df():
    return pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03", "2024-01-04"],
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "close": [10.0, 12.0, 11.0],
            "high": [10.5, 12.5, 12.2],
            "low": [9.8, 10.8, 10.9],
            "direction": [DIRECTION_BUY, DIRECTION_SELL, ""],
            "volume": [1000, 1000, 1000],
        }
    )


def _fake_cfg():
    portfolio = SimpleNamespace(
        lot_size=1,
        cash_buffer_pct=0.0,
        allow_partial_fill=True,
        initial_capital=1000.0,
        engine="slot",
        max_gross_exposure=1.0,
        max_single_position_pct=1.0,
    )
    trade_constraints = SimpleNamespace(
        enable_no_trade_day=False,
        enable_limit=False,
        enable_volume_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        max_participation_rate=1.0,
    )
    transaction_cost = SimpleNamespace(
        enable=False,
        commission_rate=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    performance = SimpleNamespace(net_value_jit=False)
    run = SimpleNamespace(exec_sell_timing="next_open", exec_allow_intraday=False, exec_shift_t1=False)
    return SimpleNamespace(
        portfolio=portfolio,
        trade_constraints=trade_constraints,
        transaction_cost=transaction_cost,
        performance=performance,
        run=run,
    )


def _cost_cfg():
    cfg = _fake_cfg()
    cfg.transaction_cost = SimpleNamespace(
        enable=True,
        commission_rate=0.01,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    return cfg


def test_apply_position_costs_short_circuits_when_disabled():
    df = pd.DataFrame(
        {
            "daily_return": [0.1],
            "net_value": [1.1],
            "trade_return": [0.2],
        }
    )
    buy_exec = pd.Series([True], dtype=bool)
    sell_exec = pd.Series([False], dtype=bool)

    out = _apply_position_costs(
        df,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        cfg=_fake_cfg(),
    )

    assert out is df
    assert "cost_rate" not in out.columns
    assert out["trade_return"].tolist() == [0.2]


def test_apply_position_costs_updates_daily_return_net_value_and_trade_return():
    df = pd.DataFrame(
        {
            "daily_return": [0.10, 0.05],
            "net_value": [1.10, 1.155],
            "trade_return": [np.nan, 0.20],
        }
    )
    buy_exec = pd.Series([True, False], dtype=bool)
    sell_exec = pd.Series([False, True], dtype=bool)

    out = _apply_position_costs(
        df.copy(),
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        cfg=_cost_cfg(),
    )

    assert np.allclose(out["cost_rate"].to_numpy(dtype="float64"), np.array([0.01, 0.01]))
    assert np.allclose(
        out["daily_return"].to_numpy(dtype="float64"),
        np.array([0.089, 0.0395], dtype="float64"),
        rtol=1e-12,
        atol=1e-12,
    )
    assert np.allclose(
        out["net_value"].to_numpy(dtype="float64"),
        np.array([1.089, 1.1320155], dtype="float64"),
        rtol=1e-12,
        atol=1e-12,
    )
    assert np.isnan(out["trade_return"].iloc[0])
    assert np.isclose(out["trade_return"].iloc[1], 0.17612, rtol=1e-12, atol=1e-12)


def test_attach_cost_summary_records_counts_and_cost_drag():
    df = pd.DataFrame(
        {
            "net_value": [1.00, 0.96],
            "cost_rate": [0.01, 0.03],
        }
    )
    buy_exec = pd.Series([True, False], dtype=bool)
    sell_exec = pd.Series([False, True], dtype=bool)

    out = _attach_cost_summary(
        df,
        buy_exec=buy_exec,
        sell_exec=sell_exec,
        pre_net_value=1.00,
    )

    assert out is df
    summary = out.attrs["cost_summary"]
    assert summary["buy_cnt"] == 1
    assert summary["sell_cnt"] == 1
    assert np.isclose(summary["net_value_pre_cost"], 1.00, rtol=1e-12, atol=1e-12)
    assert np.isclose(summary["net_value_post_cost"], 0.96, rtol=1e-12, atol=1e-12)
    assert np.isclose(summary["cost_drag"], 0.04, rtol=1e-12, atol=1e-12)
    assert np.isclose(summary["cost_rate_sum"], 0.04, rtol=1e-12, atol=1e-12)


def test_infer_exec_flags_from_trade_prices_returns_boolean_masks():
    df = pd.DataFrame(
        {
            "buy_price": [np.nan, 10.0, np.nan],
            "sell_price": [np.nan, np.nan, 11.0],
        }
    )

    inferred = _infer_exec_flags_from_trade_prices(df)

    assert inferred is not None
    buy_exec, sell_exec = inferred
    assert buy_exec.tolist() == [False, True, False]
    assert sell_exec.tolist() == [False, False, True]


def test_infer_exec_flags_from_trade_prices_returns_none_without_price_columns():
    inferred = _infer_exec_flags_from_trade_prices(pd.DataFrame({"close": [10.0]}))
    assert inferred is None


def main():
    df = _make_df()
    out = add_position_and_returns(df, apply_costs=False)
    if "trade_return" not in out.columns:
        raise AssertionError("trade_return missing for next_open")
    if not np.isclose(out["trade_return"].iloc[2], 12.0 / 11.0 - 1.0):
        raise AssertionError(f"unexpected trade_return: {out['trade_return'].tolist()}")

    cfg = _fake_cfg()
    policy = SimpleNamespace(sell_timing="next_open", allow_intraday=False)
    out_cash = add_position_and_returns_cash(
        df,
        initial_capital=1000.0,
        execution_policy=policy,
        cfg=cfg,
    )
    if "trade_return" not in out_cash.columns:
        raise AssertionError("trade_return missing for cash")
    if not np.isclose(out_cash["trade_return"].iloc[2], 12.0 / 11.0 - 1.0):
        raise AssertionError(f"unexpected cash trade_return: {out_cash['trade_return'].tolist()}")

    print("[OK] trade_return consistency")


def test_trade_return_consistency():
    main()


if __name__ == "__main__":
    main()
