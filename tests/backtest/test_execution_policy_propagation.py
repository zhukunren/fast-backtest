from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tests.support import temporary_env
from tests.support.broker_fixtures import make_execution_policy_cfg as _fake_cfg

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.positions import add_position_and_returns_cash
from core.exceptions import ConfigurationError, DataValidationError
from tests.support.panel_native_fixtures import build_trade_segments_from_frames as build_trade_segments


@contextmanager
def _with_test_env():
    with temporary_env({"RUN_QUIET": "1"}):
        yield


def test_build_trade_segments_requires_execution_policy():
    with _with_test_env():
        price_frames: dict[str, pd.DataFrame] = {}
        trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")]
        signal_df = pd.DataFrame(
            {"trade_date": [trade_days[0]], "stock_code": ["AAA.SZ"], "direction": ["buy"], "score": [1.0]}
        )
        price_frames["AAA.SZ"] = pd.DataFrame(
            {
                "trade_date": trade_days,
                "stock_code": ["AAA.SZ"] * len(trade_days),
                "open": [10.0, 10.2, 10.3],
                "high": [10.4, 10.5, 10.6],
                "low": [9.9, 10.0, 10.1],
                "close": [10.1, 10.3, 10.2],
                "volume": [1000, 1000, 1000],
                "direction": ["buy", "sell", ""],
            }
        )

        with pytest.raises(DataValidationError, match="execution_policy 不能为空"):
            build_trade_segments(price_frames=price_frames, signal_df=signal_df, trade_days=trade_days)


def test_add_position_and_returns_cash_requires_execution_policy():
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 11.0],
            "close": [10.5, 10.8],
            "high": [10.6, 11.1],
            "low": [9.8, 10.7],
            "direction": ["buy", "sell"],
            "volume": [1000, 1000],
        }
    )
    cfg = _fake_cfg()
    with pytest.raises(ConfigurationError, match="execution_policy 不能为空"):
        add_position_and_returns_cash(df, initial_capital=1000.0, cfg=cfg)


@pytest.mark.parametrize(("field", "value"), [("max_gross_exposure", 0.0), ("max_single_position_pct", 0.0)])
def test_add_position_and_returns_cash_rejects_invalid_portfolio_caps(field: str, value: float):
    df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 11.0],
            "close": [10.5, 10.8],
            "high": [10.6, 11.1],
            "low": [9.8, 10.7],
            "direction": ["buy", "sell"],
            "volume": [1000, 1000],
        }
    )
    cfg = _fake_cfg()
    setattr(cfg.portfolio, field, value)
    policy = SimpleNamespace(buy_timing="next_open", sell_timing="signal_close", allow_intraday=False)

    with pytest.raises(ConfigurationError, match=field):
        add_position_and_returns_cash(df, initial_capital=1000.0, execution_policy=policy, cfg=cfg)
