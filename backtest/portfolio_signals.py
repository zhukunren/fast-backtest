"""
Shared signal canonicalization for portfolio-stage runners.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE, SIGNAL_COL_DIRECTION
from core.exceptions import DataValidationError
from core.invariants import assert_direction_values
from core.normalizers import dedup_by_date_code, normalize_direction_series
from core.schema import SIGNAL_NORMALIZED_ATTR, SIGNAL_SORTED_DATE_CODE_ATTR

from .allocation.candidates import load_candidate_signals
from .trade_calendar import normalize_trade_days_index


_SOURCE_PRIORITY_COL = "_portfolio_signal_source_priority"


@dataclass(frozen=True, slots=True)
class PreparedPortfolioSignals:
    signal_df: pd.DataFrame
    trade_days_idx: pd.DatetimeIndex
    sort_cols: list[str]
    sort_asc: list[bool]
    end_day_filtered_topn: int = 0
    end_day_filtered_candidate: int = 0


def _build_sort_spec(spec) -> tuple[list[str], list[bool]]:
    if spec is None:
        raise DataValidationError("portfolio signal preparation 需要显式传入 spec。")

    sort_cols = [COL_TRADE_DATE]
    sort_asc = [True]
    for col, asc in spec.sort_spec:
        if not col:
            continue
        if str(col).lower() == COL_TRADE_DATE:
            continue
        sort_cols.append(str(col))
        sort_asc.append(bool(asc))
    if len(sort_cols) <= 1:
        raise DataValidationError("TopN 排序列为空：请在策略中提供 rank/score 等排序字段。")
    if COL_STOCK_CODE not in sort_cols:
        sort_cols.append(COL_STOCK_CODE)
        sort_asc.append(True)
    return sort_cols, sort_asc


def _normalize_primary_signal_df(
    signal_df: pd.DataFrame,
    *,
    sort_cols: list[str],
    sort_asc: list[bool],
) -> pd.DataFrame:
    if signal_df is None or signal_df.empty:
        raise DataValidationError("未提供 signal_df：请使用 run_signal_pipeline(return_data=True) 传入本次回测的 TopN。")
    if not {COL_TRADE_DATE, COL_STOCK_CODE}.issubset(signal_df.columns):
        raise DataValidationError("传入的 signal_df 缺少必要列（trade_date/stock_code）。")

    signal_attrs = signal_df.attrs
    assume_normalized = bool(signal_attrs.get(SIGNAL_NORMALIZED_ATTR, False))
    assume_sorted_date_code = bool(signal_attrs.get(SIGNAL_SORTED_DATE_CODE_ATTR, False))
    out = signal_df

    if not pd.api.types.is_datetime64_any_dtype(out[COL_TRADE_DATE]):
        out = out.copy()
        out[COL_TRADE_DATE] = pd.to_datetime(out[COL_TRADE_DATE], errors="raise").dt.normalize()
        assume_normalized = False
        assume_sorted_date_code = False
    if out[COL_TRADE_DATE].isna().any():
        raise DataValidationError("TopN 信号存在无法解析的 trade_date（请检查 merged_signals.csv / signal_df）。")

    if SIGNAL_COL_DIRECTION in out.columns and not assume_normalized:
        if out is signal_df:
            out = out.copy()
        out[SIGNAL_COL_DIRECTION] = normalize_direction_series(out[SIGNAL_COL_DIRECTION])
        assert_direction_values(out, col=SIGNAL_COL_DIRECTION)

    if not assume_normalized:
        if out is signal_df:
            out = out.copy()
        out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip()
        if (out[COL_STOCK_CODE] == "").any():
            raise DataValidationError("TopN 信号存在空 stock_code（请检查 merged_signals.csv / signal_df）。")
    elif not isinstance(out.index, pd.RangeIndex):
        out = out.reset_index(drop=True)

    missing = [col for col in sort_cols if col not in out.columns]
    if missing:
        raise DataValidationError(
            f"TopN 信号缺少排序列 {missing}，无法稳定分配滚动持仓。"
            "请在 merged_signals.csv / signal_df 保留排序字段。"
        )

    if not (assume_normalized and assume_sorted_date_code):
        out = out.sort_values(sort_cols, ascending=sort_asc, kind="mergesort").reset_index(drop=True)
        if not out[COL_TRADE_DATE].is_monotonic_increasing:
            raise AssertionError("signal_df trade_date 未按升序排列")
    if out.duplicated([COL_TRADE_DATE, COL_STOCK_CODE]).any():
        dup = (
            out.loc[out.duplicated([COL_TRADE_DATE, COL_STOCK_CODE]), [COL_TRADE_DATE, COL_STOCK_CODE]]
            .head(5)
            .to_dict(orient="records")
        )
        raise DataValidationError(f"signal_df trade_date+stock_code 存在重复: {dup}")
    return out


def _filter_end_day_signals(
    df: pd.DataFrame | None,
    *,
    last_trade_date: pd.Timestamp,
    buy_timing: str,
) -> tuple[pd.DataFrame | None, int]:
    if df is None or df.empty or buy_timing != "next_open":
        return df, 0
    last_mask = df[COL_TRADE_DATE].eq(last_trade_date)
    dropped = int(last_mask.sum())
    if dropped <= 0:
        return df, 0
    return df.loc[~last_mask].reset_index(drop=True), dropped


def _validate_signal_days(
    signal_df: pd.DataFrame,
    *,
    trade_days_idx: pd.DatetimeIndex,
) -> None:
    if signal_df.empty:
        return
    signal_days_idx = pd.DatetimeIndex(signal_df[COL_TRADE_DATE]).normalize()
    missing_signal_days = signal_days_idx.difference(trade_days_idx)
    if len(missing_signal_days) > 0:
        sample = [pd.Timestamp(day).strftime("%Y-%m-%d") for day in missing_signal_days[:5]]
        raise DataValidationError(f"signal_df 存在不在 trade_days 中的日期：{sample}")


def prepare_portfolio_signals(
    signal_df: pd.DataFrame,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame,
    *,
    spec,
    cfg,
    candidate_df: pd.DataFrame | None = None,
    fast_pipeline: bool,
    buy_timing: str,
) -> PreparedPortfolioSignals:
    sort_cols, sort_asc = _build_sort_spec(spec)
    primary_df = _normalize_primary_signal_df(signal_df, sort_cols=sort_cols, sort_asc=sort_asc)

    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")
    if trade_days_idx.empty:
        raise DataValidationError("trade_days 过滤后为空：请检查传入的 trade_days 是否覆盖信号日期范围。")
    last_trade_date = pd.Timestamp(trade_days_idx[-1]).normalize()

    _validate_signal_days(primary_df, trade_days_idx=trade_days_idx)
    primary_df, end_day_filtered_topn = _filter_end_day_signals(
        primary_df,
        last_trade_date=last_trade_date,
        buy_timing=buy_timing,
    )

    candidate_df = load_candidate_signals(
        sort_cols=sort_cols,
        sort_asc=sort_asc,
        candidate_df=candidate_df,
        cfg=cfg,
        fast_pipeline=fast_pipeline,
        signal_dir=cfg.paths.signal_data,
    )
    candidate_df, end_day_filtered_candidate = _filter_end_day_signals(
        candidate_df,
        last_trade_date=last_trade_date,
        buy_timing=buy_timing,
    )

    if candidate_df is not None and not candidate_df.empty:
        primary_df = primary_df.copy()
        primary_df[_SOURCE_PRIORITY_COL] = 0
        candidate_df = candidate_df.copy()
        candidate_df[_SOURCE_PRIORITY_COL] = 1
        merged_sort_cols = [COL_TRADE_DATE, _SOURCE_PRIORITY_COL] + [col for col in sort_cols if col != COL_TRADE_DATE]
        merged_sort_asc = [True, True] + [asc for col, asc in zip(sort_cols, sort_asc) if col != COL_TRADE_DATE]
        merged_df = pd.concat([primary_df, candidate_df], ignore_index=True, sort=False)
        merged_df = dedup_by_date_code(
            merged_df,
            date_col=COL_TRADE_DATE,
            code_col=COL_STOCK_CODE,
            keep="first",
            sort_cols=merged_sort_cols,
            sort_asc=merged_sort_asc,
        ).drop(columns=[_SOURCE_PRIORITY_COL], errors="ignore")
    else:
        merged_df = primary_df if isinstance(primary_df.index, pd.RangeIndex) else primary_df.reset_index(drop=True)

    _validate_signal_days(merged_df, trade_days_idx=trade_days_idx)
    return PreparedPortfolioSignals(
        signal_df=merged_df,
        trade_days_idx=trade_days_idx,
        sort_cols=sort_cols,
        sort_asc=sort_asc,
        end_day_filtered_topn=end_day_filtered_topn,
        end_day_filtered_candidate=end_day_filtered_candidate,
    )


__all__ = ["PreparedPortfolioSignals", "prepare_portfolio_signals"]
