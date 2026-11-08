from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backtest.netvalue.positions as netvalue_positions
import core.returns_calculator as returns_calculator


def test_compute_positions_and_returns_skips_jit_loader_when_prefer_jit_false(monkeypatch) -> None:
    def _unexpected_jit_loader():
        raise AssertionError("jit loader should not run when prefer_jit=False")

    monkeypatch.setattr(returns_calculator, "_get_par_jit", _unexpected_jit_loader)

    positions, buy_exec, sell_exec, daily_returns = returns_calculator.compute_positions_and_returns(
        np.asarray([10.0, 11.0, 12.0], dtype=np.float64),
        np.asarray([10.5, 11.5, 12.5], dtype=np.float64),
        np.asarray([True, False, False], dtype=bool),
        np.asarray([False, False, True], dtype=bool),
        allow_intraday=False,
        buy_timing="next_open",
        sell_timing="signal_close",
        prefer_jit=False,
    )

    assert positions.tolist() == [1, 1, 0]
    assert buy_exec.tolist() == [True, False, False]
    assert sell_exec.tolist() == [False, False, True]
    assert len(daily_returns) == 3


def test_add_position_and_returns_close_auto_skips_close_jit_loader_when_disabled(monkeypatch) -> None:
    def _unexpected_close_jit_loader():
        raise AssertionError("close jit loader should not run when net_value_jit is disabled")

    monkeypatch.setattr(netvalue_positions, "_get_close_return_jit", _unexpected_close_jit_loader)

    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "open": [10.0, 11.0, 12.0],
            "close": [10.2, 11.2, 12.3],
            "direction": ["buy", "", "sell"],
        }
    )
    cfg = SimpleNamespace(
        performance=SimpleNamespace(net_value_jit=False),
        trade_constraints=SimpleNamespace(enable_no_trade_day=False, enable_limit=False),
    )
    policy = SimpleNamespace(buy_timing="next_open", sell_timing="signal_close", allow_intraday=False)

    out = netvalue_positions.add_position_and_returns_close_auto(df, execution_policy=policy, cfg=cfg)

    assert "net_value" in out.columns
    assert float(out["net_value"].iloc[-1]) > 0.0
