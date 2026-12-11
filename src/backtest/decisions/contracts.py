"""Decision and market-data contracts for V1 portfolio engines."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Mapping, TypeAlias

import pandas as pd

from backtest.panel_native import ColumnStore, PricePanel, QuoteStore, SelectionBatch
from backtest.pipeline_result import TradeSegmentsBuildResult

if TYPE_CHECKING:
    from strategies.portfolio import TargetWeightPlan
    from strategies.protocol import StrategyPlan
    from strategies.target_weights import ResolvedPortfolioPolicy

DECISION_SCHEMA_VERSION = 4


@dataclass(frozen=True, slots=True)
class DecisionIdentity:
    source: str
    source_hash: str | None = None
    schema_version: int = DECISION_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class SignalDecisionArtifacts:
    backtest_summary_df: pd.DataFrame | None = None
    input_report_df: pd.DataFrame | None = None
    selected_df: pd.DataFrame | None = None
    candidate_df: pd.DataFrame | None = None
    daily_summary_df: pd.DataFrame | None = None
    topn_segments: TradeSegmentsBuildResult | None = None
    panel_debug_df: pd.DataFrame | None = None
    latest_signals: Mapping[str, object] | None = None


@dataclass(frozen=True, slots=True)
class TargetWeightDecisionArtifacts:
    target_weights: Mapping[str, float]
    weight_schedule: Mapping[pd.Timestamp, Mapping[str, float]] | None = None


@dataclass(frozen=True, slots=True)
class TargetWeightProgramArtifacts:
    targets_df: pd.DataFrame
    portfolio_policy: Mapping[str, object]
    plan_hash: str
    panel_debug_df: pd.DataFrame | None = None


@dataclass(frozen=True, slots=True)
class DecisionBatch:
    """Typed signal decision consumed by a portfolio engine."""

    identity: DecisionIdentity
    selection: SelectionBatch
    quote_store: QuoteStore
    trade_days: pd.DatetimeIndex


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
    quote_store: QuoteStore
    artifacts: TargetWeightDecisionArtifacts
    target_weight_plan: TargetWeightPlan | None = None
    # This is the official calendar execution axis, not QuoteStore.trade_days.
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | tuple[pd.Timestamp, ...] | None = None


@dataclass(frozen=True, slots=True)
class TargetWeightProgramDecision:
    """Causal features plus a program evaluated against each actual account snapshot."""

    identity: DecisionIdentity
    plan: StrategyPlan
    price_panel: PricePanel
    column_store: ColumnStore
    quote_store: QuoteStore
    trade_days: pd.DatetimeIndex
    policy: ResolvedPortfolioPolicy
    parameters: Mapping[str, object]


Decision: TypeAlias = DecisionBatch | TargetWeightDecision | TargetWeightProgramDecision


__all__ = [
    "DECISION_SCHEMA_VERSION",
    "Decision",
    "DecisionIdentity",
    "DecisionBatch",
    "SignalDecisionArtifacts",
    "TargetWeightDecision",
    "TargetWeightDecisionArtifacts",
    "TargetWeightProgramArtifacts",
    "TargetWeightProgramDecision",
]
