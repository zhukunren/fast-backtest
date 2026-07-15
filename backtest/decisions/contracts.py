"""Decision and market-data contracts for V1 portfolio engines."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, TypeAlias

import pandas as pd

from backtest.pipeline_result import TradeSegmentsBuildResult

DECISION_SCHEMA_VERSION = 2


@dataclass(frozen=True, slots=True)
class DecisionIdentity:
    source: str
    source_hash: str | None = None
    schema_version: int = DECISION_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class MarketDataView:
    trade_days: pd.DatetimeIndex
    price_frames: Mapping[str, pd.DataFrame]

    @classmethod
    def from_frames(
        cls,
        *,
        trade_days: pd.DatetimeIndex,
        price_frames: Mapping[str, pd.DataFrame] | None,
    ) -> MarketDataView:
        ordered = {
            str(code): frame
            for code, frame in sorted((price_frames or {}).items(), key=lambda item: str(item[0]).casefold())
        }
        return cls(
            trade_days=pd.DatetimeIndex(trade_days),
            price_frames=MappingProxyType(ordered),
        )


@dataclass(frozen=True, slots=True)
class SignalDecisionArtifacts:
    backtest_summary_df: pd.DataFrame | None = None
    input_report_df: pd.DataFrame | None = None
    selected_df: pd.DataFrame | None = None
    candidate_df: pd.DataFrame | None = None
    daily_summary_df: pd.DataFrame | None = None
    topn_segments: TradeSegmentsBuildResult | None = None


@dataclass(frozen=True, slots=True)
class TargetWeightDecisionArtifacts:
    target_weights: Mapping[str, float]
    weight_schedule: Mapping[pd.Timestamp, Mapping[str, float]] | None = None


@dataclass(frozen=True, slots=True)
class SignalDecision:
    identity: DecisionIdentity
    selected_df: pd.DataFrame
    candidate_df: pd.DataFrame | None
    market_data: MarketDataView
    artifacts: SignalDecisionArtifacts
    stock_results: tuple[object, ...] = ()


@dataclass(frozen=True, slots=True)
class TargetWeightDecision:
    identity: DecisionIdentity
    target_weights: Mapping[str, float]
    symbol_type: str
    rebalance_frequency: str
    rebalance_dates: tuple[str, ...]
    buy_price_col: str
    sell_price_col: str
    mark_price_col: str
    normalize_weights: bool
    market_data: MarketDataView
    artifacts: TargetWeightDecisionArtifacts


Decision: TypeAlias = SignalDecision | TargetWeightDecision


__all__ = [
    "DECISION_SCHEMA_VERSION",
    "Decision",
    "DecisionIdentity",
    "MarketDataView",
    "SignalDecision",
    "SignalDecisionArtifacts",
    "TargetWeightDecision",
    "TargetWeightDecisionArtifacts",
]
