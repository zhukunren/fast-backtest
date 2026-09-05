from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.panel_native import PricePanel, precheck_tradable_rows
from config import get_config
from core.execution_policy import ExecutionPolicy
from tests_support import temporary_env
from trading.market_rules import limit_price


pytestmark = pytest.mark.unit


def _precheck_rows(
    price_frame: pd.DataFrame,
    *,
    signal_date: object,
    cfg,
    policy: ExecutionPolicy,
) -> np.ndarray:
    panel = PricePanel.from_frame(price_frame)
    code = str(price_frame["stock_code"].iloc[0])
    row = panel.quote_store().position(code, signal_date)
    assert row >= 0
    kept, _ = precheck_tradable_rows(
        panel.quote_store(),
        np.array([row], dtype=np.int64),
        cfg=cfg,
        execution_policy=policy,
        end_eval=price_frame["trade_date"].max(),
    )
    return kept


def test_signal_close_precheck_keeps_window_end_signal_without_next_bar() -> None:
    with temporary_env(
        {
            "PRECHECK_TRADABLE_TOPN": "1",
            "EXEC_BUY_TIMING": "signal_close",
            "TC_REQUIRE_NEXT_BAR": "1",
            "TC_NO_TRADE_DAY": "1",
            "TC_LIMIT_ENABLE": "1",
        }
    ):
        dates = pd.date_range("2024-01-01", periods=2, freq="D")
        price_frame = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["000001.SZ"] * 2,
                "open": [10.0, 10.5],
                "high": [10.2, 10.8],
                "low": [9.8, 10.3],
                "close": [10.0, 10.6],
                "volume": [1000.0, 1200.0],
                "direction": ["", "buy"],
            }
        )
        policy = ExecutionPolicy(
            buy_timing="signal_close",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        )
        out = _precheck_rows(
            price_frame,
            signal_date=dates[-1],
            cfg=get_config(),
            policy=policy,
        )

        assert len(out) == 1


def test_precheck_uses_execution_policy_over_cfg_buy_timing() -> None:
    with temporary_env(
        {
            "PRECHECK_TRADABLE_TOPN": "1",
            "EXEC_BUY_TIMING": "next_open",
            "TC_REQUIRE_NEXT_BAR": "1",
            "TC_NO_TRADE_DAY": "0",
            "TC_LIMIT_ENABLE": "0",
        }
    ):
        date = pd.Timestamp("2024-01-02")
        price_frame = pd.DataFrame(
            {
                "trade_date": [date],
                "stock_code": ["000001.SZ"],
                "open": [10.0],
                "high": [10.5],
                "low": [9.8],
                "close": [10.2],
                "volume": [1000.0],
                "direction": [""],
            }
        )
        policy = ExecutionPolicy(
            buy_timing="signal_close",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        )

        out = _precheck_rows(
            price_frame,
            signal_date=date,
            cfg=get_config(),
            policy=policy,
        )

        assert len(out) == 1


def test_signal_close_precheck_filters_current_day_limit_locked_buy() -> None:
    with temporary_env(
        {
            "PRECHECK_TRADABLE_TOPN": "1",
            "EXEC_BUY_TIMING": "signal_close",
            "TC_REQUIRE_NEXT_BAR": "1",
            "TC_NO_TRADE_DAY": "1",
            "TC_LIMIT_ENABLE": "1",
            "TC_LIMIT_UP_PCT": "0.098",
        }
    ):
        dates = pd.date_range("2024-01-01", periods=2, freq="D")
        limit_up_price = limit_price(10.0, 0.098, side="up")
        price_frame = pd.DataFrame(
            {
                "trade_date": dates,
                "stock_code": ["000001.SZ"] * 2,
                "open": [10.0, limit_up_price],
                "high": [10.2, limit_up_price],
                "low": [9.8, limit_up_price],
                "close": [10.0, limit_up_price],
                "volume": [1000.0, 1200.0],
                "direction": ["", "buy"],
            }
        )
        policy = ExecutionPolicy(
            buy_timing="signal_close",
            sell_timing="signal_close",
            shift_t1_sell=False,
            allow_intraday=False,
        )
        out = _precheck_rows(
            price_frame,
            signal_date=dates[-1],
            cfg=get_config(),
            policy=policy,
        )

        assert len(out) == 0
