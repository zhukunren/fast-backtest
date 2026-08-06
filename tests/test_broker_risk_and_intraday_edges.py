from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.panel_native_fixtures import (
    run_broker_portfolio_from_frames as run_broker_portfolio,
)
from core.exceptions import DataValidationError
from tests_support.broker_fixtures import (
    make_broker_cfg as _make_cfg,
    make_broker_spec as _make_spec,
    make_execution_policy as _make_policy,
)


pytestmark = pytest.mark.integration


def test_broker_applies_risk_control_when_enabled(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=1.0)
    spec = _make_spec()
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

    d0 = pd.Timestamp("2024-01-02")
    d1 = pd.Timestamp("2024-01-03")
    d2 = pd.Timestamp("2024-01-04")
    d3 = pd.Timestamp("2024-01-05")
    d4 = pd.Timestamp("2024-01-08")
    trade_days = [d0, d1, d2, d3, d4]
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
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.0, 8.0, 6.0, 4.0],
            "high": [10.0, 10.0, 8.0, 6.0, 4.0],
            "low": [10.0, 8.0, 6.0, 4.0, 4.0],
            "close": [10.0, 8.0, 6.0, 4.0, 4.0],
            "volume": [1000.0] * len(trade_days),
            "direction": ["buy", "", "", "", "sell"],
        }
    )

    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.95,
        nv_danger=0.90,
        nv_clear=0.80,
        nv_ratios=(1.0, 0.6, 0.3, 0.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    out = result.merged_df
    assert "net_value_raw" in out.columns
    assert "final_position_ratio" in out.columns
    assert float(out["final_position_ratio"].min()) <= 0.6
    assert float(out["sum_net_value"].iloc[-1]) >= float(out["net_value_raw"].iloc[-1])


def test_broker_risk_control_keeps_effective_utilization_when_position_not_full(tmp_path: Path):
    cfg = _make_cfg(tmp_path, max_gross_exposure=1.0)
    spec = SimpleNamespace(
        sort_spec=[("score", False)],
        portfolio_num_j=1,
        portfolio_num_i=1,
    )
    policy = _make_policy()
    price_frames: dict[str, pd.DataFrame] = {}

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
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [500.0, 600.0, 600.0],
            "high": [500.0, 600.0, 600.0],
            "low": [500.0, 600.0, 600.0],
            "close": [500.0, 600.0, 600.0],
            "volume": [1000.0] * len(trade_days),
            "direction": ["buy", "", "sell"],
        }
    )

    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.10,
        nv_danger=0.05,
        nv_clear=0.01,
        nv_ratios=(1.0, 1.0, 1.0, 1.0),
        dd_ratios=(1.0, 1.0, 1.0, 1.0),
    )

    result = run_broker_portfolio(
        signal_df,
        trade_days,
        price_frames=price_frames,
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )

    out = result.merged_df
    day1 = out.loc[out["trade_date"] == d1].iloc[0]
    assert abs(float(day1["final_position_ratio"]) - 1.0) < 1e-12
    assert abs(float(day1["utilization_rate"]) - 0.6) < 1e-12
    assert abs(float(day1["effective_position_ratio"]) - 0.6) < 1e-12
    assert abs(float(day1["position_value"]) - 600.0) < 1e-12
    assert abs(float(day1["cash"]) - 400.0) < 1e-12


def test_broker_intraday_sell_respects_allow_intraday_false(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    spec = _make_spec()
    policy = _make_policy(allow_intraday=False)
    price_frames: dict[str, pd.DataFrame] = {}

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
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "sell", ""],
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

    fills = result.fills_df
    sells = fills.loc[fills["side"] == "sell", "trade_date"].tolist()
    assert sells, "expected sell fill"
    assert pd.Timestamp(sells[0]).normalize() == d2


def test_broker_intraday_sell_respects_allow_intraday_true(tmp_path: Path):
    cfg = _make_cfg(tmp_path)
    spec = _make_spec()
    policy = _make_policy(allow_intraday=True)
    price_frames: dict[str, pd.DataFrame] = {}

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
    price_frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["AAA.SZ"] * 3,
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "direction": ["buy", "sell", ""],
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

    fills = result.fills_df
    sells = fills.loc[fills["side"] == "sell", "trade_date"].tolist()
    assert sells, "expected sell fill"
    assert pd.Timestamp(sells[0]).normalize() == d1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_gross_exposure", 0.0),
        ("max_single_position_pct", 0.0),
    ],
)
def test_broker_rejects_invalid_portfolio_caps(tmp_path: Path, field: str, value: float):
    kwargs = {field: value}
    cfg = _make_cfg(tmp_path, **kwargs)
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
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "volume": [1000.0, 1000.0],
            "direction": ["buy", ""],
        }
    )

    with pytest.raises(DataValidationError, match=field):
        run_broker_portfolio(
            signal_df,
            trade_days,
            price_frames=price_frames,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
        )
