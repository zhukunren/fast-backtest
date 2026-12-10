"""Reviewed author API shared with local execution; only transport differs."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType, SimpleNamespace

import numpy as np

from core.contracts.signal_intent import finalize_signals
from core.frames.invariants import PANEL_SORTED_ATTR
from core.numerics.array_ops import group_offsets, rolling_by_offsets, rolling_parameters, safe_divide, shift_by_offsets
from core.panel.contracts import FeatureBatch, PanelView, SignalBatch
from strategies.advanced import resolve_declared_parameters
from strategies.base import BaseStrategy
from strategies.frame_compute import compute_feature_batch, compute_signal_batch, frame_from_view


def stock_shift(values: object, stock_ids: np.ndarray, periods: int = 1) -> np.ndarray:
    return shift_by_offsets(np.asarray(values, dtype=np.float64), group_offsets(stock_ids), int(periods))


def stock_rolling(
    values: object,
    stock_ids: np.ndarray,
    window: int,
    *,
    min_periods: int | None = None,
    mode: str = "mean",
    ddof: int = 1,
) -> np.ndarray:
    window, minimum, mode_code = rolling_parameters(window, min_periods, mode, ddof)
    return rolling_by_offsets(
        np.asarray(values, dtype=np.float64), group_offsets(stock_ids), window, minimum, mode_code, ddof=ddof
    )


def stock_pct_change(values: object, stock_ids: np.ndarray, periods: int = 1) -> np.ndarray:
    current = np.asarray(values, dtype=np.float64)
    return safe_divide(current, stock_shift(current, stock_ids, periods)) - 1.0


def received_panel_view(columns, stock_ids, date_ids, universe_eligible=None):
    """Bind received arrays to the canonical view without host storage objects."""
    columns = MappingProxyType(dict(columns))
    panel = SimpleNamespace(
        columns=columns,
        row_count=len(stock_ids),
        index=SimpleNamespace(stock_id_by_row=stock_ids, date_id_by_row=date_ids),
        universe_eligible=universe_eligible,
    )
    store = SimpleNamespace(names=(), column=columns.__getitem__)
    return PanelView(panel, store, np.arange(panel.row_count, dtype=np.int64))


@dataclass(frozen=True)
class PublicFeatureDeclaration:
    graph_id: str
    input_names: tuple
    output_names: tuple
    output_dtypes: dict


def build_shared_panel_feature_graph(strategy_type, *, graph_id, input_names, output_names, output_dtypes=None):
    return PublicFeatureDeclaration(graph_id, tuple(input_names), tuple(output_names), dict(output_dtypes or {}))


__all__ = [
    "BaseStrategy",
    "FeatureBatch",
    "SignalBatch",
    "PANEL_SORTED_ATTR",
    "PanelView",
    "PublicFeatureDeclaration",
    "build_shared_panel_feature_graph",
    "compute_feature_batch",
    "compute_signal_batch",
    "finalize_signals",
    "frame_from_view",
    "received_panel_view",
    "resolve_declared_parameters",
    "safe_divide",
    "stock_pct_change",
    "stock_rolling",
    "stock_shift",
]
