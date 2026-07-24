from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from tests_support import temporary_env

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.metrics.engine_metrics import backtest_results, build_trades_from_signals
from backtest.allocation.allocator import build_trade_segments
from backtest.broker.runner import run_broker_portfolio
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.positions import add_position_and_returns_cash
from backtest.signal.precheck import precheck_tradable
from backtest.trade_state_machine import apply_trade_state_machine, create_trade_state_runtime
from core.execution_policy import ExecutionPolicy
from config import get_config
from trading.market_rules import limit_price


def _price_df() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    return pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [11.0, 12.0, 13.0, 14.0],
            "low": [9.5, 10.5, 11.5, 12.5],
            "close": [10.5, 11.5, 12.5, 13.5],
            "volume": [1000.0, 1200.0, 1100.0, 1300.0],
        }
    )


def test_metrics_return_numeric() -> None:
    df = _price_df()
    df["direction"] = ["buy", "sell", "", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    metrics, _, _ = backtest_results(df, execution_policy=policy)
    assert not isinstance(metrics["累计收益率"], str), "metrics should keep numeric values"
    assert not isinstance(metrics["最大回撤"], str), "metrics should keep numeric values"


def test_signal_close_sell_defers_when_entry_day_intraday_is_disallowed() -> None:
    df = _price_df().iloc[:3].copy()
    df["direction"] = ["buy", "sell", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    out = add_position_and_returns_cash(
        df,
        initial_capital=100000.0,
        allow_intraday=False,
        execution_policy=policy,
        cfg=get_config(),
    )
    assert out["shares"].iloc[1] > 0, "entry-day sell should be deferred when intraday exits are disabled"
    assert out["shares"].iloc[2] == 0, "deferred signal_close sell should close on the next bar"
    assert pd.notna(out["buy_price"].iloc[1]), "buy should still execute on the next-open row"
    assert pd.notna(out["sell_price"].iloc[2]), "deferred signal_close should exit on the shifted close"
    assert float(out["trade_return"].iloc[2]) > 0.0, "deferred roundtrip should emit realized trade_return"


def test_position_helpers_do_not_mutate_input_frame() -> None:
    df = _price_df().iloc[:3].copy()
    df["direction"] = ["buy", "sell", ""]
    original_columns = list(df.columns)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    out = add_position_and_returns_cash(
        df,
        initial_capital=100000.0,
        allow_intraday=False,
        execution_policy=policy,
        cfg=get_config(),
    )

    assert out is not df
    assert list(df.columns) == original_columns
    assert "net_value" not in df.columns


def test_signal_close_entry_day_conflict_uses_same_exit_date_across_engines() -> None:
    common_env = {
        "FAST_PIPELINE": "1",
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_LOT_SIZE": "1",
        "PORTFOLIO_INITIAL_CAPITAL": "1000",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
        "TC_ENABLE": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "TC_REQUIRE_NEXT_BAR": "1",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "0",
        "EXEC_ALLOW_INTRADAY": "0",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
    }
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    signal_df = pd.DataFrame(
        {"trade_date": [dates[0]], "stock_code": ["AAA.SZ"], "direction": ["buy"], "score": [1.0]}
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 11.0, 12.0],
                "high": [10.0, 12.0, 14.0],
                "low": [10.0, 11.0, 12.0],
                "close": [10.0, 12.0, 14.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "sell", ""],
            }
        )
    }
    spec = SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)
    risk_cfg = SimpleNamespace(enabled=False)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )

    exit_dates = {}
    for engine in ("legacy", "slot"):
        with temporary_env({**common_env, "PORTFOLIO_ENGINE": engine}):
            cfg = get_config()
            allocation = build_trade_segments(
                price_frames=price_frames,
                signal_df=signal_df,
                trade_days=dates,
                trade_func=lambda df: df,
                execution_policy=policy,
                cfg=cfg,
                spec=spec,
            )
            merged = merge_net_value_result_from_trading_dfs(
                allocation.trading_dfs,
                accounting_mode="cash" if engine in {"slot", "slot_broker"} else "close",
                collect_ledger_artifacts=engine == "slot_broker",
                trade_days=dates,
                execution_policy=policy,
                cfg=cfg,
                spec=spec,
                risk_cfg=risk_cfg,
            )
            exit_dates[engine] = pd.Timestamp(merged.trade_segments_df.loc[0, "卖出日"]).normalize()

    with temporary_env({**common_env, "PORTFOLIO_ENGINE": "broker"}):
        cfg = get_config()
        broker_result = run_broker_portfolio(
            signal_df,
            dates,
            price_frames=price_frames,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
        )
        sell_dates = broker_result.fills_df.loc[broker_result.fills_df["side"] == "sell", "trade_date"]
        exit_dates["broker"] = pd.Timestamp(sell_dates.iloc[0]).normalize()

    assert exit_dates == {"legacy": dates[2], "slot": dates[2], "broker": dates[2]}


def test_forced_final_exit_reason_for_next_open() -> None:
    df = _price_df().iloc[:3].copy()
    df["direction"] = ["buy", "", ""]
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    trades = build_trades_from_signals(df, execution_policy=policy)
    assert not trades.empty, "expected a trade"
    assert trades["卖出原因"].iloc[0] == "forced_final_exit", "final exit should be marked as forced"


def test_shift_fail_does_not_fallback_to_same_day_sell() -> None:
    buy_raw = np.array([True, False], dtype=bool)
    sell_raw = np.array([False, True], dtype=bool)
    runtime = create_trade_state_runtime()
    buy_trade, sell_trade = apply_trade_state_machine(
        buy_raw,
        sell_raw,
        print_on_shift=False,
        shift_t1_sell=True,
        aggregate_t1_stats=True,
        runtime=runtime,
    )
    assert buy_trade[0], "buy should still execute"
    assert not bool(sell_trade.any()), "T+1 shift fail must not fallback to same-day sell"
    assert runtime.get_t1_stats(clear=False)["shift_fail"] == 1


def test_broker_window_end_mark_to_market_does_not_emit_forced_sell() -> None:
    env = {
        "FAST_PIPELINE": "1",
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_ENGINE": "broker",
        "PORTFOLIO_FORCE_CLOSE_MODE": "mark_to_market",
        "PORTFOLIO_LOT_SIZE": "1",
        "PORTFOLIO_INITIAL_CAPITAL": "1000",
        "PORTFOLIO_MAX_POSITIONS": "1",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
        "PORTFOLIO_CASH_BUFFER_PCT": "0",
        "TC_ENABLE": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "1",
        "EXEC_ALLOW_INTRADAY": "0",
    }
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    signal_df = pd.DataFrame(
        {"trade_date": [dates[0]], "stock_code": ["AAA.SZ"], "direction": ["buy"], "score": [1.0]}
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.0, 12.0],
                "high": [10.0, 10.0, 12.0],
                "low": [10.0, 10.0, 12.0],
                "close": [10.0, 10.0, 12.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        )
    }
    spec = SimpleNamespace(top_n=1, sort_spec=[("score", False)], portfolio_num_j=1, portfolio_num_i=1)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=True,
        allow_intraday=False,
    )

    with temporary_env(env):
        result = run_broker_portfolio(
            signal_df,
            dates,
            price_frames=price_frames,
            cfg=get_config(),
            spec=spec,
            execution_policy=policy,
            risk_cfg=SimpleNamespace(enabled=False),
        )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    assert fills["side"].astype(str).tolist() == ["buy"]
    assert float(result.merged_df["net_value"].iloc[-1]) == 1.2
    assert float(result.merged_df["position_value"].iloc[-1]) == 1200.0


def test_signal_close_failed_sell_retries_on_next_open() -> None:
    with temporary_env({"TC_ENABLE": "0"}):
        dates = pd.date_range("2024-01-01", periods=5, freq="D")
        df = pd.DataFrame(
            {
                "trade_date": dates,
                "open": [10.0, 11.0, 12.0, 20.0, 21.0],
                "high": [10.5, 11.8, 12.0, 30.0, 21.5],
                "low": [9.8, 10.8, 12.0, 19.5, 20.5],
                "close": [10.2, 11.6, 12.0, 30.0, 21.2],
                "volume": [1000.0, 1200.0, 0.0, 1500.0, 1300.0],
                "direction": ["buy", "", "sell", "", ""],
            }
        )
        policy = ExecutionPolicy(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        )
        out = add_position_and_returns_cash(
            df,
            initial_capital=100000.0,
            allow_intraday=False,
            execution_policy=policy,
            cfg=get_config(),
        )
        assert out["shares"].iloc[2] > 0, "failed signal_close sell should keep the position on the blocked day"
        assert out["shares"].iloc[3] == 0, "deferred sell should close on the next tradable day"
        assert np.isclose(float(out["sell_price"].iloc[3]), 20.0, atol=1e-12, rtol=0.0)
        assert pd.isna(out["sell_price"].iloc[2]), "blocked signal_close day should not record a close-price sell"


def test_signal_close_limit_locked_sell_retries_on_next_open() -> None:
    with temporary_env({"TC_ENABLE": "0"}):
        dates = pd.date_range("2024-01-01", periods=5, freq="D")
        prev_close = 11.6
        limit_down_close = limit_price(prev_close, 0.098, side="down")
        df = pd.DataFrame(
            {
                "trade_date": dates,
                "open": [10.0, 11.0, limit_down_close, 10.5, 10.8],
                "high": [10.5, 11.8, limit_down_close, 10.9, 11.0],
                "low": [9.8, 10.8, limit_down_close, 10.2, 10.6],
                "close": [10.2, 11.6, limit_down_close, 10.7, 10.9],
                "volume": [1000.0, 1200.0, 1300.0, 1500.0, 1400.0],
                "direction": ["buy", "", "sell", "", ""],
            }
        )
        policy = ExecutionPolicy(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        )
        out = add_position_and_returns_cash(
            df,
            initial_capital=100000.0,
            allow_intraday=False,
            execution_policy=policy,
            cfg=get_config(),
        )
        assert out["shares"].iloc[2] > 0, "limit-locked sell day should keep the position open"
        assert out["shares"].iloc[3] == 0, "deferred limit-locked sell should close on the next open"
        assert np.isclose(float(out["sell_price"].iloc[3]), 10.5, atol=1e-12, rtol=0.0)
        assert pd.isna(out["sell_price"].iloc[2]), "limit-locked signal_close day should not record a close-price sell"


def test_precheck_exception_keeps_signals() -> None:
    with temporary_env({"PRECHECK_TRADABLE_TOPN": "1", "FAST_PIPELINE": "1"}):
        dates = pd.date_range("2024-01-01", periods=2, freq="D")
        df = pd.DataFrame(
            {
                "trade_date": dates[:1],
                "stock_code": ["000001"],
                "direction": ["buy"],
            }
        )
        price_frames = {
            "000001": pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["000001", "000001"],
                "close": [10.0, 10.5],
                "direction": ["", ""],
            }
            )
        }
        out = precheck_tradable(df, cfg=get_config(), price_frames=price_frames)
        assert len(out) == len(df), "precheck should keep signals on exception"


def test_signal_close_precheck_keeps_window_end_signal_without_next_bar() -> None:
    with temporary_env(
        {
            "PRECHECK_TRADABLE_TOPN": "1",
            "FAST_PIPELINE": "1",
            "EXEC_BUY_TIMING": "signal_close",
            "TC_REQUIRE_NEXT_BAR": "1",
            "TC_NO_TRADE_DAY": "1",
            "TC_LIMIT_ENABLE": "1",
        }
    ):
        dates = pd.date_range("2024-01-01", periods=2, freq="D")
        df = pd.DataFrame(
            {
                "trade_date": [dates[-1]],
                "stock_code": ["000001.SZ"],
                "direction": ["buy"],
            }
        )
        price_frames = {
            "000001.SZ": pd.DataFrame(
                {
                    "trade_date": dates,
                    "stock_code": ["000001.SZ"] * 2,
                    "open": [10.0, 10.5],
                    "high": [10.2, 10.8],
                    "low": [9.8, 10.3],
                    "close": [10.0, 10.6],
                    "volume": [1000.0, 1200.0],
                    "direction": ["", "buy"],
                }
            )
        }

        out = precheck_tradable(df, cfg=get_config(), price_frames=price_frames)

        assert len(out) == 1


def test_precheck_uses_execution_policy_over_cfg_buy_timing() -> None:
    with temporary_env(
        {
            "PRECHECK_TRADABLE_TOPN": "1",
            "FAST_PIPELINE": "1",
            "EXEC_BUY_TIMING": "next_open",
            "TC_REQUIRE_NEXT_BAR": "1",
            "TC_NO_TRADE_DAY": "0",
            "TC_LIMIT_ENABLE": "0",
        }
    ):
        date = pd.Timestamp("2024-01-02")
        df = pd.DataFrame(
            {
                "trade_date": [date],
                "stock_code": ["000001.SZ"],
                "direction": ["buy"],
            }
        )
        price_frames = {
            "000001.SZ": pd.DataFrame(
                {
                    "trade_date": [date],
                    "stock_code": ["000001.SZ"],
                    "open": [10.0],
                    "high": [10.5],
                    "low": [9.8],
                    "close": [10.2],
                    "volume": [1000.0],
                    "direction": [""],
                }
            )
        }
        policy = ExecutionPolicy(
            buy_timing="signal_close",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        )

        out = precheck_tradable(df, cfg=get_config(), price_frames=price_frames, execution_policy=policy)

        assert len(out) == 1


def test_signal_close_precheck_filters_current_day_limit_locked_buy() -> None:
    with temporary_env(
        {
            "PRECHECK_TRADABLE_TOPN": "1",
            "FAST_PIPELINE": "1",
            "EXEC_BUY_TIMING": "signal_close",
            "TC_REQUIRE_NEXT_BAR": "1",
            "TC_NO_TRADE_DAY": "1",
            "TC_LIMIT_ENABLE": "1",
            "TC_LIMIT_UP_PCT": "0.098",
        }
    ):
        dates = pd.date_range("2024-01-01", periods=2, freq="D")
        limit_up_price = limit_price(10.0, 0.098, side="up")
        df = pd.DataFrame(
            {
                "trade_date": [dates[-1]],
                "stock_code": ["000001.SZ"],
                "direction": ["buy"],
            }
        )
        price_frames = {
            "000001.SZ": pd.DataFrame(
                {
                    "trade_date": dates,
                    "stock_code": ["000001.SZ"] * 2,
                    "open": [10.0, limit_up_price],
                    "high": [10.2, limit_up_price],
                    "low": [9.8, limit_up_price],
                    "close": [10.0, limit_up_price],
                    "volume": [1000.0, 1200.0],
                    "direction": ["", "buy"],
                }
            )
        }

        out = precheck_tradable(df, cfg=get_config(), price_frames=price_frames)

        assert out.empty


def main() -> int:
    try:
        test_metrics_return_numeric()
        test_forced_final_exit_reason_for_next_open()
        test_shift_fail_does_not_fallback_to_same_day_sell()
        test_broker_window_end_mark_to_market_does_not_emit_forced_sell()
        test_signal_close_failed_sell_retries_on_next_open()
        test_signal_close_limit_locked_sell_retries_on_next_open()
        test_precheck_exception_keeps_signals()
        test_signal_close_precheck_keeps_window_end_signal_without_next_bar()
        test_precheck_uses_execution_policy_over_cfg_buy_timing()
        test_signal_close_precheck_filters_current_day_limit_locked_buy()
        print("[OK] p0 regressions")
        return 0
    except AssertionError as e:
        print(f"[FAIL] p0 regressions: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
