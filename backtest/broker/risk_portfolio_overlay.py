"""Portfolio-level risk overlay for broker execution results."""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Iterator
from typing import Any

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.invariants import ensure_trade_date_normalized
from ..risk_control import _resolve_effective_position_ratio, apply_risk_fsm
from .risk_fills import build_risk_execution_result as _build_risk_execution_result
from .risk_overlay import daily_return_from_net_value as _daily_return_from_net_value
from .risk_overlay import risk_execution_flags as _risk_execution_flags


@dataclass(frozen=True, slots=True)
class RiskOverlayResult:
    equity_curve: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    risk_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_position_snapshots: tuple[dict[str, Any], ...]
    risk_control_events_df: pd.DataFrame

    def __iter__(self) -> Iterator[object]:
        """Keep the historical five-value unpacking contract for callers."""

        yield self.equity_curve
        yield self.strategy_fills_df
        yield self.risk_fills_df
        yield self.strategy_rejections_df
        yield self.daily_position_snapshots


def project_strategy_orders(
    orders_df: pd.DataFrame,
    strategy_fills_df: pd.DataFrame,
    strategy_rejections_df: pd.DataFrame,
) -> pd.DataFrame:
    """Align strategy order status with the effective risk-ledger replay."""

    if not isinstance(orders_df, pd.DataFrame) or orders_df.empty:
        return orders_df
    out = orders_df.copy()
    if "order_id" not in out.columns:
        return out
    accepted: dict[str, int] = {}
    if isinstance(strategy_fills_df, pd.DataFrame) and not strategy_fills_df.empty:
        for order_id, frame in strategy_fills_df.groupby("order_id", sort=False):
            qty_values = frame["qty"] if "qty" in frame.columns else pd.Series(dtype="float64")
            accepted[str(order_id)] = int(
                pd.to_numeric(qty_values, errors="coerce")
                .fillna(0)
                .sum()
            )
    rejected: dict[str, tuple[int, str]] = {}
    if isinstance(strategy_rejections_df, pd.DataFrame) and not strategy_rejections_df.empty:
        for _, row in strategy_rejections_df.iterrows():
            order_id = str(row.get("order_id") or "").strip()
            if not order_id:
                continue
            requested = int(
                pd.to_numeric(
                    row.get("requested_qty", row.get("qty", 0)),
                    errors="coerce",
                )
                or 0
            )
            rejected[order_id] = (requested, str(row.get("reason") or "risk_rejected"))

    for index, row in out.iterrows():
        order_id = str(row.get("order_id") or "").strip()
        status = str(row.get("status") or "").strip().lower()
        if status != "filled" or not order_id:
            continue
        requested = int(
            pd.to_numeric(
                row.get("requested_qty", row.get("qty", 0)),
                errors="coerce",
            )
            or 0
        )
        if order_id in rejected:
            rejected_requested, reason = rejected[order_id]
            requested = max(requested, rejected_requested)
            out.at[index, "qty"] = requested
            out.at[index, "requested_qty"] = requested
            out.at[index, "filled_qty"] = 0
            out.at[index, "remaining_qty"] = requested
            out.at[index, "status"] = "rejected"
            out.at[index, "reason"] = reason
            continue
        if order_id not in accepted:
            continue
        filled = min(max(accepted[order_id], 0), requested)
        out.at[index, "qty"] = requested
        out.at[index, "requested_qty"] = requested
        out.at[index, "filled_qty"] = filled
        out.at[index, "remaining_qty"] = max(requested - filled, 0)
        out.at[index, "status"] = "filled" if filled > 0 else "rejected"
        out.at[index, "reason"] = "partial_fill" if 0 < filled < requested else ""
    return out


def apply_risk_overlay(
    run: Any,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
) -> RiskOverlayResult:
    risk_cfg = run.risk_cfg
    if risk_cfg is None or not bool(getattr(risk_cfg, "enabled", False)):
        snapshots = tuple(dict(item) for item in run.daily_position_snapshots)
        return RiskOverlayResult(
            equity_curve=df_out,
            strategy_fills_df=fills_df,
            risk_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_position_snapshots=snapshots,
            risk_control_events_df=pd.DataFrame(),
        )
    position, buy_exec, sell_exec = _risk_execution_flags(df_out, fills_df)
    raw_position_ratio = (
        pd.to_numeric(df_out["utilization_rate"], errors="coerce")
        .fillna(0.0)
        .to_numpy(dtype="float64", copy=False)
    )
    daily_returns = pd.to_numeric(df_out["daily_return"], errors="coerce").fillna(0.0).to_numpy(
        dtype="float64",
        copy=False,
    )
    risk_cols = apply_risk_fsm(
        daily_returns,
        buy_exec,
        sell_exec,
        position,
        enable_nv=bool(getattr(risk_cfg, "enable_nv", False)),
        enable_dd=bool(getattr(risk_cfg, "enable_dd", False)),
        warn_dd=float(getattr(risk_cfg, "warn_dd", -0.10)),
        danger_dd=float(getattr(risk_cfg, "danger_dd", -0.20)),
        lock_dd=float(getattr(risk_cfg, "lock_dd", -0.30)),
        nv_warn=float(getattr(risk_cfg, "nv_warn", 0.9)),
        nv_danger=float(getattr(risk_cfg, "nv_danger", 0.8)),
        nv_clear=float(getattr(risk_cfg, "nv_clear", 0.5)),
        nv_ratios=tuple(float(value) for value in getattr(risk_cfg, "nv_ratios", (1.0, 0.8, 0.5, 0.3))),
        dd_ratios=tuple(float(value) for value in getattr(risk_cfg, "dd_ratios", (1.0, 0.8, 0.5, 0.3))),
        daily_return_scope="portfolio",
        portfolio_position_ratio=raw_position_ratio,
    )
    for key, value in risk_cols.items():
        df_out[key] = value
    raw_columns = {
        "net_value_raw": "net_value",
        "equity_raw": "equity",
        "cash_raw": "cash",
        "position_value_raw": "position_value",
    }
    for raw_name, source_name in raw_columns.items():
        if raw_name not in df_out.columns:
            df_out[raw_name] = df_out[source_name]
    if "utilization_rate_raw" not in df_out.columns:
        df_out["utilization_rate_raw"] = pd.to_numeric(
            df_out["utilization_rate"],
            errors="coerce",
        ).fillna(0.0)
    effective_ratio = _resolve_effective_position_ratio(
        raw_ratio=df_out["utilization_rate_raw"],
        final_ratio=df_out["final_position_ratio"],
    )
    risk_equity_model = (
        pd.to_numeric(df_out["equity_final"], errors="coerce").fillna(0.0)
        * float(run.cfg.portfolio.initial_capital)
    )
    df_out["effective_position_ratio"] = effective_ratio
    df_out["equity_risk_model"] = risk_equity_model
    risk_fill_result = _build_risk_execution_result(
        df_out=df_out,
        fills_df=fills_df,
        daily_position_snapshots=run.daily_position_snapshots,
        initial_cash=float(run.cfg.portfolio.initial_capital),
        lot_size=run.lot_size,
        allow_partial_fill=bool(run.cfg.portfolio.allow_partial_fill),
        cost_cfg=run.cfg.transaction_cost,
        trade_constraints=run.constraints,
    )
    risk_fills_df = risk_fill_result.fills_df
    accounting_df = risk_fill_result.daily_accounting_df
    if accounting_df.empty or len(accounting_df) != len(df_out):
        raise DataValidationError("broker 风控影子账本缺失，无法闭合 cash + position_value = equity。")
    accounting_df = ensure_trade_date_normalized(accounting_df, col=COL_TRADE_DATE)
    accounting_df = accounting_df.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    output_dates = pd.to_datetime(df_out[COL_TRADE_DATE], errors="coerce").dt.normalize()
    accounting_dates = pd.to_datetime(accounting_df[COL_TRADE_DATE], errors="coerce").dt.normalize()
    if not output_dates.reset_index(drop=True).equals(accounting_dates.reset_index(drop=True)):
        raise DataValidationError("broker 风控影子账本日期与净值日期不一致。")

    accounting_columns = (
        "cash",
        "position_value",
        "equity",
        "utilization_rate",
        "risk_fill_count",
        "risk_buy_count",
        "risk_sell_count",
        "risk_commission",
        "risk_stamp_tax",
        "risk_slippage_cost",
        "risk_fee_cost",
        "risk_total_cost",
        "strategy_fill_count",
        "strategy_buy_count",
        "strategy_sell_count",
        "strategy_commission",
        "strategy_stamp_tax",
        "strategy_slippage_cost",
        "strategy_fee_cost",
        "strategy_total_cost",
    )
    for column in accounting_columns:
        df_out[column] = pd.to_numeric(accounting_df[column], errors="raise").to_numpy(copy=False)
    initial_capital = float(run.cfg.portfolio.initial_capital)
    df_out["net_value"] = df_out["equity"] / initial_capital
    df_out["equity_final"] = df_out["net_value"]
    df_out["sum_net_value"] = df_out["net_value"]
    df_out["daily_return"] = _daily_return_from_net_value(df_out["net_value"])
    df_out["cash_equity"] = df_out["cash"] / initial_capital
    df_out["invested_equity"] = df_out["position_value"] / initial_capital
    peak = df_out["net_value"].cummax()
    df_out["drawdown"] = df_out["net_value"] / peak - 1.0
    return RiskOverlayResult(
        equity_curve=df_out,
        strategy_fills_df=risk_fill_result.strategy_fills_df,
        risk_fills_df=risk_fills_df,
        strategy_rejections_df=risk_fill_result.strategy_rejections_df,
        daily_position_snapshots=risk_fill_result.daily_position_snapshots,
        risk_control_events_df=risk_fill_result.risk_events_df,
    )


__all__ = ["RiskOverlayResult", "apply_risk_overlay", "project_strategy_orders"]
