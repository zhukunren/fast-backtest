"""Lazy public surface for the V1 panel-native runtime."""
from __future__ import annotations

from importlib import import_module
from typing import Any


_EXPORTS = {
    "ColumnStore": ("backtest.panel_native.panel", "ColumnStore"),
    "FeatureBatch": ("backtest.panel_native.contracts", "FeatureBatch"),
    "PanelIndex": ("backtest.panel_native.panel", "PanelIndex"),
    "PanelView": ("backtest.panel_native.panel", "PanelView"),
    "PricePanel": ("backtest.panel_native.panel", "PricePanel"),
    "QuoteStore": ("backtest.panel_native.panel", "QuoteStore"),
    "SelectionBatch": ("backtest.panel_native.contracts", "SelectionBatch"),
    "SignalBatch": ("backtest.panel_native.contracts", "SignalBatch"),
    "apply_cross_section_transforms": (
        "backtest.panel_native.market",
        "apply_cross_section_transforms",
    ),
    "apply_market_features": ("backtest.panel_native.market", "apply_market_features"),
    "build_basic_stock_summaries": (
        "backtest.panel_native.projection",
        "build_basic_stock_summaries",
    ),
    "build_selection": ("backtest.panel_native.selection", "build_selection"),
    "finalize_raw_signals": (
        "backtest.panel_native.selection",
        "finalize_raw_signals",
    ),
    "precheck_tradable_rows": (
        "backtest.panel_native.selection",
        "precheck_tradable_rows",
    ),
    "project_daily_summary": (
        "backtest.panel_native.projection",
        "project_daily_summary",
    ),
    "project_selection_frame": (
        "backtest.panel_native.projection",
        "project_selection_frame",
    ),
    "project_selection_from_quotes": (
        "backtest.panel_native.projection",
        "project_selection_from_quotes",
    ),
    "resolve_board_keep_mask": (
        "backtest.panel_native.filters",
        "resolve_board_keep_mask",
    ),
    "resolve_index_timing_mask": (
        "backtest.panel_native.filters",
        "resolve_index_timing_mask",
    ),
    "select_topn_rows": ("backtest.panel_native.selection", "select_topn_rows"),
}

__all__ = tuple(sorted(_EXPORTS, key=str.casefold))


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    value = getattr(import_module(module_name), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__), key=str.casefold)
