from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.console import WarningCollector
from app.run_summary_service import RunSummaryService
from backtest.allocation.trade_extraction import build_all_trade_segments
from backtest.result import compute_curve_metrics
from tests_support.run_result_factory import curve_result, vectorized_execution


pytestmark = pytest.mark.integration


def _make_trade_extraction_cfg(tmp_path: Path):
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            allow_missing_stock_data=False,
        ),
        paths=SimpleNamespace(
            signal_data=str(tmp_path / "signal_data"),
            stock_data=str(tmp_path / "stock_data"),
        ),
    )


def test_build_all_trade_segments_stores_topn_segment_trade_summary(tmp_path: Path):
    cfg = _make_trade_extraction_cfg(tmp_path)
    price_frames: dict[str, pd.DataFrame] = {}

    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
        }
    )
    dummy_price_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 11.0],
            "high": [10.0, 10.0, 11.0],
            "low": [10.0, 10.0, 11.0],
            "close": [10.0, 10.0, 11.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell"],
        }
    )
    price_frames["AAA.SZ"] = dummy_price_df.copy()
    price_frames["BBB.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["BBB.SZ", "BBB.SZ", "BBB.SZ"],
            "open": [20.0, 20.0, 19.0],
            "high": [20.0, 20.0, 19.0],
            "low": [20.0, 20.0, 19.0],
            "close": [20.0, 20.0, 19.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell"],
        }
    )

    result = build_all_trade_segments(
        signal_df,
        price_frames=price_frames,
        trade_func=lambda df: df,
        execution_policy=SimpleNamespace(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        ),
        cfg=cfg,
    )

    trades_df = result.topn_trade_segments_df
    summary_df = result.topn_trade_segments_summary_df

    assert isinstance(trades_df, pd.DataFrame)
    assert trades_df["stock_code"].tolist() == ["AAA.SZ", "BBB.SZ"]
    assert pd.to_datetime(trades_df["trade_date"]).tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert abs(float(trades_df.loc[0, "trade_return"]) - 0.10) < 1e-12
    assert abs(float(trades_df.loc[1, "trade_return"]) + 0.05) < 1e-12

    assert isinstance(summary_df, pd.DataFrame)
    assert int(summary_df.loc[0, "TopN后交易段交易笔数"]) == 2
    assert int(summary_df.loc[0, "TopN后交易段收益率为正的交易笔数"]) == 1
    assert int(summary_df.loc[0, "TopN后交易段收益率为负的交易笔数"]) == 1
    assert int(summary_df.loc[0, "TopN后交易段收益率为0的交易笔数"]) == 0
    assert abs(float(summary_df.loc[0, "TopN后交易段平均每笔收益率"]) - 0.025) < 1e-12
    assert abs(float(summary_df.loc[0, "TopN后交易段胜率"]) - 0.5) < 1e-12


def test_build_all_trade_segments_supports_signal_close_entry(tmp_path: Path):
    cfg = _make_trade_extraction_cfg(tmp_path)
    price_frames: dict[str, pd.DataFrame] = {}
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.0, 11.0, 12.0],
            "low": [10.0, 11.0, 12.0],
            "close": [10.1, 11.1, 12.1],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell"],
        }
    )

    result = build_all_trade_segments(
        signal_df,
        price_frames=price_frames,
        trade_func=lambda df: df,
        execution_policy=SimpleNamespace(
            buy_timing="signal_close",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=True,
        ),
        cfg=cfg,
    )

    trades_df = result.topn_trade_segments_df
    all_trade_dates_df = result.all_trade_dates_df
    assert len(trades_df) == 1
    assert pd.Timestamp(trades_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-02")
    assert pd.Timestamp(trades_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-04")
    assert abs(float(trades_df.loc[0, "trade_return"]) - (12.1 / 10.1 - 1.0)) < 1e-12
    buy_rows = all_trade_dates_df.loc[pd.to_numeric(all_trade_dates_df["buy_price"], errors="coerce").notna(), :]
    assert len(buy_rows) == 1
    assert pd.Timestamp(buy_rows.iloc[0]["trade_date"]) == pd.Timestamp("2024-01-02")


def test_build_all_trade_segments_clips_exit_to_trade_days_window(tmp_path: Path):
    cfg = _make_trade_extraction_cfg(tmp_path)
    price_frames: dict[str, pd.DataFrame] = {}
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 11.0, 12.0, 13.0],
            "high": [10.0, 11.0, 12.0, 13.0],
            "low": [10.0, 11.0, 12.0, 13.0],
            "close": [10.0, 11.2, 12.3, 13.4],
            "volume": [1000.0, 1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "", ""],
        }
    )

    result = build_all_trade_segments(
        signal_df,
        price_frames=price_frames,
        trade_func=lambda df: df,
        execution_policy=SimpleNamespace(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        ),
        cfg=cfg,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03"]).tolist(),
    )

    trades_df = result.topn_trade_segments_df
    all_trade_dates_df = result.all_trade_dates_df
    assert len(trades_df) == 1
    assert pd.Timestamp(trades_df.loc[0, "buy_date"]) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(trades_df.loc[0, "sell_date"]) == pd.Timestamp("2024-01-03")
    assert abs(float(trades_df.loc[0, "trade_return"]) - (11.2 / 11.0 - 1.0)) < 1e-12
    assert pd.to_datetime(all_trade_dates_df["trade_date"]).tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]


def test_build_all_trade_segments_skips_last_trade_day_next_open(tmp_path: Path):
    cfg = _make_trade_extraction_cfg(tmp_path)
    price_frames: dict[str, pd.DataFrame] = {}
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03"]),
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ"] * 2,
            "open": [10.0, 11.0],
            "high": [10.0, 11.0],
            "low": [10.0, 11.0],
            "close": [10.0, 11.0],
            "volume": [1000.0, 1000.0],
            "direction": ["buy", ""],
        }
    )

    result = build_all_trade_segments(
        signal_df,
        price_frames=price_frames,
        trade_func=lambda df: df,
        execution_policy=SimpleNamespace(
            buy_timing="next_open",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        ),
        cfg=cfg,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03"]).tolist(),
    )

    assert result.topn_trade_segments_df.empty
    assert result.topn_trade_segments_summary_df.empty
    report_df = result.report_df
    assert len(report_df) == 1
    assert report_df.loc[0, "status"] == "skipped"
    assert report_df.loc[0, "reason"] == "window_end_no_next_open"


def test_print_final_summary_for_curve_mode_outputs_actual_segment_metrics(monkeypatch):
    monkeypatch.setattr(
        "app.run_summary_support.build_benchmark_curves_from_net_value_payload",
        lambda payload, *, cfg=None: {},
    )
    outputs: list[str] = []
    summary = RunSummaryService()
    trade_segments_summary_df = pd.DataFrame(
        [
            {
                "实际交易段交易笔数": 20,
                "实际交易段平均每笔收益率": 0.03,
                "实际交易段胜率": 0.55,
            }
        ]
    )
    ctx = SimpleNamespace(
        cfg=SimpleNamespace(
            run=SimpleNamespace(run_mode="curve"),
            backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        ),
        start_ts=time.time() - 1,
        run_id="test_curve_actual_summary",
        output_root=Path("."),
        run_meta_dir=Path("."),
        logger=logging.getLogger("test_curve_actual_summary"),
        raw_print=lambda *args: outputs.append(" ".join(str(a) for a in args)),
        warn_collector=WarningCollector(),
        meta={"extra": {"status": "running"}},
    )
    merged_df = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-02", periods=6, freq="D"),
            "sum_net_value": [1.0, 1.04, 1.08, 1.09, 1.095, 1.1],
        }
    )

    result = curve_result(
        equity_curve=merged_df,
        metrics=compute_curve_metrics(
            merged_df,
            trade_segments_summary_df=trade_segments_summary_df,
        ),
        execution=vectorized_execution(
            equity_curve=merged_df,
            trade_segments_summary_df=trade_segments_summary_df,
        ),
    )
    summary.print_final_summary(ctx, result)

    text = "\n".join(outputs)
    assert "[MARKET_STATE]" in text
    assert "上涨市" in text
    assert "累计收益率: 10.00%" in text
    assert "最大回撤: 0.00%" in text
    assert "实际交易段交易笔数: 20" in text
    assert "实际交易段平均每笔收益率: 3.00%" in text
    assert "实际交易段胜率: 55.00%" in text
    assert ctx.meta["result"]["actual_segment_trade_count"] == 20
    assert abs(float(ctx.meta["result"]["actual_segment_avg_trade_return"]) - 0.03) < 1e-12
    assert abs(float(ctx.meta["result"]["actual_segment_win_rate"]) - 0.55) < 1e-12
