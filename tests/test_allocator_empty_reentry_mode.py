from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.allocator import build_trade_segments
from backtest.results import AllocationBuildResult
from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_spec
from strategies.base import BaseStrategy


class ReentryStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 3,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }

    def trade_function(self, df):
        return df


@contextmanager
def _with_env(
    empty_reentry_mode: str,
    *,
    buy_timing: str = "next_open",
    allow_intraday: str = "0",
    no_trade_day: str = "0",
    require_next_bar: str = "1",
):
    keys = [
        "FAST_PIPELINE",
        "RUN_QUIET",
        "CLEAR_OUTPUTS",
        "PORTFOLIO_ENGINE",
        "PORTFOLIO_EMPTY_REENTRY_MODE",
        "EXEC_BUY_TIMING",
        "EXEC_SELL_TIMING",
        "EXEC_SHIFT_T1",
        "EXEC_ALLOW_INTRADAY",
        "TC_NO_TRADE_DAY",
        "TC_LIMIT_ENABLE",
        "TC_REQUIRE_NEXT_BAR",
    ]
    old = {k: os.environ.get(k) for k in keys}
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = "legacy"
    os.environ["PORTFOLIO_EMPTY_REENTRY_MODE"] = empty_reentry_mode
    os.environ["EXEC_BUY_TIMING"] = buy_timing
    os.environ["EXEC_SELL_TIMING"] = "signal_close"
    os.environ["EXEC_SHIFT_T1"] = "0"
    os.environ["EXEC_ALLOW_INTRADAY"] = allow_intraday
    os.environ["TC_NO_TRADE_DAY"] = no_trade_day
    os.environ["TC_LIMIT_ENABLE"] = "0"
    os.environ["TC_REQUIRE_NEXT_BAR"] = require_next_bar
    get_config(reload=True)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def _build_inputs():
    trade_days = pd.date_range("2024-01-02", periods=9, freq="D").tolist()
    signal_days = [trade_days[4], trade_days[5], trade_days[6], trade_days[7]]
    signal_rows = []
    price_data: dict[str, pd.DataFrame] = {}

    ranked_codes = {
        signal_days[0]: ["A1.SZ", "A2.SZ", "A3.SZ"],
        signal_days[1]: ["B1.SZ", "B2.SZ", "B3.SZ"],
        signal_days[2]: ["C1.SZ", "C2.SZ", "C3.SZ"],
        signal_days[3]: ["D1.SZ"],
    }
    for signal_day, codes in ranked_codes.items():
        for rank, code in enumerate(codes, start=1):
            signal_rows.append(
                {
                    "trade_date": signal_day,
                    "stock_code": code,
                    "direction": "buy",
                    "score": float(len(codes) - rank + 1),
                }
            )
            directions = [""] * len(trade_days)
            directions[trade_days.index(signal_day)] = "buy"
            directions[-1] = "sell"
            price_data[code] = pd.DataFrame(
                {
                    "trade_date": trade_days,
                    "stock_code": [code] * len(trade_days),
                    "open": [10.0] * len(trade_days),
                    "high": [10.5] * len(trade_days),
                    "low": [9.5] * len(trade_days),
                    "close": [10.2] * len(trade_days),
                    "volume": [1000.0] * len(trade_days),
                    "direction": directions,
                }
            )

    signal_df = pd.DataFrame(signal_rows)
    return signal_df, trade_days, price_data


def _run_allocator(empty_reentry_mode: str) -> AllocationBuildResult:
    with _with_env(empty_reentry_mode):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = ReentryStrategy()
        signal_df, trade_days, price_data = _build_inputs()
        for code, price_df in price_data.items():
            price_frames[code] = price_df
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        return build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )


def _first_entry(df: pd.DataFrame) -> tuple[pd.Timestamp, str]:
    non_empty = df.loc[df["stock_code"].notna(), ["trade_date", "stock_code"]].reset_index(drop=True)
    first = non_empty.iloc[0]
    return pd.Timestamp(first["trade_date"]), str(first["stock_code"])


def test_empty_reentry_mode_fill_all_opens_all_slots_on_first_signal_day():
    out = _run_allocator("fill_all")

    assert _first_entry(out.trading_dfs["df_1_1"]) == (pd.Timestamp("2024-01-06"), "A1.SZ")
    assert _first_entry(out.trading_dfs["df_2_1"]) == (pd.Timestamp("2024-01-06"), "A2.SZ")
    assert _first_entry(out.trading_dfs["df_3_1"]) == (pd.Timestamp("2024-01-06"), "A3.SZ")


def test_empty_reentry_mode_staggered_restarts_slot_layers_day_by_day():
    out = _run_allocator("staggered")

    assert _first_entry(out.trading_dfs["df_1_1"]) == (pd.Timestamp("2024-01-06"), "A1.SZ")
    assert _first_entry(out.trading_dfs["df_2_1"]) == (pd.Timestamp("2024-01-07"), "B1.SZ")
    assert _first_entry(out.trading_dfs["df_3_1"]) == (pd.Timestamp("2024-01-08"), "C1.SZ")


def test_allocator_keeps_full_trade_calendar_for_next_open_signal_on_penultimate_day():
    with _with_env("fill_all"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = ReentryStrategy()
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)

        trade_days = pd.to_datetime(
            ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]
        ).tolist()
        signal_df = pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-05")],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_frames["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-05", "2024-01-06", "2024-01-07"]),
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.5, 11.0],
                "high": [10.2, 10.7, 11.2],
                "low": [9.8, 10.3, 10.8],
                "close": [10.1, 10.6, 11.1],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "sell", ""],
            }
        )

        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

    first = _first_entry(out.trading_dfs["df_1_1"])
    assert first == (pd.Timestamp("2024-01-05"), "AAA.SZ")


def test_allocator_supports_signal_close_entry_on_final_trade_day():
    with _with_env("fill_all", buy_timing="signal_close"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = ReentryStrategy()
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)

        trade_days = pd.to_datetime(["2024-01-02", "2024-01-03"]).tolist()
        signal_df = pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-03")],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_frames["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 11.0],
                "high": [10.3, 11.3],
                "low": [9.8, 10.8],
                "close": [10.1, 11.1],
                "volume": [1000.0, 1000.0],
                "direction": ["", "buy"],
            }
        )

        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

    df_out = out.trading_dfs["df_1_1"]
    non_empty = df_out.loc[df_out["stock_code"].notna(), ["trade_date", "stock_code"]].reset_index(drop=True)
    assert policy.buy_timing == "signal_close"
    assert len(non_empty) == 1
    assert pd.Timestamp(non_empty.loc[0, "trade_date"]) == pd.Timestamp("2024-01-03")
    assert str(non_empty.loc[0, "stock_code"]) == "AAA.SZ"


def test_allocator_signal_close_uses_current_bar_tradability_check():
    with _with_env("fill_all", buy_timing="signal_close", no_trade_day="1"):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = ReentryStrategy()
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)

        trade_days = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist()
        signal_df = pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02")],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        price_frames["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.5, 11.0],
                "high": [10.2, 10.7, 11.2],
                "low": [9.8, 10.3, 10.8],
                "close": [10.1, 10.6, 11.1],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", "sell"],
            }
        )

        out = build_trade_segments(
            price_frames=price_frames,
            signal_df=signal_df,
            trade_days=trade_days,
            trade_func=lambda df: df,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )

    assert policy.buy_timing == "signal_close"
    assert _first_entry(out.trading_dfs["df_1_1"]) == (pd.Timestamp("2024-01-02"), "AAA.SZ")
