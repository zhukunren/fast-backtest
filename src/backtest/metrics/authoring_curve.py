"""Curve and execution metrics shared by authoring and research summaries."""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np
import pandas as pd


class ObjectiveError(ValueError):
    """Raised when an objective or metric cannot be evaluated."""


def _finite(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _curve_values(equity_curve: pd.DataFrame) -> tuple[pd.Series, pd.Series, bool]:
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
        (name for name in ("sum_net_value", "net_value", "portfolio_value", "equity") if name in work.columns), None
    )
    if value_column is None:
        raise ObjectiveError("equity curve has no supported value column")
    values = pd.to_numeric(work[value_column], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if len(values) < 2:
        raise ObjectiveError("equity curve needs at least two finite values")
    dates = work.loc[values.index, "_metric_date"]
    normalized = value_column in {"sum_net_value", "net_value"}
    return dates.reset_index(drop=True), values.reset_index(drop=True), normalized


def summarize_metrics(
    equity_curve: pd.DataFrame | None, *, base_metrics: Mapping[str, Any] | None = None, turnover: float | None = None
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
        dates, values, normalized = _curve_values(equity_curve)
    except ObjectiveError:
        return output
    previous = values.shift()
    opening_value = 1.0 if normalized else float(values.iloc[0])
    if normalized:
        previous.iloc[0] = opening_value
    returns = (values.div(previous.where(previous.gt(0))) - 1).replace([np.inf, -np.inf], np.nan).dropna()
    growth = float(values.iloc[-1]) / opening_value if opening_value > 0 else None
    if output["cum_return"] is None and growth is not None:
        output["cum_return"] = _finite(growth - 1.0)
    if output["max_drawdown"] is None:
        peak = values.cummax().clip(lower=opening_value)
        drawdown = values.div(peak.where(peak.gt(0))) - 1.0
        worst = _finite(drawdown.min())
        if worst is not None:
            output["max_drawdown"] = max(0.0, -worst)
    if len(returns) > 1:
        mean = float(returns.mean())
        std = float(returns.std(ddof=1))
        output["sharpe"] = mean / std * math.sqrt(252.0) if std > 0.0 else None
        downside = np.minimum(returns.to_numpy(dtype=float), 0.0)
        downside_dev = float(np.sqrt(np.mean(np.square(downside))))
        output["sortino"] = mean / downside_dev * math.sqrt(252.0) if downside_dev > 0.0 else None
        day_count = max(1, len(returns))
        years = day_count / 252.0
        if growth is not None:
            with np.errstate(over="ignore", invalid="ignore"):
                output["annualized_return"] = _finite(np.power(max(0.0, growth), 1.0 / years) - 1.0)
    max_drawdown = _finite(output["max_drawdown"])
    annualized = _finite(output["annualized_return"])
    if max_drawdown is not None and annualized is not None and max_drawdown > 0.0:
        output["calmar"] = annualized / abs(max_drawdown)
    output["observation_count"] = int(len(returns))
    output["start_date"] = str(dates.iloc[0].date())
    output["end_date"] = str(dates.iloc[-1].date())
    return output


def turnover_from_execution(execution: Any, equity_curve: pd.DataFrame | None) -> float | None:
    """Divide the notional of all observed fills by mean monetary equity."""
    if not isinstance(equity_curve, pd.DataFrame) or "equity" not in equity_curve:
        return None
    equity = pd.to_numeric(equity_curve["equity"], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    mean_equity = float(equity.mean())
    if not math.isfinite(mean_equity) or mean_equity <= 0:
        return None
    notionals: list[float] = []
    for attribute in ("fills_df", "risk_fills_df"):
        fills = getattr(execution, attribute, None)
        if not isinstance(fills, pd.DataFrame) or fills.empty:
            continue
        if not {"qty", "price"}.issubset(fills.columns):
            return None
        qty = pd.to_numeric(fills["qty"], errors="coerce").abs()
        price = pd.to_numeric(fills["price"], errors="coerce").abs()
        notional = (qty * price).replace([np.inf, -np.inf], np.nan).dropna()
        if not notional.empty:
            notionals.append(float(notional.sum()))
    return math.fsum(notionals) / mean_equity if notionals else None
