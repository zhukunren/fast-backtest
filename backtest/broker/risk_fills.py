"""Rebuild synthetic broker fills produced by portfolio-level risk scaling."""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from .risk_fill_execution import affordable_risk_buy_qty, new_risk_row
from .risk_fill_planning import desired_quantities, strategy_buy_guard
from .risk_fill_primitives import (
    RiskDay,
    RiskLedger,
    build_risk_day,
    constrained_risk_qty,
    group_fills_by_date,
    normalize_strategy_fills,
    positions_by_date,
    risk_execution_price,
    risk_trade_rejection,
    trade_price,
)
from .shadow_costs import (
    apply_shadow_strategy_fills as _apply_strategy_fills,
    build_shadow_strategy_fills_frame as _strategy_fills_frame,
    build_shadow_strategy_rejections_frame as _strategy_rejections_frame,
    starting_risk_order_index as _starting_risk_order_index,
)


@dataclass(frozen=True, slots=True)
class SyntheticRiskFillResult:
    fills_df: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_accounting_df: pd.DataFrame
    daily_position_snapshots: tuple[dict[str, Any], ...]


def _apply_risk_sell(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    code: str,
    current_qty: int,
    target_qty: int,
    price: float,
    lot_size: int,
    cost_cfg: Any,
    trade_constraints: Any,
) -> None:
    from ..risk_lot_rules import normalize_risk_sell_qty

    sell_qty = normalize_risk_sell_qty(
        code,
        current_qty - target_qty,
        position_qty=current_qty,
        lot_size=lot_size,
    )
    sell_qty = constrained_risk_qty(
        day,
        code=code,
        side="sell",
        qty=sell_qty,
        position_qty=current_qty,
        lot_size=lot_size,
        trade_constraints=trade_constraints,
    )
    row = new_risk_row(ledger, day, code=code, side="sell", qty=sell_qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return
    remaining_qty = current_qty - sell_qty
    if remaining_qty > 0:
        ledger.qty[code] = remaining_qty
    else:
        ledger.qty.pop(code, None)
    ledger.append(row)
    ledger.risk_reduced_codes.add(code)


def _apply_risk_buy(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    code: str,
    current_qty: int,
    target_qty: int,
    price: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any,
) -> None:
    qty = affordable_risk_buy_qty(
        ledger,
        code=code,
        qty=target_qty - current_qty,
        price=price,
        lot_size=lot_size,
        allow_partial_fill=allow_partial_fill,
        cost_cfg=cost_cfg,
        day=day,
    )
    qty = constrained_risk_qty(
        day,
        code=code,
        side="buy",
        qty=qty,
        position_qty=None,
        lot_size=lot_size,
        trade_constraints=trade_constraints,
    )
    if qty <= 0:
        return
    row = new_risk_row(ledger, day, code=code, side="buy", qty=qty, price=price, cost_cfg=cost_cfg)
    if row is None:
        return
    ledger.qty[code] = current_qty + qty
    ledger.append(row)


def _reconcile_risk_positions(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any,
) -> None:
    desired = desired_quantities(ledger, day, lot_size=lot_size, cost_cfg=cost_cfg)
    codes = sorted(set(ledger.qty) | set(desired), key=str.casefold)
    for code in codes:
        current_qty = int(ledger.qty.get(code, 0) or 0)
        target_qty = int(desired.get(code, 0) or 0)
        if target_qty >= current_qty:
            continue
        price = risk_execution_price(day, code, trade_constraints=trade_constraints)
        if not math.isfinite(price) or price <= 0:
            if trade_constraints is not None:
                continue
            raise DataValidationError(f"broker {day.trade_date_text}: 风控调仓缺少 {code} 的有效收盘价。")
        if risk_trade_rejection(day, code=code, side="sell", trade_constraints=trade_constraints) is not None:
            continue
        _apply_risk_sell(
            ledger,
            day,
            code=code,
            current_qty=current_qty,
            target_qty=target_qty,
            price=price,
            lot_size=lot_size,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )
    for code in codes:
        current_qty = int(ledger.qty.get(code, 0) or 0)
        target_qty = int(desired.get(code, 0) or 0)
        if target_qty <= current_qty:
            continue
        price = risk_execution_price(day, code, trade_constraints=trade_constraints)
        if not math.isfinite(price) or price <= 0:
            if trade_constraints is not None:
                continue
            raise DataValidationError(f"broker {day.trade_date_text}: 风控调仓缺少 {code} 的有效收盘价。")
        if risk_trade_rejection(day, code=code, side="buy", trade_constraints=trade_constraints) is not None:
            continue
        _apply_risk_buy(
            ledger,
            day,
            code=code,
            current_qty=current_qty,
            target_qty=target_qty,
            price=price,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )


def _record_daily_accounting(
    ledger: RiskLedger,
    day: RiskDay,
    *,
    emitted_rows: list[dict[str, Any]],
    strategy_rows: list[dict[str, Any]],
) -> None:
    for code, item in day.raw_positions.items():
        price = float(pd.to_numeric(item.get("close", item.get("trade_price", 0.0)), errors="coerce") or 0.0)
        if math.isfinite(price) and price > 0:
            ledger.last_prices[code] = price
    position_value = sum(
        int(qty) * float(ledger.last_prices.get(code, 0.0) or 0.0)
        for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
    )
    equity = float(ledger.cash + position_value)
    commission = sum(float(row.get("commission", 0.0) or 0.0) for row in emitted_rows)
    stamp_tax = sum(float(row.get("stamp_tax", 0.0) or 0.0) for row in emitted_rows)
    slippage_cost = sum(float(row.get("slippage_cost", 0.0) or 0.0) for row in emitted_rows)
    fee_cost = sum(float(row.get("total_cost", 0.0) or 0.0) for row in emitted_rows)
    risk_buy_count = sum(str(row.get("side", "")).strip().lower() == "buy" for row in emitted_rows)
    risk_sell_count = sum(str(row.get("side", "")).strip().lower() == "sell" for row in emitted_rows)
    strategy_commission = sum(float(row.get("commission", 0.0) or 0.0) for row in strategy_rows)
    strategy_stamp_tax = sum(float(row.get("stamp_tax", 0.0) or 0.0) for row in strategy_rows)
    strategy_slippage_cost = sum(float(row.get("slippage_cost", 0.0) or 0.0) for row in strategy_rows)
    strategy_fee_cost = sum(float(row.get("total_cost", 0.0) or 0.0) for row in strategy_rows)
    strategy_buy_count = sum(str(row.get("side", "")).strip().lower() == "buy" for row in strategy_rows)
    strategy_sell_count = sum(str(row.get("side", "")).strip().lower() == "sell" for row in strategy_rows)
    ledger.daily_rows.append(
        {
            COL_TRADE_DATE: day.trade_date,
            "cash": float(ledger.cash),
            "position_value": float(position_value),
            "equity": equity,
            "utilization_rate": float(position_value / equity) if equity else 0.0,
            "risk_fill_count": len(emitted_rows),
            "risk_buy_count": int(risk_buy_count),
            "risk_sell_count": int(risk_sell_count),
            "risk_commission": float(commission),
            "risk_stamp_tax": float(stamp_tax),
            "risk_slippage_cost": float(slippage_cost),
            "risk_fee_cost": float(fee_cost),
            "risk_total_cost": float(fee_cost + slippage_cost),
            "strategy_fill_count": len(strategy_rows),
            "strategy_buy_count": int(strategy_buy_count),
            "strategy_sell_count": int(strategy_sell_count),
            "strategy_commission": float(strategy_commission),
            "strategy_stamp_tax": float(strategy_stamp_tax),
            "strategy_slippage_cost": float(strategy_slippage_cost),
            "strategy_fee_cost": float(strategy_fee_cost),
            "strategy_total_cost": float(strategy_fee_cost + strategy_slippage_cost),
        }
    )
    ledger.daily_snapshots.append(
        {
            "trade_date": day.trade_date_text,
            "positions": [
                {
                    "stock_code": code,
                    "qty": int(qty),
                    "close": float(ledger.last_prices.get(code, 0.0) or 0.0),
                    "current_quote_valid": trade_price(day, code) > 0,
                }
                for code, qty in sorted(ledger.qty.items(), key=lambda item: item[0].casefold())
                if int(qty) > 0
            ],
        }
    )


def build_synthetic_risk_fill_result(
    *,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
    daily_position_snapshots: list[dict[str, Any]],
    initial_cash: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any = None,
) -> SyntheticRiskFillResult:
    if not math.isfinite(initial_cash):
        raise DataValidationError("broker 风控影子账本 initial_cash 必须为有限数值。")
    if not daily_position_snapshots or "effective_position_ratio" not in df_out.columns:
        return SyntheticRiskFillResult(
            fills_df=pd.DataFrame(),
            strategy_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_accounting_df=pd.DataFrame(),
            daily_position_snapshots=(),
        )
    normalized_fills = normalize_strategy_fills(fills_df)
    fills_by_date = group_fills_by_date(normalized_fills)
    snapshots_by_date = positions_by_date(daily_position_snapshots)
    ledger = RiskLedger(cash=float(initial_cash), next_order_idx=_starting_risk_order_index(normalized_fills))
    work = df_out.copy()
    work[COL_TRADE_DATE] = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if work[COL_TRADE_DATE].isna().any():
        raise DataValidationError("broker 风控净值 trade_date 存在 NaT。")
    work = work.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    raw_util_col = "utilization_rate_raw" if "utilization_rate_raw" in work.columns else "utilization_rate"
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        day = build_risk_day(row, raw_positions=snapshots_by_date.get(trade_date, {}), raw_util_col=raw_util_col)
        strategy_rows = _apply_strategy_fills(
            ledger,
            fills_by_date.get(trade_date, []),
            cost_cfg=cost_cfg,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            buy_guard=strategy_buy_guard(ledger, day),
            rejections=ledger.strategy_rejections,
        )
        ledger.strategy_rows.extend(strategy_rows)
        emitted_start = len(ledger.rows)
        _reconcile_risk_positions(
            ledger,
            day,
            lot_size=lot_size,
            allow_partial_fill=allow_partial_fill,
            cost_cfg=cost_cfg,
            trade_constraints=trade_constraints,
        )
        _record_daily_accounting(ledger, day, emitted_rows=ledger.rows[emitted_start:], strategy_rows=strategy_rows)
    return SyntheticRiskFillResult(
        fills_df=pd.DataFrame(ledger.rows) if ledger.rows else pd.DataFrame(),
        strategy_fills_df=_strategy_fills_frame(ledger.strategy_rows),
        strategy_rejections_df=_strategy_rejections_frame(ledger.strategy_rejections),
        daily_accounting_df=pd.DataFrame(ledger.daily_rows) if ledger.daily_rows else pd.DataFrame(),
        daily_position_snapshots=tuple(ledger.daily_snapshots),
    )


def build_synthetic_risk_fills_df(**kwargs) -> pd.DataFrame:
    return build_synthetic_risk_fill_result(**kwargs).fills_df


__all__ = ["SyntheticRiskFillResult", "build_synthetic_risk_fill_result", "build_synthetic_risk_fills_df"]
