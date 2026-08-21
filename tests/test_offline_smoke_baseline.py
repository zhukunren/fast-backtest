from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.offline_smoke_service import run_offline_smoke_backtest
from backtest.decisions import SignalDecisionArtifacts
from backtest.result import CurvePayload
from tests_support import stub_tushare_trade_calendar


BASELINE_PATH = ROOT / "tests" / "baselines" / "offline_smoke_curve_baseline.json"
pytestmark = pytest.mark.integration


def _install_offline_smoke_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "test-tushare-token")
    stub_tushare_trade_calendar(
        monkeypatch,
        pd.bdate_range("2025-01-02", "2025-03-31"),
    )


def _normalize_merged_signals(df: pd.DataFrame) -> list[dict[str, object]]:
    out = df.loc[:, ["trade_date", "stock_code", "score", "direction"]].copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.strftime("%Y-%m-%d")
    out["score"] = pd.to_numeric(out["score"], errors="raise").round(6)
    out = out.sort_values(
        ["trade_date", "score", "stock_code"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    return out.to_dict("records")


def _normalize_signal_daily_summary(df: pd.DataFrame) -> list[dict[str, object]]:
    out = df.loc[:, ["trade_date", "signal_cnt", "candidate_cnt", "top_cnt"]].copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.strftime("%Y-%m-%d")
    for col in ["signal_cnt", "candidate_cnt", "top_cnt"]:
        out[col] = pd.to_numeric(out[col], errors="raise").astype(int)
    out = out.sort_values("trade_date", kind="mergesort")
    return out.to_dict("records")


def _normalize_net_value_records(df: pd.DataFrame) -> list[dict[str, object]]:
    out = df.loc[:, ["trade_date", "sum_net_value"]].copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.strftime("%Y-%m-%d")
    out["sum_net_value"] = pd.to_numeric(out["sum_net_value"], errors="raise").round(6)
    return out.to_dict("records")


def test_offline_smoke_curve_baseline_is_stable(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_offline_smoke_calendar(monkeypatch)
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    run = run_offline_smoke_backtest(artifact_policy="full")
    payload = run.result.payload
    assert isinstance(payload, CurvePayload)
    signals = payload.decision_artifacts
    assert isinstance(signals, SignalDecisionArtifacts)
    merged_signals_df = signals.selected_df
    assert isinstance(merged_signals_df, pd.DataFrame)
    assert _normalize_merged_signals(merged_signals_df) == baseline["merged_signals"]

    signal_daily_summary_df = signals.daily_summary_df
    assert isinstance(signal_daily_summary_df, pd.DataFrame)
    assert _normalize_signal_daily_summary(signal_daily_summary_df) == baseline["signal_daily_summary"]

    result = run.result
    merged_df = payload.equity_curve
    assert merged_df is not None
    metrics = payload.metrics
    assert metrics is not None
    assert len(merged_df) == int(baseline["result"]["row_count"])
    assert round(float(metrics.final_net_value), 6) == float(baseline["result"]["final_net_value"])
    assert round(float(metrics.max_drawdown), 6) == float(baseline["result"]["max_drawdown"])
    assert int(result.request.signal_stock_count) == int(baseline["result"]["signal_stock_count"])
    assert int(metrics.actual_segment_trade_count) == int(baseline["result"]["actual_segment_trade_count"])
    assert round(float(metrics.actual_segment_avg_trade_return), 6) == float(
        baseline["result"]["actual_segment_avg_trade_return"]
    )
    assert round(float(metrics.actual_segment_win_rate), 6) == float(baseline["result"]["actual_segment_win_rate"])
    assert _normalize_net_value_records(merged_df.head(5)) == baseline["net_value_head"]
    assert _normalize_net_value_records(merged_df.tail(5)) == baseline["net_value_tail"]
