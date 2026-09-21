"""Tests for stock-range panel partitioning and positional merging."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.engine_batch_parallel_support import (
    _merge_stock_feature_partition_results,
    _partition_panel_by_stock_ranges,
    _resolve_partition_count,
)
from backtest.panel_native import PanelView, PricePanel
from core.exceptions import ConfigurationError, DataValidationError
from core.panel_contracts import FeatureBatch
from core.panel_storage import (
    PanelIndex,
    _prepare_mapped_index_arrays,
    _readonly,
    _readonly_int,
)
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
            ),
            author_hook_compatibility=True,
        )

    from backtest.engine_batch_parallel_support import _execute_stock_feature_partition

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


def test_panel_storage_index_and_readonly_contract_edges():
    empty = PanelIndex.build(np.asarray([], dtype=str), np.asarray([], dtype="datetime64[ns]"))
    assert empty.row_count == 0
    assert empty.unique_trade_dates.tolist() == []
    with pytest.raises(IndexError, match="stock_id"):
        empty.stock_slice(0)
    with pytest.raises(IndexError, match="date_id"):
        empty.date_rows(0)

    with pytest.raises(DataValidationError, match="one-dimensional"):
        PanelIndex.build(np.zeros((1, 1)), np.asarray(["2024-01-01"], dtype="datetime64[ns]"))
    with pytest.raises(DataValidationError, match="NaT"):
        PanelIndex.build(np.asarray(["AAA.SZ"]), np.asarray(["NaT"], dtype="datetime64[ns]"))
    with pytest.raises(DataValidationError, match="blank"):
        PanelIndex.build(np.asarray([""], dtype=str), np.asarray(["2024-01-01"], dtype="datetime64[ns]"))
    with pytest.raises(DataValidationError, match="duplicate"):
        PanelIndex.build(
            np.asarray(["AAA.SZ", "AAA.SZ"]),
            np.asarray(["2024-01-01", "2024-01-01"], dtype="datetime64[ns]"),
        )
    with pytest.raises(DataValidationError, match="strictly increasing"):
        PanelIndex.build(
            np.asarray(["AAA.SZ", "AAA.SZ"]),
            np.asarray(["2024-01-02", "2024-01-01"], dtype="datetime64[ns]"),
        )
    with pytest.raises(DataValidationError, match="normalized stock-major"):
        PanelIndex.build(
            np.asarray(["BBB.SZ", "AAA.SZ"]),
            np.asarray(["2024-01-01", "2024-01-01"], dtype="datetime64[ns]"),
        )

    array = np.arange(3, dtype=np.int64)
    readonly = _readonly(array)
    readonly_int = _readonly_int([1, 2, 3], dtype=np.dtype(np.int32))
    assert readonly.flags.writeable is False
    assert readonly_int.dtype == np.dtype(np.int32)
    with pytest.raises(DataValidationError, match="one-dimensional"):
        _readonly(np.zeros((2, 2)))

    frame = _make_test_panel(n_stocks=2, n_dates=2)
    panel = PricePanel.from_frame(frame)
    mapped = _prepare_mapped_index_arrays(
        panel.index.stock_id_by_row,
        panel.index.stock_offsets,
        panel.index.trade_dates,
        panel.index.date_id_by_row,
        panel.index.rows_by_date,
        panel.index.date_offsets,
        panel.index.next_row_by_row,
    )
    restored = PanelIndex.from_arrays(
        stock_codes=panel.index.stock_codes,
        stock_id_by_row=mapped[0],
        stock_offsets=mapped[1],
        trade_dates=mapped[2],
        date_id_by_row=mapped[3],
        rows_by_date=mapped[4],
        date_offsets=mapped[5],
        next_row_by_row=mapped[6],
    )
    assert restored.stock_codes == panel.index.stock_codes
    with pytest.raises(DataValidationError, match="stock_codes"):
        PanelIndex.from_arrays(
            stock_codes=("BBB.SZ", "AAA.SZ"),
            stock_id_by_row=mapped[0],
            stock_offsets=mapped[1],
            trade_dates=mapped[2],
            date_id_by_row=mapped[3],
            rows_by_date=mapped[4],
            date_offsets=mapped[5],
            next_row_by_row=mapped[6],
        )
