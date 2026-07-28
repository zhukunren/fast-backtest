"""Stable typing contracts for strategy authors and runtime consumers."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import pandas as pd

if TYPE_CHECKING:
    from .portfolio import TargetWeightContext


TradeFunction = Callable[[pd.DataFrame], pd.DataFrame]
MarketFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelFeatureFunction = Callable[[pd.DataFrame], pd.DataFrame]
PanelSignalFunction = Callable[[pd.DataFrame], pd.DataFrame]
TimingSignalFunction = Callable[[pd.DataFrame], pd.Series]
IndexTimingFunction = Callable[[str], pd.DataFrame]
BoardTimingFunction = Callable[[str], pd.DataFrame]
ResetFunction = Callable[[], None]
TargetWeightFunction = Callable[["TargetWeightContext"], Mapping[str, float]]


@runtime_checkable
class StrategyLike(Protocol):
    """Minimum strategy contract required by the V1 runtime."""

    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class MarketFeatureStrategyLike(StrategyLike, Protocol):
    def build_market_features(self, df: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class PanelFeatureStrategyLike(StrategyLike, Protocol):
    def build_panel_features(self, panel: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class PanelSignalStrategyLike(StrategyLike, Protocol):
    def build_panel_signals(self, panel: pd.DataFrame) -> pd.DataFrame:
        ...


@runtime_checkable
class IndexTimingStrategyLike(StrategyLike, Protocol):
    def build_time_ok(self, stock_code: str) -> pd.DataFrame:
        ...


@runtime_checkable
class BoardTimingStrategyLike(StrategyLike, Protocol):
    def build_board_time_ok(self, board_code: str) -> pd.DataFrame:
        ...


@runtime_checkable
class ResettableStrategyLike(Protocol):
    def reset_runtime_state(self) -> None:
        ...


@runtime_checkable
class TargetWeightStrategyLike(StrategyLike, Protocol):
    """Optional target-weight decision hook for compatible portfolio engines."""

    def build_target_weights(self, context: TargetWeightContext) -> Mapping[str, float]:
        ...


__all__ = [
    "BoardTimingFunction",
    "BoardTimingStrategyLike",
    "IndexTimingFunction",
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
    "TargetWeightFunction",
    "TargetWeightStrategyLike",
    "TimingSignalFunction",
    "TradeFunction",
]
