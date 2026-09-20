"""TopN row-local conversion: preserve ordering and bound conversion inputs."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from backtest.panel_native import selection_helpers as selection


def _expected_order(rows, columns, sort_spec):
    # Independent full-sort oracle; retain the existing float64 key semantics.
    def key(row):
        parts = []
        for name, ascending in sort_spec:
            value = float(np.float64(columns[name][row]))
            parts.append((0, value if ascending else -value) if np.isfinite(value) else (1, 0.0))
        return tuple(parts)

    return np.asarray(sorted(rows.tolist(), key=key), dtype=np.int64)


@pytest.mark.parametrize("dtype", [np.float16, np.float32, np.float64, np.int16, np.int32, np.int64, np.uint64])
@pytest.mark.parametrize("ascending", [False, True])
@pytest.mark.parametrize("candidate_n", [1, 3, 20, 100])
def test_date_selection_matches_independent_full_sort(dtype, ascending, candidate_n):
    rng = np.random.default_rng(20260920)
    primary = rng.integers(0, 7, 146).astype(dtype)[::2]
    secondary = rng.integers(0, 5, 146).astype(dtype)[::2]
    columns = {"primary": primary, "secondary": secondary}
    originals = {name: values.copy() for name, values in columns.items()}
    for values in columns.values():
        values.setflags(write=False)
    rows = np.arange(len(primary), dtype=np.int64)
    row_mask = (rows % 3) != 1
    sort_spec = [("primary", ascending), ("secondary", not ascending)]
    panel = SimpleNamespace(index=SimpleNamespace(date_rows=lambda _date_id: rows))
    view = SimpleNamespace(column=columns.__getitem__)
    expected = _expected_order(rows[row_mask], columns, sort_spec)

    date_id, candidates, selected, diagnostics = selection.select_date_rows(
        panel, view, row_mask, sort_spec, candidate_n, min(2, candidate_n), 0,
    )

    assert date_id == 0
    np.testing.assert_array_equal(candidates, expected[:candidate_n])
    np.testing.assert_array_equal(selected, expected[:min(2, candidate_n)])
    assert diagnostics[2:] == (len(candidates), len(selected))
    for name, values in columns.items():
        np.testing.assert_array_equal(values, originals[name])
        assert not values.flags.writeable


@pytest.mark.parametrize("ascending", [False, True])
@pytest.mark.parametrize("candidate_n", [1, 4, 20])
def test_nonfinite_keys_and_boundary_ties(ascending, candidate_n):
    columns = {
        "primary": np.array([np.nan, np.inf, -np.inf, 2, 2, 1, -0.0, 0.0], dtype=np.float32),
        "secondary": np.array([0, 2, 1, 5, 5, 3, 4, 4], dtype=np.float32),
    }
    rows = np.arange(8, dtype=np.int64)
    view = SimpleNamespace(column=columns.__getitem__)
    spec = [("primary", ascending), ("secondary", False)]
    bounded = selection._argpartition_candidate_rows(rows, view=view, sort_spec=spec, candidate_n=candidate_n)
    result = selection._stable_sort_rows(bounded, view=view, sort_spec=spec)
    np.testing.assert_array_equal(result[:candidate_n], _expected_order(rows, columns, spec)[:candidate_n])


@pytest.mark.parametrize("values", [
    np.array([True, False]), np.array([1j, 2j]), np.array(["a", "b"]),
    np.array([1, 2], dtype=object), np.array(["2026-01-01", "2026-01-02"], dtype="datetime64[D]"),
])
def test_invalid_sort_dtypes_remain_rejected(values):
    view = SimpleNamespace(column=lambda _name: values)
    rows = np.array([0, 1], dtype=np.int64)
    with pytest.raises(ValueError, match="must contain"):
        selection._stable_sort_rows(rows, view=view, sort_spec=[("score", False)])
    with pytest.raises(ValueError, match="must contain"):
        selection._argpartition_candidate_rows(rows, view=view, sort_spec=[("score", False)], candidate_n=1)


@pytest.mark.parametrize("phase", ["partition", "stable_sort"])
def test_only_requested_rows_reach_conversion(monkeypatch, phase):
    source = np.arange(20_000, dtype=np.float32)
    rows = np.array([2, 11, 37, 91], dtype=np.int64)
    observed = []
    original = selection._validate_sort_column

    def record(values, *, name):
        observed.append(len(values))
        return original(values, name=name)

    monkeypatch.setattr(selection, "_validate_sort_column", record)
    view = SimpleNamespace(column=lambda _name: source)
    if phase == "partition":
        selection._argpartition_candidate_rows(rows, view=view, sort_spec=[("score", False)], candidate_n=2)
    else:
        selection._stable_sort_rows(rows, view=view, sort_spec=[("score", False)])
    assert observed == [len(rows)]


@pytest.mark.parametrize("dtype", [np.int64, np.uint64])
def test_large_integer_float64_tie_semantics_are_preserved(dtype):
    columns = {"score": np.array([2**53 + 1, 2**53, 2**53 + 2, 2**53 + 3], dtype=dtype)}
    rows = np.arange(4, dtype=np.int64)
    view = SimpleNamespace(column=columns.__getitem__)
    spec = [("score", False)]
    result = selection._stable_sort_rows(rows, view=view, sort_spec=spec)
    np.testing.assert_array_equal(result, _expected_order(rows, columns, spec))


def test_empty_day_does_not_request_columns():
    rows = np.arange(5, dtype=np.int64)
    panel = SimpleNamespace(index=SimpleNamespace(date_rows=lambda _date_id: rows))

    def fail_on_read(_name):
        raise AssertionError("an empty day must not read sort columns")

    result = selection.select_date_rows(
        panel, SimpleNamespace(column=fail_on_read), np.zeros(5, dtype=bool), [("score", False)], 3, 2, 0,
    )
    assert result[0] == 0 and result[3] is None
    assert result[1].shape == (0,) and result[2].shape == (0,)
