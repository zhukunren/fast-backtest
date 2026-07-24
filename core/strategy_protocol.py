"""
Typing contracts for strategy runtime objects.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

import pandas as pd

TradeFunction = Callable[[pd.DataFrame], pd.DataFrame]
MarketFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]
TimingFunction = Callable[..., Any]
ResetFunction = Callable[[], None]


@runtime_checkable
class StrategyLike(Protocol):
    """Minimum strategy contract required by the V1 runtime."""

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class MarketFeatureStrategyLike(StrategyLike, Protocol):
    """Strategy capability for full-market cross-sectional ranking features."""

    def build_market_features(self, df: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class PanelFeatureStrategyLike(StrategyLike, Protocol):
    """Strategy capability for pre-split panel-wide feature construction."""

    def build_panel_features(self, panel: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class PanelSignalStrategyLike(StrategyLike, Protocol):
    """Strategy capability for panel-wide raw signal construction."""

    def build_panel_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class IndexTimingStrategyLike(StrategyLike, Protocol):
    """Strategy capability for index-timing filters."""

    def build_time_ok(self, *args: Any, **kwargs: Any) -> Any:
        ...


@runtime_checkable
class BoardTimingStrategyLike(StrategyLike, Protocol):
    """Strategy capability for board-timing filters."""

    def build_board_time_ok(self, *args: Any, **kwargs: Any) -> Any:
        ...


@runtime_checkable
class ResettableStrategyLike(Protocol):
    """Strategy capability for clearing strategy-local runtime state."""

    def reset_runtime_state(self) -> None:
        ...


__all__ = [
    "BoardTimingStrategyLike",
    "IndexTimingStrategyLike",
    "MarketFeatureFunction",
    "MarketFeatureStrategyLike",
    "PanelFeatureFunction",
    "PanelFeatureStrategyLike",
    "PanelSignalFunction",
    "PanelSignalStrategyLike",
    "ResetFunction",
    "ResettableStrategyLike",
    "StrategyLike",
    "TimingFunction",
    "TradeFunction",
]
