"""
Structured result for broker portfolio execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.constants import COL_TRADE_DATE
from core.frames.invariants import ensure_trade_date_normalized

from ..ledger_contracts import validate_ledger_invariants
from .execution_contracts import BrokerExecutionState
from .risk_overlay import daily_return_from_net_value
from .risk_portfolio_overlay import apply_risk_overlay, project_strategy_orders


@dataclass(frozen=True, slots=True)
class BrokerPortfolioResult:
    merged_df: pd.DataFrame
    orders_df: pd.DataFrame
    fills_df: pd.DataFrame
    risk_fills_df: pd.DataFrame
    daily_position_snapshots: tuple[dict[str, object], ...]
    strategy_rejections_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    risk_control_events_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    corporate_actions: tuple[dict, ...] = ()


@dataclass(slots=True)
class BrokerResultProjector:
    """Project broker ledgers, risk overlay, snapshots, and the equity curve."""

    state: BrokerExecutionState

    @staticmethod
    def empty(trade_days: list[pd.Timestamp], *, initial_capital: float) -> BrokerPortfolioResult:
        equity_curve = pd.DataFrame(
            {
                COL_TRADE_DATE: trade_days,
                "equity": [float(initial_capital)] * len(trade_days),
                "cash": [float(initial_capital)] * len(trade_days),
                "position_value": [0.0] * len(trade_days),
                "utilization_rate": [0.0] * len(trade_days),
                "net_value": [1.0] * len(trade_days),
                "daily_return": [0.0] * len(trade_days),
                "sum_net_value": [1.0] * len(trade_days),
            }
        )
        return BrokerPortfolioResult(
            merged_df=equity_curve,
            orders_df=pd.DataFrame(),
            fills_df=pd.DataFrame(),
            risk_fills_df=pd.DataFrame(),
            daily_position_snapshots=(),
            strategy_rejections_df=pd.DataFrame(),
            risk_control_events_df=pd.DataFrame(),
        )

    def build(self) -> BrokerPortfolioResult:
        account = self.state.broker.action_account
        actions = tuple(account.journal) if account else ()
        validate_ledger_invariants(
            self.state.broker.orders, self.state.broker.fills, self.state.daily_rows, corporate_actions=actions
        )
        equity_curve, orders_df, fills_df = self._build_frames()
        risk_result = apply_risk_overlay(self.state, equity_curve, fills_df)
        if self.state.risk_cfg is not None and bool(getattr(self.state.risk_cfg, "enabled", False)):
            orders_df = project_strategy_orders(
                orders_df, risk_result.strategy_fills_df, risk_result.strategy_rejections_df
            )
            validate_ledger_invariants(
                orders_df.to_dict(orient="records"),
                risk_result.strategy_fills_df.to_dict(orient="records"),
                corporate_actions=risk_result.corporate_actions,
            )
        return BrokerPortfolioResult(
            merged_df=risk_result.equity_curve,
            orders_df=orders_df,
            fills_df=risk_result.strategy_fills_df,
            risk_fills_df=risk_result.risk_fills_df,
            daily_position_snapshots=risk_result.daily_position_snapshots,
            strategy_rejections_df=risk_result.strategy_rejections_df,
            risk_control_events_df=risk_result.risk_control_events_df,
            corporate_actions=risk_result.corporate_actions,
        )

    def _build_frames(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        state = self.state
        equity_curve = ensure_trade_date_normalized(pd.DataFrame(state.daily_rows), col=COL_TRADE_DATE)
        equity_curve = equity_curve.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        equity_curve["net_value"] = equity_curve["equity"] / float(state.cfg.portfolio.initial_capital)
        equity_curve["daily_return"] = daily_return_from_net_value(equity_curve["net_value"])
        equity_curve["sum_net_value"] = equity_curve["net_value"]
        orders_df = (
            pd.DataFrame([order.to_intent().to_record() for order in state.broker.orders])
            if state.broker.orders
            else pd.DataFrame()
        )
        fills_df = (
            pd.DataFrame([fill.to_event().to_record() for fill in state.broker.fills])
            if state.broker.fills
            else pd.DataFrame()
        )
        if not fills_df.empty and "source" not in fills_df.columns:
            fills_df["source"] = "strategy"
        return equity_curve, orders_df, fills_df


__all__ = ["BrokerPortfolioResult", "BrokerResultProjector"]
