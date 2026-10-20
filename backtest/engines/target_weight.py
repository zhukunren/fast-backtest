"""Strategy-sourced absolute-weight preset backed by the shared broker."""

from __future__ import annotations

from dataclasses import replace

from backtest.decisions import TargetWeightProgramDecision
from core.exceptions import DataValidationError

from .contracts import EngineRequest, EngineResult, LedgerAssessmentSource


class TargetWeightPreset:
    engine_id = "target_weight"

    def run(self, request: EngineRequest) -> EngineResult:
        mode = str(request.run_spec.mode or "").strip().casefold()
        if request.engine_spec.engine_id != self.engine_id or mode not in {"curve", "assess"}:
            raise DataValidationError("target_weight preset supports only matching curve or assess requests")
        if not isinstance(request.decision, TargetWeightProgramDecision) or request.engine_spec.strategy_spec is None:
            raise DataValidationError("target_weight requires a strategy-owned TargetWeightProgramDecision")
        if request.risk_policy.enabled:
            raise DataValidationError("target_weight risk overlays are not yet supported")
        policy = request.execution_policy
        if (
            policy.buy_timing != "next_open"
            or policy.sell_timing != "next_open"
            or policy.allow_intraday
            or not policy.shift_t1_sell
        ):
            raise DataValidationError("target_weight requires next_open execution with T+1")
        from backtest.target_weight.decision import validate_target_weight_trade_constraints
        from backtest.target_weight.runner import run_target_weight_program

        validate_target_weight_trade_constraints(request.engine_spec.runtime_config.trade_constraints)
        execution = run_target_weight_program(
            request.decision,
            runtime_config=request.engine_spec.runtime_config,
            start_time=request.run_spec.start_time,
            end_time=request.run_spec.end_time,
            check_cancelled=request.services.check_cancelled,
        )
        assessment_source = None
        if mode == "assess":
            from backtest.evaluation.assess_broker_projection import build_assess_trades_from_broker_fills
            from backtest.evaluation.trade_segment_summary import build_trade_segments_summary_df
            from backtest.target_weight.assessment import terminal_marks_from_positions

            terminal_marks = terminal_marks_from_positions(execution.positions_df)
            trade_segments_df = build_assess_trades_from_broker_fills(
                execution.fills_df,
                risk_fills_df=execution.risk_fills_df,
                logger=request.services.logger,
                terminal_marks=terminal_marks,
                require_terminal_marks=True,
            )
            execution = replace(
                execution,
                trade_segments_df=trade_segments_df,
                trade_segments_summary_df=build_trade_segments_summary_df(trade_segments_df, prefix="实际交易段"),
            )
            assessment_source = LedgerAssessmentSource(
                equity_curve=execution.equity_curve,
                fills_df=execution.fills_df,
                risk_fills_df=execution.risk_fills_df,
                trade_segments_df=trade_segments_df,
            )
        return EngineResult(
            engine_id=self.engine_id,
            execution=execution,
            diagnostics=dict(execution.diagnostics or {}),
            assessment_source=assessment_source,
        )
