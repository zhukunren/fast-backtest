from __future__ import annotations

from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.allocation.candidates import load_candidate_signals
from backtest.broker.runner import run_broker_portfolio
from tests_support.broker_fixtures import (
    make_broker_cfg as _make_cfg,
    make_broker_spec as _make_spec,
    make_execution_policy as _make_policy,
)
from trading.market_rules import limit_price


pytestmark = pytest.mark.integration


def test_broker_volume_limit_zero_volume_blocks_buy(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=False)
    cfg.portfolio.max_positions = 1
    cfg.trade_constraints.enable_volume_limit = True
    cfg.trade_constraints.max_participation_rate = 0.5
    spec = _make_spec()
    policy = _make_policy()

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * 3,
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", "sell"],
            }
        )
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    if isinstance(fills, pd.DataFrame) and not fills.empty and "side" in fills.columns:
        assert not fills["side"].astype(str).str.lower().eq("buy").any()
    assert result.merged_df["net_value"].tolist() == [1.0, 1.0, 1.0]


def test_broker_allow_missing_stock_data_skips_missing_code(tmp_path: Path):
    cfg = _make_cfg(tmp_path, allow_missing_stock_data=True)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0],
            "stock_code": ["AAA.SZ", "MISS.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    out = result.merged_df
    assert isinstance(out, pd.DataFrame)
    assert not out.empty
    fills = result.fills_df
    assert fills is not None
    buy_codes = set(fills.loc[fills["side"] == "buy", "stock_code"].astype(str).tolist())
    assert "AAA.SZ" in buy_codes
    assert "MISS.SZ" not in buy_codes


def test_load_candidate_signals_reads_explicit_candidate_df_in_fast_pipeline(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.run.topn_candidate_factor = 2.0
    candidate_df = pd.DataFrame(
        {
            "trade_date": [pd.Timestamp("2024-01-02")],
            "stock_code": ["AAA.SZ"],
            "score": [1.0],
        }
    )

    out = load_candidate_signals(
        sort_cols=["trade_date", "score", "stock_code"],
        sort_asc=[True, False, True],
        candidate_df=candidate_df,
        cfg=cfg,
        fast_pipeline=True,
        signal_dir=cfg.paths.signal_data,
    )

    assert out is not None
    assert out["stock_code"].astype(str).tolist() == ["AAA.SZ"]


def test_broker_topn_candidate_backfills_when_max_positions_one(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    cfg.run.topn_candidate_factor = 2.0
    cfg.portfolio.max_positions = 1
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [2.0],
        }
    )
    candidate_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["BBB.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.1, 10.0, 10.1],
                "low": [9.9, 10.0, 9.9],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        candidate_df=candidate_df,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    buy_codes = fills.loc[fills["side"].astype(str).str.lower().eq("buy"), "stock_code"].astype(str).tolist()
    assert buy_codes == ["BBB.SZ"]

def test_broker_plans_but_zero_fills_still_writes_empty_frames(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    trade_days = [d0, d1]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0],
            "stock_code": ["AAA.SZ"],
            "direction": ["buy"],
            "score": [1.0],
        }
    )
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "volume": [1000.0, 0.0],
            "direction": ["buy", "sell"],
        }
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    assert result.orders_df is not None
    assert result.orders_df.empty
    assert result.fills_df is not None
    assert result.fills_df.empty


def test_broker_next_open_buy_no_trade_day_falls_back_to_next_candidate(tmp_path: Path):
    cfg = _make_cfg(tmp_path, enable_no_trade_day=True)
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0, d0],
            "stock_code": ["AAA.SZ", "BBB.SZ", "CCC.SZ"],
            "direction": ["buy", "buy", "buy"],
            "score": [3.0, 2.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.1, 10.0, 10.1],
                "low": [9.9, 10.0, 9.9],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 0.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "CCC.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["CCC.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    buy_codes = fills.loc[fills["side"].astype(str).str.lower().eq("buy"), "stock_code"].astype(str).tolist()
    assert buy_codes == ["AAA.SZ", "CCC.SZ"]


def test_broker_next_open_limit_locked_buy_falls_back_to_next_candidate(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    cfg.portfolio.max_positions = 1
    cfg.trade_constraints.enable_limit = True
    spec = _make_spec()
    policy = _make_policy()
    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    trade_days = [d0, d1, d2]
    prev_close = 10.0
    limit_up_close = limit_price(prev_close, cfg.trade_constraints.limit_up_pct, side="up")
    signal_df = pd.DataFrame(
        {
            "trade_date": [d0, d0],
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "direction": ["buy", "buy"],
            "score": [2.0, 1.0],
        }
    )
    price_frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [prev_close, limit_up_close, 10.5],
                "high": [prev_close, limit_up_close, 10.7],
                "low": [prev_close, limit_up_close, 10.3],
                "close": [prev_close, limit_up_close, 10.6],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["BBB.SZ"] * len(trade_days),
                "open": [10.0, 10.0, 10.0],
                "high": [10.2, 10.2, 10.2],
                "low": [9.8, 9.8, 9.8],
                "close": [10.0, 10.0, 10.0],
                "volume": [1000.0, 1000.0, 1000.0],
                "direction": ["buy", "", ""],
            }
        ),
    }

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
    )

    fills = result.fills_df
    assert fills is not None and not fills.empty
    buy_codes = fills.loc[fills["side"].astype(str).str.lower().eq("buy"), "stock_code"].astype(str).tolist()
    assert buy_codes == ["BBB.SZ"]
