from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.strategy_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from indicators.indicator_utils import compute_RSI
from core.constants import (
    SIGNAL_COL_BUY_RAW, SIGNAL_COL_SELL_RAW, SIGNAL_COL_BUY, SIGNAL_COL_SELL, SIGNAL_COL_DIRECTION,
    DIRECTION_BUY, DIRECTION_SELL, DIRECTION_NONE,
    RISK_COL_NEXT_UP_LIMIT_OK,
    COL_STOCK_CODE,
    COL_TRADE_DATE,
)
from core.market_rules import infer_limit_percent_series, resolve_main_limit_percent

# ============================================================================
def preprocess_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by=COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(df)
    validate_required_columns(df)
    return df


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
    buy_cond = pd.Series(buy_cond, index=df.index).fillna(False)
    sell_cond = pd.Series(sell_cond, index=df.index).fillna(False)

    next_open = df["open"].shift(-1)
    prev_close = df["close"].replace(0, np.nan)
    next_open_chg_pct = (next_open / prev_close - 1.0) * 100.0

    code_series = df[COL_STOCK_CODE].astype(str)
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    base_main_pct = resolve_main_limit_percent()
    limit_pct = infer_limit_percent_series(code_series, base_main_pct=base_main_pct, name_series=name_series)

    # 涨停过滤：次日开盘涨幅小于涨停幅度才能成交
    df[RISK_COL_NEXT_UP_LIMIT_OK] = next_open_chg_pct < limit_pct
    buy_cond = buy_cond & df[RISK_COL_NEXT_UP_LIMIT_OK].fillna(False)

    df[SIGNAL_COL_BUY_RAW] = buy_cond.astype(bool)
    df[SIGNAL_COL_SELL_RAW] = sell_cond.astype(bool)
    df[SIGNAL_COL_BUY] = df[SIGNAL_COL_BUY_RAW].copy()
    df[SIGNAL_COL_SELL] = df[SIGNAL_COL_SELL_RAW].copy()
    df[SIGNAL_COL_DIRECTION] = np.select(
        [df[SIGNAL_COL_SELL], df[SIGNAL_COL_BUY]],
        [DIRECTION_SELL, DIRECTION_BUY],
        default=DIRECTION_NONE,
    )

    return df
