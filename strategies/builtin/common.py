from __future__ import annotations

import numpy as np
import pandas as pd

from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
)
from indicators.indicator_utils import compute_RSI
from core.constants import (
    SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL, SIGNAL_COL_DIRECTION,
    DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NONE,
    RISK_COL_NEXT_UP_LIMIT_OK,
    COL_STOCK_CODE,
    COL_TRADE_DATE,
    LIMIT_UP_PERCENT_BEIJING,
    LIMIT_UP_PERCENT_CYTECH,
    LIMIT_UP_PERCENT_ST,
)
from core.market_rules import (
    infer_limit_percent_series,
    is_st_name,
    is_st_stock,
    resolve_main_limit_percent,
)

_NUMERIC_COLS = ("open", "high", "low", "close", "volume")

# ============================================================================
def preprocess_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    out = df
    cols = out.columns
    cols_str = cols.astype(str)
    cols_lower = cols_str.str.lower()
    if (not cols_lower.equals(cols_str)) or ("ts_code" in cols) or ("vol" in cols and "volume" not in cols):
        out = normalize_columns(out.copy())

    if COL_TRADE_DATE in out.columns and pd.api.types.is_datetime64_any_dtype(out[COL_TRADE_DATE]):
        td = out[COL_TRADE_DATE]
        if td.isna().any():
            bad = out.loc[td.isna()].head(5).to_dict(orient="records")
            raise ValueError(f"{COL_TRADE_DATE} has invalid dates: {bad}")
    else:
        if out is df:
            out = out.copy()
        out = parse_trade_date(out)
        td = out[COL_TRADE_DATE]

    if not td.is_monotonic_increasing:
        out = out.sort_values(by=COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    elif not isinstance(out.index, pd.RangeIndex):
        out = out.reset_index(drop=True)

    validate_no_duplicate_dates(out)

    missing = [col for col in (*_NUMERIC_COLS, COL_STOCK_CODE) if col not in out.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    for col in _NUMERIC_COLS:
        series = out[col]
        if not pd.api.types.is_numeric_dtype(series):
            if out is df:
                out = out.copy()
            out[col] = pd.to_numeric(series, errors="raise")
            series = out[col]
        if series.isna().any():
            bad = out.loc[series.isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5).to_dict(orient="records")
            raise ValueError(f"{col} contains NaN: {bad}")

    code_series = out[COL_STOCK_CODE]
    if code_series.isna().any():
        bad = out.loc[code_series.isna(), [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")
    empty_codes = code_series.astype(str).str.strip().eq("")
    if empty_codes.any():
        bad = out.loc[empty_codes, [COL_TRADE_DATE, COL_STOCK_CODE]].head(5)
        raise ValueError(f"stock_code contains empty values: {bad.to_dict(orient='records')}")

    return out


def finalize_signals(
    df: pd.DataFrame,
    buy_cond: pd.Series,
    sell_cond: pd.Series,
) -> pd.DataFrame:
    """
    最终化信号，添加涨停保护过滤

    涨停板保护逻辑：
    1. 检测股票代码，判断所属板块
    2. 根据板块确定涨停幅度限制
    3. 计算次日开盘价相对于前一收盘价的涨幅
    4. 如果涨幅超过限制，过滤掉买入信号（无法成交）

    Args:
        df: OHLCV 数据，需要包含 stock_code, open, close 等列
        buy_cond: 买入条件（布尔序列）
        sell_cond: 卖出条件（布尔序列）

    Returns:
        更新后的 DataFrame，包含：
        - next_up_limit_ok: 是否未触及涨停板
        - buy_signal_raw: 原始买入信号
        - sell_signal_raw: 原始卖出信号
        - buy_signal: 经过涨停过滤后的买入信号
        - sell_signal: 卖出信号
        - direction: 最终交易方向（"buy", "sell", ""）
    """
    buy_raw = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    sell_raw = pd.Series(sell_cond, index=df.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)

    open_arr = df["open"].to_numpy(dtype="float64", copy=False)
    close_arr = df["close"].to_numpy(dtype="float64", copy=False)
    next_open_arr = np.empty(len(df), dtype="float64")
    if len(df) > 0:
        next_open_arr[:-1] = open_arr[1:]
        next_open_arr[-1] = np.nan
    prev_close_arr = close_arr.copy()
    prev_close_arr[prev_close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open_arr / prev_close_arr - 1.0) * 100.0

    code_series = df[COL_STOCK_CODE]
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    base_main_pct = resolve_main_limit_percent()
    single_stock = len(df) <= 1 or code_series.eq(code_series.iloc[0]).all()
    if single_stock:
        code_val = str(code_series.iloc[0]).strip().upper() if len(code_series) else ""
        code_no_suffix = code_val.split(".")[0]
        name_val = str(name_series.iloc[0]) if name_series is not None and len(name_series) else None
        if code_val.endswith(".BJ") or code_no_suffix.startswith("BJ"):
            limit_pct = LIMIT_UP_PERCENT_BEIJING
        elif code_no_suffix.startswith(("688", "689", "300", "301")):
            limit_pct = LIMIT_UP_PERCENT_CYTECH
        elif code_val and (is_st_stock(code_val) or is_st_name(name_val)):
            limit_pct = LIMIT_UP_PERCENT_ST
        else:
            limit_pct = float(base_main_pct)
    else:
        limit_pct = infer_limit_percent_series(
            code_series.astype(str),
            base_main_pct=base_main_pct,
            name_series=name_series,
        ).to_numpy(dtype="float64", copy=False)

    # 涨停过滤：次日开盘涨幅小于涨停幅度才能成交
    next_up_limit_ok = next_open_chg_pct < limit_pct
    buy_trade = np.logical_and(buy_raw, next_up_limit_ok)

    df[RISK_COL_NEXT_UP_LIMIT_OK] = next_up_limit_ok
    df[SIGNAL_COL_BUY_RAW] = buy_raw
    df[SIGNAL_COL_SELL_RAW] = sell_raw
    df[SIGNAL_COL_BUY] = buy_trade
    df[SIGNAL_COL_SELL] = sell_raw
    direction_arr = np.full(len(df), DIRECTION_NONE, dtype=object)
    direction_arr[buy_trade] = DIRECTION_BUY
    direction_arr[sell_raw] = DIRECTION_SELL
    df[SIGNAL_COL_DIRECTION] = direction_arr

    return df
