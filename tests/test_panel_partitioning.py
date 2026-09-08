"""Tests for stock-range panel partitioning and positional merging."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine_batch import (
    _check_partition_safety,
    _memory_safe_kernel_threads,
    _merge_stock_feature_partition_results,
    _partition_panel_by_stock_ranges,
    _resolve_partition_count,
    _should_use_parallel_partitioning,
)
from backtest.panel_native import PanelView, PricePanel
from core.exceptions import ConfigurationError, DataValidationError
from core.panel_contracts import FeatureBatch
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
        plan=SimpleNamespace(parallel_feature_safe=True),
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
        kernel_threads=4,
        descriptor=_make_descriptor(),
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is False
    assert "below threshold" in reason


def test_parallel_partitioning_requires_explicit_pure_kernel():
    descriptor = _make_descriptor()
    descriptor.plan = SimpleNamespace(parallel_feature_safe=False)

    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=200_000,
        kernel_threads=4,
        descriptor=descriptor,
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is False
    assert "pure stock feature kernel" in reason


def test_large_stock_local_panel_is_parallel_candidate():
    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=200_000,
        kernel_threads=4,
        descriptor=_make_descriptor(),
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is True
    assert reason is None


def test_memory_guard_does_not_change_small_panels():
    workers, reason = _memory_safe_kernel_threads(200_000, 24)

    assert workers == 24
    assert reason is None


def test_memory_guard_disables_large_panel_when_available_memory_is_low(monkeypatch):
    import psutil

    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=1_500 * 1024**2),
    )

    workers, reason = _memory_safe_kernel_threads(2_000_000, 24)

    assert workers == 1
    assert reason and "可用内存不足" in reason


def test_memory_guard_reserves_shared_panel_and_thread_scratch(monkeypatch):
    import psutil

    frame = _make_test_panel(n_stocks=4, n_dates=3)
    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=600 * 1024**2),
    )

    workers, reason = _memory_safe_kernel_threads(
        len(frame),
        4,
        panel_frame=frame,
        stock_count=4,
        max_partitions=4,
    )

    assert workers == 1
    assert reason and "可用内存不足" in reason


@pytest.mark.parametrize(("available_mb", "expected_workers"), [(600, 1), (2048, 5), (8192, 24)])
def test_memory_guard_preserves_budget_after_panel_is_sealed(monkeypatch, available_mb, expected_workers):
    import psutil

    frame = _make_test_panel(n_stocks=24, n_dates=3)
    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(available=available_mb * 1024**2),
    )
    before = _memory_safe_kernel_threads(len(frame), 24, panel_frame=frame, stock_count=24)
    panel = PricePanel.from_frame(frame)

    after = _memory_safe_kernel_threads(len(frame), 24, panel_frame=frame, stock_count=24)

    assert before[0] == expected_workers
    assert after == before
    assert not panel.stock_code_by_row.flags.writeable
    assert np.shares_memory(panel.stock_code_by_row, frame["stock_code"].to_numpy(copy=False))


def test_memory_guard_fails_closed_when_estimation_raises(monkeypatch):
    import psutil

    frame = _make_test_panel(n_stocks=24, n_dates=3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=16 * 1024**3))

    def unavailable_memory_usage(*arguments, **keywords):
        raise ValueError("cannot estimate column memory")

    monkeypatch.setattr(pd.Series, "memory_usage", unavailable_memory_usage)

    workers, reason = _memory_safe_kernel_threads(len(frame), 24, panel_frame=frame)

    assert workers == 1
    assert reason and "无法估算 panel 内存" in reason


def test_sealed_panel_memory_estimate_matches_pandas_without_mutation():
    from backtest.engine_batch_parallel_support import _panel_frame_memory_bytes

    frame = _make_test_panel(n_stocks=4, n_dates=3)
    frame["label"] = pd.Series(["行业", "longer label", None] * 4, dtype=object)
    frame["object_number"] = pd.Series([1, 2.0, np.nan] * 4, dtype=object)
    frame["category"] = pd.Categorical(["first", "second", "third"] * 4)
    expected_bytes = int(frame.memory_usage(index=True, deep=True).sum())
    expected_frame = frame.copy(deep=True)
    panel = PricePanel.from_frame(frame)
    column_arrays = dict(panel.columns)

    actual_bytes = _panel_frame_memory_bytes(frame)

    assert actual_bytes == expected_bytes
    pd.testing.assert_frame_equal(frame, expected_frame)
    for name, values in column_arrays.items():
        assert panel.columns[name] is values
        assert not values.flags.writeable


def test_memory_guard_keeps_declared_scratch_budget_after_seal(monkeypatch):
    import psutil

    frame = _make_test_panel(n_stocks=4, n_dates=3)
    PricePanel.from_frame(frame)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=2 * 1024**3))

    without_scratch = _memory_safe_kernel_threads(2_000_000, 4, panel_frame=frame)
    workers, reason = _memory_safe_kernel_threads(
        2_000_000, 4, panel_frame=frame, scratch_bytes_per_row=1024,
    )

    assert without_scratch == (4, None)
    assert workers == 1
    assert reason and "可用内存不足" in reason


def test_resolve_partition_count_clamps_to_available_stocks():
    count = _resolve_partition_count(
        kernel_threads=10,
        unique_dates=5,
        cfg=_make_mock_cfg(),
    )

    assert count == 5


@pytest.mark.parametrize("stock_count", [0, 1])
def test_resolve_partition_count_avoids_empty_or_singleton_partitions(stock_count):
    count = _resolve_partition_count(
        kernel_threads=4,
        unique_dates=stock_count,
        cfg=_make_mock_cfg(),
    )

    assert count == 1


def test_resolve_partition_count_clamps_to_configured_maximum():
    count = _resolve_partition_count(
        kernel_threads=100,
        unique_dates=200,
        cfg=_make_mock_cfg(),
    )

    assert count == 32


def test_resolve_partition_count_rejects_invalid_maximum():
    with pytest.raises(ConfigurationError, match="parallel_partition_max"):
        _resolve_partition_count(
            kernel_threads=4,
            unique_dates=10,
            cfg=_make_mock_cfg(max_partitions=1),
        )


def test_resolve_partition_count_resolves_all_cores():
    import os

    count = _resolve_partition_count(
        kernel_threads=-1,
        unique_dates=100,
        cfg=_make_mock_cfg(),
    )

    assert count == min(os.cpu_count() or 1, 32)


def test_stock_ranges_preserve_complete_sequences_and_row_space():
    panel_frame = _make_test_panel(n_stocks=7, n_dates=9)
    panel = PricePanel.from_frame(panel_frame)

    partitions = _partition_panel_by_stock_ranges(panel, n_partitions=3)

    assert len(partitions) == 3
    expected_start = 0
    seen_codes = []
    for start, stop, stock_start, stock_stop in partitions:
        assert start == expected_start
        assert stop > start
        partition = panel.stock_range(stock_start, stock_stop)
        assert partition.row_count == stop - start
        codes = list(partition.index.stock_codes)
        assert codes
        assert all(
            int(partition.index.stock_offsets[index + 1] - partition.index.stock_offsets[index]) == 9
            for index in range(len(codes))
        )
        seen_codes.extend(codes)
        expected_start = stop
    assert expected_start == panel.row_count
    assert seen_codes == sorted(seen_codes, key=str.casefold)


def test_price_panel_stock_range_reuses_parent_columns_and_rebases_index():
    frame = _make_test_panel(n_stocks=4, n_dates=5)
    panel = PricePanel.from_frame(frame)

    view = panel.stock_range(1, 3)

    assert view.index.stock_codes == ("000001.SZ", "000002.SZ")
    assert view.row_count == 10
    assert view.index.stock_id_by_row.tolist() == [0] * 5 + [1] * 5
    assert view.index.stock_offsets.tolist() == [0, 5, 10]
    assert np.shares_memory(view.columns["close"], panel.columns["close"])
    assert np.shares_memory(view.columns["volume"], panel.columns["volume"])
    assert not view.columns["close"].flags.writeable

    with pytest.raises(DataValidationError, match="invalid stock range"):
        panel.stock_range(0, 0)


def test_stock_range_feature_tasks_receive_panel_views_without_dataframes():
    frame = _make_test_panel(n_stocks=2, n_dates=4)
    panel = PricePanel.from_frame(frame)
    strategy = BaseStrategy()

    class _Descriptor:
        plan = SimpleNamespace(
            execute_features=lambda view: FeatureBatch(
                columns={"score": np.asarray(view.column("close"), dtype=float).copy()}
            )
        )

    from backtest.engine_batch import _execute_stock_feature_partition

    start, stop, stock_start, stock_stop = (0, 4, 0, 1)
    result_start, result_stop, columns = _execute_stock_feature_partition(
        (start, stop, stock_start, stock_stop, panel, _Descriptor(), strategy, _make_mock_cfg())
    )

    assert (result_start, result_stop) == (start, stop)
    assert columns["score"].tolist() == frame["close"].iloc[:4].tolist()
    assert np.shares_memory(panel.columns["close"], frame["close"].to_numpy())


def test_merge_feature_results_rejects_noncontiguous_row_space():
    panel = PricePanel.from_frame(_make_test_panel(n_stocks=2, n_dates=3))
    results = [
        (0, 3, {"score": np.ones(3)}),
        (4, 6, {"score": np.ones(2)}),
    ]

    with pytest.raises(DataValidationError, match="contiguous row space"):
        _merge_stock_feature_partition_results(panel, results)


def test_merge_feature_results_rejects_dtype_drift_between_partitions():
    panel = PricePanel.from_frame(_make_test_panel(n_stocks=2, n_dates=2))
    results = [
        (0, 2, {"score": np.asarray([1.0, 2.0], dtype=np.float32)}),
        (2, 4, {"score": np.asarray([16_777_217.0, 16_777_218.0], dtype=np.float64)}),
    ]

    with pytest.raises(DataValidationError, match="changed dtype across partitions"):
        _merge_stock_feature_partition_results(panel, results)


def test_panel_view_subset_preserves_parent_positions_and_date_rows():
    panel = PricePanel.from_frame(_make_test_panel(n_stocks=2, n_dates=3))
    store = SimpleNamespace(column=lambda name: panel.columns[name], names=())
    view = PanelView(
        panel,
        store,
        np.asarray([0, 1, 3, 4], dtype=np.int64),
    )

    assert view.row_count == 4
    assert view.row_positions.tolist() == [0, 1, 3, 4]
    assert view.column("close").tolist() == [10.0, 10.01, 11.0, 11.01]
    assert view.date_rows(0).tolist() == [0, 2]
