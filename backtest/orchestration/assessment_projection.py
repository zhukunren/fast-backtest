"""Assessment-source dispatch at the orchestration result boundary."""
from __future__ import annotations

import pandas as pd

from core.exceptions import DataValidationError

from backtest.context import BacktestContext
from backtest.engines import LedgerAssessmentSource, SegmentAssessmentSource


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

    if isinstance(assessment_source, SegmentAssessmentSource):
        summary_df = assess.build_assess_summary_from_segments(
            ctx,
            dict(assessment_source.trading_frames),
            assess_stock_count=assess_stock_count,
            accounting_mode=assessment_source.accounting_mode,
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
        raise DataValidationError(
            f"engine {engine_id!r} did not provide an assessment source"
        )
    return assess.attach_topn_trade_segments_summary(
        summary_df,
        topn_summary_df,
    )


__all__ = ["project_assessment_summary"]
