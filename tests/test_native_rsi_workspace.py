"""Workspace reuse must preserve the historical float64 formulas exactly."""

from __future__ import annotations

import weakref

import numpy as np
import pytest

from strategies import native_feature_runtime as runtime
from web.strategy_features import bulk_profiles as bulk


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


def reference_bulk(values, stock_ids, *, fast_span, slow_span, rsi_long, volume_window):
    close, open_, low, volume = (values[name] for name in ("close", "open", "low", "volume"))
    em = runtime.stock_ema(close, stock_ids, fast_span)
    es = runtime.stock_ema(close, stock_ids, slow_span)
    rf, rs = reference_rsi(close, stock_ids, 4), reference_rsi(close, stock_ids, rsi_long)
    r1, r5 = runtime.stock_pct_change(close, stock_ids, 1), runtime.stock_pct_change(close, stock_ids, 5)
    lower_body = np.minimum(open_, close)
    ls = runtime.finite_clip(runtime.safe_divide(lower_body - low, close), 0.0, 0.2)
    vm = runtime.stock_rolling(volume, stock_ids, volume_window)
    vr = runtime.safe_divide(volume, vm)
    raw = (
        runtime.finite_clip(runtime.safe_divide(50.0 - rf, 50.0), -0.5, 1.0)
        + 0.5 * runtime.finite_clip(ls, 0.0, 0.12)
        + 0.6 * runtime.finite_clip(runtime.safe_divide(em, es) - 1.0, -0.08, 0.18)
        + 0.3 * runtime.finite_clip(-r1, -0.08, 0.12)
    )
    score = np.where(np.isfinite(raw), raw, -1e9).astype(np.float64, copy=False)
    return dict(zip(bulk._BULK_OUTPUTS, (em, es, rf, rs, r1, r5, ls, vm, vr, score), strict=True))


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


@pytest.mark.parametrize("backend", ["numpy", "numba"])
@pytest.mark.parametrize("edge_cases", [False, True])
def test_all_bulk_outputs_are_bitwise_identical_and_inputs_unchanged(monkeypatch, backend, edge_cases):
    if backend == "numpy":
        monkeypatch.setattr(runtime, "_numba_ops", lambda: None)
    rng = np.random.default_rng(312)
    close = rng.uniform(3.0, 20.0, 240)
    values = {
        "close": close,
        "open": close + rng.normal(0, 0.1, 240),
        "low": close - rng.uniform(0, 0.4, 240),
        "volume": rng.uniform(0, 1e5, 240),
    }
    if edge_cases:
        values["close"][[10, 20, 90, 140, 170]] = [0.0, -0.0, np.nan, np.inf, -np.inf]
        values["volume"][180:210] = 0.0
    for array in values.values():
        array.setflags(write=False)
    before = {name: array.view(np.uint64).copy() for name, array in values.items()}
    stock_ids = np.repeat(np.arange(3, dtype=np.int64), 80)
    parameters = dict(fast_span=29, slow_span=54, rsi_long=21, volume_window=19)
    with np.errstate(all="ignore"):
        expected = reference_bulk(values, stock_ids, **parameters)
        actual = bulk._bulk_rsi_features(values, stock_ids, **parameters)
    assert tuple(actual) == tuple(expected) == bulk._BULK_OUTPUTS
    for name in actual:
        assert_identical(actual[name], expected[name])
        for source in values.values():
            assert not np.shares_memory(actual[name], source)
    for name, array in values.items():
        np.testing.assert_array_equal(array.view(np.uint64), before[name])
        assert not array.flags.writeable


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
