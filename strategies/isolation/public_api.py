"""Reviewed computational author types shipped without the private engine.

These objects are local to the untrusted worker. The host validates all returned
data again and owns market stages, selection, execution and performance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType

import numpy as np
import pandas as pd


class BaseStrategy:
    STRATEGY_META = {}
    STRATEGY_SEMANTICS = {}
    STRATEGY_DESCRIPTION = {}
    STRATEGY_LIMITS = {}

    def reset_runtime_state(self):
        pass


@dataclass(frozen=True)
class FeatureBatch:
    columns: dict


@dataclass(frozen=True)
class SignalBatch:
    buy_raw: np.ndarray
    sell_raw: np.ndarray
    columns: dict = field(default_factory=dict)


class PanelView:
    def __init__(self, columns, stock_ids, date_ids, universe_eligible=None):
        self._columns = MappingProxyType(columns)
        self.stock_id_by_row = stock_ids
        self.date_id_by_row = date_ids
        self.row_count = len(stock_ids)
        self.column_names = tuple(columns)
        self.universe_eligible = universe_eligible

    def column(self, name):
        return self._columns[name]

    def series(self, name):
        return pd.Series(self.column(name), copy=False, name=name)

    def stock_slice(self, stock_id):
        rows = np.flatnonzero(self.stock_id_by_row == stock_id)
        if not len(rows) or not np.array_equal(rows, np.arange(rows[0], rows[-1] + 1)):
            raise IndexError("stock rows are missing or non-contiguous")
        return slice(int(rows[0]), int(rows[-1]) + 1)

    def date_rows(self, date_id):
        rows = np.flatnonzero(self.date_id_by_row == date_id)
        if not len(rows):
            raise IndexError("date rows are missing")
        rows.setflags(write=False)
        return rows


@dataclass(frozen=True)
class PublicFeatureDeclaration:
    graph_id: str
    input_names: tuple
    output_names: tuple
    output_dtypes: dict


def build_shared_panel_feature_graph(strategy_type, *, graph_id, input_names, output_names, output_dtypes=None):
    return PublicFeatureDeclaration(graph_id, tuple(input_names), tuple(output_names), dict(output_dtypes or {}))


def _frame(panel, columns=None):
    names = panel.column_names if columns is None else tuple(columns)
    return pd.DataFrame({name: panel.column(name) for name in names}).copy(deep=True)


def _derived(source, result):
    if not isinstance(result, pd.DataFrame) or not result.columns.is_unique or len(result) != len(source):
        raise ValueError("formula must return an aligned DataFrame")
    for name in source.columns:
        if name in result and not source[name].reset_index(drop=True).equals(result[name].reset_index(drop=True)):
            raise ValueError("formula changed an input column")
    for name in ("stock_code", "trade_date"):
        if name in source and name not in result:
            raise ValueError("formula removed a panel key")
    return {str(name): result[name].to_numpy(copy=True) for name in result if name not in source}


def compute_feature_batch(panel, builder, *, strategy_meta, input_columns=None):
    source = _frame(panel, input_columns)
    return FeatureBatch(_derived(source, builder(source.copy(deep=True))))


def compute_signal_batch(panel, builder, *, input_columns=None):
    source = _frame(panel, input_columns)
    result = builder(source.copy(deep=True))
    if not isinstance(result, tuple) or len(result) != 3:
        raise ValueError("signal formula must return buy, sell and aligned frame")
    buy, sell, frame = result
    for condition in (buy, sell):
        if isinstance(condition, pd.Series) and not condition.index.equals(frame.index):
            raise ValueError("signal condition index is not aligned")
        array = np.asarray(condition)
        if array.dtype != np.dtype(bool) or array.ndim != 1 or len(array) != len(source):
            raise ValueError("signal conditions must be aligned boolean arrays")
    return SignalBatch(np.array(buy, copy=True), np.array(sell, copy=True), _derived(source, frame))


def finalize_signals(frame, buy_cond, sell_cond):
    """Public raw-intent projection; execution remains in the trusted engine."""
    for condition in (buy_cond, sell_cond):
        if isinstance(condition, pd.Series) and not condition.index.equals(frame.index):
            raise ValueError("signal index is not aligned")
        values = np.asarray(condition)
        if values.ndim != 1 or len(values) != len(frame) or values.dtype != np.dtype(bool):
            raise ValueError("signals must be aligned boolean arrays")
    frame["buy_signal_raw"] = frame["buy_signal"] = np.asarray(buy_cond)
    frame["sell_signal_raw"] = frame["sell_signal"] = np.asarray(sell_cond)
    direction = np.full(len(frame), "", dtype=object)
    direction[buy_cond] = "buy"
    direction[sell_cond] = "sell"
    frame["direction"] = direction
    return frame


def resolve_declared_parameters(meta):
    specs = meta.get("strategy_parameter_specs", {})
    overrides = meta.get("runtime_parameters", {})
    values = {}
    if set(overrides) - set(specs):
        raise ValueError("unknown parameter override")
    for name, spec in specs.items():
        value = overrides.get(name, spec.get("default"))
        if spec.get("type") == "choice":
            choices = spec.get("choices")
            if not isinstance(choices, (list, tuple)) or not choices or value not in choices:
                raise ValueError("parameter is not a declared choice")
            values[name] = value
            continue
        expected = {"int": int, "float": (int, float), "str": str, "bool": bool}.get(spec.get("type"))
        if expected is None or type(value) not in (expected if isinstance(expected, tuple) else (expected,)):
            raise ValueError("invalid parameter type")
        if "min" in spec and value < spec["min"] or "max" in spec and value > spec["max"]:
            raise ValueError("parameter outside declared bounds")
        if "choices" in spec and value not in spec["choices"]:
            raise ValueError("parameter is not a declared choice")
        values[name] = value
    return MappingProxyType(values)
