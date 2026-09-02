"""Common metric definitions and directional objective gaps."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd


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


class ObjectiveError(ValueError):
    """Raised when an objective or metric cannot be evaluated."""


def _finite(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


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
        return {
            **self.to_dict(),
            "actual": actual,
            "passed": passed,
            "gap": gap,
            "missing_metric": actual is None,
        }


def _curve_values(equity_curve: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    if not isinstance(equity_curve, pd.DataFrame) or equity_curve.empty:
        raise ObjectiveError("equity curve must be a non-empty DataFrame")
    work = equity_curve.copy()
    if "trade_date" in work.columns:
        dates = pd.to_datetime(work["trade_date"], errors="raise")
        work = work.assign(_metric_date=dates).sort_values("_metric_date", kind="mergesort")
    else:
        dates = pd.to_datetime(work.index, errors="raise")
        work = work.assign(_metric_date=dates).sort_values("_metric_date", kind="mergesort")
    value_column = next(
        (name for name in ("sum_net_value", "net_value", "portfolio_value", "equity") if name in work.columns),
        None,
    )
    if value_column is None:
        raise ObjectiveError("equity curve has no supported value column")
    values = pd.to_numeric(work[value_column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if len(values) < 2:
        raise ObjectiveError("equity curve needs at least two finite values")
    dates = work.loc[values.index, "_metric_date"]
    return dates.reset_index(drop=True), values.reset_index(drop=True)


def summarize_metrics(
    equity_curve: pd.DataFrame | None,
    *,
    base_metrics: Mapping[str, Any] | None = None,
    turnover: float | None = None,
) -> dict[str, float | int | None]:
    """Return one metric vocabulary for curve and validation reports.

    Turnover remains missing unless the execution report explicitly supplies it;
    inferring it from trade count would change the financial meaning of the metric.
    """
    base = dict(base_metrics or {})
    output: dict[str, Any] = {
        "cum_return": _finite(base.get("cum_return")),
        "annualized_return": _finite(base.get("annualized_return")),
        "sharpe": _finite(base.get("sharpe")),
        "sortino": _finite(base.get("sortino")),
        "calmar": _finite(base.get("calmar")),
        "max_drawdown": _finite(base.get("max_drawdown")),
        "turnover": _finite(turnover if turnover is not None else base.get("turnover")),
        "win_rate": _finite(base.get("actual_segment_win_rate", base.get("win_rate"))),
        "trade_count": int(base.get("actual_segment_trade_count", base.get("trade_count", 0)) or 0),
    }
    if equity_curve is None:
        return output
    try:
        dates, values = _curve_values(equity_curve)
    except ObjectiveError:
        return output
    returns = values.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan).dropna()
    if output["cum_return"] is None:
        output["cum_return"] = float(values.iloc[-1] / values.iloc[0] - 1.0)
    if output["max_drawdown"] is None:
        drawdown = values / values.cummax() - 1.0
        output["max_drawdown"] = float(max(0.0, -drawdown.min()))
    if len(returns) > 1:
        mean = float(returns.mean())
        std = float(returns.std(ddof=1))
        output["sharpe"] = mean / std * math.sqrt(252.0) if std > 0.0 else None
        downside = np.minimum(returns.to_numpy(dtype=float), 0.0)
        downside_dev = float(np.sqrt(np.mean(np.square(downside))))
        output["sortino"] = mean / downside_dev * math.sqrt(252.0) if downside_dev > 0.0 else None
        day_count = max(1, len(returns))
        years = day_count / 252.0
        total = max(float(values.iloc[-1] / values.iloc[0]), 0.0)
        output["annualized_return"] = float(total ** (1.0 / years) - 1.0) if total > 0.0 else -1.0
    max_drawdown = _finite(output["max_drawdown"])
    annualized = _finite(output["annualized_return"])
    if max_drawdown is not None and annualized is not None and max_drawdown > 0.0:
        output["calmar"] = annualized / abs(max_drawdown)
    output["observation_count"] = int(len(returns))
    output["start_date"] = str(dates.iloc[0].date())
    output["end_date"] = str(dates.iloc[-1].date())
    return output


def turnover_from_execution(execution: Any, equity_curve: pd.DataFrame | None) -> float | None:
    """Compute turnover only when executed quantity and price are explicit."""
    fills = getattr(execution, "fills_df", None)
    if not isinstance(fills, pd.DataFrame) or fills.empty or not {"qty", "price"}.issubset(fills.columns):
        return None
    qty = pd.to_numeric(fills["qty"], errors="coerce").abs()
    price = pd.to_numeric(fills["price"], errors="coerce").abs()
    notional = (qty * price).replace([np.inf, -np.inf], np.nan).dropna()
    if not len(notional):
        return None
    if not isinstance(equity_curve, pd.DataFrame) or equity_curve.empty:
        return None
    value_column = "equity" if "equity" in equity_curve.columns else "sum_net_value" if "sum_net_value" in equity_curve.columns else "net_value" if "net_value" in equity_curve.columns else ""
    if not value_column:
        return None
    equity = pd.to_numeric(equity_curve[value_column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if not len(equity) or float(equity.mean()) <= 0.0:
        return None
    return float(notional.sum() / equity.mean())


def evaluate_objectives(
    objectives: Sequence[ObjectiveSpec | Mapping[str, Any]],
    metrics: Mapping[str, Any],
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
