"""Cost and sizing helpers for net-value cash execution."""
from __future__ import annotations

import numpy as np

from core.constants import FLOAT_TOLERANCE
from core.exceptions import ConfigurationError
from trading.lot_rules import normalize_buy_qty

from ..costs import (
    calculate_execution_cost,
    legacy_cost_rate,
    max_affordable_execution,
)


def _trade_cost_rates_from_config(cfg) -> tuple[float, float]:
    return (
        legacy_cost_rate(cfg, side="buy"),
        legacy_cost_rate(cfg, side="sell"),
    )


def _require_portfolio_fraction(value: object, *, name: str) -> float:
    try:
        pct = float(value)
    except Exception as exc:
        raise ConfigurationError(f"{name} 非法，必须是 (0, 1] 区间内的数值。") from exc
    if not (0.0 < pct <= 1.0):
        raise ConfigurationError(f"{name}={pct} 非法，必须在 (0, 1] 区间内。")
    return pct


def _resolve_slot_like_single_position_ratio(
    *,
    initial_capital: float,
    portfolio_initial_capital: float | None,
    max_single_position_pct: float,
) -> float:
    """Translate portfolio-level cap into a slot-level rolling cap ratio."""
    slot_capital = float(initial_capital)
    total_capital = float(portfolio_initial_capital if portfolio_initial_capital is not None else initial_capital)
    if not np.isfinite(slot_capital) or slot_capital <= 0:
        return float(max_single_position_pct)
    if not np.isfinite(total_capital) or total_capital <= 0:
        return float(max_single_position_pct)
    slot_count = total_capital / slot_capital
    rounded_slot_count = round(slot_count)
    if np.isclose(slot_count, rounded_slot_count, rtol=0.0, atol=1e-9):
        slot_count = float(rounded_slot_count)
    slot_count = max(float(slot_count), 1.0)
    return min(float(max_single_position_pct) * slot_count, 1.0)


def _calc_order_costs(
    *,
    qty: int,
    exec_price: float,
    raw_price: float,
    side: str,
    cfg,
    cost_enabled: bool,
) -> tuple[float, float, float, float, float]:
    if qty <= 0:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    execution = calculate_execution_cost(
        raw_price,
        side=side,
        qty=qty,
        cfg=cfg,
        cost_enabled=cost_enabled,
        execution_price=exec_price,
    )
    if execution is None:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    return (
        float(execution.notional),
        float(execution.slippage_cost),
        float(execution.commission),
        float(execution.stamp_tax),
        float(execution.total_cost),
    )


def _max_affordable_buy_qty(
    *,
    cash: float,
    qty_limit: int,
    lot_size: int,
    exec_price: float,
    open_price: float,
    cfg,
    cost_enabled: bool,
    stock_code: str | None = None,
) -> tuple[int, float, float, float, float, float]:
    qty_limit = normalize_buy_qty(stock_code, qty_limit, lot_size=lot_size)
    if cash <= FLOAT_TOLERANCE or qty_limit <= 0 or exec_price <= FLOAT_TOLERANCE:
        return 0, 0.0, 0.0, 0.0, 0.0, 0.0

    execution = max_affordable_execution(
        cash=cash,
        qty_limit=qty_limit,
        lot_size=lot_size,
        raw_price=open_price,
        cfg=cfg,
        stock_code=stock_code,
        cost_enabled=cost_enabled,
    )
    if execution is None:
        return 0, 0.0, 0.0, 0.0, 0.0, 0.0
    return (
        int(execution.qty),
        float(execution.notional),
        float(execution.slippage_cost),
        float(execution.commission),
        float(execution.stamp_tax),
        float(execution.total_cost),
    )
