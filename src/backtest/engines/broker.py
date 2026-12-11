"""Broker portfolio-engine preset."""

from __future__ import annotations

from typing import Any, cast

import pandas as pd

from backtest.broker.cost_summary import build_broker_cost_summary
from backtest.broker.runner import run_broker_portfolio
from backtest.decisions import DecisionBatch
from backtest.evaluation.assess import build_actual_trade_segments_from_broker
from backtest.evaluation.trade_segment_summary import build_trade_segments_summary_df
from backtest.result import LedgerExecutionArtifacts, merge_ledger_rejections
from backtest.slot_broker import build_slot_broker_risk_orders
from core.exceptions import DataValidationError

from .contracts import EngineRequest, EngineResult, LedgerAssessmentSource


class BrokerPreset:
    engine_id = "broker"

    def run(self, request: EngineRequest) -> EngineResult:
        if request.engine_spec.engine_id != self.engine_id:
            raise DataValidationError("engine request does not match broker preset")
        request.engine_spec.calculation.require("shared_cash", "ledger")
        if not isinstance(request.decision, DecisionBatch):
            raise DataValidationError("broker requires DecisionBatch")
        strategy_spec = request.engine_spec.strategy_spec
        if strategy_spec is None:
            raise DataValidationError("broker requires strategy_spec")
        decision = request.decision
        with request.services.measure("engine_broker_account"):
            broker_result = run_broker_portfolio(
                decision.selection,
                decision.quote_store,
                decision.trade_days,
                logger=request.services.logger,
                run_id=request.services.run_id,
                cfg=request.engine_spec.runtime_config,
                spec=strategy_spec,
                execution_policy=request.execution_policy,
                risk_cfg=request.risk_policy,
                check_cancelled=request.services.check_cancelled,
            )
        snapshots = broker_result.daily_position_snapshots
        terminal = snapshots[-1] if snapshots else {"positions": []}
        positions = cast(list[dict[str, Any]], terminal["positions"])
        terminal_marks = {
            item["stock_code"]: (pd.Timestamp(str(terminal["trade_date"])), float(item["close"]))
            for item in positions
            if int(item["qty"]) > 0
        }
        trade_segments_df = build_actual_trade_segments_from_broker(
            fills_df=broker_result.fills_df,
            risk_fills_df=broker_result.risk_fills_df,
            logger=request.services.logger,
            terminal_marks=terminal_marks,
            require_terminal_marks=True,
            corporate_actions=broker_result.corporate_actions,
        )
        trade_segments_summary_df = build_trade_segments_summary_df(trade_segments_df, prefix="实际交易段")
        risk_orders_df = build_slot_broker_risk_orders(broker_result.risk_fills_df)
        runtime_config = request.engine_spec.runtime_config
        cost_summary_df = build_broker_cost_summary(
            merged_df=broker_result.merged_df,
            fills_df=broker_result.fills_df,
            risk_fills_df=broker_result.risk_fills_df,
            initial_capital=float(runtime_config.portfolio.initial_capital),
            cost_cfg=runtime_config.transaction_cost,
        )
        execution = LedgerExecutionArtifacts(
            equity_curve=broker_result.merged_df,
            orders_df=broker_result.orders_df,
            fills_df=broker_result.fills_df,
            risk_orders_df=risk_orders_df,
            risk_fills_df=broker_result.risk_fills_df,
            rejections_df=merge_ledger_rejections(broker_result.orders_df, broker_result.strategy_rejections_df),
            daily_state_df=broker_result.merged_df,
            daily_position_snapshots=broker_result.daily_position_snapshots,
            trade_segments_df=trade_segments_df,
            trade_segments_summary_df=trade_segments_summary_df,
            risk_control_events_df=broker_result.risk_control_events_df,
            cost_summary_df=cost_summary_df,
            corporate_actions=broker_result.corporate_actions,
        )
        return EngineResult(
            engine_id=self.engine_id,
            execution=execution,
            diagnostics={},
            assessment_source=LedgerAssessmentSource(
                equity_curve=broker_result.merged_df,
                fills_df=broker_result.fills_df,
                risk_fills_df=broker_result.risk_fills_df,
                trade_segments_df=trade_segments_df,
            ),
        )


__all__ = ["BrokerPreset"]
