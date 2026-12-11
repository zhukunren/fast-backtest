from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.engines import LedgerAssessmentSource
from backtest.orchestration import assessment_projection as assessment_owner
from backtest.orchestration import result_projection as result_owner
from tests.support.run_result_factory import ledger_execution


def test_execution_projection_uses_explicit_schema_v2_artifact_types() -> None:
    equity_curve = pd.DataFrame({"trade_date": [pd.Timestamp("2024-01-02")]})
    execution = ledger_execution(equity_curve=equity_curve)

    assert result_owner.execution_equity_curve(execution) is equity_curve
    assert result_owner.execution_trade_summary(execution) is None
    assert result_owner.execution_equity_curve(object()) is None


@pytest.mark.parametrize("engine_id", ["broker", "renamed-engine"])
def test_assessment_projection_dispatches_ledger_source_and_attaches_topn(monkeypatch, engine_id) -> None:
    summary_df = pd.DataFrame({"交易笔数": [1]})
    topn_df = pd.DataFrame({"实际交易段交易笔数": [2]})
    calls: dict[str, object] = {}

    class _AssessFacade:
        @staticmethod
        def build_assess_summary_from_broker(ctx, **kwargs):
            calls["broker"] = kwargs
            return summary_df

        @staticmethod
        def attach_topn_trade_segments_summary(base, extra):
            calls["attach"] = (base, extra)
            return base.assign(**{"实际交易段交易笔数": extra.iloc[0]["实际交易段交易笔数"]})

    monkeypatch.setattr(
        "backtest.evaluation.assess.build_assess_summary_from_broker", _AssessFacade.build_assess_summary_from_broker
    )
    monkeypatch.setattr(
        "backtest.evaluation.assess.attach_topn_trade_segments_summary",
        _AssessFacade.attach_topn_trade_segments_summary,
    )

    source = LedgerAssessmentSource(equity_curve=pd.DataFrame(), fills_df=pd.DataFrame(), risk_fills_df=pd.DataFrame())
    ctx = SimpleNamespace(execution=SimpleNamespace(report_kind="ledger_assessment"))
    result = assessment_owner.project_assessment_summary(
        ctx, assessment_source=source, engine_id=engine_id, assess_stock_count=1, topn_summary_df=topn_df
    )

    assert int(result.iloc[0]["交易笔数"]) == 1
    assert int(result.iloc[0]["实际交易段交易笔数"]) == 2
    assert calls["broker"]["fills_df"].empty
