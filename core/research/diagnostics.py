"""Bounded, data-only observations shared by canonical and Web authoring feedback."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

_METRIC_SOURCES = {
    "cum_return": ("cum_return",),
    "max_drawdown": ("max_drawdown",),
    "actual_segment_win_rate": ("actual_segment_win_rate",),
    "annual_return": ("annualized_return", "annual_return"),
    "sharpe_ratio": ("sharpe", "sharpe_ratio"),
    "trade_count": ("actual_segment_trade_count", "trade_count"),
    "avg_trade_return": ("actual_segment_avg_trade_return", "avg_trade_return"),
    "final_net_value": ("final_net_value",),
}
_FIELDS = {
    "selection": (
        "trade_count",
        "avg_trade_return",
        "win_rate",
        "fill_count",
        "traded_stock_count",
        "top1_slot_profit_share",
        "effective_slot_count",
        "trade_return_hhi",
        "top_trade_return_share",
        "top_decile_trimmed_avg_trade_return",
    ),
    "timing": (
        "index_timing_enabled",
        "board_timing_enabled",
        "cross_section_declared",
        "candidates_before_timing",
        "candidates_after_timing",
        "blocked_candidate_count",
    ),
    "holding": (
        "trade_segment_count",
        "span_sample_count",
        "mean_span_sessions",
        "median_span_sessions",
        "p90_span_sessions",
        "exit_reason_sample_count",
        "signal_exit_count",
        "stop_loss_exit_count",
        "other_exit_count",
    ),
    "cost": (
        "commission",
        "stamp_tax",
        "slippage_cost",
        "fee_cost",
        "total_cost",
        "summary_portfolio_count",
        "min_reported_cost_drag_pct",
        "max_reported_cost_drag_pct",
    ),
}
_BOOL_FIELDS = frozenset({"index_timing_enabled", "board_timing_enabled", "cross_section_declared"})
_BASIS = {
    "selection": "Actual trade segments; concentration describes positive-return contributions, not causal attribution.",
    "timing": (
        "Stock-date candidate counts around framework index/board timing and board membership filters, "
        "after window/universe eligibility and before terminal-buy, calendar, TopN and execution rules. "
        "Embedded formula gates and causal performance effects are not inferred."
    ),
    "holding": "Recorded segment spans in observed trading sessions; window-end marked segments may be included.",
    "cost": "Actual fill costs in CNY; cost-drag ranges are reported percentage values, not a cost-free rerun.",
}


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _number(value: object) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) else None
    except (OverflowError, TypeError):
        return None


def normalize_iteration_metrics(raw: object) -> dict[str, int | float]:
    """Prefer canonical actual-segment metrics; do not replace invalid values with stale aliases."""
    values = _mapping(raw)
    result: dict[str, int | float] = {}
    for target, aliases in _METRIC_SOURCES.items():
        for alias in aliases:
            if alias in values:
                value = _number(values[alias])
                if value is not None:
                    result[target] = value
                break
    return result


def project_iteration_diagnostics(raw: object) -> dict[str, Any]:
    """Revalidate persisted or freshly produced observations without opening artifact paths."""
    source = _mapping(raw)
    result: dict[str, Any] = {"schema_version": 1}
    for section, fields in _FIELDS.items():
        values = _mapping(_mapping(source.get(section)).get("observations"))
        observations: dict[str, Any] = {}
        for name in fields:
            value = values.get(name)
            observations[name] = (value if type(value) is bool else None) if name in _BOOL_FIELDS else _number(value)
        available = sum(value is not None for value in observations.values())
        result[section] = {
            "status": "available" if available == len(fields) else "partial" if available else "not_collected",
            "observations": observations,
            "basis": _BASIS[section],
        }
    return result


def build_iteration_diagnostics(*, metrics: object, strategy_spec: object, run_diagnostics: object) -> dict[str, Any]:
    """Project current result observations, keeping unavailable evidence explicit."""
    data, spec = _mapping(run_diagnostics), _mapping(strategy_spec)
    normalized = normalize_iteration_metrics(metrics)
    observations = _mapping(data.get("iteration_observations"))
    pipeline = _mapping(data.get("signal_pipeline"))
    finalization = _mapping(pipeline.get("finalization"))
    fills, concentration = _mapping(observations.get("selection")), _mapping(observations.get("concentration"))
    selection: dict[str, Any] = {
        "trade_count": normalized.get("trade_count"),
        "avg_trade_return": normalized.get("avg_trade_return"),
        "win_rate": normalized.get("actual_segment_win_rate"),
        "fill_count": fills.get("fill_count"),
        "traded_stock_count": fills.get("traded_stock_count"),
    }
    if (_number(concentration.get("slot_count")) or 0) > 0:
        for field in ("top1_slot_profit_share", "effective_slot_count"):
            selection[field] = concentration.get(field)
    if (_number(concentration.get("trade_count")) or 0) > 0:
        for field in ("trade_return_hhi", "top_trade_return_share", "top_decile_trimmed_avg_trade_return"):
            selection[field] = concentration.get(field)
    return project_iteration_diagnostics(
        {
            "selection": {"observations": selection},
            "timing": {
                "observations": {
                    "candidates_before_timing": finalization.get("candidates_before_timing"),
                    "candidates_after_timing": finalization.get("candidates_after_timing"),
                    "blocked_candidate_count": finalization.get("blocked_candidate_count"),
                    "index_timing_enabled": spec.get("use_index_timing"),
                    "board_timing_enabled": spec.get("use_board_timing"),
                    "cross_section_declared": bool(spec["cross_section_specs"])
                    if isinstance(spec.get("cross_section_specs"), (list, tuple))
                    else None,
                }
            },
            "holding": {"observations": observations.get("holding")},
            "cost": {"observations": observations.get("cost")},
        }
    )
