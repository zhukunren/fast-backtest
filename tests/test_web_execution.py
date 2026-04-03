from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.results import PortfolioArtifacts, PortfolioRunResult
import web.execution as web_execution


pytestmark = pytest.mark.unit


def test_execute_web_backtest_returns_completed_with_explicit_artifacts(monkeypatch) -> None:
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = PortfolioRunResult(mode="curve", data=merged_df, artifacts=PortfolioArtifacts())
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"status": "completed"}}),
    )
    export_calls: list[tuple[str, object]] = []

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(
        web_execution,
        "export_run",
        lambda run_id, run_result=None, artifacts=None: export_calls.append((run_id, run_result or artifacts)),
    )

    result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert result.status == "completed"
    assert result.error is None
    assert result.run_result is run_result
    assert result.artifacts is run_result.artifacts
    assert result.merged_df is not None
    assert export_calls == [("web_run", run_result)]


def test_execute_web_backtest_fails_fast_when_run_result_lacks_artifacts(monkeypatch) -> None:
    merged_df = pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.1]})
    run_result = PortfolioRunResult(mode="curve", data=merged_df, artifacts=None)
    outcome = SimpleNamespace(
        result=run_result,
        ctx=SimpleNamespace(run_id="web_run", meta={"extra": {"status": "completed"}}),
    )

    monkeypatch.setattr(web_execution, "run_backtest_session_with_overrides", lambda *args, **kwargs: outcome)

    result = web_execution.execute_web_backtest(base_cfg=object(), overrides={})

    assert result.status == "failed"
    assert "PortfolioArtifacts" in str(result.error)
    assert result.artifacts is None
    assert result.merged_df is None
