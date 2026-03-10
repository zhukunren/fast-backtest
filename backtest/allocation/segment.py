"""
Single-trade segment extraction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import (
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    DIRECTION_BUY,
    DIRECTION_SELL,
    SIGNAL_COL_DIRECTION,
)
from core.exceptions import TradeSegmentError
from core.invariants import assert_sorted_unique, ensure_trade_date_normalized


def extract_trade_segment(
    price_df: pd.DataFrame,
    start_date: pd.Timestamp,
    *,
    preprocessed: bool = False,
) -> pd.DataFrame:
    """
    从价格序列中提取单笔交易段落。
    """
    base_cols = [COL_TRADE_DATE, COL_STOCK_CODE, "open", "close", "high", "low", SIGNAL_COL_DIRECTION]
    optional_cols = ["volume"]

    if price_df is None or len(price_df) == 0:
        raise TradeSegmentError("price_df 为空，无法提取交易段落。")

    if COL_TRADE_DATE not in price_df.columns:
        raise TradeSegmentError("price_df 缺少 trade_date 列，无法提取交易段落。")

    df = price_df
    if preprocessed:
        if not pd.api.types.is_datetime64_any_dtype(df[COL_TRADE_DATE]):
            raise TradeSegmentError("preprocessed=True 但 price_df['trade_date'] 不是 datetime64 类型。")

    if not preprocessed:
        df = price_df.copy()
        df = ensure_trade_date_normalized(df, col=COL_TRADE_DATE)
        df = df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        assert_sorted_unique(df, [COL_TRADE_DATE], name="price_df trade_date")
    else:
        if not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index(drop=True)

    missing_cols = [c for c in base_cols if c not in df.columns]
    if missing_cols:
        raise TradeSegmentError(f"price_df 缺少列 {missing_cols}，无法提取交易段落。")
    cols_in = base_cols + [c for c in optional_cols if c in df.columns]

    start_date = pd.Timestamp(start_date).normalize()
    buy_mask = (df[SIGNAL_COL_DIRECTION] == DIRECTION_BUY) & (df[COL_TRADE_DATE] == start_date)
    buy_idxs = df.index[buy_mask]

    if buy_idxs.empty:
        raise TradeSegmentError(f"提取交易段落失败：没有找到买入信号 trade_date={start_date}（price_df 内无对应 buy）。")

    start_pos = int(buy_idxs[0])
    if start_pos >= len(df) - 1:
        raise TradeSegmentError(f"提取交易段落失败：买入信号位于样本最后一天 trade_date={start_date}，无法 next-bar-open 成交。")

    tail = df.iloc[start_pos + 1:]
    sell_idxs = tail.index[tail[SIGNAL_COL_DIRECTION] == DIRECTION_SELL]

    force_sell_at_end = False
    extra_day_included = False

    if sell_idxs.empty:
        end_pos = len(df) - 1
        force_sell_at_end = True
    else:
        sell_pos = int(sell_idxs[0])
        extra_pos = sell_pos + 1
        extra_day_included = extra_pos <= (len(df) - 1)
        end_pos = extra_pos if extra_day_included else sell_pos

    segment = df.iloc[start_pos:end_pos + 1][cols_in].copy()

    for c in base_cols:
        if c not in segment.columns:
            segment[c] = np.nan
    for c in optional_cols:
        if c not in segment.columns:
            segment[c] = np.nan
    segment = segment[base_cols + optional_cols]
    if isinstance(segment[SIGNAL_COL_DIRECTION].dtype, pd.CategoricalDtype):
        segment[SIGNAL_COL_DIRECTION] = segment[SIGNAL_COL_DIRECTION].astype(object)

    if force_sell_at_end and not segment.empty:
        segment.loc[segment.index[-1], SIGNAL_COL_DIRECTION] = DIRECTION_SELL

    if (not force_sell_at_end) and extra_day_included and (not segment.empty):
        segment.loc[segment.index[-1], SIGNAL_COL_DIRECTION] = np.nan

    return segment


__all__ = ["extract_trade_segment"]
