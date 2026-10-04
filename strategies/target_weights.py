"""Absolute target-weight contracts; no account mutation or implicit normalization."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from numbers import Integral, Real
from types import MappingProxyType

from .advanced import PortfolioConstructionSpec


def construction_for_strategy(strategy: object) -> PortfolioConstructionSpec:
    meta = getattr(strategy, "STRATEGY_META", {})
    return PortfolioConstructionSpec.from_value(meta.get("portfolio_construction"))


def finite_weight(value: object, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a real number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{name} must be finite and non-negative")
    return number


@dataclass(frozen=True, slots=True)
class ResolvedPortfolioPolicy:
    max_gross_exposure: float
    cash_buffer: float
    max_single_weight: float
    max_positions: int = 0
    max_turnover: float | None = None

    def __post_init__(self) -> None:
        for name in ("max_gross_exposure", "cash_buffer", "max_single_weight", "max_turnover"):
            value = getattr(self, name)
            if value is None and name == "max_turnover":
                continue
            number = finite_weight(value, name=name)
            if number > 1:
                raise ValueError(f"{name} must not exceed one")
            object.__setattr__(self, name, number)
        if self.max_gross_exposure > 1 - self.cash_buffer + 1e-12:
            raise ValueError("max_gross_exposure conflicts with cash_buffer")
        if (
            isinstance(self.max_positions, bool)
            or not isinstance(self.max_positions, Integral)
            or self.max_positions < 0
        ):
            raise ValueError("max_positions must be a non-negative integer")
        object.__setattr__(self, "max_positions", int(self.max_positions))

    def to_dict(self) -> dict[str, float | int | None]:
        return {
            "max_gross_exposure": self.max_gross_exposure,
            "cash_buffer": self.cash_buffer,
            "max_single_weight": self.max_single_weight,
            "max_positions": int(self.max_positions),
            "max_turnover": self.max_turnover,
        }

    @classmethod
    def resolve(cls, portfolio: object, construction: PortfolioConstructionSpec) -> ResolvedPortfolioPolicy:
        if construction.mode != "target_weight":
            raise ValueError("absolute portfolio policy requires mode=target_weight")

        def fraction(name: str, default: float) -> float:
            value = finite_weight(getattr(portfolio, name, default), name=name)
            if value > 1:
                raise ValueError(f"{name} must not exceed one")
            return value

        cash = max(fraction("cash_buffer_pct", 0.0), construction.cash_buffer)
        gross = min(fraction("max_gross_exposure", 1.0), 1.0 - cash, construction.target_exposure)
        single = min(
            fraction("max_single_position_pct", 1.0),
            construction.max_single_weight if construction.max_single_weight is not None else 1.0,
        )
        count = getattr(portfolio, "max_positions", 0)
        if isinstance(count, bool) or not isinstance(count, Integral) or count < 0:
            raise ValueError("max_positions must be a non-negative integer")
        counts = [item for item in (count, construction.max_positions) if item > 0]
        return cls(gross, cash, single, min(counts) if counts else 0, construction.max_turnover)


def target_turnover(weights: Mapping[str, float], actual: Mapping[str, float]) -> float:
    codes = sorted(set(weights) | set(actual), key=str.casefold)
    assets = math.fsum(abs(weights.get(code, 0.0) - actual.get(code, 0.0)) for code in codes)
    cash = abs(math.fsum(weights.get(code, 0.0) for code in codes) - math.fsum(actual.get(code, 0.0) for code in codes))
    return 0.5 * (assets + cash)


def validate_absolute_weights(
    weights: object,
    *,
    policy: ResolvedPortfolioPolicy,
    actual_weights: Mapping[str, float],
    known_codes: frozenset[str],
) -> Mapping[str, float]:
    if not isinstance(weights, Mapping):
        raise ValueError("target weights must be a mapping; None alone means no new target")
    for code, value in actual_weights.items():
        if not isinstance(code, str) or not code or code != code.strip().upper():
            raise ValueError("actual_weights requires normalized symbols")
        if finite_weight(value, name=f"actual_weights[{code}]") > 1 + 1e-12:
            raise ValueError("actual_weights exceed account equity")
    if math.fsum(actual_weights.values()) > 1 + 1e-12:
        raise ValueError("actual_weights exceed account equity")
    parsed: dict[str, float] = {}
    for raw_code, raw_weight in sorted(weights.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(raw_code, str) or not raw_code.strip():
            raise ValueError("target weight symbol must be a non-empty string")
        code = raw_code.strip().upper()
        if code in parsed:
            raise ValueError(f"duplicate normalized target symbol: {code}")
        if code not in known_codes:
            raise ValueError(f"unknown target symbol: {code}")
        value = finite_weight(raw_weight, name=f"weight[{code}]")
        if value > policy.max_single_weight + 1e-12:
            raise ValueError(f"target weight exceeds max_single_weight: {code}")
        parsed[code] = value
    if math.fsum(parsed.values()) > policy.max_gross_exposure + 1e-12:
        raise ValueError("target weights exceed effective total exposure / cash buffer")
    positive = {code: value for code, value in parsed.items() if value > 0}
    if policy.max_positions and len(positive) > policy.max_positions:
        raise ValueError("target weights exceed max_positions")
    turnover = target_turnover(positive, actual_weights)
    if policy.max_turnover is not None and turnover > policy.max_turnover + 1e-12:
        raise ValueError("target weights exceed max_turnover")
    return MappingProxyType(positive)
