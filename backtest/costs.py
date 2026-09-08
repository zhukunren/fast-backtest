from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping, Sequence
import math
from typing import Any, Literal

from trading.lot_rules import buy_min_qty, buy_qty_step, normalize_buy_qty
from trading.market_rules import round_price_to_tick


Side = Literal["buy", "sell"]


@dataclass(frozen=True)
class CostBreakdown:
    """Fees charged on an executed notional.

    ``total`` retains the schema-v2 meaning of fee cost (commission plus
    stamp tax). Slippage is reported separately and is already reflected in
    the execution price. ``economic_total`` is the all-in diagnostic value.
    """

    commission: float
    stamp_tax: float
    slippage_cost: float
    total: float

    @property
    def fee_total(self) -> float:
        return float(self.total)

    @property
    def economic_total(self) -> float:
        return float(self.total) + float(self.slippage_cost)


@dataclass(frozen=True, slots=True)
class ExecutionCost:
    """Canonical price, cost, and cash delta for one accepted fill."""

    side: Side
    qty: int
    raw_price: float
    execution_price: float
    notional: float
    costs: CostBreakdown
    cash_delta: float

    @property
    def commission(self) -> float:
        return float(self.costs.commission)

    @property
    def stamp_tax(self) -> float:
        return float(self.costs.stamp_tax)

    @property
    def slippage_cost(self) -> float:
        return float(self.costs.slippage_cost)

    @property
    def fee_cost(self) -> float:
        return float(self.costs.total)

    @property
    def total_cost(self) -> float:
        """Schema-v2 fee field; slippage is reported separately."""
        return float(self.costs.total)

    @property
    def economic_total(self) -> float:
        return float(self.costs.economic_total)

    @property
    def cash_required(self) -> float:
        return max(-float(self.cash_delta), 0.0)

    @property
    def proceeds(self) -> float:
        return max(float(self.cash_delta), 0.0)


def _to_float(value: float | int | None, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except Exception:
        return default


def _nonnegative_finite(value: object, default: float | None = None) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number) or number < 0:
        return default
    return number


def _resolve_tc(cfg):
    if cfg is None:
        return None
    if hasattr(cfg, "transaction_cost"):
        return cfg.transaction_cost
    return cfg


def is_cost_enabled(cfg) -> bool:
    tc = _resolve_tc(cfg)
    try:
        return bool(tc.enable)
    except Exception:
        return False


def get_tc(cfg):
    return _resolve_tc(cfg)


def slippage_multiplier(side: Side, slippage_bps: float) -> float:
    slip = _to_float(slippage_bps, 0.0) / 10000.0
    if slip <= 0:
        return 1.0
    if side == "buy":
        return 1.0 + slip
    return 1.0 - slip


def apply_slippage(price: float, side: Side, slippage_bps: float) -> float:
    if price is None:
        return price
    try:
        p = float(price)
    except Exception:
        return price
    multiplier = slippage_multiplier(side, slippage_bps)
    if multiplier == 1.0:
        return p
    mode = "up" if side == "buy" else "down"
    return round_price_to_tick(p * multiplier, mode=mode)


def calc_commission(notional: float, *, rate: float, min_commission: float) -> float:
    if notional <= 0:
        return 0.0
    fee = notional * max(rate, 0.0)
    if min_commission > 0:
        fee = max(fee, min_commission)
    return fee


def calc_stamp_duty(notional: float, *, rate: float) -> float:
    if notional <= 0:
        return 0.0
    return notional * max(rate, 0.0)


def calc_trade_costs(
    notional: float,
    *,
    side: Side,
    commission_rate: float,
    min_commission: float,
    stamp_duty_rate: float,
    include_buy_commission: bool = True,
    include_sell_commission: bool = True,
) -> CostBreakdown:
    if str(side).strip().lower() not in {"buy", "sell"}:
        raise ValueError(f"unsupported trade side: {side!r}")
    if notional <= 0:
        return CostBreakdown(commission=0.0, stamp_tax=0.0, slippage_cost=0.0, total=0.0)

    commission = 0.0
    if side == "buy" and include_buy_commission:
        commission = calc_commission(notional, rate=commission_rate, min_commission=min_commission)
    elif side == "sell" and include_sell_commission:
        commission = calc_commission(notional, rate=commission_rate, min_commission=min_commission)

    stamp_tax = 0.0
    if side == "sell" and stamp_duty_rate > 0:
        stamp_tax = calc_stamp_duty(notional, rate=stamp_duty_rate)

    total = commission + stamp_tax
    return CostBreakdown(commission=commission, stamp_tax=stamp_tax, slippage_cost=0.0, total=total)


def cost_from_config(
    cfg,
    *,
    side: Side,
    notional: float,
    slippage_cost: float = 0.0,
) -> CostBreakdown:
    tc = _resolve_tc(cfg)
    if tc is None:
        return CostBreakdown(commission=0.0, stamp_tax=0.0, slippage_cost=slippage_cost, total=0.0)
    breakdown = calc_trade_costs(
        notional,
        side=side,
        commission_rate=_to_float(getattr(tc, "commission_rate", 0.0), 0.0),
        min_commission=_to_float(getattr(tc, "min_commission", 0.0), 0.0),
        stamp_duty_rate=_to_float(getattr(tc, "stamp_duty_rate", 0.0), 0.0),
        include_buy_commission=bool(getattr(tc, "include_buy_commission", True)),
        include_sell_commission=bool(getattr(tc, "include_sell_commission", True)),
    )
    if slippage_cost:
        total = breakdown.total + slippage_cost
        return CostBreakdown(
            commission=breakdown.commission,
            stamp_tax=breakdown.stamp_tax,
            slippage_cost=slippage_cost,
            total=total,
        )
    return breakdown


def legacy_cost_rate(cfg, *, side: Side) -> float:
    """Return the documented rate approximation for close-frame compatibility.

    The legacy close accounting path has no fill notional, so it cannot apply
    minimum commissions or tick-level slippage exactly. Keeping this small
    approximation here makes that limitation explicit while ensuring its
    configured rates still come from the canonical cost owner.
    """

    if not is_cost_enabled(cfg):
        return 0.0
    tc = _resolve_tc(cfg)
    normalized_side = str(side).strip().lower()
    rate = 0.0
    if normalized_side == "buy" and bool(getattr(tc, "include_buy_commission", True)):
        rate += _to_float(getattr(tc, "commission_rate", 0.0))
    if normalized_side == "sell":
        if bool(getattr(tc, "include_sell_commission", True)):
            rate += _to_float(getattr(tc, "commission_rate", 0.0))
        rate += _to_float(getattr(tc, "stamp_duty_rate", 0.0))
    rate += max(_to_float(getattr(tc, "slippage_bps", 0.0)), 0.0) / 10000.0
    return max(float(rate), 0.0)


def calculate_execution_cost(
    raw_price: object,
    *,
    side: Side,
    qty: object,
    cfg=None,
    cost_enabled: bool | None = None,
    execution_price: object | None = None,
) -> ExecutionCost | None:
    """Resolve one fill using the shared V1 cost and cash convention.

    The returned ``cash_delta`` is the only value callers should apply to
    their cash ledger. Slippage changes the execution price, so it must not
    be subtracted a second time from that delta.
    """

    normalized_side = str(side).strip().lower()
    if normalized_side not in {"buy", "sell"}:
        raise ValueError(f"unsupported execution side: {side!r}")
    try:
        normalized_qty = int(qty)
    except (TypeError, ValueError, OverflowError):
        return None
    if normalized_qty <= 0:
        return None
    try:
        raw = float(raw_price)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(raw) or raw <= 0:
        return None

    enabled = is_cost_enabled(cfg) if cost_enabled is None else bool(cost_enabled)
    tc = _resolve_tc(cfg)
    slippage_bps = 0.0
    if enabled:
        slippage_bps_value = _nonnegative_finite(
            getattr(tc, "slippage_bps", None),
            default=None,
        )
        if slippage_bps_value is None:
            return None
        slippage_bps = slippage_bps_value
    if execution_price is None:
        try:
            execution = float(apply_slippage(raw, normalized_side, slippage_bps))
        except (ArithmeticError, TypeError, ValueError, OverflowError):
            return None
    else:
        try:
            execution = float(execution_price)
        except (TypeError, ValueError, OverflowError):
            return None
    if not math.isfinite(execution) or execution <= 0:
        return None
    notional = float(normalized_qty) * execution
    if not math.isfinite(notional) or notional <= 0:
        return None

    slippage_cost = (
        max(execution - raw, 0.0) * normalized_qty
        if normalized_side == "buy"
        else max(raw - execution, 0.0) * normalized_qty
    )
    if enabled:
        base_breakdown = calc_trade_costs(
            notional,
            side=normalized_side,
            commission_rate=_to_float(getattr(tc, "commission_rate", 0.0)),
            min_commission=_to_float(getattr(tc, "min_commission", 0.0)),
            stamp_duty_rate=_to_float(getattr(tc, "stamp_duty_rate", 0.0)),
            include_buy_commission=bool(getattr(tc, "include_buy_commission", True)),
            include_sell_commission=bool(getattr(tc, "include_sell_commission", True)),
        )
    else:
        base_breakdown = CostBreakdown(
            commission=0.0,
            stamp_tax=0.0,
            slippage_cost=0.0,
            total=0.0,
        )
    costs = CostBreakdown(
        commission=float(base_breakdown.commission),
        stamp_tax=float(base_breakdown.stamp_tax),
        slippage_cost=float(slippage_cost),
        total=float(base_breakdown.total),
    )
    cash_delta = (
        -(notional + costs.fee_total)
        if normalized_side == "buy"
        else notional - costs.fee_total
    )
    if not math.isfinite(cash_delta):
        return None
    return ExecutionCost(
        side=normalized_side,
        qty=normalized_qty,
        raw_price=raw,
        execution_price=execution,
        notional=notional,
        costs=costs,
        cash_delta=float(cash_delta),
    )


def max_affordable_execution(
    *,
    cash: object,
    qty_limit: object,
    lot_size: int,
    raw_price: object,
    cfg=None,
    stock_code: str | None = None,
    cost_enabled: bool | None = None,
    execution_price: object | None = None,
) -> ExecutionCost | None:
    """Return the largest lot-valid buy fill affordable by ``cash``."""

    try:
        available_cash = float(cash)
        upper_qty = int(qty_limit)
        lot = max(int(lot_size or 1), 1)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(available_cash) or available_cash <= 0 or upper_qty <= 0:
        return None
    upper_qty = normalize_buy_qty(stock_code, upper_qty, lot_size=lot)
    if upper_qty <= 0:
        return None
    step = buy_qty_step(stock_code, lot_size=lot)
    left = max(1, buy_min_qty(stock_code, lot_size=lot) // step)
    right = upper_qty // step
    best: ExecutionCost | None = None
    while left <= right:
        middle = (left + right) // 2
        candidate_qty = normalize_buy_qty(
            stock_code,
            middle * step,
            lot_size=lot,
        )
        candidate = calculate_execution_cost(
            raw_price,
            side="buy",
            qty=candidate_qty,
            cfg=cfg,
            cost_enabled=cost_enabled,
            execution_price=execution_price,
        )
        if candidate is not None and candidate.cash_required <= available_cash:
            best = candidate
            left = middle + 1
        else:
            right = middle - 1
    return best


def fill_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, float | int]:
    """Ledger totals: total_cost is a fee; economic cost also includes slippage."""
    totals = {
        name: sum(float(row.get(field, 0.0) or 0.0) for row in rows)
        for name, field in (
            ("commission", "commission"), ("stamp_tax", "stamp_tax"),
            ("slippage_cost", "slippage_cost"), ("fee_cost", "total_cost"),
        )
    }
    return {
        "fill_count": len(rows),
        "buy_count": sum(str(row.get("side", "")).strip().lower() == "buy" for row in rows),
        "sell_count": sum(str(row.get("side", "")).strip().lower() == "sell" for row in rows),
        **totals,
        "total_cost": totals["fee_cost"] + totals["slippage_cost"],
    }


__all__ = [
    "CostBreakdown",
    "ExecutionCost",
    "Side",
    "apply_slippage",
    "calc_commission",
    "calc_stamp_duty",
    "calc_trade_costs",
    "calculate_execution_cost",
    "cost_from_config",
    "fill_totals",
    "get_tc",
    "is_cost_enabled",
    "legacy_cost_rate",
    "max_affordable_execution",
    "slippage_multiplier",
]
