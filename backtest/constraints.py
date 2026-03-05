from __future__ import annotations

import math
from core.constants import FLOAT_TOLERANCE
from core.market_rules import infer_limit_pct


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
    stock_name: str | None = None,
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

    limit_up_pct, limit_down_pct = infer_limit_pct(
        stock_code,
        base_up_pct=limit_up_pct,
        base_down_pct=limit_down_pct,
        stock_name=stock_name,
    )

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


def is_tradable(
    *,
    bar_today,
    bar_next,
    cons,
    side: str,
    stock_code: str | None = None,
) -> tuple[bool, str]:
    """
    统一的可成交性判定，用于 TopN 预检与槽位分配。

    返回 (ok, reason)，reason 取值：
    - "ok"：可成交
    - "missing_price"：缺少今日或次日行情（require_next_bar=0 时仅告警并放行）
    - "no_trade_day"：停牌/无量
    - "limit_locked"：涨跌停封板
    """
    require_next = getattr(cons, "require_next_bar", True)
    if bar_today is None or bar_next is None:
        if not require_next:
            return True, "missing_price"
        return False, "missing_price"

    def _get(obj, key):
        return obj.get(key) if hasattr(obj, "get") else obj[key]

    try:
        prev_close = _get(bar_today, "close")
        open_price = _get(bar_next, "open")
        high_price = _get(bar_next, "high")
        low_price = _get(bar_next, "low")
        close_price = _get(bar_next, "close")
        try:
            volume = _get(bar_next, "volume")
        except Exception:
            volume = None
    except Exception:
        if not require_next:
            return True, "missing_price"
        return False, "missing_price"

    prices = [prev_close, open_price, high_price, low_price, close_price]
    try:
        prices_f = [float(p) for p in prices]
    except Exception:
        if not require_next:
            return True, "missing_price"
        return False, "missing_price"
    if any((not math.isfinite(p)) for p in prices_f):
        if not require_next:
            return True, "missing_price"
        return False, "missing_price"

    if cons.enable_no_trade_day and is_no_trade_day(
        open_price=open_price,
        high_price=high_price,
        low_price=low_price,
        close_price=close_price,
        volume=volume,
    ):
        return False, "no_trade_day"

    try:
        stock_name = _get(bar_next, "stock_name")
    except Exception:
        stock_name = None

    if cons.enable_limit and is_limit_locked(
        open_price=open_price,
        high_price=high_price,
        low_price=low_price,
        close_price=close_price,
        prev_close=prev_close,
        limit_up_pct=cons.limit_up_pct,
        limit_down_pct=cons.limit_down_pct,
        side=side,
        stock_code=stock_code,
        stock_name=stock_name,
    ):
        return False, "limit_locked"

    return True, "ok"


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
