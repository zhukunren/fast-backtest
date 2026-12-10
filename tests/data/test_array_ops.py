"""Shared positional semantics independent of either business runtime."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from core.numerics.array_ops import (
    group_index,
    grouped_rows,
    rank_values,
    rolling_by_offsets,
    shift_by_offsets,
    topological_order,
)


def test_group_index_preserves_interleaved_row_order_and_empty_layout() -> None:
    ids = np.array([2, 0, 2, 1, 0, 2])
    order, offsets = group_index(ids)
    np.testing.assert_array_equal(order, [1, 4, 3, 0, 2, 5])
    np.testing.assert_array_equal(offsets, [0, 2, 3, 6])
    assert [(key, rows.tolist()) for key, rows in grouped_rows(ids)] == [(0, [1, 4]), (1, [3]), (2, [0, 2, 5])]
    empty_order, empty_offsets = group_index(np.array([], dtype=np.int64))
    assert empty_order.size == 0
    np.testing.assert_array_equal(empty_offsets, [0])


@pytest.mark.parametrize("ddof", [0, 1, 2])
def test_population_and_sample_rolling_std_preserve_pandas_nan_and_group_semantics(ddof):
    from strategies.native_feature_runtime import stock_rolling

    values = np.array([1e12, 1e12 + 0.125, np.nan, 1e12 + 0.25, 4.0, np.inf, 4.0, 4.0, -np.inf])
    ids = np.array([0] * 4 + [1] * 5)
    expected = np.concatenate(
        [
            pd.Series(values[left:right]).rolling(3, min_periods=2).std(ddof=ddof).to_numpy()
            for left, right in ((0, 4), (4, 9))
        ]
    )
    np.testing.assert_array_equal(rolling_by_offsets(values, [0, 4, 9], 3, 2, 1, ddof=ddof), expected)
    np.testing.assert_array_equal(stock_rolling(values, ids, window=3, min_periods=2, mode="std", ddof=ddof), expected)


@pytest.mark.parametrize("ascending", [True, False])
@pytest.mark.parametrize("as_percent", [True, False])
def test_average_ties_match_pandas_and_sort_is_stable(ascending: bool, as_percent: bool) -> None:
    values = np.array([3.0, 1.0, 3.0, -2.0, 1.0])
    order, ranks = rank_values(values, ascending=ascending, as_percent=as_percent)
    expected = pd.Series(values).rank(method="average", ascending=ascending, pct=as_percent)
    np.testing.assert_array_equal(ranks, expected.to_numpy()[order])
    assert order.tolist() == ([3, 1, 4, 0, 2] if ascending else [0, 2, 1, 4, 3])


@pytest.mark.parametrize("mode,operation", [(0, "mean"), (1, "std"), (2, "sum"), (3, "min"), (4, "max")])
def test_reference_rolling_keeps_groups_and_finite_sample_rules(mode: int, operation: str) -> None:
    values = np.array([1e12, 1e12 + 0.125, np.inf, 1e12 + 0.25, 4.0, np.nan, 7.0])
    offsets = np.array([0, 4, 7])
    expected = []
    for left, right in zip(offsets[:-1], offsets[1:]):
        finite = pd.Series(values[left:right]).replace([np.inf, -np.inf], np.nan)
        expected.extend(getattr(finite.rolling(3, min_periods=2), operation)().tolist())
    np.testing.assert_array_equal(rolling_by_offsets(values, offsets, 3, 2, mode), expected)
    np.testing.assert_allclose(
        shift_by_offsets(values, offsets, 1), [np.nan, 1e12, 1e12 + 0.125, np.inf, np.nan, 4.0, np.nan], equal_nan=True
    )


@pytest.mark.parametrize("mode,operation", [(0, "mean"), (1, "std"), (2, "sum"), (3, "min"), (4, "max")])
def test_rolling_is_exact_at_stock_boundaries_and_prefix_causal(mode: int, operation: str) -> None:
    values = np.random.default_rng(73).normal(20, 3, 130)
    values[::13] = np.nan
    offsets = np.array([0, 50, 130])
    expected = np.concatenate(
        [
            getattr(pd.Series(values[left:right]).rolling(20, min_periods=5), operation)().to_numpy()
            for left, right in zip(offsets[:-1], offsets[1:])
        ]
    )
    actual = rolling_by_offsets(values, offsets, 20, 5, mode)
    np.testing.assert_array_equal(actual, expected)
    np.testing.assert_array_equal(actual[:40], rolling_by_offsets(values[:40], np.array([0, 40]), 20, 5, mode))
    assert rolling_by_offsets(np.array([]), np.array([0]), 20, 5, mode).size == 0


def test_topology_rejects_cycles_and_is_independent_of_mapping_insertion() -> None:
    left = {"c": ("b",), "b": ("a",), "a": ()}
    assert topological_order(left) == topological_order(dict(reversed(list(left.items()))))
    assert tuple(topological_order(left)) == ("a", "b", "c")
    with pytest.raises(ValueError, match="cycle"):
        topological_order({"a": ("b",), "b": ("a",)})
