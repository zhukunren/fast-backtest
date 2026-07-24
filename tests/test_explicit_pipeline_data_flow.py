from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.trade_extraction import build_all_trade_segments
from backtest.broker.plan import build_trade_plan
from backtest.signal.processor import run_signal_pipeline
from core.execution_policy import ExecutionPolicy
from core.strategy_spec import get_strategy_spec


class DummyStrategy:
    STRATEGY_META = {
        "sort_spec": [("score", False)],
        "top_n": 1,
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "use_index_timing": False,
        "use_board_timing": False,
        "require_board_member": False,
    }


def _signal_cfg():
    return SimpleNamespace(
        run=SimpleNamespace(
            topn_candidate_factor=1.0,
            quiet=True,
            precheck_tradable_topn=False,
            fast_pipeline=True,
            signal_read_fail_ratio=0.0,
        ),
        backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
        tushare=SimpleNamespace(trade_cal_start="", trade_cal_end="", exchange="", token=""),
        paths=SimpleNamespace(signal_data=ROOT / "_pytest_tmp" / "_tmp_explicit_pipeline" / "signal_data"),
        trade_constraints=SimpleNamespace(require_next_bar=True),
    )


def _segment_cfg():
    base = ROOT / "_pytest_tmp" / "_tmp_explicit_pipeline"
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            allow_missing_stock_data=False,
        ),
        paths=SimpleNamespace(
            signal_data=base / "signal_data",
            stock_data=base / "stock_data",
        ),
    )


def _policy() -> ExecutionPolicy:
    return ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _price_df(code: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": [code] * 3,
            "open": [10.0, 11.0, 12.0],
            "high": [10.2, 11.2, 12.2],
            "low": [9.8, 10.8, 11.8],
            "close": [10.1, 11.2, 12.3],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell"],
        }
    )


def test_run_signal_pipeline_accepts_explicit_signal_frames_without_store():
    cfg = _signal_cfg()
    spec = get_strategy_spec(module=DummyStrategy())
    signal_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": ["2024-01-02"],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [10.0],
            }
        )
    }

    with patch("backtest.signal.processor.get_trade_days", return_value=[pd.Timestamp("2024-01-02")]):
        out = run_signal_pipeline(
                signal_frames=signal_frames,
            return_data=True,
            cfg=cfg,
            spec=spec,
        )

    assert out.topn_df is not None
    assert out.topn_df["stock_code"].tolist() == ["AAA.SZ"]
    assert out.candidate_df is not None
    assert out.candidate_df["stock_code"].tolist() == ["AAA.SZ"]
    assert out.trade_days is not None


def test_explicit_signal_frames_take_precedence_in_disk_output_mode():
    cfg = _signal_cfg()
    cfg.run.fast_pipeline = False
    spec = get_strategy_spec(module=DummyStrategy())
    signal_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": ["2024-01-02"],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [10.0],
            }
        )
    }

    with patch("backtest.signal.processor.get_trade_days", return_value=[pd.Timestamp("2024-01-02")]), patch(
        "backtest.signal.processor.read_and_concat_signal_files",
        side_effect=AssertionError("explicit signal frames must not fall back to disk"),
    ):
        out = run_signal_pipeline(
            signal_frames=signal_frames,
            return_data=True,
            cfg=cfg,
            spec=spec,
        )

    assert out.topn_df is not None
    assert out.topn_df["stock_code"].tolist() == ["AAA.SZ"]


def test_build_all_trade_segments_accepts_explicit_price_frames_without_store():
    cfg = _segment_cfg()
    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )

    result = build_all_trade_segments(
        topn_df,
        price_frames={"AAA.SZ": _price_df("AAA.SZ")},
        execution_policy=_policy(),
        cfg=cfg,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist(),
    )

    assert result.topn_trade_segments_df["stock_code"].tolist() == ["AAA.SZ"]
    assert int(result.topn_trade_segments_summary_df.loc[0, "TopN后交易段交易笔数"]) == 1
    assert not result.all_trade_dates_df.empty


def test_build_trade_plan_accepts_explicit_price_frames_without_store():
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )
    cfg = _segment_cfg()

    plans = build_trade_plan(
        signal_df,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist(),
        price_frames={"AAA.SZ": _price_df("AAA.SZ")},
        execution_policy=_policy(),
        cfg=cfg,
    )

    assert len(plans) == 1
    assert plans[0].stock_code == "AAA.SZ"
    assert pd.Timestamp(plans[0].entry_date) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(plans[0].exit_date) == pd.Timestamp("2024-01-04")
