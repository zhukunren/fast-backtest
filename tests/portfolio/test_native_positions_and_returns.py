from __future__ import annotations

import ctypes
import sys
import sysconfig
from itertools import product

import numpy as np
import pytest

from core.market import positions as aot
from core.market import returns

_OPTIONS = {"allow_intraday": True, "buy_timing": "signal_close", "sell_timing": "next_open"}


def _inputs():
    prices = np.array([10.0, 11.0, 12.0, 13.0, 14.0])
    entry = np.array([True, True, False, False, True])
    exit_ = np.array([True, False, True, False, True])
    return prices, prices + 1.0, entry, exit_


def test_non_windows_returns_does_not_import_the_windows_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    inputs = _inputs()
    expected = returns.compute_positions_and_returns(*inputs, **_OPTIONS, prefer_jit=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "core.market.positions", None)
    monkeypatch.setattr(returns, "_get_par_jit", lambda: None)
    actual = returns.compute_positions_and_returns(*inputs, **_OPTIONS)
    for seen, reference in zip(actual, expected, strict=True):
        np.testing.assert_array_equal(seen, reference)


def test_windows_returns_dispatches_readonly_arrays_before_numba(monkeypatch: pytest.MonkeyPatch) -> None:
    inputs = _inputs()
    expected = returns.compute_positions_and_returns(*inputs, **_OPTIONS, prefer_jit=False)
    for array in inputs:
        array.setflags(write=False)

    def kernel(*args):
        assert args[:4] == tuple(array.ctypes.data for array in inputs)
        assert args[4:8] == (len(inputs[0]), True, True, True)
        for pointer, array in zip(args[8:], expected, strict=True):
            ctypes.memmove(pointer, array.ctypes.data, array.nbytes)

    monkeypatch.delenv("JSHS_POSITIONS_RETURNS_AOT", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: kernel)
    monkeypatch.setattr(returns, "_get_par_jit", lambda: pytest.fail("the native path should dispatch before Numba"))
    for actual, reference in zip(returns.compute_positions_and_returns(*inputs, **_OPTIONS), expected, strict=True):
        np.testing.assert_array_equal(actual.view(np.uint8), reference.view(np.uint8))


def test_windows_returns_validates_layout_and_respects_opt_out(monkeypatch: pytest.MonkeyPatch) -> None:
    inputs = _inputs()
    expected = returns.compute_positions_and_returns(*inputs, **_OPTIONS, prefer_jit=False)
    monkeypatch.delenv("JSHS_POSITIONS_RETURNS_AOT", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: lambda *_: pytest.fail("expected the original backend"))
    monkeypatch.setattr(returns, "_get_par_jit", lambda: None)
    for subset in (tuple(array[::2] for array in inputs), (*inputs[:3], inputs[3][:-1])):
        actual = aot.try_windows_positions_and_returns(
            *subset, allow_intraday=True, buy_at_close=True, sell_at_open=True
        )
        assert actual is None
    for actual, reference in zip(
        returns.compute_positions_and_returns(*inputs, **_OPTIONS, prefer_jit=False), expected, strict=True
    ):
        np.testing.assert_array_equal(actual, reference)
    monkeypatch.setenv("JSHS_POSITIONS_RETURNS_AOT", "0")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: pytest.fail("disabled AOT must leave the DLL unopened"))
    for actual, reference in zip(returns.compute_positions_and_returns(*inputs, **_OPTIONS), expected, strict=True):
        np.testing.assert_array_equal(actual, reference)


@pytest.mark.skipif(sysconfig.get_platform() != "win-amd64", reason="requires Windows x64")
def test_built_returns_dll_matches_original_backends(monkeypatch: pytest.MonkeyPatch) -> None:
    if not aot.windows_positions_and_returns_path().is_file():
        pytest.skip("the optional positions and returns DLL was not built")
    monkeypatch.delenv("JSHS_POSITIONS_RETURNS_AOT", raising=False)
    aot._windows_kernel.cache_clear()
    compiled = returns._get_par_jit()
    rng = np.random.default_rng(73)
    count = 8_723
    open_arr = rng.lognormal(size=count)
    close_arr = rng.lognormal(size=count)
    open_arr[::71] = -0.0
    close_arr[::17] = 0.0
    # Packed consecutive entries and exits exercise switching between true intraday
    # round trips and T+1 positions under all execution timing combinations.
    inputs = (open_arr, close_arr, rng.random(count) < 0.5, rng.random(count) < 0.5)
    for array in inputs:
        array.setflags(write=False)
    for allow_intraday, buy_at_close, sell_at_open in product((False, True), repeat=3):
        expected = returns.compute_positions_and_returns(
            *inputs,
            allow_intraday=allow_intraday,
            buy_timing="signal_close" if buy_at_close else "next_open",
            sell_timing="next_open" if sell_at_open else "signal_close",
            prefer_jit=False,
        )
        actual = aot.try_windows_positions_and_returns(
            *inputs, allow_intraday=allow_intraday, buy_at_close=buy_at_close, sell_at_open=sell_at_open
        )
        assert actual is not None
        for seen, reference in zip(actual, expected, strict=True):
            np.testing.assert_array_equal(seen.view(np.uint8), reference.view(np.uint8))
        if compiled is not None:
            jit = compiled(*inputs, allow_intraday, int(buy_at_close), int(sell_at_open))
            for seen, reference in zip(actual, jit, strict=True):
                np.testing.assert_array_equal(seen.view(np.uint8), reference.view(np.uint8))
