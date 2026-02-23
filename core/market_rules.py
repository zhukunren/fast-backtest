from __future__ import annotations

import math
from typing import Tuple

import pandas as pd

from core.constants import (
    LIMIT_UP_PCT_CYTECH,
    LIMIT_UP_PCT_BEIJING,
    LIMIT_UP_PCT_ST,
    LIMIT_UP_PERCENT_MAIN,
    LIMIT_UP_PERCENT_CYTECH,
    LIMIT_UP_PERCENT_BEIJING,
    LIMIT_UP_PERCENT_ST,
)


def infer_limit_pct(
    stock_code: str | None,
    *,
    base_up_pct: float,
    base_down_pct: float,
) -> Tuple[float, float]:
    """
    根据股票板块/标记推断涨跌停幅度（小数形式）。
    - 创业/科创：19.8%
    - 北交所：29.8%
    - ST：4.9%（若未同时匹配科创/创业/北交所）
    - 其他：使用传入默认值
    """
    if stock_code is None:
        return base_up_pct, base_down_pct
    code = str(stock_code).strip().upper()
    code_no_suffix = code.split(".")[0]
    is_bj = code.endswith(".BJ") or code_no_suffix.startswith("BJ")
    is_kc = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
    is_cy = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
    is_st = code_no_suffix.startswith("ST") or code_no_suffix.startswith("*ST")

    up = base_up_pct
    down = base_down_pct
    if is_kc or is_cy:
        up = LIMIT_UP_PCT_CYTECH
        down = LIMIT_UP_PCT_CYTECH
    if is_bj:
        up = LIMIT_UP_PCT_BEIJING
        down = LIMIT_UP_PCT_BEIJING
    if is_st and not (is_kc or is_cy or is_bj):
        up = LIMIT_UP_PCT_ST
        down = LIMIT_UP_PCT_ST
    return up, down


def resolve_main_limit_percent() -> float:
    """
    读取配置中的主板涨停幅度（百分比）。
    - 若配置不可用或非法，回退到默认常量。
    """
    try:
        from config import get_config

        cfg = get_config()
        raw = float(cfg.trade_constraints.limit_up_pct) * 100.0
        if math.isfinite(raw) and raw > 0:
            return raw
    except Exception:
        pass
    return LIMIT_UP_PERCENT_MAIN


def infer_limit_percent_series(
    code_series: pd.Series,
    *,
    base_main_pct: float | None = None,
) -> pd.Series:
    """
    根据股票代码序列推断涨停幅度（百分比）。
    - 默认主板使用 base_main_pct（未传则使用 LIMIT_UP_PERCENT_MAIN）
    - 创业/科创：19.8%
    - 北交所：29.8%
    - ST：4.9%（若未同时匹配科创/创业/北交所）
    """
    if base_main_pct is None:
        base_main_pct = LIMIT_UP_PERCENT_MAIN

    code = code_series.astype(str).str.upper().str.strip()
    code_no_suffix = code.str.split(".").str[0]
    is_bj = code.str.endswith(".BJ") | code_no_suffix.str.startswith("BJ")
    is_kc = code_no_suffix.str.startswith("688") | code_no_suffix.str.startswith("689")
    is_cy = code_no_suffix.str.startswith("300") | code_no_suffix.str.startswith("301")
    is_st = code_no_suffix.str.match(r"^\*?ST")

    limit_pct = pd.Series(float(base_main_pct), index=code_series.index)
    limit_pct = limit_pct.mask(is_kc | is_cy, LIMIT_UP_PERCENT_CYTECH)
    limit_pct = limit_pct.mask(is_bj, LIMIT_UP_PERCENT_BEIJING)
    limit_pct = limit_pct.mask(is_st & ~(is_kc | is_cy | is_bj), LIMIT_UP_PERCENT_ST)
    return limit_pct.astype("float64")
