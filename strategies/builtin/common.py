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
    RISK_COL_NEXT_UP_LIMIT_OK
)

# ============================================================================
# 涨停板保护配置
# ============================================================================
# 中国股市各板块的涨停幅度限制，用于风控过滤
# 当次日开盘价相对于前一交易日收盘价的涨幅超过该限制时，被视为"涨停"，
# 无法正常成交，需要过滤掉这些交易信号
#
# 定义：
# - 主板（沪深京）：最多涨停 9.8%
# - 创业板 (300/301)：最多涨停 19.8%（2020年后实施）
# - 科创板 (688/689)：最多涨停 19.8%（2020年后实施）
# - 北交所 (.BJ)：最多涨停 29.8%（新股上市后的前5个交易日）
# - ST股票：涨跌幅限制 ±4.9%（退市警示期间）
#
LIMIT_UP_PERCENT_MAIN = 9.8      # 主板（沪深）
LIMIT_UP_PERCENT_CYTECH = 19.8   # 创业板和科创板
LIMIT_UP_PERCENT_BEIJING = 29.8  # 北交所
LIMIT_UP_PERCENT_ST = 4.9        # ST股票


def preprocess_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df = df.sort_values(by="trade_date", kind="mergesort").reset_index(drop=True)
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

    code_series = df["stock_code"].astype(str)
    if len(code_series) > 0 and code_series.nunique(dropna=False) == 1:
        # 单个股票的情况
        code_val = code_series.iloc[0].strip().upper()
        code_no_suffix = code_val.split(".")[0]

        # 各板块判断
        # is_bj: 北交所（BJ 前缀）
        # is_kc: 科创板（688/689 开头）
        # is_cy: 创业板（300/301 开头）
        # is_st: ST 股票（ST 或 *ST 前缀，表示退市警示）
        is_bj = code_val.endswith(".BJ") or code_no_suffix.startswith("BJ")
        is_kc = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
        is_cy = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
        is_st = code_no_suffix.startswith("ST") or code_no_suffix.startswith("*ST")

        # 根据板块确定涨停幅度限制
        limit_pct_val = LIMIT_UP_PERCENT_MAIN
        if is_kc or is_cy:
            limit_pct_val = LIMIT_UP_PERCENT_CYTECH
        if is_bj:
            limit_pct_val = LIMIT_UP_PERCENT_BEIJING
        if is_st and not (is_kc or is_cy or is_bj):
            limit_pct_val = LIMIT_UP_PERCENT_ST
        limit_pct = pd.Series(limit_pct_val, index=df.index, dtype="float64")
    else:
        # 多个股票的情况，向量化计算
        code = code_series.str.upper().str.strip()
        code_no_suffix = code.str.split(".").str[0]
        is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
        is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
        is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
        is_st = code_no_suffix.str.match(r"^\\*?ST")

        # 初始值为主板涨停幅度，然后根据板块调整
        limit_pct = pd.Series(LIMIT_UP_PERCENT_MAIN, index=df.index)
        limit_pct = limit_pct.mask(is_kc | is_cy, LIMIT_UP_PERCENT_CYTECH)
        limit_pct = limit_pct.mask(is_bj, LIMIT_UP_PERCENT_BEIJING)
        limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), LIMIT_UP_PERCENT_ST)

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
