"""Vectorized presets for legacy, slot, and slot_broker engines."""

from __future__ import annotations

import pandas as pd

from backtest.allocation.allocator import build_trade_segments
from backtest.decisions import DecisionBatch
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.result import LedgerExecutionArtifacts, VectorizedExecutionArtifacts, merge_ledger_rejections
from core.exceptions import DataValidationError

from .contracts import CalculationPolicy, EngineRequest, EngineResult, SegmentAssessmentSource


class VectorizedPreset:
    def __init__(self, engine_id: str, portfolio_policy: CalculationPolicy) -> None:
        if portfolio_policy.account_model not in {"close_returns", "cash_slots"} or portfolio_policy.kind not in {
            "aggregate",
            "ledger",
        }:
            raise ValueError("vectorized preset requires a segment aggregation policy")
        self.engine_id = engine_id
        self.portfolio_policy = portfolio_policy

    @property
    def supports_reentry_rebalance(self) -> bool:
        """The cash merge component used by this preset implements slot reentry."""
        return self.portfolio_policy.account_model == "cash_slots"

    def run(self, request: EngineRequest) -> EngineResult:
        if request.engine_spec.engine_id != self.engine_id:
            raise DataValidationError("engine request does not match composed preset")
        calculation = request.engine_spec.calculation
        if calculation.account_model != self.portfolio_policy.account_model or calculation.kind not in {
            "segments",
            self.portfolio_policy.kind,
        }:
            raise DataValidationError("calculation policy does not match composed vectorized preset")
        if not isinstance(request.decision, DecisionBatch):
            raise DataValidationError(f"{self.engine_id} requires DecisionBatch")
        strategy_spec = request.engine_spec.strategy_spec
        if strategy_spec is None:
            raise DataValidationError(f"{self.engine_id} requires strategy_spec")
        if bool(getattr(request.engine_spec.runtime_config.portfolio, "rebalance_on_reentry", False)) and not (
            self.supports_reentry_rebalance and request.engine_spec.supports_reentry_rebalance
        ):
            raise DataValidationError("reentry rebalance was not admitted by the execution profile")

        decision = request.decision
        allocation = build_trade_segments(
            selection=decision.selection,
            quote_store=decision.quote_store,
            trade_days=decision.trade_days,
            execution_policy=request.execution_policy,
            cfg=request.engine_spec.runtime_config,
            spec=strategy_spec,
            check_cancelled=request.services.check_cancelled,
            stage_measure=request.services.stage_measure,
        )
        request.services.check_cancelled()
        diagnostics = dict(allocation.diagnostics or {})
        actions = getattr(request.engine_spec.runtime_config, "corporate_actions", None)
        assessment_source = SegmentAssessmentSource(
            trading_frames=dict(allocation.trading_dfs),
            accounting_mode=calculation.accounting_mode,
            quote_store=decision.quote_store,
            corporate_actions=actions,
            trade_days=decision.trade_days if actions else None,
        )
        if calculation.kind == "segments":
            execution = VectorizedExecutionArtifacts(
                equity_curve=None,
                trading_frames=dict(allocation.trading_dfs),
                processed_frames={},
                diagnostics=diagnostics,
            )
            return EngineResult(
                engine_id=self.engine_id,
                execution=execution,
                diagnostics=diagnostics,
                assessment_source=assessment_source,
            )

        merge_result = merge_net_value_result_from_trading_dfs(
            allocation.trading_dfs,
            accounting_mode=assessment_source.accounting_mode,
            collect_ledger_artifacts=calculation.kind == "ledger",
            quote_store=decision.quote_store,
            trade_days=decision.trade_days,
            execution_policy=request.execution_policy,
            cfg=request.engine_spec.runtime_config,
            spec=strategy_spec,
            risk_cfg=request.risk_policy,
            net_value_runtime=request.services.net_value_runtime,
            check_cancelled=request.services.check_cancelled,
            stage_measure=request.services.stage_measure,
        )
        request.services.check_cancelled()
        if calculation.kind == "ledger":
            execution = LedgerExecutionArtifacts(
                corporate_actions=getattr(merge_result, "corporate_actions", ()),
                equity_curve=merge_result.merged_df,
                orders_df=_frame_or_empty(merge_result.portfolio_orders_df),
                fills_df=_frame_or_empty(merge_result.portfolio_fills_df),
                risk_orders_df=_frame_or_empty(merge_result.risk_orders_df),
                risk_fills_df=_frame_or_empty(merge_result.risk_fills_df),
                rejections_df=merge_ledger_rejections(
                    merge_result.portfolio_orders_df, merge_result.strategy_rejections_df
                ),
                daily_state_df=merge_result.merged_df,
                trading_frames=dict(allocation.trading_dfs),
                processed_frames=dict(merge_result.processed_dfs),
                trade_segments_df=merge_result.trade_segments_df,
                trade_segments_summary_df=merge_result.trade_segments_summary_df,
                risk_control_summary_df=merge_result.risk_control_summary_df,
                risk_control_events_df=merge_result.risk_control_events_df,
                cost_summary_df=merge_result.cost_summary_df,
                diagnostics=diagnostics,
            )
        else:
            execution = VectorizedExecutionArtifacts(
                equity_curve=merge_result.merged_df,
                trading_frames=dict(allocation.trading_dfs),
                processed_frames=dict(merge_result.processed_dfs),
                trade_segments_df=merge_result.trade_segments_df,
                trade_segments_summary_df=merge_result.trade_segments_summary_df,
                risk_control_summary_df=merge_result.risk_control_summary_df,
                risk_control_events_df=merge_result.risk_control_events_df,
                cost_summary_df=merge_result.cost_summary_df,
                diagnostics=diagnostics,
            )
        return EngineResult(
            engine_id=self.engine_id, execution=execution, diagnostics=diagnostics, assessment_source=assessment_source
        )


def _frame_or_empty(value: pd.DataFrame | None) -> pd.DataFrame:
    return value if isinstance(value, pd.DataFrame) else pd.DataFrame()


__all__ = ["VectorizedPreset"]
