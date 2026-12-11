from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from types import SimpleNamespace

import pandas as pd

from backtest.risk.control import apply_risk_control, apply_risk_fsm
from backtest.risk.limits import DrawdownState, RiskState, evaluate_risk_limits
from core.exceptions import DataValidationError
from strategies.spec import RiskControlSpec


def _assert_close(value: float, expected: float, msg: str, tol: float = 1e-12) -> None:
    assert np.isclose(value, expected, atol=tol, rtol=0), f"{msg}: expected {expected}, got {value}"


@pytest.mark.parametrize(
    ("nav", "drawdown", "enabled", "expected"),
    [
        (0.90, -0.10, True, (RiskState.NORMAL, 1.0, DrawdownState.WARNING, 0.8)),
        (0.80, -0.20, True, (RiskState.REDUCE_80, 0.8, DrawdownState.DANGER, 0.5)),
        (0.50, -0.30, True, (RiskState.REDUCE_50, 0.5, DrawdownState.LOCK, 0.3)),
        (0.49, -0.31, True, (RiskState.CLEAR, 0.0, DrawdownState.LOCK, 0.3)),
        (0.49, -0.31, False, (RiskState.NORMAL, 1.0, DrawdownState.NORMAL, 1.0)),
    ],
)
def test_risk_limit_inclusivity_and_disabled_policies(nav, drawdown, enabled, expected) -> None:
    policy = RiskControlSpec(
        enable_nv=enabled,
        enable_dd=enabled,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_warn=0.90,
        nv_danger=0.80,
        nv_clear=0.50,
        nv_ratios=(1.0, 0.8, 0.5, 0.0),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    assert evaluate_risk_limits(policy, nav=nav, drawdown=drawdown) == expected


def test_state_alignment_and_clear_lock() -> None:
    daily_returns = np.array([0.0, -0.6, 0.0], dtype="float64")
    buy_exec = np.array([True, False, False])
    sell_exec = np.array([False, False, False])
    position = np.array([1, 1, 1], dtype=np.int8)
    nv_ratios = (1.0, 0.8, 0.5, 0.3)
    dd_ratios = (1.0, 0.8, 0.5, 0.3)

    res = apply_risk_fsm(
        daily_returns,
        buy_exec,
        sell_exec,
        position,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_ratios=nv_ratios,
        dd_ratios=dd_ratios,
    )

    assert res["risk_state"][1] == "CLEAR", "risk_state should align with equity on the same day"
    assert res["dd_state"][1] == "LOCK", "dd_state should align with drawdown on the same day"
    _assert_close(res["nv_position_ratio"][1], 0.3, "CLEAR ratio should be 0.3")
    _assert_close(res["dd_position_ratio"][1], 0.3, "LOCK ratio should be 0.3")
    _assert_close(res["equity_final"][1], 0.4, "equity_final should match return")
    _assert_close(res["final_position_ratio"][1], 0.3, "final_position_ratio should reflect rebalance")

    eq = res["equity_final"][1]
    invested = res["invested_equity"][1]
    expected_ratio = 0.0 if eq == 0 else invested / eq
    _assert_close(
        res["final_position_ratio"][1], expected_ratio, "utilization should match cash/invested after rebalance"
    )


def test_pending_reduce() -> None:
    daily_returns = np.array([-0.25, 0.0, 0.0], dtype="float64")
    buy_exec = np.array([True, False, False])
    sell_exec = np.array([False, False, False])
    position = np.array([1, 1, 1], dtype=np.int8)
    nv_ratios = (1.0, 0.8, 0.5, 0.3)
    dd_ratios = (1.0, 0.8, 0.5, 0.3)

    res = apply_risk_fsm(
        daily_returns,
        buy_exec,
        sell_exec,
        position,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        nv_ratios=nv_ratios,
        dd_ratios=dd_ratios,
    )

    _assert_close(res["final_position_ratio"][0], 1.0, "reduce should be delayed on buy day")
    _assert_close(res["final_position_ratio"][1], 0.5, "reduce should apply on next day if still needed")


def test_portfolio_return_scope_does_not_dilute_cash_twice() -> None:
    daily_returns = np.array([-0.10, 0.0, 0.10], dtype="float64")
    buy_exec = np.array([True, False, False])
    sell_exec = np.array([False, False, False])
    position = np.array([1, 1, 1], dtype=np.int8)
    raw_position_ratio = np.array([0.5, 0.5, 0.5], dtype="float64")
    kwargs = {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.05,
        "danger_dd": -0.20,
        "lock_dd": -0.30,
        "dd_ratios": (1.0, 0.5, 0.5, 0.5),
    }

    portfolio_result = apply_risk_fsm(
        daily_returns,
        buy_exec,
        sell_exec,
        position,
        daily_return_scope="portfolio",
        portfolio_position_ratio=raw_position_ratio,
        **kwargs,
    )
    invested_result = apply_risk_fsm(daily_returns, buy_exec, sell_exec, position, **kwargs)

    _assert_close(portfolio_result["final_position_ratio"][1], 0.5, "risk cap should be active")
    _assert_close(
        portfolio_result["equity_final"][2], 0.99, "portfolio return already includes its 50% cash allocation"
    )
    _assert_close(
        invested_result["equity_final"][2], 0.945, "single-asset return scope should retain invested-only behavior"
    )


def test_cash_scope_scales_the_liquidation_day_return_using_opening_exposure() -> None:
    result = apply_risk_fsm(
        np.array([0.0, -0.15, 0.0, 0.10]),
        np.array([True, False, False, False]),
        np.array([False, False, False, True]),
        np.array([1, 1, 1, 0]),
        enable_nv=False,
        enable_dd=True,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
        dd_ratios=(1.0, 0.5, 0.25, 0.0),
        daily_return_scope="portfolio",
        portfolio_position_ratio=np.array([1.0, 1.0, 1.0, 0.0]),
    )
    _assert_close(result["equity_final"][-1], 0.85 * 1.05, "liquidation made with half the reference exposure")


def test_apply_risk_control_derives_portfolio_exposure_for_cash_returns() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "open": [10.0, 9.0, 9.9],
            "close": [9.0, 9.0, 9.9],
            "direction": ["buy", "", ""],
            "position": [1, 1, 1],
            "buy_price": [10.0, np.nan, np.nan],
            "sell_price": [np.nan, np.nan, np.nan],
            "daily_return": [-0.10, 0.0, 0.10],
            "net_value": [0.90, 0.90, 0.99],
            "utilization_rate": [0.5, 0.5, 0.5],
        }
    )

    out = apply_risk_control(
        df,
        enable_nv=False,
        enable_dd=True,
        warn_dd=-0.05,
        danger_dd=-0.20,
        lock_dd=-0.30,
        dd_ratios=(1.0, 0.5, 0.5, 0.5),
        daily_return_scope="portfolio",
    )

    _assert_close(float(out["final_position_ratio"].iloc[1]), 0.5, "risk cap should be active")
    _assert_close(
        float(out["net_value"].iloc[-1]),
        0.99,
        "cash-accounting return should not be multiplied by its 50% exposure twice",
    )


def test_apply_risk_control_keeps_explicit_portfolio_ratio_aligned_when_sorting() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-01"]),
            "open": [11.0, 10.0],
            "close": [11.0, 9.0],
            "direction": ["", ""],
            "position": [1, 1],
            "daily_return": [0.10, -0.10],
            "net_value": [0.99, 0.90],
        }
    )

    out = apply_risk_control(
        df,
        enable_nv=False,
        enable_dd=True,
        warn_dd=-0.05,
        danger_dd=-0.20,
        lock_dd=-0.30,
        dd_ratios=(1.0, 0.5, 0.5, 0.5),
        daily_return_scope="portfolio",
        portfolio_position_ratio=np.array([0.2, 0.8], dtype="float64"),
    )

    assert out["trade_date"].tolist() == pd.to_datetime(["2024-01-01", "2024-01-02"]).tolist()
    _assert_close(float(out["net_value"].iloc[-1]), 0.99, "explicit ratios should follow sorted rows")


def test_apply_risk_control_rejects_infinite_daily_return() -> None:
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01"]),
            "open": [10.0],
            "close": [10.0],
            "direction": [""],
            "position": [1],
            "daily_return": [float("inf")],
        }
    )

    with pytest.raises(DataValidationError, match="daily_return 存在非有限数值"):
        apply_risk_control(df, enable_nv=False, enable_dd=False, warn_dd=-0.10, danger_dd=-0.20, lock_dd=-0.30)


def test_apply_risk_control_uses_trade_prices_for_signal_close_entry() -> None:
    policy = SimpleNamespace(
        buy_timing="signal_close", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=False
    )
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "open": [10.0, 20.0, 30.0],
            "close": [10.0, 20.0, 30.0],
            "direction": ["buy", "", "sell"],
            "position": [1, 1, 0],
            "buy_price": [10.0, np.nan, np.nan],
            "sell_price": [np.nan, np.nan, 30.0],
            "daily_return": [0.0, 1.0, 0.5],
            "net_value": [1.0, 2.0, 3.0],
        }
    )

    out = apply_risk_control(
        df,
        execution_policy=policy,
        allow_intraday=False,
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
    )

    assert np.allclose(out["net_value"].to_numpy(dtype=float), [1.0, 2.0, 3.0], atol=1e-12, rtol=0.0)
    _assert_close(float(out["cash_equity"].iloc[-1]), 3.0, "signal_close sell should end in cash")
    _assert_close(float(out["invested_equity"].iloc[-1]), 0.0, "signal_close sell should clear invested")


def test_apply_risk_control_recognizes_delayed_non_intraday_sell() -> None:
    policy = SimpleNamespace(
        buy_timing="next_open", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=False
    )
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
            "open": [10.0, 10.0, 12.0, 12.0],
            "close": [10.0, 11.0, 13.0, 13.0],
            "direction": ["buy", "sell", "", ""],
            "position": [0, 1, 0, 0],
            "buy_price": [np.nan, 10.0, np.nan, np.nan],
            "sell_price": [np.nan, np.nan, 13.0, np.nan],
            "daily_return": [0.0, 0.1, 13.0 / 11.0 - 1.0, 0.0],
            "net_value": [1.0, 1.1, 1.3, 1.3],
        }
    )

    out = apply_risk_control(
        df,
        execution_policy=policy,
        allow_intraday=False,
        enable_nv=False,
        enable_dd=False,
        warn_dd=-0.10,
        danger_dd=-0.20,
        lock_dd=-0.30,
    )

    _assert_close(float(out["cash_equity"].iloc[2]), 1.3, "delayed sell should be recognized on execution day")
    _assert_close(float(out["invested_equity"].iloc[2]), 0.0, "delayed sell should clear invested")


def main() -> int:
    tests = [
        ("state_alignment", test_state_alignment_and_clear_lock),
        ("pending_reduce", test_pending_reduce),
        ("portfolio_return_scope", test_portfolio_return_scope_does_not_dilute_cash_twice),
        ("risk_control_portfolio_exposure", test_apply_risk_control_derives_portfolio_exposure_for_cash_returns),
        ("risk_signal_close_entry", test_apply_risk_control_uses_trade_prices_for_signal_close_entry),
        ("risk_delayed_sell", test_apply_risk_control_recognizes_delayed_non_intraday_sell),
    ]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"[OK] {name}")
        except AssertionError as e:
            print(f"[FAIL] {name}: {e}")
            failed += 1
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
