from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.returns_calculator import (
    compute_daily_returns,
    compute_exec_flags,
    compute_positions,
    compute_positions_and_returns,
)


def _assert_same_case(
    *,
    open_arr: np.ndarray,
    close_arr: np.ndarray,
    entry: np.ndarray,
    exit_: np.ndarray,
    allow_intraday: bool,
    buy_timing: str,
    sell_timing: str,
) -> None:
    expected_positions = compute_positions(entry, exit_, allow_intraday=allow_intraday)
    expected_buy_exec, expected_sell_exec = compute_exec_flags(
        entry,
        exit_,
        expected_positions,
        allow_intraday=allow_intraday,
    )
    expected_daily = compute_daily_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        expected_positions,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
    )

    positions, buy_exec, sell_exec, daily_returns = compute_positions_and_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
    )

    assert np.array_equal(positions, expected_positions)
    assert np.array_equal(buy_exec, expected_buy_exec)
    assert np.array_equal(sell_exec, expected_sell_exec)
    assert np.allclose(daily_returns, expected_daily, rtol=0.0, atol=1e-12, equal_nan=True)


def test_compute_positions_and_returns_matches_composed_helpers() -> None:
    open_arr = np.array([10.0, 11.0, 12.0, 13.0, 12.5, 12.8], dtype="float64")
    close_arr = np.array([10.5, 11.5, 11.8, 12.7, 12.6, 13.1], dtype="float64")

    cases = [
        (
            np.array([False, True, False, False, True, False], dtype=bool),
            np.array([False, False, True, False, False, True], dtype=bool),
            False,
            "next_open",
            "signal_close",
        ),
        (
            np.array([False, True, False, False, True, False], dtype=bool),
            np.array([False, False, True, False, False, True], dtype=bool),
            False,
            "next_open",
            "next_open",
        ),
        (
            np.array([False, True, False, True, False, False], dtype=bool),
            np.array([False, True, False, False, True, False], dtype=bool),
            True,
            "next_open",
            "signal_close",
        ),
        (
            np.array([False, True, False, True, False, False], dtype=bool),
            np.array([False, True, False, False, True, False], dtype=bool),
            True,
            "signal_close",
            "signal_close",
        ),
    ]

    for entry, exit_, allow_intraday, buy_timing, sell_timing in cases:
        _assert_same_case(
            open_arr=open_arr,
            close_arr=close_arr,
            entry=entry,
            exit_=exit_,
            allow_intraday=allow_intraday,
            buy_timing=buy_timing,
            sell_timing=sell_timing,
        )
