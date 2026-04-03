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


class SlotAssignmentStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 3,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }

    def trade_function(self, df):
        return df


@contextmanager
def _with_env(slot_assignment_mode: str):
    keys = [
        "FAST_PIPELINE",
        "RUN_QUIET",
        "CLEAR_OUTPUTS",
        "PORTFOLIO_ENGINE",
        "PORTFOLIO_EMPTY_REENTRY_MODE",
        "PORTFOLIO_SLOT_ASSIGNMENT_MODE",
        "EXEC_BUY_TIMING",
        "EXEC_SELL_TIMING",
        "EXEC_SHIFT_T1",
        "EXEC_ALLOW_INTRADAY",
        "TC_NO_TRADE_DAY",
        "TC_LIMIT_ENABLE",
        "TC_REQUIRE_NEXT_BAR",
    ]
    old = {key: os.environ.get(key) for key in keys}
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = "legacy"
    os.environ["PORTFOLIO_EMPTY_REENTRY_MODE"] = "fill_all"
    os.environ["PORTFOLIO_SLOT_ASSIGNMENT_MODE"] = slot_assignment_mode
    os.environ["EXEC_BUY_TIMING"] = "next_open"
    os.environ["EXEC_SELL_TIMING"] = "signal_close"
    os.environ["EXEC_SHIFT_T1"] = "0"
    os.environ["EXEC_ALLOW_INTRADAY"] = "0"
    os.environ["TC_NO_TRADE_DAY"] = "0"
    os.environ["TC_LIMIT_ENABLE"] = "0"
    os.environ["TC_REQUIRE_NEXT_BAR"] = "1"
    get_config(reload=True)
    try:
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_config(reload=True)


def _build_inputs() -> tuple[pd.DataFrame, list[pd.Timestamp], dict[str, pd.DataFrame]]:
    trade_days = pd.date_range("2024-01-02", periods=6, freq="D").tolist()
    signal_rows: list[dict] = []
    price_data: dict[str, pd.DataFrame] = {}
    ranked_codes = {
        trade_days[0]: ["A1.SZ", "A2.SZ", "A3.SZ"],
        trade_days[1]: ["B1.SZ", "B2.SZ", "B3.SZ"],
        trade_days[2]: ["C1.SZ", "C2.SZ", "C3.SZ"],
    }
    for signal_day, codes in ranked_codes.items():
        signal_day_idx = trade_days.index(signal_day)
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
            directions[signal_day_idx] = "buy"
            directions[signal_day_idx + 1] = "sell"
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


def _run_allocator(slot_assignment_mode: str) -> AllocationBuildResult:
    with _with_env(slot_assignment_mode):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = SlotAssignmentStrategy()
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


def _entry_codes_by_slot(out: AllocationBuildResult) -> dict[str, list[str]]:
    return {
        key: df.loc[df["direction"].eq("buy"), "stock_code"].astype(str).tolist()
        for key, df in sorted(out.trading_dfs.items())
    }


def test_slot_assignment_mode_fixed_preserves_slot_order():
    out = _run_allocator("fixed")

    assert _entry_codes_by_slot(out) == {
        "df_1_1": ["A1.SZ", "B1.SZ", "C1.SZ"],
        "df_1_2": ["A2.SZ", "B2.SZ", "C2.SZ"],
        "df_1_3": ["A3.SZ", "B3.SZ", "C3.SZ"],
    }


def test_slot_assignment_mode_round_robin_rotates_first_access_slot():
    out = _run_allocator("round_robin")

    assert _entry_codes_by_slot(out) == {
        "df_1_1": ["A1.SZ", "B3.SZ", "C2.SZ"],
        "df_1_2": ["A2.SZ", "B1.SZ", "C3.SZ"],
        "df_1_3": ["A3.SZ", "B2.SZ", "C1.SZ"],
    }


def test_slot_assignment_mode_round_robin_is_deterministic():
    first = _entry_codes_by_slot(_run_allocator("round_robin"))
    second = _entry_codes_by_slot(_run_allocator("round_robin"))

    assert first == second
