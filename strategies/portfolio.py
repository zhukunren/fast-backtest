"""Strategy-facing target-weight contracts and validation helpers."""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
import math
from types import MappingProxyType
from typing import Any

import pandas as pd

from .advanced import PortfolioConstructionSpec
from .target_weights import ResolvedPortfolioPolicy


def _freeze_context_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_context_value(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(_freeze_context_value(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze_context_value(item) for item in value)
    return deepcopy(value)


@dataclass(frozen=True, slots=True, init=False)
class TargetWeightContext:
    """An isolated decision snapshot; previous_weights is an alias for the last target.

    Account mappings are immutable. Each market_slice access returns a defensive
    copy, so author code cannot mutate a later decision or the shared feature store.
    """

    trade_date: pd.Timestamp
    _market_slice: pd.DataFrame = field(repr=False)
    previous_weights: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType({})
    )
    parameters: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    actual_weights: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))
    last_target_weights: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))
    positions: Mapping[str, int] = field(default_factory=lambda: MappingProxyType({}))
    sellable_quantities: Mapping[str, int] = field(default_factory=lambda: MappingProxyType({}))
    average_costs: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))
    cash: float = 0.0
    equity: float = 0.0
    execution_date: pd.Timestamp | None = None
    policy: ResolvedPortfolioPolicy | None = None
    mark_prices: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))
    execution_feedback: tuple[Mapping[str, Any], ...] = ()

    def __init__(
        self, trade_date: pd.Timestamp, market_slice: pd.DataFrame,
        previous_weights: Mapping[str, float] | None = None,
        parameters: Mapping[str, Any] | None = None, *,
        actual_weights: Mapping[str, float] | None = None,
        last_target_weights: Mapping[str, float] | None = None,
        positions: Mapping[str, int] | None = None,
        sellable_quantities: Mapping[str, int] | None = None,
        average_costs: Mapping[str, float] | None = None,
        cash: float = 0.0, equity: float = 0.0,
        execution_date: pd.Timestamp | None = None,
        policy: ResolvedPortfolioPolicy | None = None,
        mark_prices: Mapping[str, float] | None = None,
        execution_feedback: tuple[Mapping[str, Any], ...] = (),
    ) -> None:
        if not isinstance(market_slice, pd.DataFrame):
            raise ValueError("market_slice must be a DataFrame")
        if not market_slice.columns.is_unique:
            raise ValueError("market_slice must have unique columns")
        decision_date = pd.Timestamp(trade_date)
        if pd.isna(decision_date):
            raise ValueError("trade_date must be a valid decision date")
        if "trade_date" in market_slice:
            dates = pd.to_datetime(market_slice["trade_date"], errors="raise")
            if dates.isna().any() or (dates > decision_date).any():
                raise ValueError("market_slice cannot contain missing dates or future rows")
        if previous_weights is not None and last_target_weights is not None and dict(previous_weights) != dict(last_target_weights):
            raise ValueError("previous_weights must match last_target_weights")
        target = last_target_weights if last_target_weights is not None else previous_weights
        object.__setattr__(self, "trade_date", decision_date)
        object.__setattr__(self, "_market_slice", self._copy_frame(market_slice))
        for name, value in (
            ("previous_weights", target), ("parameters", parameters),
            ("actual_weights", actual_weights), ("last_target_weights", target),
            ("positions", positions), ("sellable_quantities", sellable_quantities),
            ("average_costs", average_costs), ("mark_prices", mark_prices),
        ):
            if value is not None and not isinstance(value, Mapping):
                raise ValueError(f"{name} must be a mapping")
            object.__setattr__(self, name, _freeze_context_value({} if value is None else value))
        object.__setattr__(self, "cash", cash)
        object.__setattr__(self, "equity", equity)
        object.__setattr__(self, "execution_date", None if execution_date is None else pd.Timestamp(execution_date))
        object.__setattr__(self, "policy", policy)
        object.__setattr__(self, "execution_feedback", _freeze_context_value(execution_feedback))

    @staticmethod
    def _copy_frame(frame: pd.DataFrame) -> pd.DataFrame:
        copied = frame.copy(deep=True)
        for name in copied.select_dtypes(include=["object"]).columns:
            copied[name] = copied[name].map(deepcopy)
        return copied

    @property
    def market_slice(self) -> pd.DataFrame:
        return self._copy_frame(self._market_slice)

    @property
    def decision_date(self) -> pd.Timestamp:
        return self.trade_date

    @property
    def as_of(self) -> pd.Timestamp:
        return self.trade_date


@dataclass(frozen=True, slots=True)
class TargetWeightPlan:
    weights: Mapping[str, float]
    construction: PortfolioConstructionSpec

    def to_dict(self) -> dict[str, Any]:
        return {
            "weights": dict(self.weights),
            "portfolio_construction": self.construction.to_dict(),
        }


def _parse_target_weight_mapping(weights: Mapping[str, object]) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for raw_symbol, raw_weight in sorted(weights.items(), key=lambda item: str(item[0]).casefold()):
        symbol = str(raw_symbol or "").strip().upper()
        if not symbol:
            raise ValueError("target weight contains an empty symbol")
        if isinstance(raw_weight, bool):
            raise ValueError(f"target weight for {symbol} must be numeric, not bool")
        weight = float(raw_weight)
        if not math.isfinite(weight) or weight < 0:
            raise ValueError(f"target weight for {symbol} must be finite and non-negative")
        if symbol in parsed:
            raise ValueError(f"duplicate target-weight symbol: {symbol}")
        parsed[symbol] = weight
    return parsed


def _parse_previous_weight_mapping(
    previous_weights: Mapping[str, object],
) -> dict[str, float]:
    previous: dict[str, float] = {}
    for raw_symbol, raw_weight in sorted(
        previous_weights.items(),
        key=lambda item: str(item[0]).casefold(),
    ):
        symbol = str(raw_symbol or "").strip().upper()
        if not symbol or symbol in previous:
            raise ValueError("previous_weights contains an empty or duplicate symbol")
        if isinstance(raw_weight, bool):
            raise ValueError(f"previous target weight for {symbol} must be numeric, not bool")
        weight = float(raw_weight)
        if not math.isfinite(weight) or weight < 0:
            raise ValueError(
                f"previous target weight for {symbol} must be finite and non-negative"
            )
        previous[symbol] = weight
    return previous


def _validate_turnover(
    parsed: Mapping[str, float],
    previous_weights: Mapping[str, object] | None,
    *,
    max_turnover: float,
) -> None:
    if previous_weights is None:
        raise ValueError("previous_weights is required when max_turnover is configured")
    if not isinstance(previous_weights, Mapping):
        raise ValueError("previous_weights must be a mapping")
    previous = _parse_previous_weight_mapping(previous_weights)
    previous_total = sum(previous.values())
    if previous_total > 1.0 + 1e-12:
        raise ValueError("previous target weights must not exceed total exposure 1")
    symbols = set(parsed) | set(previous)
    asset_turnover = sum(
        abs(parsed.get(symbol, 0.0) - previous.get(symbol, 0.0))
        for symbol in symbols
    )
    cash_turnover = abs((1.0 - sum(parsed.values())) - (1.0 - previous_total))
    turnover = 0.5 * (asset_turnover + cash_turnover)
    if turnover > max_turnover + 1e-12:
        raise ValueError(
            f"target-weight turnover {turnover:.12g} exceeds max_turnover={max_turnover}"
        )


def validate_target_weights(
    weights: Mapping[str, object],
    *,
    construction: PortfolioConstructionSpec | Mapping[str, object] | None = None,
    previous_weights: Mapping[str, object] | None = None,
) -> TargetWeightPlan:
    if not isinstance(weights, Mapping) or not weights:
        raise ValueError("target weights must be a non-empty mapping")
    spec = (
        construction
        if isinstance(construction, PortfolioConstructionSpec)
        else PortfolioConstructionSpec.from_value(construction)
    )
    parsed = _parse_target_weight_mapping(weights)
    total = sum(parsed.values())
    investable = 1.0 - spec.cash_buffer
    if total <= 0:
        raise ValueError("target weights must contain positive total exposure")
    if spec.normalize_weights:
        parsed = {symbol: weight / total * investable for symbol, weight in parsed.items()}
    elif total > investable + 1e-12:
        raise ValueError(
            f"target weights sum to {total:.12g}, above investable exposure {investable:.12g}"
        )
    if spec.max_single_weight is not None:
        excessive = {
            symbol: weight
            for symbol, weight in parsed.items()
            if weight > spec.max_single_weight + 1e-12
        }
        if excessive:
            raise ValueError(
                "normalized target weights exceed "
                f"max_single_weight={spec.max_single_weight}: {excessive}"
            )
    if spec.max_turnover is not None:
        _validate_turnover(
            parsed,
            previous_weights,
            max_turnover=spec.max_turnover,
        )
    return TargetWeightPlan(
        weights=MappingProxyType(parsed),
        construction=spec,
    )


__all__ = [
    "TargetWeightContext",
    "TargetWeightPlan",
    "validate_target_weights",
]
