"""Reviewed author API shared with local execution; only transport differs."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType, SimpleNamespace

import numpy as np

from core.panel_contracts import FeatureBatch, PanelView, SignalBatch
from core.signal_intent import finalize_signals
from strategies.advanced import resolve_declared_parameters
from strategies.base import BaseStrategy
from strategies.frame_compute import compute_feature_batch, compute_signal_batch, frame_from_view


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
    "PanelView",
    "PublicFeatureDeclaration",
    "build_shared_panel_feature_graph",
    "compute_feature_batch",
    "compute_signal_batch",
    "finalize_signals",
    "frame_from_view",
    "received_panel_view",
    "resolve_declared_parameters",
]
