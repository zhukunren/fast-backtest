from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.risk_control import apply_risk_fsm


def _assert_close(value: float, expected: float, msg: str, tol: float = 1e-12) -> None:
    assert np.isclose(value, expected, atol=tol, rtol=0), f"{msg}: expected {expected}, got {value}"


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
        res["final_position_ratio"][1],
        expected_ratio,
        "utilization should match cash/invested after rebalance",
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


def main() -> int:
    tests = [
        ("state_alignment", test_state_alignment_and_clear_lock),
        ("pending_reduce", test_pending_reduce),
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
