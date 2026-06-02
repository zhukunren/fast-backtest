"""
Signal/state-machine helpers for the single-stock backtest pipeline.
"""
from __future__ import annotations

from collections.abc import Mapping
import time

import numpy as np
import pandas as pd

from core.dataframe_schema import normalize_trade_output
from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.exceptions import DataValidationError, StrategyError
from core.invariants import ensure_trade_date_normalized
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR
from core.strategy_spec import StrategySpec
from backtest.trade_state_machine import apply_trade_state_machine as _apply_trade_state_machine

from .execution_semantics import resolve_execution_semantics


def _canonicalize_raw_signal_cols(df_in: pd.DataFrame) -> pd.DataFrame:
    signal_cols = {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}
    out_df = df_in
    for col in list(out_df.columns):
        low = str(col).lower()
        if low in signal_cols and col != low:
            if low in out_df.columns:
                out_df = out_df.drop(columns=[col])
            else:
                out_df = out_df.rename(columns={col: low})
    return out_df


def _validate_trade_frame_contract(df: pd.DataFrame, *, stock_code: str) -> pd.DataFrame:
    if df is None or df.empty:
        raise DataValidationError(f"{stock_code}: trade_function 返回空 DataFrame。")

    required_cols = {COL_TRADE_DATE, COL_STOCK_CODE, "open", "high", "low", "close"}
    missing = required_cols - set(df.columns)
    if missing:
        raise DataValidationError(f"{stock_code}: trade_function 输出缺少价格列 {sorted(missing)}。")

    out = df
    td = out[COL_TRADE_DATE]
    if not pd.api.types.is_datetime64_any_dtype(td):
        out = ensure_trade_date_normalized(df, col=COL_TRADE_DATE)
        td = out[COL_TRADE_DATE]

    if td.isna().any():
        bad = out.loc[td.isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: trade_date 存在 NaT（示例：{bad}）。")
    if not td.is_monotonic_increasing:
        raise DataValidationError(f"{stock_code}: trade_function 输出必须按 trade_date 升序。")
    if td.duplicated().any():
        dup = out.loc[td.duplicated(), [COL_TRADE_DATE]].head(5).to_dict(orient="records")
        raise DataValidationError(f"{stock_code}: trade_date 存在重复（示例：{dup}）。")
    return out


def _attach_signal_payload_industry(
    signal_payload: pd.DataFrame,
    *,
    stock_industry_map: Mapping[str, object] | None = None,
) -> pd.DataFrame:
    if (
        stock_industry_map is None
        or signal_payload.empty
        or "industry" in signal_payload.columns
        or COL_STOCK_CODE not in signal_payload.columns
    ):
        return signal_payload

    stock_codes = signal_payload[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    out = signal_payload.copy()
    out["industry"] = stock_codes.map(stock_industry_map)
    return out


def _build_signal_payload(
    df: pd.DataFrame,
    spec: StrategySpec,
    *,
    stock_industry_map: Mapping[str, object] | None = None,
    include_signal_df: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    empty_df = df.iloc[0:0]
    if {SIGNAL_COL_BUY, SIGNAL_COL_SELL}.issubset(df.columns):
        buy_mask = df[SIGNAL_COL_BUY].fillna(False).to_numpy(dtype=bool)
        sell_mask = df[SIGNAL_COL_SELL].fillna(False).to_numpy(dtype=bool)
    else:
        dir_series = df[SIGNAL_COL_DIRECTION]
        buy_mask = dir_series.eq(DIRECTION_BUY).to_numpy(dtype=bool, copy=False)
        sell_mask = dir_series.eq(DIRECTION_SELL).to_numpy(dtype=bool, copy=False)

    signal_mask = buy_mask | sell_mask
    signal_pos = np.flatnonzero(signal_mask)
    if signal_pos.size == 0:
        return empty_df, empty_df

    signal_df = df.iloc[signal_pos] if include_signal_df else df.iloc[signal_pos[:1]]

    buy_pos = np.flatnonzero(buy_mask)
    buy_payload_df = df.iloc[buy_pos] if buy_pos.size else empty_df

    sig_cols: list[str] = []
    for col in [COL_TRADE_DATE, COL_STOCK_CODE, SIGNAL_COL_DIRECTION]:
        if col in buy_payload_df.columns and col not in sig_cols:
            sig_cols.append(col)
    if "time_ok" in buy_payload_df.columns and "time_ok" not in sig_cols:
        sig_cols.append("time_ok")
    for col, _asc in spec.sort_spec:
        if col in buy_payload_df.columns and col not in sig_cols:
            sig_cols.append(col)
    extra_cols = [col for col in buy_payload_df.columns if col not in sig_cols]
    signal_payload = buy_payload_df.loc[:, sig_cols + extra_cols]
    signal_payload = _attach_signal_payload_industry(
        signal_payload,
        stock_industry_map=stock_industry_map,
    )
    signal_payload.attrs[SIGNAL_NORMALIZED_ATTR] = True
    signal_payload.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True
    return signal_df, signal_payload


def _apply_trade_func_and_state_machine(
    df: pd.DataFrame,
    *,
    trade_func: callable,
    spec,
    execution_policy=None,
    shift_t1_sell: bool | None = None,
    allow_terminal_buy: bool | None = None,
    cfg=None,
    stock_code: str,
    offset_days: int,
    start_eval: pd.Timestamp | None,
    end_eval: pd.Timestamp | None,
    aggregate_t1_stats: bool = True,
) -> tuple[pd.DataFrame | None, float, float, dict, str | None]:
    t1_stats = {"shift": 0, "shift_fail": 0}
    collect_t1_stats = bool(aggregate_t1_stats)
    reset_t1_stats = None
    get_t1_stats = None
    if collect_t1_stats:
        try:
            from backtest.trade_state_machine import get_t1_stats, reset_t1_stats
        except Exception:
            reset_t1_stats = None
            get_t1_stats = None

    if reset_t1_stats is not None:
        reset_t1_stats()
    t_trade_start = time.perf_counter()
    try:
        df = trade_func(df)
    except Exception as exc:
        raise StrategyError(f"{stock_code}: trade_function 执行失败: {exc}") from exc
    t_trade_func_sec = time.perf_counter() - t_trade_start
    if df is None or df.empty:
        return None, t_trade_func_sec, 0.0, t1_stats, "trade_func_empty"

    df = _canonicalize_raw_signal_cols(df)
    df = _validate_trade_frame_contract(df, stock_code=stock_code)

    eval_mask = None
    if offset_days > 0 and COL_TRADE_DATE in df.columns and start_eval is not None:
        eval_mask = (df[COL_TRADE_DATE] >= start_eval) & (df[COL_TRADE_DATE] <= end_eval)

    if not {SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW}.issubset(df.columns):
        raise DataValidationError(f"{stock_code}: 策略必须输出 {SIGNAL_COL_BUY_RAW}/{SIGNAL_COL_SELL_RAW}（小写）")

    buy_raw = df[SIGNAL_COL_BUY_RAW].fillna(False).to_numpy(dtype=bool)
    sell_raw = df[SIGNAL_COL_SELL_RAW].fillna(False).to_numpy(dtype=bool)

    if getattr(spec, "use_index_timing", False) and "time_ok" in df.columns:
        time_ok_mask = df["time_ok"].fillna(False).to_numpy(dtype=bool)
        if len(time_ok_mask) != len(buy_raw):
            raise DataValidationError(f"{stock_code}: time_ok 长度与信号不一致（{len(time_ok_mask)} vs {len(buy_raw)}）。")
        buy_raw = np.logical_and(buy_raw, time_ok_mask)

    if execution_policy is not None:
        semantics = resolve_execution_semantics(execution_policy)
        resolved_shift_t1_sell = semantics.shift_t1_sell if shift_t1_sell is None else bool(shift_t1_sell)
        resolved_allow_terminal_buy = (
            semantics.allow_terminal_buy if allow_terminal_buy is None else bool(allow_terminal_buy)
        )
    else:
        resolved_shift_t1_sell = bool(shift_t1_sell)
        resolved_allow_terminal_buy = bool(allow_terminal_buy)

    if reset_t1_stats is not None:
        reset_t1_stats()
    if eval_mask is not None:
        inside = eval_mask.to_numpy(dtype=bool)
        buy_raw = np.logical_and(buy_raw, inside)
        sell_raw = np.logical_and(sell_raw, inside)
        if not resolved_allow_terminal_buy:
            end_mask = (df[COL_TRADE_DATE] == end_eval).to_numpy(dtype=bool)
            buy_raw = np.logical_and(buy_raw, ~end_mask)

    code_val = str(df[COL_STOCK_CODE].iloc[0]) if COL_STOCK_CODE in df.columns and len(df) > 0 else ""
    t_state_start = time.perf_counter()
    buy_trade, sell_trade = _apply_trade_state_machine(
        buy_raw,
        sell_raw,
        trade_dates=None,
        stock_code=code_val,
        print_on_shift=False,
        shift_t1_sell=resolved_shift_t1_sell,
        allow_terminal_buy=resolved_allow_terminal_buy,
        aggregate_t1_stats=collect_t1_stats,
        cfg=cfg,
    )
    t_state_machine_sec = time.perf_counter() - t_state_start

    df[SIGNAL_COL_BUY_RAW] = buy_raw
    df[SIGNAL_COL_SELL_RAW] = sell_raw
    df[SIGNAL_COL_BUY] = buy_trade
    df[SIGNAL_COL_SELL] = sell_trade
    direction_arr = np.full(len(df), "", dtype=object)
    direction_arr[buy_trade] = DIRECTION_BUY
    direction_arr[sell_trade] = DIRECTION_SELL
    df[SIGNAL_COL_DIRECTION] = direction_arr

    if eval_mask is not None:
        df = df.loc[eval_mask].copy()
        if df.empty:
            return None, t_trade_func_sec, t_state_machine_sec, t1_stats, "trade_func_empty"

    if get_t1_stats is not None:
        t1_stats = get_t1_stats()

    df = normalize_trade_output(
        df,
        sort_spec=spec.sort_spec,
        assume_signal_normalized=True,
        apply_timing_in_trade_function=bool(getattr(getattr(cfg, "run", None), "apply_timing_in_trade_function", False)),
        use_index_timing=bool(getattr(spec, "use_index_timing", False)),
        use_board_timing=bool(getattr(spec, "use_board_timing", False)),
    )

    sort_cols = [col for col, _asc in spec.sort_spec if col and str(col).lower() not in {COL_TRADE_DATE}]
    missing_cols = [col for col in sort_cols if col not in df.columns]
    if missing_cols:
        raise DataValidationError(f"{stock_code}: 缺少 TopN 排序列 {missing_cols}")
    df.attrs[SIGNAL_NORMALIZED_ATTR] = True
    df.attrs[SIGNAL_SORTED_DATE_CODE_ATTR] = True

    return df, t_trade_func_sec, t_state_machine_sec, t1_stats, None


__all__ = [
    "_apply_trade_func_and_state_machine",
    "_build_signal_payload",
]
