from __future__ import annotations

import ctypes
import sysconfig

import numpy as np
import pytest

from strategies import native_feature_runtime as runtime
from strategies import native_stock_shift as aot


@pytest.mark.parametrize("dtype", [np.int32, np.int64])
def test_public_shift_dispatches_compatible_readonly_buffers_to_windows_kernel(monkeypatch, dtype):
    values = np.array([0.5, -0.0, np.nan, 4, 5, 6], dtype=np.float64)
    codes = np.array([1, 1, 1, 8, 8, 8], dtype=dtype)
    values.setflags(write=False)
    codes.setflags(write=False)
    expected = np.array([np.nan, 0.5, -0.0, np.nan, 4, 5], dtype=np.float64)

    def kernel(values_ptr, codes_ptr, code_size, rows, periods, output_ptr):
        assert values_ptr == values.ctypes.data
        assert codes_ptr == codes.ctypes.data
        assert (code_size, rows, periods) == (codes.itemsize, len(values), 1)
        ctypes.memmove(output_ptr, expected.ctypes.data, expected.nbytes)

    def unexpected_numba():
        pytest.fail("the AOT kernel should run before the Numba backend is resolved")

    monkeypatch.delenv("JSHS_STOCK_SHIFT_AOT", raising=False)
    monkeypatch.setattr(aot.sys, "platform", "win32")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: kernel)
    monkeypatch.setattr(runtime, "_numba_ops", unexpected_numba)
    np.testing.assert_array_equal(runtime.stock_shift(values, codes, 1).view(np.uint64), expected.view(np.uint64))


def test_public_shift_keeps_legacy_backend_for_incompatible_buffers(monkeypatch):
    values = np.arange(8, dtype=np.float64)[::2]
    codes = np.array([2, 2, 5, 5], dtype=np.int32)
    monkeypatch.delenv("JSHS_STOCK_SHIFT_AOT", raising=False)
    monkeypatch.setattr(aot.sys, "platform", "win32")
    monkeypatch.setattr(aot, "_windows_kernel", lambda: pytest.fail("the strided input should stay on the legacy path"))
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    np.testing.assert_array_equal(runtime.stock_shift(values, codes), [np.nan, 0.0, np.nan, 4.0])


def test_disabled_and_missing_dll_stay_on_legacy_path(monkeypatch, tmp_path):
    monkeypatch.setattr(aot.sys, "platform", "win32")
    monkeypatch.setattr(sysconfig, "get_platform", lambda: "win-amd64")
    monkeypatch.setattr(aot, "windows_stock_shift_path", lambda: tmp_path / "missing.dll")
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    values = np.array([1.0, 2.0])
    codes = np.ones(2, dtype=np.int32)
    cached_kernel = aot._windows_kernel
    cached_kernel.cache_clear()
    try:
        monkeypatch.delenv("JSHS_STOCK_SHIFT_AOT", raising=False)
        np.testing.assert_array_equal(runtime.stock_shift(values, codes), [np.nan, 1.0])
        monkeypatch.setenv("JSHS_STOCK_SHIFT_AOT", "0")
        monkeypatch.setattr(
            aot, "_windows_kernel", lambda: pytest.fail("disabled AOT should not attempt to load a DLL")
        )
        np.testing.assert_array_equal(runtime.stock_shift(values, codes), [np.nan, 1.0])
    finally:
        cached_kernel.cache_clear()


@pytest.mark.skipif(sysconfig.get_platform() != "win-amd64", reason="requires Windows x64")
def test_windows_stock_shift_dll_when_built(monkeypatch):
    if not aot.windows_stock_shift_path().is_file():
        pytest.skip("the optional DLL was not built in this cache")
    monkeypatch.delenv("JSHS_STOCK_SHIFT_AOT", raising=False)
    aot._windows_kernel.cache_clear()
    values = np.array([2.0, -0.0, np.inf, np.nan, 5.0, -np.inf])
    for dtype in (np.int32, np.int64):
        codes = np.array([1, 1, 1, 4, 4, 9], dtype=dtype)
        for periods in (-2, 0, 1, 2, 6, np.iinfo(np.int64).max):
            expected = runtime._fallback_shift(values, codes, int(periods))
            actual = aot.try_windows_stock_shift(values, codes, int(periods))
            assert actual is not None
            np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))
