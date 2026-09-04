"""Tests for stock-range panel partitioning and positional merging."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine_batch import (
    _check_partition_safety,
    _memory_safe_n_jobs,
    _merge_stock_feature_partition_results,
    _merge_stock_partition_results,
    _partition_panel_by_stock_ranges,
    _resolve_partition_count,
    _should_use_parallel_partitioning,
)
from backtest.panel_native import PricePanel
from core.exceptions import DataValidationError
from strategies.base import BaseStrategy


pytestmark = pytest.mark.unit


def _make_test_panel(n_stocks: int, n_dates: int) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=n_dates, freq="D")
    rows = []
    for stock_index in range(n_stocks):
        code = f"{stock_index:06d}.SZ"
        for date_index, date in enumerate(dates):
            rows.append(
                {
                    "stock_code": code,
                    "trade_date": date,
                    "close": 10.0 + stock_index + date_index / 100.0,
                    "volume": 1_000_000 + date_index,
                }
            )
    return pd.DataFrame(rows)


def _make_mock_cfg(threshold=100_000, max_partitions=32):
    return SimpleNamespace(
        performance=SimpleNamespace(
            parallel_partition_threshold=threshold,
            parallel_partition_max=max_partitions,
        )
    )


def _make_descriptor(*, strategy=None, cross_section_transforms=()):
    return SimpleNamespace(
        strategy=BaseStrategy() if strategy is None else strategy,
        advanced=SimpleNamespace(
            cross_section_transforms=cross_section_transforms,
        ),
    )


@pytest.mark.parametrize(
    ("use_market_features", "cross_section_transforms"),
    [
        (False, ()),
        (True, ()),
        (False, (("feature", "rank"),)),
    ],
)
def test_partition_safety_allows_stock_local_feature_stage(
    use_market_features,
    cross_section_transforms,
):
    descriptor = _make_descriptor(
        cross_section_transforms=cross_section_transforms,
    )
    spec = SimpleNamespace(
        feature_scope="stock",
        use_market_features=use_market_features,
    )

    is_safe, reason = _check_partition_safety(descriptor, spec)

    assert is_safe is True
    assert reason is None


def test_partition_safety_rejects_cross_section_scope():
    is_safe, reason = _check_partition_safety(
        _make_descriptor(),
        SimpleNamespace(feature_scope="cross_section"),
    )

    assert is_safe is False
    assert "stock-local" in reason


def test_partition_safety_rejects_strategy_instance_state():
    strategy = BaseStrategy()
    strategy.cache = {}

    is_safe, reason = _check_partition_safety(
        _make_descriptor(strategy=strategy),
        SimpleNamespace(feature_scope="stock"),
    )

    assert is_safe is False
    assert "mutable runtime state" in reason


def test_partition_safety_rejects_custom_state_lifecycle():
    class StatefulStrategy(BaseStrategy):
        def reset_runtime_state(self) -> None:
            return None

    is_safe, reason = _check_partition_safety(
        _make_descriptor(strategy=StatefulStrategy()),
        SimpleNamespace(feature_scope="stock"),
    )

    assert is_safe is False
    assert "runtime-state lifecycle" in reason


def test_parallel_partitioning_requires_threshold():
    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=50_000,
        n_jobs=4,
        descriptor=_make_descriptor(),
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is False
    assert "below threshold" in reason


def test_large_stock_local_panel_is_parallel_candidate():
    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=200_000,
        n_jobs=4,
        descriptor=_make_descriptor(),
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is True
    assert reason is None


def test_memory_guard_does_not_change_small_panels():
    workers, reason = _memory_safe_n_jobs(200_000, 24)

    assert workers == 24
    assert reason is None


def test_memory_guard_disables_large_panel_when_available_memory_is_low(monkeypatch):
    import psutil

    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=3 * 1024**3),
    )

    workers, reason = _memory_safe_n_jobs(2_000_000, 24)

    assert workers == 1
    assert reason and "可用内存不足" in reason


def test_resolve_partition_count_clamps_to_available_stocks():
    count = _resolve_partition_count(
        n_jobs=10,
        unique_dates=5,
        cfg=_make_mock_cfg(),
    )

    assert count == 5


@pytest.mark.parametrize("stock_count", [0, 1])
def test_resolve_partition_count_avoids_empty_or_singleton_partitions(stock_count):
    count = _resolve_partition_count(
        n_jobs=4,
        unique_dates=stock_count,
        cfg=_make_mock_cfg(),
    )

    assert count == 1


def test_resolve_partition_count_clamps_to_configured_maximum():
    count = _resolve_partition_count(
        n_jobs=100,
        unique_dates=200,
        cfg=_make_mock_cfg(),
    )

    assert count == 32


def test_resolve_partition_count_resolves_all_cores():
    import os

    count = _resolve_partition_count(
        n_jobs=-1,
        unique_dates=100,
        cfg=_make_mock_cfg(),
    )

    assert count == min(os.cpu_count() or 1, 32)


def test_stock_ranges_preserve_complete_sequences_and_row_space():
    panel_frame = _make_test_panel(n_stocks=7, n_dates=9)

    partitions = _partition_panel_by_stock_ranges(
        panel_frame,
        n_partitions=3,
    )

    assert len(partitions) == 3
    expected_start = 0
    seen_codes = []
    for start, stop, partition in partitions:
        assert start == expected_start
        assert stop > start
        assert len(partition) == stop - start
        codes = partition["stock_code"].drop_duplicates().tolist()
        assert codes
        assert all((partition["stock_code"] == code).sum() == 9 for code in codes)
        seen_codes.extend(codes)
        expected_start = stop
    assert expected_start == len(panel_frame)
    assert seen_codes == sorted(seen_codes, key=str.casefold)


def test_merge_stock_partition_results_restores_original_row_order():
    panel_frame = _make_test_panel(n_stocks=4, n_dates=5)
    panel = PricePanel.from_frame(panel_frame)
    partitions = _partition_panel_by_stock_ranges(panel_frame, n_partitions=2)
    results = []
    for start, stop, _partition in partitions:
        size = stop - start
        results.append(
            (
                start,
                stop,
                {"score": np.full(size, float(start))},
                np.arange(size) % 2 == 0,
                np.arange(size) % 3 == 0,
            )
        )

    store, buy_raw, sell_raw = _merge_stock_partition_results(panel, results)

    assert store.names == ("score",)
    assert np.array_equal(
        store.columns["score"],
        np.r_[np.zeros(10), np.full(10, 10.0)],
    )
    assert np.array_equal(
        buy_raw,
        np.r_[np.arange(10) % 2 == 0, np.arange(10) % 2 == 0],
    )
    assert not buy_raw.flags.writeable
    assert not sell_raw.flags.writeable


def test_merge_feature_results_rejects_noncontiguous_row_space():
    panel = PricePanel.from_frame(_make_test_panel(n_stocks=2, n_dates=3))
    results = [
        (0, 3, {"score": np.ones(3)}),
        (4, 6, {"score": np.ones(2)}),
    ]

    with pytest.raises(DataValidationError, match="contiguous row space"):
        _merge_stock_feature_partition_results(panel, results)


def test_merge_results_rejects_inconsistent_feature_columns():
    panel = PricePanel.from_frame(_make_test_panel(n_stocks=2, n_dates=3))
    results = [
        (0, 3, {"score": np.ones(3)}, np.zeros(3, dtype=bool), np.zeros(3, dtype=bool)),
        (3, 6, {"other": np.ones(3)}, np.zeros(3, dtype=bool), np.zeros(3, dtype=bool)),
    ]

    with pytest.raises(DataValidationError, match="different feature columns"):
        _merge_stock_partition_results(panel, results)
