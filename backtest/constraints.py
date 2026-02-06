from __future__ import annotations

import math
from core.constants import FLOAT_TOLERANCE


def is_no_trade_day(
    *,
    open_price: float | None,
    high_price: float | None,
    low_price: float | None,
    close_price: float | None,
    volume: float | None = None,
) -> bool:
    """
    更保守的停牌/无量判断：
    - 任一价格缺失/不可解析 → 视为不可成交
    - 成交量缺失/非正数 → 视为不可成交
    """
    prices = [open_price, high_price, low_price, close_price]
    try:
        prices_f = [float(p) for p in prices]
    except Exception:
        return True
    if any((not math.isfinite(p)) for p in prices_f):
        return True
    if any(abs(p) <= FLOAT_TOLERANCE for p in prices_f):
        return True

    try:
        if volume is None:
            return True
        vol_f = float(volume)
    except Exception:
        return True
    if (not math.isfinite(vol_f)) or vol_f <= FLOAT_TOLERANCE:
        return True
    return False


def _limit_price(prev_close: float, pct: float, *, side: str) -> float:
    if side == "up":
        return prev_close * (1.0 + pct)
    return prev_close * (1.0 - pct)


def _infer_limit_pct(stock_code: str | None, up_pct: float, down_pct: float) -> tuple[float, float]:
    """
    根据股票板块/标记推断涨跌停幅度。
    - 创业/科创：19.8%
    - 北交所：29.8%
    - ST：4.9%（若未同时匹配科创/创业/北交所）
    - 其他：使用传入默认值
    """
    if stock_code is None:
        return up_pct, down_pct
    code = str(stock_code).strip().upper()
    code_no_suffix = code.split(".")[0]
    is_bj = code.endswith(".BJ") or code_no_suffix.startswith("BJ")
    is_kc = code_no_suffix.startswith("688") or code_no_suffix.startswith("689")
    is_cy = code_no_suffix.startswith("300") or code_no_suffix.startswith("301")
    is_st = code_no_suffix.startswith("ST") or code_no_suffix.startswith("*ST")

    up = up_pct
    down = down_pct
    if is_kc or is_cy:
        up = 0.198
        down = 0.198
    if is_bj:
        up = 0.298
        down = 0.298
    if is_st and not (is_kc or is_cy or is_bj):
        up = 0.049
        down = 0.049
    return up, down


def is_limit_locked(
    *,
    open_price: float | None,
    high_price: float | None,
    low_price: float | None,
    close_price: float | None,
    prev_close: float | None,
    limit_up_pct: float,
    limit_down_pct: float,
    side: str,
    stock_code: str | None = None,
) -> bool:
    if prev_close is None or prev_close <= 0:
        return False
    try:
        o = float(open_price)
        h = float(high_price)
        l = float(low_price)
        c = float(close_price)
    except Exception:
        return False

    limit_up_pct, limit_down_pct = _infer_limit_pct(stock_code, limit_up_pct, limit_down_pct)

    # only treat as locked when bar is flat (no intraday range)
    if not (abs(o - h) <= FLOAT_TOLERANCE and abs(h - l) <= FLOAT_TOLERANCE and abs(l - c) <= FLOAT_TOLERANCE):
        return False

    tol = FLOAT_TOLERANCE
    if side == "buy":
        limit_up = _limit_price(prev_close, limit_up_pct, side="up")
        return c >= limit_up - tol
    if side == "sell":
        limit_down = _limit_price(prev_close, limit_down_pct, side="down")
        return c <= limit_down + tol
    return False


def max_trade_qty(
    *,
    volume: float | None,
    participation_rate: float,
    lot_size: int,
) -> int:
    if volume is None:
        return 0
    try:
        vol = float(volume)
    except Exception:
        return 0
    if (not math.isfinite(vol)) or vol <= 0 or participation_rate <= 0:
        return 0
    qty = int(math.floor(vol * participation_rate))
    if lot_size > 1:
        qty = (qty // lot_size) * lot_size
    return max(qty, 0)
