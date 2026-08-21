from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.netvalue import positions
from core.exceptions import ConfigurationError


pytestmark = pytest.mark.unit


def _cost_cfg(*, enabled: bool, buy_commission: bool = True, sell_commission: bool = True):
    return SimpleNamespace(
        transaction_cost=SimpleNamespace(
            enable=enabled,
            commission_rate=0.001,
            min_commission=0.0,
            stamp_duty_rate=0.002,
            slippage_bps=10.0,
            include_buy_commission=buy_commission,
            include_sell_commission=sell_commission,
        ),
        performance=SimpleNamespace(net_value_jit=False),
    )


def test_net_value_runtime_owns_jit_cache_and_warns_once(monkeypatch: pytest.MonkeyPatch) -> None:
    warnings: list[str] = []
    compiled = object()
    monkeypatch.setattr(positions, "log_warn", lambda message: warnings.append(message))
    monkeypatch.setattr(positions, "_compile_close_return_jit", lambda: compiled)
    runtime = positions.create_net_value_runtime()

    assert runtime.get_close_return_jit() is compiled
    assert runtime.get_close_return_jit() is compiled
    runtime.warn_once("first")
    runtime.warn_once("second")
    assert warnings == ["first"]
    runtime.reset_jit_warning()
    runtime.warn_once("third")
    assert warnings == ["first", "third"]
    assert positions._get_close_return_jit(runtime=runtime) is compiled
    assert positions._use_net_value_jit(SimpleNamespace(performance=SimpleNamespace(net_value_jit=1)))
    assert not positions._use_net_value_jit(SimpleNamespace())


def test_stable_net_value_and_trade_frame_preparation_cover_sort_index_and_trailing_gaps() -> None:
    assert positions._stable_net_value(pd.Series([0.1, -0.1])).tolist() == pytest.approx(
        [1.1, 0.99]
    )
    frame = pd.DataFrame(
        {
            "trade_date": ["20240103", "20240102", "20240104"],
            "open": [11.0, 10.0, np.nan],
            "close": [11.5, 10.5, np.nan],
        },
        index=[4, 2, 8],
    )
    prepared = positions._prepare_trade_frame(frame)
    assert prepared["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert isinstance(prepared.index, pd.RangeIndex)

    no_date = pd.DataFrame({"open": [np.nan], "close": [np.nan]}, index=[2])
    assert isinstance(positions._prepare_trade_frame(no_date).index, pd.RangeIndex)
    assert positions._clip_trailing_price_nan_rows(pd.DataFrame()).empty
    no_prices = pd.DataFrame({"value": [1]})
    assert positions._clip_trailing_price_nan_rows(no_prices) is no_prices
    all_bad = pd.DataFrame({"open": [np.nan], "close": [np.nan]})
    assert positions._clip_trailing_price_nan_rows(all_bad) is all_bad
    complete = pd.DataFrame({"open": [1.0], "close": [1.0]})
    assert positions._clip_trailing_price_nan_rows(complete) is complete


def test_entry_exit_and_buy_price_helpers_respect_all_execution_modes() -> None:
    direction = pd.Series(["buy", "sell", "buy", ""])
    entry, exit_, allow = positions._build_entry_exit_from_direction(
        direction,
        buy_timing="signal_close",
        sell_timing="next_open",
        allow_intraday=True,
    )
    assert entry.tolist() == [True, False, True, False]
    assert exit_.tolist() == [False, False, True, False]
    assert allow is False

    entry, exit_, allow = positions._build_entry_exit_from_direction(
        direction,
        buy_timing="next_open",
        sell_timing="signal_close",
        allow_intraday=False,
        shift_t1_sell=True,
    )
    assert entry.tolist() == [False, True, False, True]
    assert exit_.dtype == bool
    assert allow is False
    assert positions._normalize_buy_timing(None) == "next_open"
    assert positions._normalize_buy_timing(SimpleNamespace(buy_timing=" SIGNAL_CLOSE ")) == (
        "signal_close"
    )

    frame = pd.DataFrame({"open": [10.0, 11.0], "close": [10.5, 11.5]})
    assert positions._buy_exec_price_series(
        frame, buy_exec=[True, False], buy_timing="signal_close"
    ).tolist()[:1] == [10.5]
    assert positions._buy_exec_price_series(
        frame, buy_exec=[False, True], buy_timing="next_open"
    ).iloc[1] == 11.0

    object_quotes = pd.DataFrame({"open": ["10.0", "not-a-price"], "close": ["10.5", "11.5"]})
    buy_prices = positions._buy_exec_price_series(
        object_quotes,
        buy_exec=[True, True],
        buy_timing="next_open",
    )
    assert buy_prices.iloc[0] == pytest.approx(10.0)
    assert pd.isna(buy_prices.iloc[1])


def test_position_cost_helpers_cover_disabled_zero_and_enabled_rates() -> None:
    trade_return = pd.Series([np.nan, 0.1])
    buy = pd.Series([True, False])
    sell = pd.Series([False, True])
    disabled = _cost_cfg(enabled=False)
    assert positions._apply_trade_return_cost_approx(
        trade_return, buy_exec=buy, sell_exec=sell, cfg=disabled
    ) is trade_return
    frame = pd.DataFrame(
        {
            "daily_return": [0.1, 0.0],
            "net_value": [1.1, 1.1],
            "trade_return": [np.nan, 0.1],
        }
    )
    assert positions._apply_position_costs(
        frame, buy_exec=buy, sell_exec=sell, cfg=disabled
    ) is frame

    enabled = _cost_cfg(enabled=True, buy_commission=False, sell_commission=False)
    adjusted_trade = positions._apply_trade_return_cost_approx(
        trade_return, buy_exec=buy, sell_exec=sell, cfg=enabled
    )
    assert adjusted_trade.iloc[1] < 0.1
    with pytest.raises(ConfigurationError, match="显式传入 cfg"):
        positions._apply_costs_rate(frame.copy(), buy_exec=buy, sell_exec=sell)
    adjusted = positions._apply_costs_rate(
        frame.copy(), buy_exec=buy, sell_exec=sell, cfg=enabled
    )
    assert adjusted["cost_rate"].tolist() == pytest.approx([0.001, 0.003])
    assert adjusted["net_value"].iloc[-1] < 1.1

    enabled_all = _cost_cfg(enabled=True)
    adjusted_all = positions._apply_position_costs(
        frame.copy(), buy_exec=buy, sell_exec=sell, cfg=enabled_all
    )
    assert adjusted_all["trade_return"].iloc[1] < 0.1


def test_cash_accounting_handles_invalid_capital_empty_and_zero_equity() -> None:
    empty = positions._apply_cash_accounting(
        shares_arr=np.asarray([], dtype=int),
        cash_arr=np.asarray([], dtype=float),
        close_arr=np.asarray([], dtype=float),
        initial_capital="bad",
    )
    assert empty["daily_return"].tolist() == []
    assert empty["net_value"].tolist() == []

    accounting = positions._apply_cash_accounting(
        shares_arr=np.asarray([1, 0, 0]),
        cash_arr=np.asarray([0.0, 0.0, 10.0]),
        close_arr=np.asarray([10.0, 10.0, 10.0]),
        initial_capital=10.0,
    )
    assert accounting["position"].tolist() == [1, 0, 0]
    assert accounting["daily_return"].tolist() == [0.0, -1.0, 0.0]
    assert accounting["utilization_rate"].tolist() == [1.0, 0.0, 0.0]


def test_safe_last_force_exit_and_cost_summaries_classify_edge_cases() -> None:
    assert np.isnan(positions._safe_last_value(pd.Series(dtype=float)))
    assert np.isnan(positions._safe_last_value(None))
    assert np.isnan(positions._safe_last_value(pd.Series(["bad"])))
    assert positions._safe_last_value(pd.Series([1.25])) == pytest.approx(1.25)

    empty = pd.DataFrame()
    assert positions._force_final_exit_next_open(empty) is empty
    no_position = pd.DataFrame({"position": [0], "sell_price": [np.nan], "close": [10.0]})
    assert positions._force_final_exit_next_open(no_position).loc[0, "position"] == 0
    already_sold = pd.DataFrame({"position": [1], "sell_price": [9.5], "close": [10.0]})
    assert positions._force_final_exit_next_open(already_sold).loc[0, "position"] == 1
    open_position = pd.DataFrame({"position": [1], "sell_price": [np.nan], "close": [10.0]})
    forced = positions._force_final_exit_next_open(open_position)
    assert forced.loc[0, "position"] == 0
    assert forced.loc[0, "sell_price"] == 10.0

    summary = positions._build_cost_summary(
        pd.DataFrame({"cost_rate": [0.01, np.nan]}),
        buy_exec=pd.Series([True, False]),
        sell_exec=pd.Series([False, True]),
        pre_net_value=1.0,
        post_net_value=0.9,
    )
    assert summary["buy_cnt"] == summary["sell_cnt"] == 1
    assert summary["cost_drag"] == pytest.approx(0.1)
    assert summary["cost_rate_sum"] == pytest.approx(0.01)
    no_cost = positions._build_cost_summary(
        pd.DataFrame(),
        buy_exec=pd.Series(dtype=bool),
        sell_exec=pd.Series(dtype=bool),
        pre_net_value=np.nan,
        post_net_value=np.nan,
    )
    assert np.isnan(no_cost["cost_drag"])
    assert no_cost["cost_rate_sum"] == 0.0


def test_trade_return_and_exec_flag_inference_cover_price_and_direction_paths() -> None:
    trade_return = positions._build_trade_return(
        pd.Series([10.0, np.nan, np.nan]),
        pd.Series([np.nan, 11.0, 12.0]),
        sell_exec=pd.Series([False, True, True]),
    )
    assert trade_return.iloc[1] == pytest.approx(0.1)
    missing_entry = positions._build_trade_return(
        pd.Series([np.nan]), pd.Series([10.0]), sell_exec=pd.Series([True])
    )
    assert missing_entry.iloc[0] == 0.0
    object_prices = positions._build_trade_return(
        pd.Series(["10.0", None]),
        pd.Series([None, "11.0"]),
        sell_exec=pd.Series([False, True]),
    )
    assert object_prices.iloc[1] == pytest.approx(0.1)

    priced = pd.DataFrame({"buy_price": [10.0, np.nan], "sell_price": [np.nan, 11.0]})
    close_buy, close_sell = positions._infer_exec_flags_close(priced, allow_intraday=False)
    assert close_buy.tolist() == [True, False]
    assert close_sell.tolist() == [False, True]
    next_buy, next_sell = positions._infer_exec_flags_next_open(priced)
    assert next_buy.tolist() == close_buy.tolist()
    assert next_sell.tolist() == close_sell.tolist()

    directional = pd.DataFrame(
        {
            "direction": ["buy", "sell", ""],
            "position": [0, 1, 0],
        }
    )
    close_buy, close_sell = positions._infer_exec_flags_close(
        directional, allow_intraday=True
    )
    assert close_buy.tolist() == [False, True, False]
    assert close_sell.tolist() == [False, True, False]
    close_buy, close_sell = positions._infer_exec_flags_close(
        directional, allow_intraday=False
    )
    assert close_sell.tolist() == [False, False, False]
    next_buy, next_sell = positions._infer_exec_flags_next_open(directional)
    assert next_buy.tolist() == [False, True, False]
    assert next_sell.tolist() == [False, False, True]
