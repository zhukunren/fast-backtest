from __future__ import annotations

import sys
from types import SimpleNamespace

import numpy as np
import pytest

from core.market import returns

pytestmark = pytest.mark.unit


def _bools(values) -> np.ndarray:
    return np.asarray(values, dtype=bool)


def _floats(values) -> np.ndarray:
    return np.asarray(values, dtype="float64")


def test_defer_entry_day_exit_validates_shape_and_only_moves_fresh_entry_conflicts() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        returns.defer_entry_day_signal_close_exits(_bools([True]), _bools([True, False]), allow_intraday=False)
    unchanged = returns.defer_entry_day_signal_close_exits(
        _bools([True, False]), _bools([True, False]), allow_intraday=True
    )
    assert unchanged.tolist() == [True, False]

    deferred = returns.defer_entry_day_signal_close_exits(
        _bools([True, True, False, False]), _bools([True, True, False, True]), allow_intraday=False
    )
    assert deferred.tolist() == [False, True, False, True]
    forced_t1 = returns.defer_entry_day_signal_close_exits(
        _bools([True, False]), _bools([True, False]), allow_intraday=True, shift_t1_sell=True
    )
    assert forced_t1.tolist() == [False, True]
    terminal = returns.defer_entry_day_signal_close_exits(
        _bools([False, True]), _bools([False, True]), allow_intraday=False
    )
    assert terminal.tolist() == [False, False]


@pytest.mark.parametrize(
    ("entry", "exit_", "allow_intraday", "expected"),
    [
        ([], [], False, []),
        ([True], [True], False, [1]),
        ([True], [True], True, [0]),
        ([True, False, False], [False, False, True], False, [1, 1, 0]),
        ([False, True, False], [False, True, False], False, [0, 1, 1]),
        ([True, True, False], [False, False, False], False, [1, 1, 1]),
    ],
)
def test_compute_positions_state_machine(entry, exit_, allow_intraday: bool, expected) -> None:
    actual = returns.compute_positions(_bools(entry), _bools(exit_), allow_intraday=allow_intraday)
    assert actual.tolist() == expected


def test_compute_exec_flags_handles_empty_intraday_and_terminal_flat() -> None:
    buy, sell = returns.compute_exec_flags(_bools([]), _bools([]), np.asarray([], dtype=int), allow_intraday=False)
    assert buy.tolist() == sell.tolist() == []

    entry = _bools([True, False, True])
    exit_ = _bools([True, True, True])
    intraday_positions = returns.compute_positions(entry, exit_, allow_intraday=True)
    buy, sell = returns.compute_exec_flags(entry, exit_, intraday_positions, allow_intraday=True)
    assert buy.tolist() == [True, False, True]
    assert sell.tolist() == [True, False, True]

    buy, sell = returns.compute_exec_flags(
        _bools([False, True]), _bools([False, True]), np.asarray([0, 0]), allow_intraday=False
    )
    assert buy.tolist() == [False, True]
    assert sell.tolist() == [False, False]


def test_close_jit_keeps_a_fresh_terminal_buy_open_when_intraday_is_disabled() -> None:
    from backtest.netvalue.close_jit import compile_close_return_jit

    compute = compile_close_return_jit(False)
    if compute is None:
        pytest.skip("Numba is unavailable")
    positions, buys, sells, _, _, _ = compute(
        _floats([10.0, 10.0]), _floats([10.0, 11.0]), _bools([False, True]), _bools([False, True]), False
    )
    assert positions.tolist() == [0, 1]
    assert buys[1] == 10.0 and np.isnan(sells[1])


@pytest.mark.parametrize(
    ("allow_intraday", "buy_timing", "sell_timing", "expected"),
    [
        (False, "next_open", "signal_close", [0.1, 0.1, 0.0909090909]),
        (False, "signal_close", "signal_close", [0.0, 0.1, 0.0909090909]),
        (False, "next_open", "next_open", [0.1, 0.1, -0.0082644628]),
        (True, "next_open", "signal_close", [0.1, 0.0, 0.0]),
    ],
)
def test_compute_daily_returns_respects_execution_timing(
    allow_intraday: bool, buy_timing: str, sell_timing: str, expected
) -> None:
    open_arr = _floats([10.0, 11.0, 12.0])
    close_arr = _floats([11.0, 12.1, 13.2])
    entry = _bools([True, False, False])
    exit_ = _bools([allow_intraday, False, True])
    positions = returns.compute_positions(entry, exit_, allow_intraday=allow_intraday)
    actual = returns.compute_daily_returns(
        open_arr,
        close_arr,
        entry,
        exit_,
        positions,
        allow_intraday=allow_intraday,
        buy_timing=buy_timing,
        sell_timing=sell_timing,
    )
    assert actual == pytest.approx(expected)


def test_compute_daily_returns_handles_empty_and_zero_denominators() -> None:
    empty = returns.compute_daily_returns(
        _floats([]),
        _floats([]),
        _bools([]),
        _bools([]),
        np.asarray([], dtype=int),
        allow_intraday=False,
        buy_timing="",
        sell_timing="next_open",
    )
    assert empty.tolist() == []
    zero = returns.compute_daily_returns(
        _floats([0.0, 0.0]),
        _floats([0.0, 1.0]),
        _bools([True, False]),
        _bools([False, True]),
        np.asarray([1, 0]),
        allow_intraday=False,
        buy_timing="next_open",
        sell_timing="next_open",
    )
    assert zero.tolist() == [0.0, 0.0]


def test_python_fallback_covers_intraday_signal_close_next_open_and_jit_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JSHS_POSITIONS_RETURNS_AOT", "0")
    open_arr = _floats([10.0, 11.0, 12.0, 13.0])
    close_arr = _floats([11.0, 12.0, 13.0, 14.0])
    entry = _bools([True, False, True, False])
    exit_ = _bools([True, False, False, True])
    monkeypatch.setattr(returns, "_get_par_jit", lambda: (_ for _ in ()).throw(RuntimeError("loader failure")))
    with pytest.raises(RuntimeError, match="loader failure"):
        returns.compute_positions_and_returns(
            open_arr, close_arr, entry, exit_, allow_intraday=True, buy_timing="signal_close", sell_timing="next_open"
        )

    def _failing_jit(*_args):
        raise RuntimeError("compiled failure")

    monkeypatch.setattr(returns, "_get_par_jit", lambda: _failing_jit)
    positions, buy, sell, daily = returns.compute_positions_and_returns(
        open_arr, close_arr, entry, exit_, allow_intraday=True, buy_timing="signal_close", sell_timing="next_open"
    )
    assert positions.tolist() == [0, 0, 1, 0]
    assert buy.tolist() == [True, False, True, False]
    assert sell.tolist() == [True, False, False, True]
    assert daily.tolist() == pytest.approx([0.0, 0.0, 0.0, 0.0])


def test_jit_loader_handles_missing_numba_cache_and_identity_compiled_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JSHS_POSITIONS_RETURNS_AOT", "0")
    original_numba = sys.modules.get("numba")
    try:
        returns._NUMBA_JIT_RESOLVED = False
        returns._par_jit = None
        monkeypatch.setitem(sys.modules, "numba", SimpleNamespace(njit=lambda **_kwargs: lambda function: function))
        compiled = returns._get_par_jit()
        assert compiled is returns._get_par_jit()
        result = compiled(
            _floats([10.0, 11.0, 12.0]),
            _floats([11.0, 12.0, 13.0]),
            _bools([True, False, False]),
            _bools([False, False, True]),
            False,
            0,
            1,
        )
        assert result[0].tolist() == [1, 1, 0]
        assert result[1].tolist() == [True, False, False]
        assert result[2].tolist() == [False, False, True]

        direct = returns.compute_positions_and_returns(
            _floats([10.0]),
            _floats([11.0]),
            _bools([True]),
            _bools([True]),
            allow_intraday=False,
            buy_timing="next_open",
            sell_timing="next_open",
        )
        assert direct[0].tolist() == [1]
    finally:
        returns._NUMBA_JIT_RESOLVED = False
        returns._par_jit = None
        if original_numba is not None:
            sys.modules["numba"] = original_numba
