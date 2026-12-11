"""Execute portfolio-level risk adjustments on the effective ledger."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import partial
from typing import Any

import pandas as pd

from backtest.risk.execution import RiskOrderRules
from backtest.risk.ledger import RiskLedgerDayResult, RiskLedgerReplay, group_fills_by_date, prepare_risk_days
from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError

from ..constraints import RiskQuotePolicy
from ..ledger_contracts import Side, validate_risk_event_links
from .risk_fill_primitives import (
    RiskDay,
    RiskLedger,
    build_risk_day,
    normalize_strategy_fills,
    positions_by_date,
    risk_execution_price,
    trade_price,
    valuation_price,
)
from .shadow_costs import build_shadow_strategy_fills_frame as _strategy_fills_frame
from .shadow_costs import build_shadow_strategy_rejections_frame as _strategy_rejections_frame
from .shadow_costs import starting_risk_order_index as _starting_risk_order_index


@dataclass(frozen=True, slots=True)
class RiskExecutionResult:
    fills_df: pd.DataFrame
    strategy_fills_df: pd.DataFrame
    strategy_rejections_df: pd.DataFrame
    daily_accounting_df: pd.DataFrame
    daily_position_snapshots: tuple[dict[str, Any], ...]
    risk_events_df: pd.DataFrame
    corporate_actions: tuple[dict, ...] = ()


def _record_daily_accounting(ledger: RiskLedger, day: RiskDay, accounting: RiskLedgerDayResult) -> None:
    snapshot_row = accounting.snapshot.to_record()
    snapshot_row[COL_TRADE_DATE] = snapshot_row.pop("trade_date")
    for source, totals in (("risk", accounting.risk_totals), ("strategy", accounting.strategy_totals)):
        snapshot_row.update({f"{source}_{name}": value for name, value in totals.items()})
    ledger.daily_rows.append(snapshot_row)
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


def _execution_quote(day: RiskDay, code: str, side: Side, *, quote_policy: RiskQuotePolicy) -> tuple[float, str | None]:
    price = risk_execution_price(day, code, trade_constraints=quote_policy.trade_constraints)
    if price <= 0:
        if quote_policy.trade_constraints is None:
            raise DataValidationError(f"broker {day.trade_date_text}: 风控调仓缺少 {code} 的有效收盘价。")
        return price, "missing_price"
    return price, quote_policy.rejection(day.raw_positions.get(code, {}), stock_code=code, side=side)


def build_risk_execution_result(
    *,
    df_out: pd.DataFrame,
    fills_df: pd.DataFrame,
    daily_position_snapshots: list[dict[str, Any]],
    initial_cash: float,
    lot_size: int,
    allow_partial_fill: bool,
    cost_cfg: Any,
    trade_constraints: Any = None,
    require_buy_eligibility: bool = False,
    corporate_actions=None,
    enforce_t1: bool = False,
) -> RiskExecutionResult:
    if not math.isfinite(initial_cash):
        raise DataValidationError("broker 风控影子账本 initial_cash 必须为有限数值。")
    if not daily_position_snapshots or "effective_position_ratio" not in df_out.columns:
        return RiskExecutionResult(
            fills_df=pd.DataFrame(),
            strategy_fills_df=pd.DataFrame(),
            strategy_rejections_df=pd.DataFrame(),
            daily_accounting_df=pd.DataFrame(),
            daily_position_snapshots=(),
            risk_events_df=pd.DataFrame(),
        )
    normalized_fills = normalize_strategy_fills(fills_df)
    fills_by_date = group_fills_by_date(normalized_fills)
    snapshots_by_date = positions_by_date(daily_position_snapshots)
    quote_policy = RiskQuotePolicy(trade_constraints, require_buy_eligibility=require_buy_eligibility)
    rules = RiskOrderRules(lot_size, allow_partial_fill, cost_cfg, trade_constraints, enforce_t1=enforce_t1)
    replay = RiskLedgerReplay(
        rules,
        strategy_cost_cfg=cost_cfg,
        valuation_price=valuation_price,
        trade_price=trade_price,
        execution_quote=partial(_execution_quote, quote_policy=quote_policy),
        mark_column="close",
        fallback_column="trade_price",
    )
    ledger = RiskLedger(
        cash=float(initial_cash),
        initial_capital=float(initial_cash),
        next_order_idx=_starting_risk_order_index(normalized_fills),
    )
    if corporate_actions is not None:
        from ..corporate_actions import CorporateActionAccount

        ledger.action_account = CorporateActionAccount(corporate_actions)
    work, raw_util_col = prepare_risk_days(df_out, invalid_date_message="broker 风控净值 trade_date 存在 NaT。")
    for _, row in work.iterrows():
        trade_date = pd.Timestamp(row[COL_TRADE_DATE]).normalize()
        day = build_risk_day(row, raw_positions=snapshots_by_date.get(trade_date, {}), raw_util_col=raw_util_col)
        accounting = replay.advance(
            ledger,
            day,
            fills_by_date.get(trade_date, []),
            reported_ratios=(row.get(raw_util_col, 0.0), row.get("effective_position_ratio", 0.0)),
        )
        _record_daily_accounting(ledger, day, accounting)
    risk_events_df = pd.DataFrame(ledger.risk_events) if ledger.risk_events else pd.DataFrame()
    validate_risk_event_links(risk_events_df.to_dict(orient="records"), ledger.rows)
    return RiskExecutionResult(
        fills_df=pd.DataFrame(ledger.rows) if ledger.rows else pd.DataFrame(),
        strategy_fills_df=_strategy_fills_frame(ledger.strategy_rows),
        strategy_rejections_df=_strategy_rejections_frame(ledger.strategy_rejections),
        daily_accounting_df=pd.DataFrame(ledger.daily_rows) if ledger.daily_rows else pd.DataFrame(),
        daily_position_snapshots=tuple(ledger.daily_snapshots),
        risk_events_df=risk_events_df,
        corporate_actions=tuple(ledger.action_account.journal) if ledger.action_account else (),
    )


def build_synthetic_risk_fill_result(**kwargs) -> RiskExecutionResult:
    """Compatibility alias for historical synthetic-risk replay callers."""
    return build_risk_execution_result(**kwargs)


def build_synthetic_risk_fills_df(**kwargs) -> pd.DataFrame:
    return build_risk_execution_result(**kwargs).fills_df


SyntheticRiskFillResult = RiskExecutionResult


__all__ = [
    "RiskExecutionResult",
    "SyntheticRiskFillResult",
    "build_risk_execution_result",
    "build_synthetic_risk_fill_result",
    "build_synthetic_risk_fills_df",
]
