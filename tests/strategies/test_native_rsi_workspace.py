"""Workspace reuse must preserve the historical float64 formulas exactly."""

from __future__ import annotations

import weakref

import numpy as np
import pytest

from strategies import native_feature_runtime as runtime


def reference_rsi(values, stock_ids, window):
    current = np.asarray(values, dtype=np.float64)
    delta = current - runtime.stock_shift(current, stock_ids, 1)
    gain = np.where(np.isfinite(delta), np.maximum(delta, 0.0), np.nan)
    loss = np.where(np.isfinite(delta), np.maximum(-delta, 0.0), np.nan)
    average_gain = runtime.stock_rolling(gain, stock_ids, window)
    average_loss = runtime.stock_rolling(loss, stock_ids, window)
    with np.errstate(divide="ignore", invalid="ignore"):
        relative = np.divide(average_gain, average_loss, out=np.full(len(current), np.nan), where=average_loss != 0)
        return 100.0 - (100.0 / (1.0 + relative))


def assert_identical(actual, expected):
    assert actual.dtype == expected.dtype == np.dtype("float64")
    np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))


@pytest.mark.parametrize("backend", ["numpy", "numba"])
@pytest.mark.parametrize("window", [1, 4, 21])
def test_rsi_is_bitwise_identical_and_preserves_readonly_input(monkeypatch, backend, window):
    if backend == "numpy":
        monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    rng = np.random.default_rng(20261018)
    values = rng.normal(10.0, 2.0, 180)
    values[[2, 30, 61, 120]] = [np.nan, 0.0, -0.0, np.inf]
    values[90:110] = 5.0
    stock_ids = np.repeat(np.arange(3, dtype=np.int64), 60)
    values.setflags(write=False)
    before = values.view(np.uint64).copy()
    with np.errstate(all="ignore"):
        expected = reference_rsi(values, stock_ids, window)
        actual = runtime.stock_rsi(values, stock_ids, window)
    assert_identical(actual, expected)
    np.testing.assert_array_equal(values.view(np.uint64), before)
    assert not values.flags.writeable
    assert not np.shares_memory(actual, values)


def test_gain_and_loss_workspaces_release_before_later_arithmetic(monkeypatch):
    references = []

    def rolling(values, stock_ids, window):
        if references:
            assert references[-1]() is None
        references.append(weakref.ref(values))
        return values.copy()

    monkeypatch.setattr(runtime, "stock_rolling", rolling)
    monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    result = runtime.stock_rsi(np.arange(20.0), np.zeros(20, dtype=np.int64), 4)
    assert result.shape == (20,)
    assert all(reference() is None for reference in references)
