from __future__ import annotations

import math


def is_no_trade_day(
    *,
    open_price: float | None,
    high_price: float | None,
    low_price: float | None,
    close_price: float | None,
    volume: float | None = None,
) -> bool:
    try:
        if volume is not None and float(volume) <= 0:
            return True
    except Exception:
        return True

    prices = [open_price, high_price, low_price, close_price]
    try:
        prices_f = [float(p) for p in prices if p is not None]
    except Exception:
        return True
    if len(prices_f) != 4:
        return True
    if volume is None:
        return False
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

    # only treat as locked when bar is flat (no intraday range)
    if not (o == h == l == c):
        return False

    tol = 1e-8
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
