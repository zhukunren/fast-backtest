from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

from trading.lot_rules import normalize_buy_qty, search_buy_lots
from trading.market_rules import round_price_to_tick

if TYPE_CHECKING:
    from _typeshed import ConvertibleToFloat, ConvertibleToInt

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


def _finite_float(value: object) -> float | None:
    # Runtime cost inputs are validated by the same coercions as the builtins.
    try:
        number = float(cast("ConvertibleToFloat", value))
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _integer(value: object) -> int | None:
    try:
        return int(cast("ConvertibleToInt", value))
    except (TypeError, ValueError, OverflowError):
        return None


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


def cash_can_settle(cash: float, cash_delta: float) -> bool:
    """Fees may exceed sale proceeds only when existing cash covers the difference."""
    remaining = float(cash) + float(cash_delta)
    return math.isfinite(remaining) and remaining >= -1e-9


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

    side_name = str(side).strip().lower()
    if side_name not in {"buy", "sell"}:
        raise ValueError(f"unsupported execution side: {side!r}")
    normalized_side = cast(Side, side_name)
    normalized_qty = _integer(qty)
    if normalized_qty is None or normalized_qty <= 0:
        return None
    raw = _finite_float(raw_price)
    if raw is None or raw <= 0:
        return None

    enabled = is_cost_enabled(cfg) if cost_enabled is None else bool(cost_enabled)
    tc = _resolve_tc(cfg)
    slippage_bps = 0.0
    if enabled:
        slippage_bps_value = _finite_float(getattr(tc, "slippage_bps", None))
        if slippage_bps_value is None or slippage_bps_value < 0:
            return None
        slippage_bps = slippage_bps_value
    if execution_price is None:
        try:
            execution_price = apply_slippage(raw, normalized_side, slippage_bps)
        except (ArithmeticError, TypeError, ValueError, OverflowError):
            return None
    execution = _finite_float(execution_price)
    if execution is None or execution <= 0:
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
        base_breakdown = CostBreakdown(commission=0.0, stamp_tax=0.0, slippage_cost=0.0, total=0.0)
    costs = CostBreakdown(
        commission=float(base_breakdown.commission),
        stamp_tax=float(base_breakdown.stamp_tax),
        slippage_cost=float(slippage_cost),
        total=float(base_breakdown.total),
    )
    cash_delta = -(notional + costs.fee_total) if normalized_side == "buy" else notional - costs.fee_total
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

    available_cash = _finite_float(cash)
    if available_cash is None or available_cash <= 0:
        return None
    upper_qty = _integer(qty_limit)
    if upper_qty is None or upper_qty <= 0:
        return None
    try:
        lot = max(int(lot_size or 1), 1)
    except (TypeError, ValueError, OverflowError):
        return None
    upper_qty = normalize_buy_qty(stock_code, upper_qty, lot_size=lot)
    if upper_qty <= 0:
        return None

    def evaluate(qty: int) -> ExecutionCost | None:
        candidate = calculate_execution_cost(
            raw_price,
            side="buy",
            qty=normalize_buy_qty(stock_code, qty, lot_size=lot),
            cfg=cfg,
            cost_enabled=cost_enabled,
            execution_price=execution_price,
        )
        return candidate if candidate is not None and candidate.cash_required <= available_cash else None

    return search_buy_lots(stock_code, upper_qty, lot_size=lot, evaluate=evaluate)


def fit_buy_execution_to_cash(
    execution: ExecutionCost,
    *,
    cash: float,
    lot_size: int,
    allow_partial_fill: bool,
    cfg: object,
    stock_code: str | None,
    cost_enabled: bool | None = None,
) -> ExecutionCost | None:
    """Fit a priced buy to available cash, recomputing fees if the lot changes."""
    if execution.cash_required <= cash:
        return execution
    if not allow_partial_fill:
        return None
    return max_affordable_execution(
        cash=cash,
        qty_limit=execution.qty,
        lot_size=lot_size,
        raw_price=execution.raw_price,
        execution_price=execution.execution_price,
        cfg=cfg,
        stock_code=stock_code,
        cost_enabled=cost_enabled,
    )


def fill_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, float | int]:
    """Ledger totals: total_cost is a fee; economic cost also includes slippage."""
    totals = {
        name: sum(float(row.get(field, 0.0) or 0.0) for row in rows)
        for name, field in (
            ("commission", "commission"),
            ("stamp_tax", "stamp_tax"),
            ("slippage_cost", "slippage_cost"),
            ("fee_cost", "total_cost"),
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
    "fill_totals",
    "fit_buy_execution_to_cash",
    "get_tc",
    "is_cost_enabled",
    "legacy_cost_rate",
    "max_affordable_execution",
    "slippage_multiplier",
]
