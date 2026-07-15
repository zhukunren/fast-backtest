from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.offline_smoke_support import FIXTURE_ROOT, run_offline_smoke_backtest
from backtest.decisions import SignalDecisionArtifacts
from backtest.result import CurvePayload


BASELINE_PATH = ROOT / "tests" / "baselines" / "offline_smoke_curve_baseline.json"
pytestmark = pytest.mark.integration


def _normalize_merged_signals(df: pd.DataFrame) -> list[dict[str, object]]:
    out = df.loc[:, ["trade_date", "stock_code", "score", "direction"]].copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.strftime("%Y-%m-%d")
    out["score"] = pd.to_numeric(out["score"], errors="raise").round(6)
    out = out.sort_values(["trade_date", "score", "stock_code"], ascending=[True, False, True], kind="mergesort")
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


def _load_offline_smoke_price_panel() -> pd.DataFrame:
    frames = [
        pd.read_csv(path)
        for path in sorted((FIXTURE_ROOT / "prices").glob("*.csv"), key=lambda item: str(item).casefold())
    ]
    if not frames:
        raise FileNotFoundError(f"offline smoke price fixtures missing: {FIXTURE_ROOT / 'prices'}")
    panel = pd.concat(frames, ignore_index=True)
    panel["stock_code"] = panel["stock_code"].astype(str).str.strip().str.upper()
    panel["trade_date"] = pd.to_datetime(panel["trade_date"].astype(str), format="%Y%m%d", errors="raise")
    panel.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
    return panel.reset_index(drop=True)


def _write_offline_smoke_parquet_panel(panel: pd.DataFrame, panel_path: Path) -> None:
    panel_path.mkdir(parents=True, exist_ok=True)
    work = panel.copy()
    work["year"] = work["trade_date"].dt.year
    for year, group in work.groupby("year", sort=True):
        year_dir = panel_path / f"year={int(year)}"
        year_dir.mkdir(parents=True, exist_ok=True)
        group.drop(columns=["year"]).to_parquet(year_dir / "part-00000.parquet", index=False)

    manifest = {
        "rows": int(len(work)),
        "stocks": int(work["stock_code"].nunique()),
        "min_trade_date": work["trade_date"].min().strftime("%Y-%m-%d"),
        "max_trade_date": work["trade_date"].max().strftime("%Y-%m-%d"),
        "duplicate_keys": int(work.duplicated(["stock_code", "trade_date"]).sum()),
        "columns": [*panel.columns.tolist(), "year"],
    }
    panel_path.with_name(f"{panel_path.name}.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _filter_offline_smoke_panel(
    panel: pd.DataFrame,
    stock_codes,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pd.DataFrame:
    codes = {str(code).strip().upper() for code in stock_codes if str(code).strip()}
    out = panel.loc[panel["stock_code"].isin(codes)].copy()
    if start_date:
        out = out.loc[out["trade_date"].ge(pd.to_datetime(str(start_date), format="%Y%m%d", errors="raise"))]
    if end_date:
        out = out.loc[out["trade_date"].le(pd.to_datetime(str(end_date), format="%Y%m%d", errors="raise"))]
    return out.reset_index(drop=True)


def _offline_smoke_result_fingerprint(result) -> dict[str, object]:
    payload = result.payload
    assert isinstance(payload, CurvePayload)
    merged_df = payload.equity_curve
    assert isinstance(merged_df, pd.DataFrame)
    signals = payload.decision_artifacts
    assert isinstance(signals, SignalDecisionArtifacts)
    topn_df = signals.selected_df
    assert isinstance(topn_df, pd.DataFrame)
    daily_summary_df = signals.daily_summary_df
    assert isinstance(daily_summary_df, pd.DataFrame)
    metrics = payload.metrics
    assert metrics is not None
    return {
        "final_net_value": round(float(metrics.final_net_value), 10),
        "max_drawdown": round(float(metrics.max_drawdown), 10),
        "signal_stock_count": int(result.request.signal_stock_count),
        "actual_segment_trade_count": int(metrics.actual_segment_trade_count),
        "actual_segment_avg_trade_return": round(float(metrics.actual_segment_avg_trade_return), 10),
        "actual_segment_win_rate": round(float(metrics.actual_segment_win_rate), 10),
        "merged_signals": _normalize_merged_signals(topn_df),
        "signal_daily_summary": _normalize_signal_daily_summary(daily_summary_df),
        "net_value": _normalize_net_value_records(merged_df),
    }


def test_offline_smoke_curve_baseline_is_stable():
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    run = run_offline_smoke_backtest()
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


def test_offline_smoke_backtest_result_is_independent_of_panel_source(tmp_path: Path, monkeypatch) -> None:
    panel = _load_offline_smoke_price_panel()
    panel_path = tmp_path / "stock_daily"
    _write_offline_smoke_parquet_panel(panel, panel_path)

    def _read_summary_table_panel(stock_codes, *, start_date=None, end_date=None, **kwargs):
        return _filter_offline_smoke_panel(
            panel,
            stock_codes,
            start_date=start_date,
            end_date=end_date,
        )

    monkeypatch.setattr(
        "data.market_panel.read_price_panel_from_summary_table",
        _read_summary_table_panel,
    )

    expected = _offline_smoke_result_fingerprint(
        run_offline_smoke_backtest(panel_source="off").result
    )
    for source in ("parquet", "auto", "summary_table"):
        actual = _offline_smoke_result_fingerprint(
            run_offline_smoke_backtest(panel_source=source, panel_path=panel_path).result
        )
        assert actual == expected
