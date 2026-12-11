from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, cast

import numpy as np

from core.constants import FLOAT_TOLERANCE
from core.exceptions import DataValidationError
from trading.lot_rules import normalize_buy_qty, normalize_sell_qty
from trading.market_rules import infer_execution_limit_pct, limit_price

if TYPE_CHECKING:
    from _typeshed import ConvertibleToFloat


class _QuoteValues(Protocol):
    def __getitem__(self, index: int, /) -> object: ...


def _finite_number(value: object) -> float | None:
    try:
        number = float(cast("ConvertibleToFloat", value))
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def is_limit_locked(
    *,
    price: object,
    prev_close: object,
    limit_up_pct: float,
    limit_down_pct: float,
    side: str,
    stock_code: str | None = None,
    stock_name: str | None = None,
    up_limit: object = None,
    down_limit: object = None,
) -> bool:
    """Conservatively reject a limit price at the actual execution phase."""
    if side not in {"buy", "sell"}:
        raise ValueError(f"unsupported trade side: {side!r}")
    previous = _finite_number(prev_close)
    execution = _finite_number(price)
    if execution is None:
        return False
    supplied = _finite_number(up_limit if side == "buy" else down_limit)
    if supplied is not None and supplied > 0:
        return execution >= supplied - FLOAT_TOLERANCE if side == "buy" else execution <= supplied + FLOAT_TOLERANCE
    if previous is None or previous <= 0:
        return False
    up, down = infer_execution_limit_pct(
        stock_code, base_up_pct=limit_up_pct, base_down_pct=limit_down_pct, stock_name=stock_name
    )
    if side == "buy":
        return execution >= limit_price(previous, up, side="up") - FLOAT_TOLERANCE
    return execution <= limit_price(previous, down, side="down") + FLOAT_TOLERANCE


def check_execution_quote(
    *,
    price: object,
    volume: object,
    prev_close: object,
    constraints: object,
    side: str,
    stock_code: str | None = None,
    stock_name: str | None = None,
    buy_eligible: bool = True,
    execution_phase_available: bool | None = None,
    up_limit: object = None,
    down_limit: object = None,
) -> tuple[bool, str]:
    """One trade-constraint truth table for every execution owner.

    The caller supplies the open or close used by the order. By default,
    daily zero/missing volume remains the conservative unavailable-session
    rule. A caller that executes at a named market phase may instead provide
    ``execution_phase_available`` so it does not read a later whole-session
    aggregate. Missing-price permission never bypasses either availability
    rule or a known price limit.
    """
    if side == "buy" and not buy_eligible:
        return False, "execution_ineligible"
    execution = _finite_number(price)
    if bool(getattr(constraints, "enable_no_trade_day", False)):
        if execution_phase_available is not None:
            if not bool(execution_phase_available):
                return False, "no_trade_day"
        else:
            traded_volume = _finite_number(volume)
            if traded_volume is None or traded_volume <= FLOAT_TOLERANCE:
                return False, "no_trade_day"
        if execution is not None and abs(execution) <= FLOAT_TOLERANCE:
            return False, "no_trade_day"
    if execution is None:
        return not bool(getattr(constraints, "require_next_bar", True)), "missing_price"
    if execution <= 0:
        return False, "invalid_price"
    if not bool(getattr(constraints, "enable_limit", False)):
        return True, "ok"
    previous = _finite_number(prev_close)
    if bool(getattr(constraints, "require_pre_close", False)) and (previous is None or previous <= 0):
        raise DataValidationError(
            f"execution requires valid pre_close for {stock_code or '<unknown>'}; update market inputs"
        )
    if is_limit_locked(
        price=execution,
        prev_close=prev_close,
        limit_up_pct=float(getattr(constraints, "limit_up_pct", 0.1)),
        limit_down_pct=float(getattr(constraints, "limit_down_pct", 0.1)),
        side=side,
        stock_code=stock_code,
        stock_name=stock_name,
        up_limit=up_limit,
        down_limit=down_limit,
    ):
        return False, "limit_locked"
    buffer = float(getattr(constraints, "limit_buffer_pct", 0.0))
    if not math.isfinite(buffer) or not 0 <= buffer < 0.05:
        raise DataValidationError("trade_constraints.limit_buffer_pct must be finite and in [0,0.05)")
    if buffer and previous is not None and previous > 0:
        up, down = infer_execution_limit_pct(
            stock_code,
            base_up_pct=float(getattr(constraints, "limit_up_pct", 0.1)),
            base_down_pct=float(getattr(constraints, "limit_down_pct", 0.1)),
            stock_name=stock_name,
        )
        upper = _finite_number(up_limit)
        lower = _finite_number(down_limit)
        upper = upper if upper is not None and upper > 0 else limit_price(previous, up, side="up")
        lower = lower if lower is not None and lower > 0 else limit_price(previous, down, side="down")
        if (side == "buy" and execution >= upper - previous * buffer - FLOAT_TOLERANCE) or (
            side == "sell" and execution <= lower + previous * buffer + FLOAT_TOLERANCE
        ):
            return False, "limit_buffer"
    return True, "ok"


def has_execution_state(quote: Mapping[str, Any]) -> bool:
    return any(key in quote for key in ("open", "high", "low", "volume", "pre_close", "stock_name"))


@dataclass(frozen=True, slots=True)
class RiskQuotePolicy:
    """Market constraints and the eligibility requirement for one risk replay."""

    trade_constraints: object | None
    require_buy_eligibility: bool = False

    def rejection(self, quote: Mapping[str, Any], *, stock_code: str, side: str) -> str | None:
        needs_eligibility = side == "buy" and self.require_buy_eligibility
        if self.trade_constraints is None and not needs_eligibility:
            return None
        if not has_execution_state(quote):
            return "missing_execution_state"
        eligibility = quote.get("buy_eligible")
        if needs_eligibility and not isinstance(eligibility, (bool, np.bool_)):
            raise DataValidationError(
                f"risk buy for {stock_code} requires a boolean buy_eligible from its execution quote"
            )
        allowed, reason = check_execution_quote(
            price=quote.get("execution_close", quote.get("close")),
            volume=quote.get("volume"),
            prev_close=quote.get("pre_close"),
            constraints=self.trade_constraints,
            side=side,
            stock_code=stock_code,
            stock_name=quote.get("stock_name"),
            buy_eligible=True if eligibility is None else eligibility,
            up_limit=quote.get("up_limit"),
            down_limit=quote.get("down_limit"),
        )
        return None if allowed else reason


def _finite_positive_at(values: _QuoteValues | None, idx: int) -> float:
    if values is None or idx < 0:
        return math.nan
    try:
        value = _finite_number(values[idx])
    except (IndexError, KeyError, TypeError):
        return math.nan
    return value if value is not None and value > FLOAT_TOLERANCE else math.nan


def _execution_previous_close(
    meta: Mapping[str, Any], *, execution_idx: int, fallback_idx: int, constraints: object = None
) -> float:
    supplied = _finite_positive_at(meta.get("pre_close"), execution_idx)
    if math.isfinite(supplied):
        return supplied
    if bool(getattr(constraints, "require_pre_close", False)):
        return math.nan
    codes = meta.get("stock_codes")
    if codes is not None and fallback_idx >= 0 and codes[execution_idx] != codes[fallback_idx]:
        return math.nan
    return _finite_positive_at(meta.get("close"), fallback_idx)


def check_execution_quote_at(
    meta: Mapping[str, Any], *, idx: int, price_type: str, side: str, constraints: object
) -> tuple[bool, str]:
    """Adapt a security's array row to the shared fill constraint contract.

    Unlike allocator candidate admission, an actual fill always requires a
    valid price, even when require_next_bar permits missing candidate quotes.
    """
    price = _finite_positive_at(meta.get(price_type), idx)
    if not math.isfinite(price):
        return False, "invalid_price"
    volumes = meta.get("volume")
    codes = meta.get("stock_codes")
    names = meta.get("stock_names")
    eligibility = meta.get("universe_eligible")
    return check_execution_quote(
        price=price,
        volume=volumes[idx] if volumes is not None else None,
        prev_close=_execution_previous_close(meta, execution_idx=idx, fallback_idx=idx - 1, constraints=constraints),
        constraints=constraints,
        side=side,
        stock_code=str(codes[idx]) if codes is not None else meta.get("stock_code"),
        stock_name=str(names[idx]) if names is not None else None,
        buy_eligible=eligibility is None or bool(eligibility[idx]),
        up_limit=_finite_positive_at(meta.get("up_limit"), idx),
        down_limit=_finite_positive_at(meta.get("down_limit"), idx),
    )


class DiversifyConstraint:
    """分散度约束：行业/板块限额"""

    __slots__ = ("max_per_group",)

    def __init__(self, max_per_group: int):
        self.max_per_group = max_per_group

    def check_group(self, *, group_key: str | None, group_assign_count: Mapping[str, int]) -> tuple[bool, str]:
        if group_key is None:
            return True, "ok"

        count = int(group_assign_count.get(group_key, 0))
        if count >= self.max_per_group:
            return False, "group_cap_exceeded"

        return True, "ok"


class HardRuleConstraint:
    """Adapt allocator row positions to the shared execution quote contract."""

    __slots__ = ("buy_is_signal_close",)

    def __init__(self, buy_timing: str):
        if buy_timing not in {"signal_close", "next_open"}:
            raise ValueError(f"unsupported buy timing: {buy_timing!r}")
        self.buy_is_signal_close = buy_timing == "signal_close"

    def check_meta(self, *, meta: dict, idx: int, cons_cfg: object) -> tuple[bool, str]:
        execution_idx = idx if self.buy_is_signal_close else idx + 1
        if execution_idx > meta["last_idx"]:
            return not bool(getattr(cons_cfg, "require_next_bar", True)), "missing_price"
        prices = meta["close"] if self.buy_is_signal_close else meta["open"]
        volumes = meta.get("volume")
        names = meta.get("stock_names")
        eligibility = meta.get("universe_eligible")
        return check_execution_quote(
            price=prices[execution_idx],
            volume=volumes[execution_idx] if volumes is not None else None,
            prev_close=_execution_previous_close(
                meta, execution_idx=execution_idx, fallback_idx=execution_idx - 1, constraints=cons_cfg
            ),
            constraints=cons_cfg,
            side="buy",
            stock_code=meta.get("stock_code"),
            stock_name=str(names[execution_idx]) if names is not None else None,
            buy_eligible=eligibility is None or bool(eligibility[execution_idx]),
            up_limit=_finite_positive_at(meta.get("up_limit"), execution_idx),
            down_limit=_finite_positive_at(meta.get("down_limit"), execution_idx),
        )


def max_trade_qty(
    *,
    volume: float | None,
    participation_rate: float,
    lot_size: int,
    stock_code: str | None = None,
    side: str = "buy",
    position_qty: int | None = None,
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
    if str(side).strip().lower() == "sell":
        return normalize_sell_qty(
            stock_code, qty, position_qty=int(position_qty if position_qty is not None else qty), lot_size=lot_size
        )
    return normalize_buy_qty(stock_code, qty, lot_size=lot_size)


def volume_limited_qty(
    requested_qty: int,
    *,
    volume: float | None,
    constraints: object | None,
    stock_code: str | None,
    side: str,
    lot_size: int,
    position_qty: int | None = None,
) -> int:
    """Apply the configured participation cap to an already sized order."""
    requested_qty = max(int(requested_qty), 0)
    if not requested_qty or not getattr(constraints, "enable_volume_limit", False):
        return requested_qty
    capacity = max_trade_qty(
        volume=volume,
        participation_rate=float(getattr(constraints, "max_participation_rate", 0.0)),
        stock_code=stock_code,
        side=side,
        lot_size=lot_size,
        position_qty=position_qty,
    )
    return min(requested_qty, capacity)
