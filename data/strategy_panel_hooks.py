"""Contract adapters for optional strategy-wide panel hooks."""
from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from core.exceptions import StrategyError
from core.invariants import assert_price_frame_preserved, capture_price_frame_invariants


PANEL_SORTED_ATTR = "_sorted_stock_code_trade_date"
PanelNormalizer = Callable[[pd.DataFrame], pd.DataFrame]


def _require_keyed_frame(value: object, *, hook_name: str) -> pd.DataFrame:
    if not isinstance(value, pd.DataFrame):
        raise StrategyError(f"{hook_name}(panel) 必须返回 pandas.DataFrame")
    if "trade_date" not in value.columns or "stock_code" not in value.columns:
        raise StrategyError(f"{hook_name}(panel) 返回值缺少 trade_date/stock_code 列")
    return value


def apply_panel_features_if_available(
    panel: pd.DataFrame,
    *,
    strategy,
    normalize_panel: PanelNormalizer,
) -> pd.DataFrame:
    if strategy is None:
        return panel
    hook = getattr(strategy, "build_panel_features", None)
    if not callable(hook):
        return panel

    expected = capture_price_frame_invariants(panel, error_cls=StrategyError)
    enriched = _require_keyed_frame(hook(panel), hook_name="build_panel_features")
    assert_price_frame_preserved(
        expected,
        enriched,
        source="build_panel_features(panel)",
        error_cls=StrategyError,
    )
    return enriched if enriched.attrs.get(PANEL_SORTED_ATTR) is True else normalize_panel(enriched)


def apply_panel_signals_if_available(
    panel: pd.DataFrame,
    *,
    strategy,
    normalize_panel: PanelNormalizer,
) -> pd.DataFrame | None:
    if strategy is None:
        return None
    hook = getattr(strategy, "build_panel_signals", None)
    if not callable(hook):
        return None

    expected = capture_price_frame_invariants(panel, error_cls=StrategyError)
    signals = _require_keyed_frame(hook(panel), hook_name="build_panel_signals")
    assert_price_frame_preserved(
        expected,
        signals,
        source="build_panel_signals(panel)",
        allow_price_projection=True,
        error_cls=StrategyError,
    )
    return signals if signals.attrs.get(PANEL_SORTED_ATTR) is True else normalize_panel(signals)


__all__ = [
    "PANEL_SORTED_ATTR",
    "apply_panel_features_if_available",
    "apply_panel_signals_if_available",
]
