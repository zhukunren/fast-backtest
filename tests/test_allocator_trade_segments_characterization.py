from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.allocation.allocator import build_trade_segments
from backtest.pipeline_result import AllocationBuildResult
from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_spec
from strategies.base import BaseStrategy
from tests_support import temporary_env


OUTPUT_COLUMNS = [
    "trade_date",
    "stock_code",
    "open",
    "close",
    "high",
    "low",
    "direction",
    "volume",
]


class OneSlotStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }

    def trade_function(self, df):
        return df


class TwoSlotStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 2,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }

    def trade_function(self, df):
        return df


class ThreeSlotStrategy(BaseStrategy):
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
def _allocator_env(**overrides: str):
    values = {
        "ALLOW_MISSING_STOCK_DATA": "0",
        "CLEAR_OUTPUTS": "0",
        "EXEC_ALLOW_INTRADAY": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "0",
        "FAST_PIPELINE": "1",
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
    values.update(overrides)
    with temporary_env(values):
        yield


def _price_frame(
    code: str,
    trade_days: list[pd.Timestamp],
    *,
    directions: list[str] | None = None,
    volumes: list[float] | None = None,
) -> pd.DataFrame:
    row_count = len(trade_days)
    return pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": [code] * row_count,
            "open": [10.0] * row_count,
            "close": [10.2] * row_count,
            "high": [10.5] * row_count,
            "low": [9.5] * row_count,
            "direction": directions if directions is not None else [""] * row_count,
            "volume": volumes if volumes is not None else [1000.0] * row_count,
        }
    )


def _allocate(
    *,
    strategy: BaseStrategy,
    signal_df: pd.DataFrame,
    price_frames: dict[str, pd.DataFrame],
    trade_days: list[pd.Timestamp],
) -> AllocationBuildResult:
    cfg = get_config()
    return build_trade_segments(
        signal_df=signal_df,
        price_frames=price_frames,
        trade_days=trade_days,
        trade_func=strategy.trade_function,
        execution_policy=get_execution_policy(cfg),
        cfg=cfg,
        spec=get_strategy_spec(module=strategy),
    )


def _assert_output_contract(result: AllocationBuildResult, *, slot_keys: list[str]) -> None:
    assert isinstance(result, AllocationBuildResult)
    assert list(result.trading_dfs) == slot_keys
    for frame in result.trading_dfs.values():
        assert frame.columns.tolist() == OUTPUT_COLUMNS
        assert pd.DatetimeIndex(frame["trade_date"]).is_monotonic_increasing


def _timeline(frame: pd.DataFrame) -> list[tuple[str, str | None, str | None]]:
    rows: list[tuple[str, str | None, str | None]] = []
    for trade_date, stock_code, direction in frame[
        ["trade_date", "stock_code", "direction"]
    ].itertuples(index=False, name=None):
        rows.append(
            (
                pd.Timestamp(trade_date).strftime("%Y-%m-%d"),
                None if pd.isna(stock_code) else str(stock_code),
                None if pd.isna(direction) else str(direction),
            )
        )
    return rows


@pytest.mark.parametrize(
    ("fallback", "expected_entries", "expected_counts", "expected_summary"),
    [
        (
            "strict",
            {"df_1_1": ["A1.SZ"], "df_1_2": ["B1.SZ"], "df_1_3": []},
            (1, 1, 0),
            "滚动分散约束结果：group_by=cluster_id，max_per_group_per_day=1，"
            "fallback=strict，分组限额递延 1，严格拒绝 1。",
        ),
        (
            "relax",
            {"df_1_1": ["A1.SZ"], "df_1_2": ["B1.SZ"], "df_1_3": ["A2.SZ"]},
            (1, 0, 1),
            "滚动分散约束结果：group_by=cluster_id，max_per_group_per_day=1，"
            "fallback=relax，分组限额递延 1，放宽回补 1。",
        ),
    ],
    ids=["strict-reject", "relax-backfill"],
)
def test_group_cap_characterizes_priority_fallback_and_diagnostics(
    fallback: str,
    expected_entries: dict[str, list[str]],
    expected_counts: tuple[int, int, int],
    expected_summary: str,
) -> None:
    trade_days = pd.date_range("2024-01-02", periods=4, freq="D").tolist()
    signal_df = pd.DataFrame(
        [
            {
                "trade_date": trade_days[0],
                "stock_code": "B1.SZ",
                "direction": "buy",
                "score": 1.0,
                "cluster_id": "beta",
            },
            {
                "trade_date": trade_days[0],
                "stock_code": "A2.SZ",
                "direction": "buy",
                "score": 2.0,
                "cluster_id": "alpha",
            },
            {
                "trade_date": trade_days[0],
                "stock_code": "A1.SZ",
                "direction": "buy",
                "score": 3.0,
                "cluster_id": "alpha",
            },
        ]
    )
    price_frames = {
        code: _price_frame(code, trade_days, directions=["buy", "", "sell", ""])
        for code in ["A1.SZ", "A2.SZ", "B1.SZ"]
    }

    with _allocator_env(
        PORTFOLIO_DIVERSIFY_GROUP_BY="cluster_id",
        PORTFOLIO_ENABLE_GROUP_DIVERSIFY="1",
        PORTFOLIO_GROUP_CAP_FALLBACK=fallback,
        PORTFOLIO_MAX_PER_GROUP_PER_DAY="1",
    ):
        with patch("backtest.allocation.allocator.log_info") as log_info:
            result = _allocate(
                strategy=ThreeSlotStrategy(),
                signal_df=signal_df,
                price_frames=price_frames,
                trade_days=trade_days,
            )

    _assert_output_contract(result, slot_keys=["df_1_1", "df_1_2", "df_1_3"])
    assert {
        key: frame.loc[frame["direction"].eq("buy"), "stock_code"].tolist()
        for key, frame in result.trading_dfs.items()
    } == expected_entries
    assert result.diagnostics is not None
    assert (
        result.diagnostics["group_cap_deferred"],
        result.diagnostics["group_cap_strict_reject"],
        result.diagnostics["group_cap_relax_assign"],
    ) == expected_counts
    assert expected_summary in [call.args[0] for call in log_info.call_args_list]


def test_reentry_preserves_slot_ownership_and_stable_candidate_order() -> None:
    trade_days = pd.date_range("2024-02-01", periods=5, freq="D").tolist()
    signal_df = pd.DataFrame(
        [
            {"trade_date": trade_days[2], "stock_code": "D.SZ", "direction": "buy", "score": 1.0},
            {"trade_date": trade_days[0], "stock_code": "B.SZ", "direction": "buy", "score": 3.0},
            {"trade_date": trade_days[1], "stock_code": "IGNORED.SZ", "direction": "buy", "score": 9.0},
            {"trade_date": trade_days[2], "stock_code": "C.SZ", "direction": "buy", "score": 2.0},
            {"trade_date": trade_days[0], "stock_code": "A.SZ", "direction": "buy", "score": 4.0},
        ]
    )
    price_frames = {
        "A.SZ": _price_frame("A.SZ", trade_days, directions=["buy", "", "sell", "", ""]),
        "B.SZ": _price_frame("B.SZ", trade_days, directions=["buy", "", "sell", "", ""]),
        "C.SZ": _price_frame("C.SZ", trade_days, directions=["", "", "buy", "", ""]),
        "D.SZ": _price_frame("D.SZ", trade_days, directions=["", "", "buy", "", ""]),
    }

    with _allocator_env():
        result = _allocate(
            strategy=TwoSlotStrategy(),
            signal_df=signal_df,
            price_frames=price_frames,
            trade_days=trade_days,
        )

    _assert_output_contract(result, slot_keys=["df_1_1", "df_1_2"])
    assert _timeline(result.trading_dfs["df_1_1"]) == [
        ("2024-02-01", "A.SZ", "buy"),
        ("2024-02-02", "A.SZ", ""),
        ("2024-02-03", "A.SZ", "sell"),
        ("2024-02-03", "C.SZ", "buy"),
        ("2024-02-04", "C.SZ", ""),
        ("2024-02-05", "C.SZ", "sell"),
    ]
    assert _timeline(result.trading_dfs["df_1_2"]) == [
        ("2024-02-01", "B.SZ", "buy"),
        ("2024-02-02", "B.SZ", ""),
        ("2024-02-03", "B.SZ", "sell"),
        ("2024-02-03", "D.SZ", "buy"),
        ("2024-02-04", "D.SZ", ""),
        ("2024-02-05", "D.SZ", "sell"),
    ]
    assert result.diagnostics == {
        "input_signal_rows": 5,
        "prepared_signal_rows": 5,
        "trade_day_count": 5,
        "slot_count": 2,
        "buy_timing": "next_open",
        "sell_timing": "signal_close",
        "skip_missing_price": 0,
        "skip_no_next_bar": 0,
        "skip_no_trade": 0,
        "skip_limit": 0,
        "warn_missing_price": 0,
        "group_cap_deferred": 0,
        "group_cap_strict_reject": 0,
        "group_cap_relax_assign": 0,
    }


def test_constraint_fallback_records_no_next_bar_and_suspended_volume_reasons() -> None:
    trade_days = pd.date_range("2024-03-01", periods=3, freq="D").tolist()
    signal_df = pd.DataFrame(
        [
            {"trade_date": trade_days[0], "stock_code": "VALID.SZ", "direction": "buy", "score": 1.0},
            {"trade_date": trade_days[0], "stock_code": "HALTED.SZ", "direction": "buy", "score": 2.0},
            {"trade_date": trade_days[0], "stock_code": "NO_NEXT.SZ", "direction": "buy", "score": 3.0},
        ]
    )
    price_frames = {
        "NO_NEXT.SZ": _price_frame("NO_NEXT.SZ", trade_days[:1], directions=["buy"]),
        "HALTED.SZ": _price_frame(
            "HALTED.SZ",
            trade_days,
            directions=["buy", "", "sell"],
            volumes=[1000.0, 0.0, 1000.0],
        ),
        "VALID.SZ": _price_frame("VALID.SZ", trade_days, directions=["buy", "", "sell"]),
    }

    with _allocator_env(TC_NO_TRADE_DAY="1"):
        with patch("backtest.allocation.allocator.log_info") as log_info:
            result = _allocate(
                strategy=OneSlotStrategy(),
                signal_df=signal_df,
                price_frames=price_frames,
                trade_days=trade_days,
            )

    _assert_output_contract(result, slot_keys=["df_1_1"])
    assert _timeline(result.trading_dfs["df_1_1"]) == [
        ("2024-03-01", "VALID.SZ", "buy"),
        ("2024-03-02", "VALID.SZ", ""),
        ("2024-03-03", "VALID.SZ", "sell"),
    ]
    assert result.diagnostics is not None
    assert result.diagnostics["skip_no_next_bar"] == 1
    assert result.diagnostics["skip_no_trade"] == 1
    assert result.diagnostics["skip_missing_price"] == 0
    assert "滚动分配约束结果：无next_bar 1，停牌/无量 1。" in [
        call.args[0] for call in log_info.call_args_list
    ]


def test_window_end_filters_unexecutable_signal_and_forces_segment_exit() -> None:
    trade_days = pd.date_range("2024-04-01", periods=3, freq="D").tolist()
    signal_df = pd.DataFrame(
        [
            {"trade_date": trade_days[-1], "stock_code": "TOO_LATE.SZ", "direction": "buy", "score": 2.0},
            {"trade_date": trade_days[-2], "stock_code": "ACTIVE.SZ", "direction": "buy", "score": 1.0},
        ]
    )
    later_price_days = trade_days + [pd.Timestamp("2024-04-04")]
    price_frames = {
        "ACTIVE.SZ": _price_frame("ACTIVE.SZ", later_price_days),
        "TOO_LATE.SZ": _price_frame("TOO_LATE.SZ", later_price_days),
    }

    with _allocator_env():
        with patch("backtest.allocation.allocator.log_warn") as log_warn:
            result = _allocate(
                strategy=OneSlotStrategy(),
                signal_df=signal_df,
                price_frames=price_frames,
                trade_days=trade_days,
            )

    _assert_output_contract(result, slot_keys=["df_1_1"])
    assert _timeline(result.trading_dfs["df_1_1"]) == [
        ("2024-04-01", None, None),
        ("2024-04-02", "ACTIVE.SZ", "buy"),
        ("2024-04-03", "ACTIVE.SZ", "sell"),
    ]
    assert result.diagnostics is not None
    assert result.diagnostics["input_signal_rows"] == 2
    assert result.diagnostics["prepared_signal_rows"] == 1
    assert [call.args[0] for call in log_warn.call_args_list] == [
        "窗口末日信号无法 next_open 执行：已过滤 1 条 trade_date=2024-04-03。"
    ]
