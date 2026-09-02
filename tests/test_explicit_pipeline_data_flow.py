from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.trade_extraction import build_all_trade_segments
from backtest.broker.plan import build_trade_plan
from core.execution_policy import ExecutionPolicy
from core.local_artifact_paths import pytest_workspace_root
from tests_support.panel_native_fixtures import make_panel_selection


def _segment_cfg():
    base = pytest_workspace_root("tmp_explicit_pipeline")
    return SimpleNamespace(
        run=SimpleNamespace(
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


def test_build_all_trade_segments_accepts_panel_native_state():
    cfg = _segment_cfg()
    topn_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )

    panel, selection = make_panel_selection(
        {"AAA.SZ": _price_df("AAA.SZ")},
        topn_df,
    )
    result = build_all_trade_segments(
        selection,
        panel.quote_store(),
        execution_policy=_policy(),
        cfg=cfg,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist(),
    )

    assert result.topn_trade_segments_df["stock_code"].tolist() == ["AAA.SZ"]
    assert int(result.topn_trade_segments_summary_df.loc[0, "TopN后交易段交易笔数"]) == 1
    assert not result.all_trade_dates_df.empty


def test_build_trade_plan_accepts_panel_native_state():
    signal_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "stock_code": ["AAA.SZ"],
        }
    )
    cfg = _segment_cfg()

    panel, selection = make_panel_selection(
        {"AAA.SZ": _price_df("AAA.SZ")},
        signal_df,
    )
    plans = build_trade_plan(
        selection,
        panel.quote_store(),
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]).tolist(),
        execution_policy=_policy(),
        cfg=cfg,
    )

    assert len(plans) == 1
    assert plans[0].stock_code == "AAA.SZ"
    assert pd.Timestamp(plans[0].entry_date) == pd.Timestamp("2024-01-03")
    assert pd.Timestamp(plans[0].exit_date) == pd.Timestamp("2024-01-04")
