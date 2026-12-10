from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pandas as pd
import pytest

from backtest.metrics.engine_metrics_trade_ops import TradeBuildResult, build_trades_result_from_signals
from backtest.pipeline_result import AllocationBuildResult
from config import get_config
from core.contracts.execution import ExecutionPolicy, get_execution_policy
from core.frames.normalizers import normalize_and_sort_df
from core.research_identity import stable_hash
from strategies.api import BaseStrategy
from strategies.spec import get_strategy_spec
from tests_support import temporary_env
from tests_support.panel_native_fixtures import build_trade_segments_from_frames as build_trade_segments

pytestmark = pytest.mark.unit


TRADE_SCHEMA = ["买入日", "买入价", "卖出日", "卖出价", "持仓日", "盈亏", "买入原因", "卖出原因"]
ALLOCATION_SCHEMA = [
    "trade_date",
    "stock_code",
    "open",
    "close",
    "high",
    "low",
    "direction",
    "volume",
    "pre_close",
    "up_limit",
    "down_limit",
    "stock_name",
]


class TwoSlotDeterminismStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


def _normalize_trade_result(result: TradeBuildResult) -> dict[str, object]:
    trades = result.trades_df.loc[:, TRADE_SCHEMA].copy()
    trades["卖出日"] = pd.to_datetime(trades["卖出日"], errors="raise").dt.normalize()
    trades = normalize_and_sort_df(trades, date_col="买入日", sort_cols=["买入日", "卖出日"])
    trade_records = [
        {
            "entry_date": pd.Timestamp(entry_date).strftime("%Y-%m-%d"),
            "entry_price": round(float(entry_price), 12),
            "exit_date": pd.Timestamp(exit_date).strftime("%Y-%m-%d"),
            "exit_price": round(float(exit_price), 12),
            "hold_days": int(hold_days),
            "return": round(float(trade_return), 12),
            "buy_reason": str(buy_reason),
            "sell_reason": str(sell_reason),
        }
        for (
            entry_date,
            entry_price,
            exit_date,
            exit_price,
            hold_days,
            trade_return,
            buy_reason,
            sell_reason,
        ) in trades.itertuples(index=False, name=None)
    ]

    direction_records: list[dict[str, str]] = []
    if result.direction_override is not None:
        directions = normalize_and_sort_df(
            pd.DataFrame(
                {
                    "trade_date": result.direction_override.index,
                    "direction": result.direction_override.to_numpy(copy=False),
                }
            )
        )
        direction_records = [
            {"trade_date": pd.Timestamp(trade_date).strftime("%Y-%m-%d"), "direction": str(direction)}
            for trade_date, direction in directions.itertuples(index=False, name=None)
        ]

    return {"schema": TRADE_SCHEMA, "trades": trade_records, "direction_override": direction_records}


def _allocation_price_frame(code: str, trade_days: list[pd.Timestamp]) -> pd.DataFrame:
    row_count = len(trade_days)
    return pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": [code] * row_count,
            "open": [10.0, 10.2, 10.4, 10.6],
            "close": [10.1, 10.3, 10.5, 10.7],
            "high": [10.2, 10.4, 10.6, 10.8],
            "low": [9.9, 10.1, 10.3, 10.5],
            "direction": ["buy", "", "sell", ""],
            "volume": [1000.0] * row_count,
        }
    )


@contextmanager
def _allocator_environment() -> Iterator[None]:
    with temporary_env(
        {
            "ALLOW_MISSING_STOCK_DATA": "0",
            "CLEAR_OUTPUTS": "0",
            "EXEC_ALLOW_INTRADAY": "0",
            "EXEC_BUY_TIMING": "next_open",
            "EXEC_SELL_TIMING": "signal_close",
            "EXEC_SHIFT_T1": "0",
            "PORTFOLIO_DIVERSIFY_GROUP_BY": "none",
            "PORTFOLIO_EMPTY_REENTRY_MODE": "fill_all",
            "PORTFOLIO_ENABLE_GROUP_DIVERSIFY": "0",
            "PORTFOLIO_ENGINE": "legacy",
            "PORTFOLIO_GROUP_CAP_FALLBACK": "relax",
            "PORTFOLIO_MAX_PER_GROUP_PER_DAY": "0",
            "PORTFOLIO_SLOT_ASSIGNMENT_MODE": "fixed",
            "RUN_QUIET": "1",
            "TC_LIMIT_ENABLE": "0",
            "TC_NO_TRADE_DAY": "0",
            "TC_REQUIRE_NEXT_BAR": "1",
        }
    ):
        yield


def _run_allocator(
    signal_df: pd.DataFrame, price_frames: dict[str, pd.DataFrame], trade_days: list[pd.Timestamp]
) -> AllocationBuildResult:
    cfg = get_config()
    strategy = TwoSlotDeterminismStrategy()
    return build_trade_segments(
        signal_df=signal_df,
        price_frames=price_frames,
        trade_days=trade_days,
        execution_policy=get_execution_policy(cfg),
        cfg=cfg,
        spec=get_strategy_spec(module=strategy),
    )


def _normalize_allocation_result(result: AllocationBuildResult) -> dict[str, object]:
    slots: list[dict[str, object]] = []
    for slot_id in sorted(result.trading_dfs, key=str.casefold):
        frame = result.trading_dfs[slot_id]
        assert frame.columns.tolist() == ALLOCATION_SCHEMA
        frame = normalize_and_sort_df(frame.loc[:, ALLOCATION_SCHEMA])
        records = [
            {
                "trade_date": pd.Timestamp(trade_date).strftime("%Y-%m-%d"),
                "stock_code": None if pd.isna(stock_code) else str(stock_code),
                "open": None if pd.isna(open_price) else round(float(open_price), 12),
                "close": None if pd.isna(close_price) else round(float(close_price), 12),
                "high": None if pd.isna(high_price) else round(float(high_price), 12),
                "low": None if pd.isna(low_price) else round(float(low_price), 12),
                "direction": None if pd.isna(direction) else str(direction),
                "volume": None if pd.isna(volume) else round(float(volume), 12),
                "pre_close": None if pd.isna(pre_close) else round(float(pre_close), 12),
                "up_limit": None if pd.isna(up_limit) else round(float(up_limit), 12),
                "down_limit": None if pd.isna(down_limit) else round(float(down_limit), 12),
                "stock_name": None if pd.isna(stock_name) else str(stock_name),
            }
            for (
                trade_date,
                stock_code,
                open_price,
                close_price,
                high_price,
                low_price,
                direction,
                volume,
                pre_close,
                up_limit,
                down_limit,
                stock_name,
            ) in frame.itertuples(index=False, name=None)
        ]
        slots.append({"slot_id": slot_id, "rows": records})

    return {"schema": ALLOCATION_SCHEMA, "slots": slots, "diagnostics": dict(result.diagnostics or {})}


def test_trade_metrics_normalized_hash_is_repeatable_and_row_order_invariant() -> None:
    trade_days = pd.date_range("2024-05-06", periods=6, freq="D")
    frame = pd.DataFrame(
        {
            "trade_date": trade_days,
            "open": [10.0, 11.0, 12.0, 13.0, 14.0, 15.0],
            "close": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5],
            "direction": ["buy", "", "sell", "buy", "", "sell"],
        }
    )
    policy = ExecutionPolicy(
        buy_timing="signal_close", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=False
    )
    shuffled = frame.iloc[[4, 0, 5, 2, 1, 3]].reset_index(drop=True)

    results = [
        build_trades_result_from_signals(source, stock_code="HASH.SZ", execution_policy=policy)
        for source in (frame.copy(), frame.copy(), shuffled)
    ]
    payloads = [_normalize_trade_result(result) for result in results]
    hashes = [stable_hash(payload) for payload in payloads]

    assert len(payloads[0]["trades"]) == 2
    assert payloads[0]["trades"] == payloads[1]["trades"] == payloads[2]["trades"]
    assert len(set(hashes)) == 1
    assert len(hashes[0]) == 64


def test_allocator_normalized_hash_is_repeatable_and_input_order_invariant() -> None:
    trade_days = pd.date_range("2024-06-03", periods=4, freq="D").tolist()
    signal_df = pd.DataFrame(
        [
            {"trade_date": trade_days[0], "stock_code": "BBB.SZ", "direction": "buy", "score": 1.0},
            {"trade_date": trade_days[0], "stock_code": "AAA.SZ", "direction": "buy", "score": 2.0},
        ]
    )
    price_frames = {code: _allocation_price_frame(code, trade_days) for code in ["AAA.SZ", "BBB.SZ"]}
    shuffled_signals = signal_df.iloc[::-1].reset_index(drop=True)
    shuffled_prices = {
        code: price_frames[code].iloc[[2, 0, 3, 1]].reset_index(drop=True) for code in ["BBB.SZ", "AAA.SZ"]
    }

    with _allocator_environment():
        results = [
            _run_allocator(
                source_signals.copy(), {code: frame.copy() for code, frame in source_prices.items()}, trade_days
            )
            for source_signals, source_prices in (
                (signal_df, price_frames),
                (signal_df, price_frames),
                (shuffled_signals, shuffled_prices),
            )
        ]

    payloads = [_normalize_allocation_result(result) for result in results]
    hashes = [stable_hash(payload) for payload in payloads]
    buy_codes = [
        row["stock_code"] for slot in payloads[0]["slots"] for row in slot["rows"] if row["direction"] == "buy"
    ]

    assert buy_codes == ["AAA.SZ", "BBB.SZ"]
    assert payloads[0] == payloads[1] == payloads[2]
    assert len(set(hashes)) == 1
    assert len(hashes[0]) == 64
