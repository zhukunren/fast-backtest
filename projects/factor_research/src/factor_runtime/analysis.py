"""Pure analysis projections for factor layers and horizon retention."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np

from .contracts import FactorMetrics


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if np.isfinite(result) else None


def _finite_summary(values: Iterable[object], *, compound: bool = False) -> dict[str, object]:
    observed = [value for raw in values if (value := _number(raw)) is not None]
    if not observed:
        return {
            "observations": 0,
            "mean_forward_return": None,
            "return_std": None,
            "return_ir": None,
            "positive_return_ratio": None,
            "compounded_forward_label_return": None,
        }
    array = np.asarray(observed, dtype=float)
    deviation = float(np.std(array, ddof=1)) if len(array) >= 2 else None
    compounded = None
    if compound and bool(np.all(1.0 + array > 0.0)):
        compounded = _number(np.prod(1.0 + array) - 1.0)
    return {
        "observations": len(array),
        "mean_forward_return": float(np.mean(array)),
        "return_std": deviation,
        "return_ir": float(np.mean(array) / deviation) if deviation not in {None, 0.0} else None,
        "positive_return_ratio": float(np.mean(array > 0.0)),
        "compounded_forward_label_return": compounded,
    }


def _average_tie_ranks(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    start = 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and values[order[stop]] == values[order[start]]:
            stop += 1
        ranks[order[start:stop]] = (start + stop - 1) / 2.0
        start = stop
    return ranks


def _pearson(first: np.ndarray, second: np.ndarray) -> float | None:
    if len(first) < 2:
        return None
    first_centered = first - float(np.mean(first))
    second_centered = second - float(np.mean(second))
    denominator = float(np.sqrt(np.sum(first_centered**2) * np.sum(second_centered**2)))
    return float(np.sum(first_centered * second_centered) / denominator) if denominator > 0.0 else None


def _high_to_low_spearman(returns: list[float]) -> float | None:
    if len(returns) < 2 or not np.isfinite(returns).all():
        return None
    # Q1 is the highest direction-adjusted factor value and QN is the lowest.
    high_to_low = np.arange(len(returns), 0, -1, dtype=float)
    return _pearson(_average_tie_ranks(high_to_low), _average_tie_ranks(np.asarray(returns, dtype=float)))


def build_layer_analysis(layer_records: Iterable[Mapping[str, object]]) -> dict[str, object]:
    """Summarize daily quantile-label returns without claiming strategy PnL."""
    daily: dict[int, dict[str, dict[int, Mapping[str, object]]]] = {}
    for record in layer_records:
        try:
            horizon = int(record["horizon"])
            layer = int(record["layer"])
            trade_date = str(record["trade_date"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("layer records require integer horizon/layer and trade_date") from exc
        if horizon <= 0 or layer <= 0 or not trade_date:
            raise ValueError("layer records require positive horizon/layer and trade_date")
        by_date = daily.setdefault(horizon, {}).setdefault(trade_date, {})
        if layer in by_date:
            raise ValueError(f"duplicate layer record: horizon={horizon} date={trade_date} layer={layer}")
        by_date[layer] = record

    horizons: list[dict[str, object]] = []
    for horizon, records_by_date in sorted(daily.items()):
        expected_layers = sorted({layer for entries in records_by_date.values() for layer in entries})
        layers: list[dict[str, object]] = []
        monotonicity: list[float] = []
        spreads: list[float] = []
        complete_dates = 0
        partial_dates = 0
        for _trade_date, entries in sorted(records_by_date.items()):
            complete = all(
                layer in entries
                and int(entries[layer].get("count") or 0) > 0
                and _number(entries[layer].get("equal_weight_return")) is not None
                for layer in expected_layers
            )
            if not complete:
                partial_dates += 1
                continue
            complete_dates += 1
            returns = [_number(entries[layer].get("equal_weight_return")) for layer in expected_layers]
            if any(value is None for value in returns):
                raise ValueError("complete layer record has a missing forward return")
            usable_returns = [float(value) for value in returns if value is not None]
            if (value := _high_to_low_spearman(usable_returns)) is not None:
                monotonicity.append(value)
            spreads.append(float(usable_returns[0] - usable_returns[-1]))

        for layer in expected_layers:
            records = [entries[layer] for _, entries in sorted(records_by_date.items()) if layer in entries]
            return_summary = _finite_summary((record.get("equal_weight_return") for record in records), compound=True)
            turnover = [
                value for record in records if (value := _number(record.get("membership_turnover"))) is not None
            ]
            counts = [
                int(value)
                for record in records
                if (value := _number(record.get("count"))) is not None and value >= 0 and value.is_integer()
            ]
            layers.append(
                {
                    "layer": layer,
                    **return_summary,
                    "mean_member_count": float(np.mean(counts)) if counts else None,
                    "membership_turnover_observations": len(turnover),
                    "mean_membership_turnover": float(np.mean(turnover)) if turnover else None,
                }
            )

        spread_summary = _finite_summary(spreads, compound=False)
        horizons.append(
            {
                "horizon": horizon,
                "overlapping_forward_labels": horizon > 1,
                "total_dates": len(records_by_date),
                "complete_quantile_dates": complete_dates,
                "partial_quantile_dates": partial_dates,
                "quantiles": expected_layers,
                "layers": layers,
                "long_short": {
                    **spread_summary,
                    "compounded_forward_label_return": None,
                    "label": "Q1 minus QN; label-return diagnostic, not executable PnL",
                },
                "monotonicity": {
                    "valid_dates": len(monotonicity),
                    "mean_high_to_low_spearman": float(np.mean(monotonicity)) if monotonicity else None,
                    "positive_ratio": float(np.mean(np.asarray(monotonicity) > 0.0)) if monotonicity else None,
                    "label": "Spearman correlation between high-to-low quantile order and forward label returns",
                },
            }
        )
    return {"schema_version": "factor-layer-analysis-v1", "horizons": horizons}


def build_horizon_decay(
    metrics: Iterable[FactorMetrics], layer_analysis: Mapping[str, object] | None = None
) -> dict[str, object]:
    """Project cross-horizon retention while retaining the original metric rows."""
    ordered = sorted(metrics, key=lambda item: item.horizon)
    metric_rows = [item.to_dict() for item in ordered]
    layer_by_horizon = {
        int(item["horizon"]): item
        for item in (layer_analysis or {}).get("horizons", [])
        if isinstance(item, Mapping) and isinstance(item.get("horizon"), int)
    }
    reference = ordered[0] if ordered else None
    reference_rank_ic = _number(reference.mean_rank_ic) if reference else None
    reference_mean_ic = _number(reference.mean_ic) if reference else None
    rows: list[dict[str, object]] = []
    finite_rank_ic: list[tuple[int, float]] = []
    for metric in ordered:
        rank_ic = _number(metric.mean_rank_ic)
        mean_ic = _number(metric.mean_ic)
        if rank_ic is not None:
            finite_rank_ic.append((metric.horizon, rank_ic))
        layer = layer_by_horizon.get(metric.horizon, {})
        monotonicity = layer.get("monotonicity", {}) if isinstance(layer, Mapping) else {}
        rows.append(
            {
                **metric.to_dict(),
                "overlapping_forward_labels": metric.horizon > 1,
                "rank_ic_delta_from_reference": (
                    rank_ic - reference_rank_ic if rank_ic is not None and reference_rank_ic is not None else None
                ),
                "rank_ic_retention": (
                    rank_ic / reference_rank_ic
                    if rank_ic is not None and reference_rank_ic not in {None, 0.0}
                    else None
                ),
                "mean_ic_delta_from_reference": (
                    mean_ic - reference_mean_ic if mean_ic is not None and reference_mean_ic is not None else None
                ),
                "mean_ic_retention": (
                    mean_ic / reference_mean_ic
                    if mean_ic is not None and reference_mean_ic not in {None, 0.0}
                    else None
                ),
                "mean_high_to_low_spearman": (
                    _number(monotonicity.get("mean_high_to_low_spearman"))
                    if isinstance(monotonicity, Mapping)
                    else None
                ),
            }
        )

    slope = None
    trend = "unavailable"
    if len(finite_rank_ic) >= 2:
        x = np.log(np.asarray([item[0] for item in finite_rank_ic], dtype=float))
        y = np.asarray([item[1] for item in finite_rank_ic], dtype=float)
        slope = float(np.polyfit(x, y, 1)[0])
        trend = "improving" if slope > 1e-12 else "decaying" if slope < -1e-12 else "flat"
    peak = max(finite_rank_ic, key=lambda item: (item[1], -item[0])) if finite_rank_ic else None
    half_retention = None
    if reference_rank_ic is not None and reference_rank_ic > 0.0:
        previous_horizon = reference.horizon if reference else None
        previous_retention = 1.0
        for horizon, rank_ic in finite_rank_ic:
            if reference is not None and horizon == reference.horizon:
                continue
            retention = rank_ic / reference_rank_ic
            if previous_horizon is not None and previous_retention >= 0.5 >= retention:
                if retention == previous_retention:
                    half_retention = float(horizon)
                else:
                    ratio = (0.5 - previous_retention) / (retention - previous_retention)
                    half_retention = float(
                        np.exp(np.log(previous_horizon) + ratio * (np.log(horizon) - np.log(previous_horizon)))
                    )
                break
            previous_horizon, previous_retention = horizon, retention
    return {
        "schema_version": "factor-horizon-decay-v1",
        "metrics": metric_rows,
        "horizons": rows,
        "summary": {
            "reference_horizon": reference.horizon if reference else None,
            "reference_mean_rank_ic": reference_rank_ic,
            "peak_mean_rank_ic_horizon": peak[0] if peak else None,
            "peak_mean_rank_ic": peak[1] if peak else None,
            "rank_ic_slope_per_log_horizon": slope,
            "rank_ic_trend": trend,
            "estimated_half_retention_horizon": half_retention,
            "label": "Retention is relative to the shortest evaluated horizon; it is a label diagnostic, not a strategy half-life.",
        },
    }


__all__ = ["build_horizon_decay", "build_layer_analysis"]
