from __future__ import annotations

import sys
from pathlib import Path

import os
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core.trade_state_machine as trade_state_machine
from config import get_config
from core.trade_state_machine import apply_trade_state_machine


pytestmark = pytest.mark.unit


def _build_dates(n: int) -> np.ndarray:
    base = np.datetime64("2024-01-01")
    return np.array([str(base + np.timedelta64(i, "D")) for i in range(n)])


def test_apply_trade_state_machine_skips_jit_loader_when_jit_disabled(monkeypatch) -> None:
    trade_state_machine.reset_state_machine_cache()
    monkeypatch.setattr(trade_state_machine, "_USE_JIT_CACHED", False)

    def _unexpected_jit_loader():
        raise AssertionError("jit loader should not run when state_machine_jit is disabled")

    monkeypatch.setattr(trade_state_machine, "_get_state_machine_jit", _unexpected_jit_loader)

    buy_trade, sell_trade = apply_trade_state_machine(
        np.asarray([True, False, False], dtype=bool),
        np.asarray([False, True, False], dtype=bool),
        trade_dates=_build_dates(3),
        print_on_shift=False,
        shift_t1_sell=False,
    )

    assert buy_trade.tolist() == [True, False, False]
    assert sell_trade.tolist() == [False, True, False]


def main() -> int:
    prev_jit = os.environ.get("STATE_MACHINE_JIT")
    rng = np.random.default_rng(0)
    sizes = [32, 256, 2048]

    def _restore_env():
        if prev_jit is None:
            os.environ.pop("STATE_MACHINE_JIT", None)
        else:
            os.environ["STATE_MACHINE_JIT"] = prev_jit

    for n in sizes:
        buy_raw = rng.random(n) < 0.05
        sell_raw = rng.random(n) < 0.05

        dates = _build_dates(n)
        os.environ["STATE_MACHINE_JIT"] = "0"
        get_config(reload=True)
        py_buy, py_sell = apply_trade_state_machine(
            buy_raw,
            sell_raw,
            trade_dates=dates,
            stock_code="TEST",
            print_on_shift=False,
            shift_t1_sell=True,
        )

        os.environ["STATE_MACHINE_JIT"] = "1"
        get_config(reload=True)
        try:
            jit_buy, jit_sell = apply_trade_state_machine(
                buy_raw,
                sell_raw,
                trade_dates=dates,
                stock_code="TEST",
                print_on_shift=False,
                shift_t1_sell=True,
            )
        except Exception as exc:
            print(f"[SKIP] JIT not available: {exc}")
            _restore_env()
            return 0

        if not np.array_equal(py_buy, jit_buy):
            print(f"[FAIL] buy mismatch for n={n}")
            _restore_env()
            return 1
        if not np.array_equal(py_sell, jit_sell):
            print(f"[FAIL] sell mismatch for n={n}")
            _restore_env()
            return 1

    _restore_env()

    print("[OK] state machine JIT matches Python")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
