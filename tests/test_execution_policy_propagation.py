from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.positions import add_position_and_returns_cash
from backtest.allocation.allocator import build_trade_segments
from config import get_config
from core.global_store import create_store
from core.exceptions import ConfigurationError, DataValidationError


@contextmanager
def _with_test_env():
    keys = ["FAST_PIPELINE", "RUN_QUIET"]
    old = {k: os.environ.get(k) for k in keys}
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    get_config(reload=True)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def _fake_cfg():
    portfolio = SimpleNamespace(
        lot_size=1,
        cash_buffer_pct=0.0,
        allow_partial_fill=True,
        initial_capital=1000.0,
        engine="slot",
        max_gross_exposure=1.0,
        max_single_position_pct=1.0,
    )
    trade_constraints = SimpleNamespace(
        enable_no_trade_day=False,
        enable_limit=False,
        enable_volume_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        max_participation_rate=1.0,
    )
    transaction_cost = SimpleNamespace(
        enable=False,
        commission_rate=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        min_commission=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )
    performance = SimpleNamespace(net_value_jit=False)
    run = SimpleNamespace(exec_sell_timing="next_open", exec_allow_intraday=False, exec_shift_t1=False)
    return SimpleNamespace(
        portfolio=portfolio,
        trade_constraints=trade_constraints,
        transaction_cost=transaction_cost,
        performance=performance,
        run=run,
    )


def test_build_trade_segments_requires_execution_policy():
    with _with_test_env():
        store = create_store()
        trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")]
        signal_df = pd.DataFrame(
            {
                "trade_date": [trade_days[0]],
                "stock_code": ["AAA.SZ"],
                "direction": ["buy"],
                "score": [1.0],
            }
        )
        store.prices.stock_data_dict["AAA.SZ"] = pd.DataFrame(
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
            build_trade_segments(
                store=store,
                signal_df=signal_df,
                trade_days=trade_days,
                trade_func=lambda df: df,
            )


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


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_gross_exposure", 0.0),
        ("max_single_position_pct", 0.0),
    ],
)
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
        add_position_and_returns_cash(
            df,
            initial_capital=1000.0,
            execution_policy=policy,
            cfg=cfg,
        )
