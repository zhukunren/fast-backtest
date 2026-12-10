"""Common metric definitions and directional objective gaps."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from backtest.metrics.authoring_curve import ObjectiveError, _finite, summarize_metrics, turnover_from_execution

METRIC_NAMES = frozenset(
    {
        "cum_return",
        "annualized_return",
        "sharpe",
        "sortino",
        "calmar",
        "max_drawdown",
        "turnover",
        "win_rate",
        "trade_count",
    }
)


@dataclass(frozen=True, slots=True)
class ObjectiveSpec:
    objective_id: str
    category: str
    metric: str
    operator: str
    target: float
    gap_scale: float
    difficulty: float
    primary: bool = False

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ObjectiveSpec":
        if not isinstance(value, Mapping):
            raise ObjectiveError("objective must be an object")
        objective_id = str(value.get("id") or "").strip()
        category = str(value.get("category") or "").strip()
        metric = str(value.get("metric") or "").strip()
        operator = str(value.get("operator") or "").strip()
        if not objective_id or not category or not metric:
            raise ObjectiveError("objective id/category/metric are required")
        if metric not in METRIC_NAMES:
            raise ObjectiveError(f"unsupported objective metric: {metric}")
        if operator not in {">=", ">", "<=", "<", "="}:
            raise ObjectiveError(f"unsupported objective operator: {operator}")
        target = _finite(value.get("target"))
        gap_scale = _finite(value.get("gap_scale"))
        difficulty = _finite(value.get("difficulty"))
        if target is None or gap_scale is None or difficulty is None or gap_scale <= 0.0 or difficulty < 0.0:
            raise ObjectiveError("objective target/gap_scale/difficulty are invalid")
        return cls(
            objective_id=objective_id,
            category=category,
            metric=metric,
            operator=operator,
            target=target,
            gap_scale=gap_scale,
            difficulty=difficulty,
            primary=bool(value.get("primary", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.objective_id,
            "category": self.category,
            "metric": self.metric,
            "operator": self.operator,
            "target": self.target,
            "gap_scale": self.gap_scale,
            "difficulty": self.difficulty,
            "primary": self.primary,
        }

    def evaluate(self, metrics: Mapping[str, Any]) -> dict[str, Any]:
        actual = _finite(metrics.get(self.metric))
        passed = False
        gap: float | None = None
        if actual is not None:
            if self.operator == ">=":
                passed = actual >= self.target
                gap = max(0.0, self.target - actual) / self.gap_scale
            elif self.operator == ">":
                passed = actual > self.target
                gap = max(0.0, self.target - actual) / self.gap_scale
            elif self.operator == "<=":
                passed = actual <= self.target
                gap = max(0.0, actual - self.target) / self.gap_scale
            elif self.operator == "<":
                passed = actual < self.target
                gap = max(0.0, actual - self.target) / self.gap_scale
            else:
                passed = math.isclose(actual, self.target, rel_tol=0.0, abs_tol=self.gap_scale)
                gap = abs(actual - self.target) / self.gap_scale
        return {**self.to_dict(), "actual": actual, "passed": passed, "gap": gap, "missing_metric": actual is None}


def evaluate_objectives(
    objectives: Sequence[ObjectiveSpec | Mapping[str, Any]], metrics: Mapping[str, Any]
) -> dict[str, Any]:
    resolved = [item if isinstance(item, ObjectiveSpec) else ObjectiveSpec.from_mapping(item) for item in objectives]
    evaluated = [item.evaluate(metrics) for item in resolved]
    unmet = [str(item["id"]) for item in evaluated if not item["passed"]]
    return {
        "passed": not unmet,
        "unmet": unmet,
        "objective_count": len(evaluated),
        "objectives": evaluated,
        "primary_ids": [item.objective_id for item in resolved if item.primary],
    }


__all__ = [
    "METRIC_NAMES",
    "ObjectiveError",
    "ObjectiveSpec",
    "evaluate_objectives",
    "summarize_metrics",
    "turnover_from_execution",
]
