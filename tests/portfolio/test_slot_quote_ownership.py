from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from backtest.netvalue.cash_lifecycle import simulate_cash_execution
from backtest.netvalue.cash_quotes import build_cash_quote_resolver
from backtest.netvalue.positions import build_position_and_returns_cash_result
from config import apply_config_overrides, get_config
from core.contracts.execution import ExecutionPolicy
from tests.support.panel_native_fixtures import make_quote_store

pytestmark = pytest.mark.integration


@pytest.fixture
def rotation():
    days = pd.bdate_range("2024-01-02", periods=6)
    planned = pd.DataFrame(
        {
            "trade_date": days,
            "stock_code": ["A.SZ"] * 3 + ["B.SZ"] * 3,
            "stock_name": ["A"] * 3 + ["B"] * 3,
            "open": [10.0, 10.0, 10.0, 50.0, 50.0, 60.0],
            "high": [11.0, 11.0, 11.0, 52.0, 53.0, 62.0],
            "low": [9.0, 9.0, 9.0, 48.0, 49.0, 58.0],
            "close": [10.0, 10.0, 10.0, 51.0, 52.0, 61.0],
            "volume": [1000.0, 1000.0, 0.0, 1000.0, 1000.0, 1000.0],
            "pre_close": [10.0, 10.0, 10.0, 49.0, 51.0, 52.0],
            "up_limit": [30.0] * 3 + [70.0] * 3,
            "down_limit": [5.0] * 3 + [30.0] * 3,
            "direction": ["buy", "", "sell", "buy", "", ""],
        }
    )
    held = planned.assign(
        stock_code="A.SZ",
        stock_name="held A",
        open=[10.0, 10.0, 10.0, 12.0, 11.0, 10.0],
        high=13.0,
        low=9.0,
        close=[10.0, 10.0, 10.0, 11.5, 10.5, 10.0],
        pre_close=10.0,
        up_limit=30.0,
        down_limit=5.0,
        volume=[1000.0, 1000.0, 0.0, 18.0, 1000.0, 1000.0],
    )
    quotes = make_quote_store({"A.SZ": held, "B.SZ": planned.iloc[3:]})
    cfg = apply_config_overrides(
        get_config(),
        {
            "portfolio.lot_size": 1,
            "portfolio.allow_partial_fill": True,
            "portfolio.cash_buffer_pct": 0.0,
            "portfolio.max_gross_exposure": 1.0,
            "portfolio.max_single_position_pct": 1.0,
            "transaction_cost.enable": True,
            "transaction_cost.commission_rate": 0.0,
            "transaction_cost.min_commission": 1.0,
            "transaction_cost.slippage_bps": 0.0,
            "transaction_cost.stamp_duty_rate": 0.0,
            "transaction_cost.include_buy_commission": True,
            "transaction_cost.include_sell_commission": True,
            "trade_constraints.enable_volume_limit": True,
            "trade_constraints.max_participation_rate": 0.5,
            "trade_constraints.enable_no_trade_day": False,
            "trade_constraints.enable_limit": False,
        },
    )
    return planned, quotes, cfg


@pytest.mark.parametrize("allow_intraday", [False, True])
def test_cash_slot_only_sells_new_shares_intraday_when_enabled(rotation, allow_intraday):
    planned, _, cfg = rotation
    frame = planned.iloc[[0, 0, 1]]
    result = simulate_cash_execution(
        open_arr=frame["open"].to_numpy(),
        high_arr=frame["high"].to_numpy(),
        low_arr=frame["low"].to_numpy(),
        close_arr=frame["close"].to_numpy(),
        vol_arr=frame["volume"].to_numpy(),
        trade_date_arr=frame.trade_date.dt.strftime("%Y-%m-%d").to_numpy(),
        stock_code_arr=frame["stock_code"].to_numpy(),
        stock_name_arr=None,
        entry=np.array([True, False, False]),
        exit_=np.array([True, True, False]),
        initial_capital=100.0,
        allow_intraday=allow_intraday,
        buy_timing="next_open",
        sell_timing="signal_close",
        lot_size=1,
        cash_buffer_pct=0.0,
        allow_partial_fill=True,
        cons=cfg.trade_constraints,
        cfg=cfg,
        tc=cfg.transaction_cost,
        cost_enabled=False,
    )
    dates = frame.trade_date.dt.strftime("%Y-%m-%d").tolist()
    assert [(fill["side"], fill["trade_date"]) for fill in result["fill_events"]] == [
        ("buy", dates[0]),
        ("sell", dates[0] if allow_intraday else dates[-1]),
    ]


def test_displaced_sell_and_both_fee_runs_accept_a_read_only_plan(rotation):
    planned, store, cfg = rotation

    def column(name):
        return planned[name].to_numpy(copy=True)

    inputs = dict(
        open_arr=column("open"),
        high_arr=column("high"),
        low_arr=column("low"),
        close_arr=column("close"),
        vol_arr=column("volume"),
        pre_close_arr=column("pre_close"),
        up_limit_arr=column("up_limit"),
        down_limit_arr=column("down_limit"),
        stock_code_arr=column("stock_code"),
        stock_name_arr=column("stock_name").astype("U1"),
        trade_date_arr=planned.trade_date.dt.strftime("%Y-%m-%d").to_numpy(),
        entry=np.array([False, True, False, False, True, False]),
        exit_=np.array([False, False, True, False, False, False]),
        initial_capital=100.0,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=False,
        lot_size=1,
        cash_buffer_pct=0.0,
        allow_partial_fill=True,
        cons=cfg.trade_constraints,
        cfg=cfg,
        tc=cfg.transaction_cost,
        quote_resolver=build_cash_quote_resolver(store),
    )
    for array in inputs.values():
        if isinstance(array, np.ndarray):
            array.setflags(write=False)
    no_fee = simulate_cash_execution(**inputs, cost_enabled=False)
    with_fee = simulate_cash_execution(**inputs, cost_enabled=True)
    assert no_fee["quote_columns"]["stock_code"].tolist()[3:5] == ["A.SZ", "B.SZ"]
    assert no_fee["quote_columns"]["stock_name"].tolist()[3:5] == ["held A", "B"]
    assert [no_fee["quote_columns"][name][3] for name in ("open", "high", "low", "close", "volume")] == [
        12,
        13,
        9,
        11.5,
        18,
    ]
    assert (no_fee["prev_close_arr"][3], no_fee["up_limit_arr"][3], no_fee["down_limit_arr"][3]) == (10, 30, 5)
    assert no_fee["suppressed_signal_indices"] == [3]
    assert with_fee["suppressed_signal_indices"] == []
    assert with_fee["quote_columns"]["stock_code"][3] == "B.SZ"
    sells = [
        (f["stock_code"], f["stock_name"], f["price"], f["qty"]) for f in no_fee["fill_events"] if f["side"] == "sell"
    ]
    assert sells == [("A.SZ", "held A", 12, 9), ("A.SZ", "held A", 11, 1)]
    assert with_fee["fill_events"][-1]["stock_code"] == "B.SZ"
    assert no_fee["mark_price"][3] == 11.5


def test_pre_cost_comparison_follows_its_own_slot_holdings(rotation):
    planned, quotes, cfg = rotation
    original = planned.copy(deep=True)
    policy = ExecutionPolicy("next_open", "signal_close", False, False)

    def run(config):
        return build_position_and_returns_cash_result(
            planned, initial_capital=100.0, execution_policy=policy, cfg=config, quote_store=quotes
        )

    actual = run(cfg)
    control = run(replace(cfg, transaction_cost=replace(cfg.transaction_cost, enable=False)))
    assert actual.frame.stock_code.iloc[3] == "B.SZ"
    assert control.frame.stock_code.iloc[3] == "A.SZ"
    assert actual.cost_summary["net_value_pre_cost"] == pytest.approx(control.frame.net_value.iloc[-1])
    pd.testing.assert_frame_equal(planned, original)
