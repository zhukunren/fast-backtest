from __future__ import annotations

import ctypes
import sysconfig

import numpy as np
import pytest

from strategies import native_feature_runtime as runtime
from strategies import native_stock_rolling_mean as aot


@pytest.mark.parametrize("dtype", [np.int32, np.int64])
def test_mean_dispatches_readonly_buffers_before_numba(monkeypatch: pytest.MonkeyPatch, dtype) -> None:
    values = np.array([2.0, 4.0, np.nan, 5.0, 7.0])
    ids = np.array([1, 1, 1, 4, 4], dtype=dtype)
    values.setflags(write=False)
    ids.setflags(write=False)
    expected = np.array([np.nan, 3.0, np.nan, np.nan, 6.0])

    def kernel(values_ptr, ids_ptr, code_size, rows, window, min_periods, output_ptr):
        assert values_ptr == values.ctypes.data
        assert ids_ptr == ids.ctypes.data
        assert (code_size, rows, window, min_periods) == (ids.itemsize, len(values), 2, 2)
        ctypes.memmove(output_ptr, expected.ctypes.data, expected.nbytes)

    monkeypatch.delenv("JSHS_STOCK_ROLLING_AOT", raising=False)
    monkeypatch.setattr(aot.sys, "platform", "win32")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: kernel)
    monkeypatch.setattr(runtime, "_numba_ops", lambda: pytest.fail("mean should dispatch before Numba"))
    output = runtime.stock_rolling(values, ids, 2, mode="Mean")
    np.testing.assert_array_equal(output.view(np.uint64), expected.view(np.uint64))


def test_rolling_modes_and_invalid_input_keep_their_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    values = np.array([1.0, 2.0, 5.0, 10.0])
    ids = np.array([1, 1, 2, 2], dtype=np.int32)
    monkeypatch.setattr(
        runtime, "try_windows_stock_rolling_mean", lambda *_: pytest.fail("only validated means should dispatch")
    )
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    np.testing.assert_array_equal(runtime.stock_rolling(values, ids, 2, mode="sum"), [np.nan, 3.0, np.nan, 15.0])
    np.testing.assert_array_equal(runtime.stock_rolling(values, ids, 2, mode="std", ddof=0), [np.nan, 0.5, np.nan, 2.5])
    with pytest.raises(ValueError, match="rolling window/min_periods"):
        runtime.stock_rolling(values, ids, 2, min_periods=3)


def test_strided_rolling_input_stays_on_legacy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    values = np.arange(8, dtype=np.float64)[::2]
    ids = np.array([1, 1, 11, 11], dtype=np.int32)
    monkeypatch.delenv("JSHS_STOCK_ROLLING_AOT", raising=False)
    monkeypatch.setattr(aot.sys, "platform", "win32")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: pytest.fail("strided arrays should use the original path"))
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    np.testing.assert_array_equal(runtime.stock_rolling(values, ids, 2), [np.nan, 1.0, np.nan, 5.0])


def test_missing_or_disabled_rolling_dll_stays_on_legacy_path(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    values = np.array([1.0, 3.0])
    ids = np.array([1, 1], dtype=np.int32)
    monkeypatch.delenv("JSHS_STOCK_ROLLING_AOT", raising=False)
    monkeypatch.setattr(aot.sys, "platform", "win32")
    monkeypatch.setattr(sysconfig, "get_platform", lambda: "win-amd64")
    monkeypatch.setattr(aot, "windows_stock_rolling_mean_path", lambda: tmp_path / "missing.dll")
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    cached_kernel = aot._windows_kernel
    cached_kernel.cache_clear()
    try:
        np.testing.assert_array_equal(runtime.stock_rolling(values, ids, 2), [np.nan, 2.0])
        monkeypatch.setenv("JSHS_STOCK_ROLLING_AOT", "0")
        monkeypatch.setattr(aot, "_windows_kernel", lambda: pytest.fail("disabled AOT should leave the DLL unopened"))
        np.testing.assert_array_equal(runtime.stock_rolling(values, ids, 2), [np.nan, 2.0])
    finally:
        cached_kernel.cache_clear()


@pytest.mark.skipif(sysconfig.get_platform() != "win-amd64", reason="requires Windows x64")
def test_built_rolling_dll_matches_numba_bits(monkeypatch: pytest.MonkeyPatch) -> None:
    if not aot.windows_stock_rolling_mean_path().is_file():
        pytest.skip("the optional rolling DLL was not built in this cache")
    pytest.importorskip("numba")
    monkeypatch.delenv("JSHS_STOCK_ROLLING_AOT", raising=False)
    aot._windows_kernel.cache_clear()
    baseline = runtime.build_numba_rolling()
    sizes = [1, 19, 3, 192, 7, 47]
    rng = np.random.default_rng(677)
    values = rng.normal(size=sum(sizes)) * np.exp2(rng.integers(-40, 40, size=sum(sizes)))
    values[1:5] = [np.nan, np.inf, -np.inf, -0.0]
    values[22:28] = -0.0
    values[40:54] = 0.25
    values[-12:-6] = [1e308, 1e308, -1e308, 0.0, np.nan, -1e308]
    values.setflags(write=False)
    for dtype in (np.int32, np.int64):
        distinct_id = (1 << 32) + 12 if dtype is np.int64 else 13
        ids = np.repeat(np.array([1, -5, 12, distinct_id, -5, 1], dtype=dtype), sizes)
        ids.setflags(write=False)
        for window, min_periods in ((1, 1), (3, 1), (5, 5), (15, 4), (20, 20), ((1 << 63) - 1, 20)):
            expected = baseline(values, ids, window, min_periods, 0)
            output = aot.try_windows_stock_rolling_mean(values, ids, window, min_periods)
            assert output is not None
            np.testing.assert_array_equal(output.view(np.uint64), expected.view(np.uint64))
        output = aot.try_windows_stock_rolling_mean(values[:0], ids[:0], 1, 1)
        assert output is not None and output.shape == (0,)
