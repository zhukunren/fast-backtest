"""Contracts and invariant checks for optional whole-panel strategy hooks."""
from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from core.exceptions import StrategyError
from core.invariants import (
    PANEL_SORTED_ATTR,
    assert_price_frame_preserved,
    capture_price_frame_invariants,
)

from .advanced import CrossSectionTransformSpec
from .authoring.requirements import PANEL_EXECUTION_STAGES
from .cross_section import apply_cross_section_transforms


PanelNormalizer = Callable[[pd.DataFrame], pd.DataFrame]


def require_keyed_panel(value: object, *, hook_name: str) -> pd.DataFrame:
    if not isinstance(value, pd.DataFrame):
        raise StrategyError(f"{hook_name}(panel) must return pandas.DataFrame")
    missing = [name for name in ("trade_date", "stock_code") if name not in value.columns]
    if missing:
        raise StrategyError(f"{hook_name}(panel) is missing key columns: {missing}")
    return value


def mark_panel_sorted(panel: pd.DataFrame, *, copy: bool = False) -> pd.DataFrame:
    out = panel.copy() if copy else panel
    out.attrs[PANEL_SORTED_ATTR] = True
    return out


def panel_is_marked_sorted(panel: pd.DataFrame) -> bool:
    return bool(getattr(panel, "attrs", {}).get(PANEL_SORTED_ATTR) is True)


def validate_panel_feature_output(
    source_panel: pd.DataFrame,
    result: object,
) -> pd.DataFrame:
    expected = capture_price_frame_invariants(source_panel, error_cls=StrategyError)
    enriched = require_keyed_panel(result, hook_name="build_panel_features")
    assert_price_frame_preserved(
        expected,
        enriched,
        source="build_panel_features(panel)",
        error_cls=StrategyError,
    )
    return enriched


def validate_panel_signal_output(
    source_panel: pd.DataFrame,
    result: object,
) -> pd.DataFrame:
    expected = capture_price_frame_invariants(source_panel, error_cls=StrategyError)
    signals = require_keyed_panel(result, hook_name="build_panel_signals")
    assert_price_frame_preserved(
        expected,
        signals,
        source="build_panel_signals(panel)",
        allow_price_projection=True,
        error_cls=StrategyError,
    )
    return signals


def apply_panel_features(
    panel: pd.DataFrame,
    *,
    strategy: object | None,
    normalize_panel: PanelNormalizer,
) -> pd.DataFrame:
    hook = getattr(strategy, "build_panel_features", None)
    if not callable(hook):
        return panel
    enriched = validate_panel_feature_output(panel, hook(panel))
    return enriched if panel_is_marked_sorted(enriched) else normalize_panel(enriched)


def apply_cross_section_stage(
    panel: pd.DataFrame,
    *,
    specs: tuple[CrossSectionTransformSpec, ...],
    normalize_panel: PanelNormalizer,
) -> pd.DataFrame:
    if not specs:
        return panel
    transformed = apply_cross_section_transforms(panel, specs)
    return (
        transformed
        if panel_is_marked_sorted(transformed)
        else normalize_panel(transformed)
    )


def apply_panel_signals(
    panel: pd.DataFrame,
    *,
    strategy: object | None,
    normalize_panel: PanelNormalizer,
) -> pd.DataFrame:
    hook = getattr(strategy, "build_panel_signals", None)
    if not callable(hook):
        raise StrategyError("panel signal execution requires callable build_panel_signals")
    signals = validate_panel_signal_output(panel, hook(panel))
    return signals if panel_is_marked_sorted(signals) else normalize_panel(signals)


__all__ = [
    "PANEL_EXECUTION_STAGES",
    "PANEL_SORTED_ATTR",
    "PanelNormalizer",
    "apply_cross_section_stage",
    "apply_panel_features",
    "apply_panel_signals",
    "mark_panel_sorted",
    "panel_is_marked_sorted",
    "require_keyed_panel",
    "validate_panel_feature_output",
    "validate_panel_signal_output",
]
