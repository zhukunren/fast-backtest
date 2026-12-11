from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import pytest

from tests.support import temporary_env

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.evaluation.trade_segment_summary import build_trade_segments_from_processed_df
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.positions import add_position_and_returns_cash, build_position_and_returns_cash_result
from config import get_config
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from strategies.api import BaseStrategy
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests.support.panel_native_fixtures import build_trade_segments_from_frames as build_trade_segments
from tests.support.panel_native_fixtures import make_quote_store, run_broker_portfolio_from_frames


class RegressionStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


@contextmanager
def _with_env(**overrides: str):
    defaults = {
        "RUN_QUIET": "1",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_ENGINE": "slot",
        "PORTFOLIO_LOT_SIZE": "1",
        "PORTFOLIO_ALLOW_PARTIAL_FILL": "1",
        "PORTFOLIO_CASH_BUFFER_PCT": "0",
        "PORTFOLIO_INITIAL_CAPITAL": "1000",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
        "TC_ENABLE": "0",
        "TC_COMMISSION_RATE": "0",
        "TC_MIN_COMMISSION": "0",
        "TC_STAMP_DUTY_RATE": "0",
        "TC_SLIPPAGE_BPS": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "TC_MAX_PARTICIPATION": "1.0",
        "TC_REQUIRE_NEXT_BAR": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "0",
        "EXEC_ALLOW_INTRADAY": "0",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
    }
    defaults.update({k: str(v) for k, v in overrides.items()})
    with temporary_env(defaults):
        yield


def test_slot_partial_fill_uses_max_affordable_quantity():
    with _with_env(TC_ENABLE="1", TC_COMMISSION_RATE="0.1", TC_MIN_COMMISSION="0"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ"] * 3,
                "open": [1.0, 1.0, 1.0],
                "high": [1.0, 1.0, 1.0],
                "low": [1.0, 1.0, 1.0],
                "close": [1.0, 1.0, 1.0],
                "volume": [10000.0, 10000.0, 10000.0],
                "direction": ["buy", "", ""],
            }
        )

        out = add_position_and_returns_cash(df, initial_capital=1000.0, execution_policy=policy, cfg=cfg)

    assert int(out["shares"].iloc[1]) == 909
    assert abs(float(out["cash"].iloc[1]) - 0.1) < 1e-12


@pytest.mark.parametrize(
    ("initial_cash", "allow_partial_fill", "slot_requested", "slot_filled", "broker_filled"),
    [
        (2005.0, False, 100, 100, 0),
        (2005.0, True, 100, 100, 100),
        (2025.0, False, 200, 0, 0),
        (2025.0, True, 200, 100, 100),
    ],
)
def test_broker_and_slot_preserve_buy_sizing_prices_at_cash_limit(
    initial_cash, allow_partial_fill, slot_requested, slot_filled, broker_filled
):
    code = "600000.SH"
    with _with_env(
        PORTFOLIO_INITIAL_CAPITAL=str(initial_cash),
        PORTFOLIO_LOT_SIZE="100",
        PORTFOLIO_ALLOW_PARTIAL_FILL="1" if allow_partial_fill else "0",
        TC_ENABLE="1",
        TC_MIN_COMMISSION="10",
        TC_SLIPPAGE_BPS="100",
        EXEC_SELL_TIMING="next_open",
    ):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        dates = pd.bdate_range("2024-01-02", periods=3)
        frame = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": code,
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 10_000.0,
                "direction": ["buy", "", ""],
            }
        )
        slot = build_position_and_returns_cash_result(
            frame, initial_capital=initial_cash, execution_policy=policy, cfg=cfg
        )
        signals = frame.loc[:0, ["trade_date", "stock_code", "direction"]].assign(score=1.0)
        strategy = RegressionStrategy()
        broker = run_broker_portfolio_from_frames(
            signals,
            dates,
            price_frames={code: frame},
            cfg=cfg,
            spec=get_strategy_spec(module=strategy),
            execution_policy=policy,
            risk_cfg=get_strategy_risk_config(module=strategy),
        )

    for result, cash, requested, filled in (
        (slot, slot.frame["cash"].iloc[-1], slot_requested, slot_filled),
        (broker, broker.merged_df["cash"].iloc[-1], 200, broker_filled),
    ):
        order = result.orders_df.iloc[0]
        assert order["qty"] == requested
        if not filled:
            assert result.fills_df.empty
            assert order["reason"] == "insufficient_cash"
            assert cash == pytest.approx(initial_cash)
            continue
        fill = result.fills_df.iloc[0]
        assert fill["qty"] == filled
        assert fill["price"] == pytest.approx(10.1)
        assert fill["commission"] == pytest.approx(10.0)
        assert fill["slippage_cost"] == pytest.approx(10.0)
        assert cash == pytest.approx(initial_cash - 10.1 * filled - 10.0)


def test_slot_cash_first_daily_return_matches_first_net_value_after_entry_cost():
    with _with_env(EXEC_BUY_TIMING="signal_close", TC_ENABLE="1", TC_COMMISSION_RATE="0.01", TC_MIN_COMMISSION="0"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0],
                "high": [10.0, 11.0],
                "low": [10.0, 11.0],
                "close": [10.0, 11.0],
                "volume": [10000.0, 10000.0],
                "direction": ["buy", ""],
            }
        )

        out = add_position_and_returns_cash(df, initial_capital=1000.0, execution_policy=policy, cfg=cfg)

    assert float(out["net_value"].iloc[0]) == pytest.approx(0.9901)
    assert float(out["daily_return"].iloc[0]) == pytest.approx(float(out["net_value"].iloc[0]) - 1.0)


def test_slot_trade_return_aggregates_partial_sell_roundtrip():
    with _with_env(PORTFOLIO_INITIAL_CAPITAL="100", TC_VOLUME_LIMIT="1", TC_MAX_PARTICIPATION="0.5"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.0, 10.0, 20.0],
                "high": [10.0, 10.0, 10.0, 20.0],
                "low": [10.0, 10.0, 10.0, 20.0],
                "close": [10.0, 10.0, 10.0, 20.0],
                "volume": [1000.0, 20.0, 10.0, 10.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        out = add_position_and_returns_cash(df, initial_capital=100.0, execution_policy=policy, cfg=cfg)

    assert abs(float(out["net_value"].iloc[-1]) - 1.5) < 1e-12
    assert abs(float(out["trade_return"].iloc[-1]) - 0.5) < 1e-12


def test_slot_sell_without_a_valid_cost_keeps_the_position_for_retry(monkeypatch):
    from backtest.costs import calculate_execution_cost
    from backtest.netvalue import cash_execution

    def calculate_cost(raw_price, **kwargs):
        if kwargs["side"] == "sell" and kwargs["cost_enabled"] and raw_price == 10.0:
            return None
        return calculate_execution_cost(raw_price, **kwargs)

    monkeypatch.setattr(cash_execution, "calculate_execution_cost", calculate_cost)
    with _with_env(TC_ENABLE="1"):
        cfg = get_config()
        dates = pd.bdate_range("2024-01-02", periods=4)
        prices = [10.0, 10.0, 10.0, 11.0]
        frame = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": "AAA.SZ",
                "open": prices,
                "high": prices,
                "low": prices,
                "close": prices,
                "volume": 1000.0,
                "direction": ["buy", "", "sell", ""],
            }
        )
        result = build_position_and_returns_cash_result(
            frame, initial_capital=1000.0, execution_policy=get_execution_policy(cfg), cfg=cfg
        )

    assert result.frame["shares"].tolist() == [0, 100, 100, 0]
    assert result.frame["cash"].tolist() == [1000.0, 0.0, 0.0, 1100.0]
    sells = result.orders_df.loc[result.orders_df["side"].eq("sell")]
    assert sells["status"].tolist() == ["rejected", "filled"]
    assert sells["reason"].tolist() == ["notional<=0", ""]
    assert sells["filled_qty"].tolist() == [0, 100]
    fills = result.fills_df.loc[result.fills_df["side"].eq("sell")]
    assert fills["trade_date"].tolist() == [dates[-1]]
    assert fills["exec_price_type"].tolist() == ["open"]


def test_slot_trade_summary_marks_open_remainder_to_market_at_window_end():
    with _with_env(PORTFOLIO_INITIAL_CAPITAL="100", TC_VOLUME_LIMIT="1", TC_MAX_PARTICIPATION="0.5"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0, 10.0, 20.0, 10.0],
                "high": [10.0, 10.0, 20.0, 10.0],
                "low": [10.0, 10.0, 20.0, 10.0],
                "close": [10.0, 10.0, 20.0, 10.0],
                "volume": [1000.0, 20.0, 10.0, 0.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        out = add_position_and_returns_cash(df, initial_capital=100.0, execution_policy=policy, cfg=cfg)
        trades = build_trade_segments_from_processed_df(out)

    assert abs(float(out["net_value"].iloc[-1]) - 1.5) < 1e-12
    assert abs(float(out["trade_return"].iloc[-1]) - 0.5) < 1e-12
    assert len(trades) == 1
    assert pd.Timestamp(trades.loc[0, "买入日"]) == pd.Timestamp("2024-01-02")
    assert pd.Timestamp(trades.loc[0, "卖出日"]) == pd.Timestamp("2024-01-04")
    assert abs(float(trades.loc[0, "盈亏"]) - 0.5) < 1e-12


def test_slot_pending_sell_rejects_stock_code_switch():
    with _with_env(PORTFOLIO_INITIAL_CAPITAL="1000", TC_VOLUME_LIMIT="1", TC_MAX_PARTICIPATION="0.5"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        df = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "BBB.SZ"],
                "stock_name": ["AAA", "AAA", "AAA", "BBB"],
                "open": [10.0, 10.0, 10.0, 50.0],
                "high": [10.0, 10.0, 10.0, 50.0],
                "low": [10.0, 10.0, 10.0, 50.0],
                "close": [10.0, 10.0, 10.0, 50.0],
                "volume": [1000.0, 1000.0, 0.0, 1000.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        with pytest.raises(DataValidationError, match="stock_code switch"):
            add_position_and_returns_cash(df, initial_capital=1000.0, execution_policy=policy, cfg=cfg)


def test_slot_pending_sell_preserves_owner_until_partial_sell_completes(monkeypatch):
    if hasattr(pd.options.mode, "copy_on_write"):
        monkeypatch.setattr(pd.options.mode, "copy_on_write", True)

    with _with_env(PORTFOLIO_INITIAL_CAPITAL="100", TC_VOLUME_LIMIT="1", TC_MAX_PARTICIPATION="0.5", TC_ENABLE="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"])
        planned = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "BBB.SZ"],
                "open": [10.0, 10.0, 10.0, 50.0, 50.0, 50.0],
                "high": [10.0, 10.0, 10.0, 50.0, 50.0, 50.0],
                "low": [10.0, 10.0, 10.0, 50.0, 50.0, 50.0],
                "close": [10.0, 10.0, 10.0, 50.0, 50.0, 50.0],
                "volume": [1000.0, 1000.0, 0.0, 1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", "sell", "buy", "", ""],
            }
        )
        held_prices = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["AAA.SZ"] * 6,
                "open": [10.0] * 6,
                "high": [10.0] * 6,
                "low": [10.0] * 6,
                "close": [10.0] * 6,
                "volume": [1000.0, 1000.0, 0.0, 10.0, 100.0, 100.0],
                "direction": ["buy", "", "sell", "", "", ""],
            }
        )

        result = build_position_and_returns_cash_result(
            planned,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
            quote_store=make_quote_store({"AAA.SZ": held_prices}),
        )

    out = result.frame
    assert out["stock_code"].tolist()[3] == "AAA.SZ"
    assert pd.isna(out["direction"].iloc[3])
    assert out["shares"].astype(int).tolist()[2:6] == [10, 5, 0, 0]
    assert result.fills_df["stock_code"].tolist() == ["AAA.SZ", "AAA.SZ", "AAA.SZ"]
    assert result.fills_df["side"].tolist() == ["buy", "sell", "sell"]
    assert result.fills_df["qty"].astype(int).tolist() == [10, 5, 5]


def test_slot_pending_sell_carries_last_close_across_missing_held_quote():
    with _with_env(PORTFOLIO_INITIAL_CAPITAL="100", TC_NO_TRADE_DAY="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"])
        planned = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", None, "BBB.SZ"],
                "open": [10.0, 10.0, 10.0, None, 50.0],
                "high": [10.0, 10.0, 10.0, None, 50.0],
                "low": [10.0, 10.0, 10.0, None, 50.0],
                "close": [10.0, 10.0, 10.0, None, 50.0],
                "volume": [1000.0, 1000.0, 0.0, None, 1000.0],
                "direction": ["buy", "", "sell", None, ""],
            }
        )
        held_prices = pd.DataFrame(
            {
                "trade_date": dates[[0, 1, 2, 4]],
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0] * 4,
                "high": [10.0] * 4,
                "low": [10.0] * 4,
                "close": [10.0] * 4,
                "volume": [1000.0, 1000.0, 0.0, 1000.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        result = build_position_and_returns_cash_result(
            planned,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
            quote_store=make_quote_store({"AAA.SZ": held_prices}),
        )

    out = result.frame
    assert out["stock_code"].iloc[3] == "AAA.SZ"
    assert float(out["close"].iloc[3]) == 10.0
    assert int(out["shares"].iloc[3]) == 10
    assert int(out["shares"].iloc[4]) == 0
    assert "missing_quote" in result.orders_df["reason"].tolist()


def test_slot_pending_sell_attempts_at_most_once_per_trade_date():
    with _with_env(PORTFOLIO_INITIAL_CAPITAL="100", TC_VOLUME_LIMIT="1", TC_MAX_PARTICIPATION="0.5"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        planned_dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"])
        planned = pd.DataFrame(
            {
                "trade_date": planned_dates,
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
                "open": [10.0, 10.0, 10.0, 50.0, 50.0],
                "high": [10.0, 10.0, 10.0, 50.0, 50.0],
                "low": [10.0, 10.0, 10.0, 50.0, 50.0],
                "close": [10.0, 10.0, 10.0, 50.0, 50.0],
                "volume": [1000.0, 1000.0, 10.0, 1000.0, 1000.0],
                "direction": ["buy", "", "sell", "buy", ""],
            }
        )
        held_dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"])
        held_prices = pd.DataFrame(
            {
                "trade_date": held_dates,
                "stock_code": ["AAA.SZ"] * 4,
                "open": [10.0] * 4,
                "high": [10.0] * 4,
                "low": [10.0] * 4,
                "close": [10.0] * 4,
                "volume": [1000.0, 1000.0, 10.0, 100.0],
                "direction": ["buy", "", "sell", ""],
            }
        )

        result = build_position_and_returns_cash_result(
            planned,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
            quote_store=make_quote_store({"AAA.SZ": held_prices}),
        )

    sell_fills = result.fills_df[result.fills_df["side"] == "sell"]
    jan_3 = sell_fills[pd.to_datetime(sell_fills["trade_date"]) == pd.Timestamp("2024-01-03")]
    assert jan_3["qty"].astype(int).tolist() == [5]
    assert int(result.frame["shares"].iloc[3]) == 5
    assert int(result.frame["shares"].iloc[4]) == 0


def test_slot_cash_switch_forces_pending_next_open_sell_on_held_quote():
    with _with_env(PORTFOLIO_INITIAL_CAPITAL="100", EXEC_SELL_TIMING="next_open", TC_REQUIRE_NEXT_BAR="1"):
        cfg = get_config()
        policy = get_execution_policy(cfg)
        planned_dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"])
        planned = pd.DataFrame(
            {
                "trade_date": planned_dates,
                "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
                "open": [10.0, 10.0, 50.0, 50.0],
                "high": [10.0, 10.0, 50.0, 50.0],
                "low": [10.0, 10.0, 50.0, 50.0],
                "close": [10.0, 10.0, 50.0, 50.0],
                "volume": [1000.0, 1000.0, 1000.0, 1000.0],
                "direction": ["buy", "sell", "buy", ""],
            }
        )
        held_prices = pd.DataFrame(
            {
                "trade_date": planned_dates[:3],
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.0, 11.0],
                "high": [10.0, 10.0, 11.0],
                "low": [10.0, 10.0, 11.0],
                "close": [10.0, 10.0, 11.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "sell", ""],
            }
        )
        result = build_position_and_returns_cash_result(
            planned,
            initial_capital=100.0,
            execution_policy=policy,
            cfg=cfg,
            quote_store=make_quote_store({"AAA.SZ": held_prices}),
        )

    sells = result.fills_df[result.fills_df["side"] == "sell"]
    assert sells["stock_code"].iloc[0] == "AAA.SZ"
    assert pd.Timestamp(sells["trade_date"].iloc[0]) == pd.Timestamp("2024-01-03")
    assert int(result.frame["shares"].iloc[2]) == 0


def test_allocator_caps_segments_within_explicit_trade_window():
    with _with_env(PORTFOLIO_ENGINE="legacy", TC_REQUIRE_NEXT_BAR="1"):
        strategy = RegressionStrategy()
        price_frames: dict[str, pd.DataFrame] = {}
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        risk_cfg = get_strategy_risk_config(module=strategy)
        policy = get_execution_policy(cfg)

        trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist()
        signal_df = pd.DataFrame(
            {"trade_date": [trade_days[0]], "stock_code": ["AAA.SZ"], "direction": ["buy"], "score": [1.0]}
        )
        price_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"])
        price_frames["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": price_days,
                "stock_code": ["AAA.SZ"] * len(price_days),
                "open": [10.0] * len(price_days),
                "high": [10.0] * len(price_days),
                "low": [10.0] * len(price_days),
                "close": [10.0] * len(price_days),
                "volume": [1000.0] * len(price_days),
                "direction": ["buy", "", "", "", "sell"],
            }
        )

        trading_dfs = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

        df_out = trading_dfs.trading_dfs["df_1_1"]
        assert pd.to_datetime(df_out["trade_date"]).tolist() == trade_days

        merged = merge_net_value_result_from_trading_dfs(
            trading_dfs.trading_dfs,
            accounting_mode="cash",
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        ).merged_df

    assert pd.to_datetime(merged["trade_date"]).tolist() == trade_days
