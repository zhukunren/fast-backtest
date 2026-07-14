from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from config import get_session_config
from backtest.engine_one_stock_signals import _apply_trade_func_and_state_machine, _build_signal_payload
from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL_RAW,
)
from core.execution_policy import ExecutionPolicy


pytestmark = pytest.mark.unit


def _base_price_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            COL_TRADE_DATE: pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            COL_STOCK_CODE: ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 11.0, 12.0],
            "high": [10.5, 11.5, 12.5],
            "low": [9.5, 10.5, 11.5],
            "close": [10.2, 11.2, 12.2],
            "volume": [1000.0, 1100.0, 1200.0],
        }
    )


def _trade_func(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[SIGNAL_COL_BUY_RAW] = pd.Series([True, True, False], index=out.index, dtype=bool)
    out[SIGNAL_COL_SELL_RAW] = pd.Series([False, False, True], index=out.index, dtype=bool)
    out["score"] = [1.0, 2.0, 3.0]
    return out


def test_apply_trade_func_binds_worker_session_config() -> None:
    cfg = SimpleNamespace(
        run=SimpleNamespace(apply_timing_in_trade_function=False),
        marker="worker-config",
    )
    seen: list[object] = []

    def trade_func(df: pd.DataFrame) -> pd.DataFrame:
        seen.append(get_session_config())
        return _trade_func(df)

    out_df, _trade_sec, _state_sec, _t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        _base_price_df(),
        trade_func=trade_func,
        spec=SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False),
        cfg=cfg,
        stock_code="AAA.SZ",
        offset_days=0,
        start_eval=None,
        end_eval=None,
        shift_t1_sell=False,
        aggregate_t1_stats=False,
    )

    assert skip_reason is None
    assert out_df is not None
    assert seen == [cfg]


def test_apply_trade_func_and_state_machine_handles_copy_on_write_raw_signals():
    if not hasattr(pd.options.mode, "copy_on_write"):
        pytest.skip("pandas copy_on_write option is unavailable")

    old_copy_on_write = bool(pd.options.mode.copy_on_write)
    pd.options.mode.copy_on_write = True
    try:
        out_df, _trade_sec, _state_sec, _t1_stats, skip_reason = _apply_trade_func_and_state_machine(
            _base_price_df(),
            trade_func=_trade_func,
            spec=SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False),
            cfg=SimpleNamespace(run=SimpleNamespace(apply_timing_in_trade_function=False)),
            stock_code="AAA.SZ",
            offset_days=1,
            start_eval=pd.Timestamp("2024-01-02"),
            end_eval=pd.Timestamp("2024-01-03"),
            shift_t1_sell=False,
            aggregate_t1_stats=False,
        )
    finally:
        pd.options.mode.copy_on_write = old_copy_on_write

    assert skip_reason is None
    assert out_df is not None
    assert out_df[COL_TRADE_DATE].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert out_df[SIGNAL_COL_BUY_RAW].tolist() == [True, False]
    assert out_df[SIGNAL_COL_SELL_RAW].tolist() == [False, True]
    assert out_df[SIGNAL_COL_DIRECTION].tolist() == [DIRECTION_BUY, DIRECTION_SELL]


def test_apply_trade_func_keeps_consecutive_buy_candidates_before_topn() -> None:
    def trade_func_repeated_buy(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out[SIGNAL_COL_BUY_RAW] = pd.Series([True, True, False], index=out.index, dtype=bool)
        out[SIGNAL_COL_SELL_RAW] = pd.Series([False, False, True], index=out.index, dtype=bool)
        out["score"] = [3.0, 2.0, 1.0]
        return out

    out_df, _trade_sec, _state_sec, _t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        _base_price_df(),
        trade_func=trade_func_repeated_buy,
        spec=SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False),
        cfg=SimpleNamespace(run=SimpleNamespace(apply_timing_in_trade_function=False)),
        stock_code="AAA.SZ",
        offset_days=0,
        start_eval=None,
        end_eval=None,
        shift_t1_sell=False,
        aggregate_t1_stats=False,
    )

    assert skip_reason is None
    assert out_df is not None
    assert out_df[SIGNAL_COL_BUY_RAW].tolist() == [True, True, False]
    assert out_df[SIGNAL_COL_SELL_RAW].tolist() == [False, False, True]
    assert out_df[SIGNAL_COL_DIRECTION].tolist() == [DIRECTION_BUY, DIRECTION_BUY, DIRECTION_SELL]


def test_signal_payload_marks_buy_candidate_when_same_row_has_sell_event() -> None:
    def trade_func_buy_and_sell_same_row(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out[SIGNAL_COL_BUY_RAW] = pd.Series([True, True, False], index=out.index, dtype=bool)
        out[SIGNAL_COL_SELL_RAW] = pd.Series([False, True, False], index=out.index, dtype=bool)
        out["score"] = [3.0, 2.0, 1.0]
        return out

    out_df, _trade_sec, _state_sec, _t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        _base_price_df(),
        trade_func=trade_func_buy_and_sell_same_row,
        spec=SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False),
        cfg=SimpleNamespace(run=SimpleNamespace(apply_timing_in_trade_function=False)),
        stock_code="AAA.SZ",
        offset_days=0,
        start_eval=None,
        end_eval=None,
        shift_t1_sell=False,
        aggregate_t1_stats=False,
    )

    assert skip_reason is None
    assert out_df is not None
    assert out_df[SIGNAL_COL_DIRECTION].tolist() == [DIRECTION_BUY, DIRECTION_SELL, ""]

    _signal_df, payload = _build_signal_payload(
        out_df,
        SimpleNamespace(sort_spec=[("score", False)]),
    )

    assert payload[COL_TRADE_DATE].tolist() == [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02")]
    assert payload[SIGNAL_COL_DIRECTION].tolist() == [DIRECTION_BUY, DIRECTION_BUY]


def test_apply_trade_func_and_state_machine_keeps_terminal_buy_for_signal_close():
    def trade_func_terminal_buy(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out[SIGNAL_COL_BUY_RAW] = pd.Series([False, False, True], index=out.index, dtype=bool)
        out[SIGNAL_COL_SELL_RAW] = pd.Series([False, False, False], index=out.index, dtype=bool)
        out["score"] = [0.0, 0.0, 1.0]
        return out

    out_df, _trade_sec, _state_sec, _t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        _base_price_df(),
        trade_func=trade_func_terminal_buy,
        spec=SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False),
        cfg=SimpleNamespace(run=SimpleNamespace(apply_timing_in_trade_function=False)),
        stock_code="AAA.SZ",
        offset_days=0,
        start_eval=None,
        end_eval=None,
        shift_t1_sell=False,
        allow_terminal_buy=True,
        aggregate_t1_stats=False,
    )

    assert skip_reason is None
    assert out_df is not None
    assert out_df[SIGNAL_COL_BUY_RAW].tolist() == [False, False, True]
    assert out_df[SIGNAL_COL_SELL_RAW].tolist() == [False, False, False]
    assert out_df[SIGNAL_COL_DIRECTION].tolist() == ["", "", DIRECTION_BUY]


def test_apply_trade_func_and_state_machine_keeps_eval_window_terminal_buy_for_signal_close():
    def trade_func_terminal_buy(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out[SIGNAL_COL_BUY_RAW] = pd.Series([False, False, True], index=out.index, dtype=bool)
        out[SIGNAL_COL_SELL_RAW] = pd.Series([False, False, False], index=out.index, dtype=bool)
        out["score"] = [0.0, 0.0, 1.0]
        return out

    policy = ExecutionPolicy(
        buy_timing="signal_close",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    out_df, _trade_sec, _state_sec, _t1_stats, skip_reason = _apply_trade_func_and_state_machine(
        _base_price_df(),
        trade_func=trade_func_terminal_buy,
        spec=SimpleNamespace(sort_spec=[("score", False)], use_index_timing=False),
        cfg=SimpleNamespace(run=SimpleNamespace(apply_timing_in_trade_function=False)),
        stock_code="AAA.SZ",
        offset_days=1,
        start_eval=pd.Timestamp("2024-01-02"),
        end_eval=pd.Timestamp("2024-01-03"),
        execution_policy=policy,
        aggregate_t1_stats=False,
    )

    assert skip_reason is None
    assert out_df is not None
    assert out_df[COL_TRADE_DATE].dt.strftime("%Y%m%d").tolist() == ["20240102", "20240103"]
    assert out_df[SIGNAL_COL_BUY_RAW].tolist() == [False, True]
    assert out_df[SIGNAL_COL_SELL_RAW].tolist() == [False, False]
    assert out_df[SIGNAL_COL_DIRECTION].tolist() == ["", DIRECTION_BUY]
