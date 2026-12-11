"""Assessment-source dispatch at the orchestration result boundary."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, cast

import pandas as pd

from backtest.context import BacktestContext
from backtest.engines import EngineResult, LedgerAssessmentSource, SegmentAssessmentSource
from backtest.result import TargetWeightExecutionArtifacts
from core.exceptions import DataValidationError


def _terminal_marks_from_positions(positions_df: pd.DataFrame) -> dict[str, tuple[pd.Timestamp, float]]:
    """Return one explicit close mark for every open target-weight position."""
    if not isinstance(positions_df, pd.DataFrame):
        raise DataValidationError("target_weight assess requires final position marks")
    required = {"stock_code", "qty", "last_price", "last_date"}
    missing = sorted(required.difference(positions_df.columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"target_weight assess final positions are missing columns: {missing}")

    def positive_finite(value: object) -> float | None:
        try:
            number = float(cast(Any, value))
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) and number > 0 else None

    marks: dict[str, tuple[pd.Timestamp, float]] = {}
    records = positions_df.to_dict(orient="records")
    for record in sorted(records, key=lambda item: str(item.get("stock_code") or "").casefold()):
        code = str(record.get("stock_code") or "").strip()
        qty = positive_finite(record.get("qty"))
        if not code or qty is None:
            raise DataValidationError("target_weight assess final position is invalid")
        last_date = pd.to_datetime(str(record.get("last_date")), errors="coerce")
        last_price = positive_finite(record.get("last_price"))
        if pd.isna(last_date) or last_price is None:
            raise DataValidationError(f"target_weight assess final mark is invalid: {code}")
        if code in marks:
            raise DataValidationError(f"target_weight assess has duplicate final position mark: {code}")
        marks[code] = (pd.Timestamp(str(last_date)).normalize(), last_price)
    return marks


def project_ledger_assessment(result: EngineResult, *, logger: Any = None) -> EngineResult:
    """Add report trade segments to an existing account result without trading again."""
    execution = result.execution
    if not isinstance(result.assessment_source, LedgerAssessmentSource):
        raise DataValidationError("ledger assessment requires an explicit account source")
    if not isinstance(execution, TargetWeightExecutionArtifacts):
        return result
    from backtest.evaluation.assess_broker_projection import build_assess_trades_from_broker_fills
    from backtest.evaluation.trade_segment_summary import build_trade_segments_summary_df

    trade_segments_df = build_assess_trades_from_broker_fills(
        execution.fills_df,
        risk_fills_df=execution.risk_fills_df,
        logger=logger,
        terminal_marks=_terminal_marks_from_positions(execution.positions_df),
        require_terminal_marks=True,
        corporate_actions=execution.corporate_actions,
    )
    projected = replace(
        execution,
        trade_segments_df=trade_segments_df,
        trade_segments_summary_df=build_trade_segments_summary_df(trade_segments_df, prefix="实际交易段"),
    )
    return replace(
        result,
        execution=projected,
        assessment_source=LedgerAssessmentSource(
            equity_curve=execution.equity_curve,
            fills_df=execution.fills_df,
            risk_fills_df=execution.risk_fills_df,
            trade_segments_df=trade_segments_df,
        ),
    )


def project_assessment_summary(
    ctx: BacktestContext,
    *,
    assessment_source: object,
    engine_id: str | None,
    assess_stock_count: int,
    topn_summary_df: pd.DataFrame | None,
) -> pd.DataFrame:
    """Dispatch explicit engine assessment inputs and attach TopN diagnostics."""
    # Resolve the stable facade at call time so existing assess API monkeypatches
    # remain effective for tests and downstream integrations.
    from backtest.evaluation import assess

    report_kind = ctx.execution.report_kind
    if report_kind == "signal_assessment" and not isinstance(assessment_source, SegmentAssessmentSource):
        raise DataValidationError("signal assessment requires an explicit segment source")
    if report_kind == "ledger_assessment" and not isinstance(assessment_source, LedgerAssessmentSource):
        raise DataValidationError("ledger assessment requires an explicit account source")
    if isinstance(assessment_source, SegmentAssessmentSource):
        summary_df = assess.build_assess_summary_from_segments(
            ctx,
            dict(assessment_source.trading_frames),
            assess_stock_count=assess_stock_count,
            accounting_mode=assessment_source.accounting_mode,
            quote_store=assessment_source.quote_store,
            **(
                {"corporate_actions": assessment_source.corporate_actions, "trade_days": assessment_source.trade_days}
                if assessment_source.corporate_actions is not None
                else {}
            ),
        )
    elif isinstance(assessment_source, LedgerAssessmentSource):
        summary_df = assess.build_assess_summary_from_broker(
            ctx,
            merged_df=assessment_source.equity_curve,
            assess_stock_count=assess_stock_count,
            fills_df=assessment_source.fills_df,
            risk_fills_df=assessment_source.risk_fills_df,
            trades_df=assessment_source.trade_segments_df,
        )
    else:
        raise DataValidationError(f"engine {engine_id!r} did not provide an assessment source")
    return assess.attach_topn_trade_segments_summary(summary_df, topn_summary_df)


__all__ = ["project_assessment_summary", "project_ledger_assessment"]
