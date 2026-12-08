"""Reference-parity factor evaluator over aligned stores."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Mapping

import numpy as np

from quant_runtime.contracts import RunContract
from quant_runtime.cross_section import neutralize, rank_average, winsorize, zscore
from quant_runtime.exceptions import ContractError, EvaluationError
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import FeatureStore, LabelRef, LabelStore

from .analysis import build_horizon_decay, build_layer_analysis
from .contracts import FactorDefinition, FactorMetrics, FactorRunResult
from .objective import QualificationObjective


def _finite_float(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


def _correlation(first: np.ndarray, second: np.ndarray) -> float | None:
    if len(first) < 2:
        return None
    if not np.isfinite(first).all() or not np.isfinite(second).all():
        return None
    first_centered = first - np.mean(first)
    second_centered = second - np.mean(second)
    denominator = float(np.sqrt(np.sum(first_centered**2) * np.sum(second_centered**2)))
    if denominator == 0 or not np.isfinite(denominator):
        return None
    return float(np.sum(first_centered * second_centered) / denominator)


def _ir(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    deviation = float(np.std(np.asarray(values, dtype=float), ddof=1))
    if deviation == 0 or not np.isfinite(deviation):
        return None
    return float(np.mean(values) / deviation)


def _mean(values: list[float]) -> float | None:
    return float(np.mean(values)) if values else None


def _stable_descending_order(rows: np.ndarray, values: np.ndarray, row_space: RowSpace) -> np.ndarray:
    asset_ids = row_space.asset_id_by_row[rows]
    codes = np.asarray([row_space.stock_codes[int(asset)] for asset in asset_ids], dtype=object)
    return rows[np.lexsort((codes, -values[rows]))]


def _diagnostic_number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if np.isfinite(result) else None


def _causality_payload(
    evidence: Mapping[str, object] | None, *, feature_store_sealed: bool, label_store_sealed: bool
) -> dict[str, object]:
    payload: dict[str, object] = {
        "status": "not_verified",
        "feature_store_sealed": feature_store_sealed,
        "label_store_sealed": label_store_sealed,
        "future_labels_visible_to_feature_store": False,
    }
    if evidence is not None:
        payload.update({str(key): value for key, value in evidence.items()})
    status = str(payload.get("status") or "").strip().casefold()
    if status not in {"passed", "failed", "not_verified"}:
        payload["status"] = "failed"
        payload["reason"] = "invalid_causality_status"
    else:
        payload["status"] = status
    return payload


def _neutralization_inputs(
    definition: FactorDefinition, feature_store: FeatureStore, n_rows: int
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None, int, str, tuple[str, ...]]:
    settings = definition.neutralization
    supported = {"min_samples", "rank_deficiency", "weight_ref", "group_ref"}
    unknown = sorted(set(settings) - supported, key=str.casefold)
    if unknown:
        raise EvaluationError(f"unsupported neutralization settings: {unknown}")
    if not definition.exposure_refs:
        raise EvaluationError("neutralization requires exposure_refs")
    refs_by_name = {ref.name: ref for ref in definition.exposure_refs}
    if len(refs_by_name) != len(definition.exposure_refs):
        raise EvaluationError("neutralization exposure_refs names must be unique")
    selected_names = []
    optional_values: list[np.ndarray | None] = []
    for key in ("weight_ref", "group_ref"):
        name = settings.get(key)
        if name is None:
            optional_values.append(None)
            continue
        if not isinstance(name, str) or name not in refs_by_name:
            raise EvaluationError(f"neutralization.{key} must name a declared exposure_ref")
        selected_names.append(name)
        optional_values.append(np.asarray(feature_store.get(refs_by_name[name])))
    if len(set(selected_names)) != len(selected_names):
        raise EvaluationError("neutralization weight_ref and group_ref must be distinct")
    continuous_refs = tuple(ref for ref in definition.exposure_refs if ref.name not in selected_names)
    exposures = [np.asarray(feature_store.get(ref), dtype=float) for ref in continuous_refs]
    matrix = np.column_stack(exposures) if exposures else np.empty((n_rows, 0))
    try:
        raw_samples = settings.get("min_samples", 3)
        samples = int(raw_samples)
        if float(raw_samples) != samples or samples < 1:
            raise ValueError
    except (TypeError, ValueError, OverflowError) as exc:
        raise EvaluationError("neutralization.min_samples must be a positive integer") from exc
    deficiency = str(settings.get("rank_deficiency", "nan")).strip().casefold()
    return (
        matrix,
        optional_values[0],
        optional_values[1],
        samples,
        deficiency,
        tuple(ref.name for ref in continuous_refs),
    )


def _diagnostic_average(records: Iterable[Mapping[str, object]], key: str) -> float | None:
    values = [_diagnostic_number(record.get(key)) for record in records]
    finite = [value for value in values if value is not None]
    return float(np.mean(finite)) if finite else None


def _build_exposure_report(
    diagnostics: Iterable[Mapping[str, object]],
    *,
    trade_dates: tuple[str, ...],
    exposure_names: tuple[str, ...],
    settings: Mapping[str, object],
) -> dict[str, object]:
    daily = [{**dict(item), "trade_date": trade_dates[int(item["date_id"])]} for item in diagnostics]
    total_dates = len(daily)
    fitted_dates = [item for item in daily if int(item.get("fitted_group_count") or 0) > 0]
    fully_fitted_dates = [
        item for item in fitted_dates if int(item.get("fitted_group_count") or 0) == int(item.get("group_count") or 0)
    ]
    partial_dates = [
        item for item in fitted_dates if int(item.get("fitted_group_count") or 0) != int(item.get("group_count") or 0)
    ]
    status_counts: dict[str, int] = {}
    for item in daily:
        raw_counts = item.get("status_counts")
        if isinstance(raw_counts, Mapping):
            for key, value in raw_counts.items():
                status_counts[str(key)] = status_counts.get(str(key), 0) + int(value or 0)
    exposures = []
    for name in exposure_names:
        pre: list[float] = []
        post: list[float] = []
        coefficients: list[float] = []
        for item in daily:
            correlations = item.get("exposure_correlations")
            pair = correlations.get(name) if isinstance(correlations, Mapping) else None
            if isinstance(pair, Mapping):
                if (value := _diagnostic_number(pair.get("pre"))) is not None:
                    pre.append(value)
                if (value := _diagnostic_number(pair.get("post"))) is not None:
                    post.append(value)
            coefficient_map = item.get("mean_coefficients")
            if (
                isinstance(coefficient_map, Mapping)
                and (value := _diagnostic_number(coefficient_map.get(name))) is not None
            ):
                coefficients.append(value)
        mean_abs_pre = float(np.mean(np.abs(pre))) if pre else None
        mean_abs_post = float(np.mean(np.abs(post))) if post else None
        exposures.append(
            {
                "name": name,
                "correlation_dates": min(len(pre), len(post)),
                "mean_pre_correlation": float(np.mean(pre)) if pre else None,
                "mean_post_correlation": float(np.mean(post)) if post else None,
                "mean_abs_pre_correlation": mean_abs_pre,
                "mean_abs_post_correlation": mean_abs_post,
                "mean_abs_correlation_reduction": (
                    mean_abs_pre - mean_abs_post if mean_abs_pre is not None and mean_abs_post is not None else None
                ),
                "coefficient_dates": len(coefficients),
                "mean_coefficient": float(np.mean(coefficients)) if coefficients else None,
            }
        )
    grouped = any(bool(item.get("grouped")) for item in daily)
    weighted = any(bool(item.get("weighted")) for item in daily)
    method = "grouped_" if grouped else ""
    method += "weighted_" if weighted else ""
    method += "cross_sectional_ols"
    status = (
        "not_available"
        if not fitted_dates
        else "partial"
        if partial_dates or len(fully_fitted_dates) < total_dates
        else "applied"
    )
    return {
        "status": status,
        "method": method,
        "exposures": exposures,
        "weight_ref": settings.get("weight_ref"),
        "group_ref": settings.get("group_ref"),
        "min_samples": settings.get("min_samples", 3),
        "rank_deficiency": settings.get("rank_deficiency", "nan"),
        "summary": {
            "total_dates": total_dates,
            "fitted_dates": len(fitted_dates),
            "fully_fitted_dates": len(fully_fitted_dates),
            "partial_dates": len(partial_dates),
            "mean_r_squared": _diagnostic_average(fitted_dates, "r_squared"),
            "mean_explained_variance": _diagnostic_average(fitted_dates, "explained_variance"),
            "mean_residual_std": _diagnostic_average(fitted_dates, "residual_std"),
            "mean_intercept": _diagnostic_average(fitted_dates, "mean_intercept"),
            "status_counts": {key: status_counts[key] for key in sorted(status_counts, key=str.casefold)},
        },
        "daily": daily,
    }


@dataclass(frozen=True, slots=True)
class FactorEvaluator:
    """Evaluate one FactorDefinition; no execution-engine dependency exists."""

    def evaluate(
        self,
        *,
        definition: FactorDefinition,
        feature_store: FeatureStore,
        label_store: object,
        row_space: RowSpace,
        label_refs_by_horizon: Mapping[int, LabelRef],
        run_contract,
        objective: QualificationObjective | None = None,
        causality: Mapping[str, object] | None = None,
    ) -> FactorRunResult:
        if not isinstance(run_contract, RunContract):
            raise ContractError("run_contract must be RunContract")
        if not isinstance(feature_store, FeatureStore):
            raise ContractError("feature_store must be FeatureStore")
        if not isinstance(label_store, LabelStore):
            raise ContractError("label_store must be LabelStore")
        if not feature_store.sealed or not label_store.sealed:
            raise ContractError("factor evaluation requires sealed feature and label stores")
        if run_contract.horizons != definition.evaluation.horizons:
            raise ContractError("RunContract horizons do not match FactorDefinition evaluation horizons")
        if run_contract.quantiles != definition.evaluation.quantiles:
            raise ContractError("RunContract quantiles do not match FactorDefinition evaluation")
        if run_contract.minimum_breadth != definition.evaluation.minimum_breadth:
            raise ContractError("RunContract minimum_breadth does not match FactorDefinition evaluation")
        if run_contract.factor_direction != definition.direction:
            raise ContractError("RunContract factor_direction does not match FactorDefinition")
        if feature_store.row_space is not row_space and feature_store.row_space.identity() != row_space.identity():
            raise ContractError("feature store and RowSpace do not describe the same rows")
        if label_store.row_space is not row_space and label_store.row_space.identity() != row_space.identity():
            raise ContractError("label store and RowSpace do not describe the same rows")
        try:
            primary = np.asarray(feature_store.get(definition.primary), dtype=float)
        except Exception as exc:
            raise EvaluationError(f"primary factor is unavailable: {definition.primary}") from exc
        values = definition.direction * primary
        rows_by_date = tuple(row_space.rows_for_date(date_id) for date_id in range(row_space.n_dates))
        base_mask = row_space.mask_for(*definition.evaluation.availability_fields)
        transform_rows_by_date = tuple(rows[base_mask[rows]] for rows in rows_by_date)
        for operation in definition.preprocessing:
            if operation in {"rank", "pct_rank", "rank_average"}:
                values = rank_average(values, transform_rows_by_date, pct=operation == "pct_rank")
            elif operation == "winsorize":
                values = winsorize(values, transform_rows_by_date)
            elif operation in {"zscore", "standardize"}:
                values = zscore(values, transform_rows_by_date)
            elif operation in {"winsorized_zscore", "winsorized-zscore"}:
                values = zscore(winsorize(values, transform_rows_by_date), transform_rows_by_date)
            else:
                raise EvaluationError(f"unsupported factor preprocessing: {operation}")
        exposure_report: dict[str, object] = {"status": "not_requested", "daily": []}
        if definition.neutralization:
            exposure_matrix, weights, groups, min_samples, deficiency, exposure_names = _neutralization_inputs(
                definition, feature_store, row_space.n_rows
            )
            neutralized = neutralize(
                values,
                exposure_matrix,
                transform_rows_by_date,
                min_samples=min_samples,
                rank_deficiency=deficiency,
                weights=weights,
                groups=groups,
                exposure_names=exposure_names,
            )
            values = neutralized.residual
            exposure_report = _build_exposure_report(
                neutralized.diagnostics,
                trade_dates=row_space.trade_dates,
                exposure_names=exposure_names,
                settings=definition.neutralization,
            )
        daily_records: list[dict[str, object]] = []
        layer_records: list[dict[str, object]] = []
        metrics: list[FactorMetrics] = []
        factor_records = [
            {
                "trade_date": row_space.trade_dates[int(row_space.date_id_by_row[row])],
                "stock_code": row_space.stock_codes[int(row_space.asset_id_by_row[row])],
                "value": float(values[row]),
            }
            for row in range(row_space.n_rows)
            if base_mask[row] and np.isfinite(values[row])
        ]
        missing_value_policy = str(run_contract.missing_value_policy or "drop").casefold()
        missing_horizon_policy = str(run_contract.missing_horizon_policy or "nan").casefold()
        total_dates = sum(1 for rows in rows_by_date if bool(np.any(base_mask[rows])))
        for horizon in definition.evaluation.horizons:
            try:
                label_ref = label_refs_by_horizon[int(horizon)]
                label = np.asarray(label_store.get(label_ref), dtype=float)
            except Exception as exc:
                raise EvaluationError(f"label for horizon {horizon} is unavailable") from exc
            if missing_horizon_policy == "error" and bool(np.any(base_mask & ~np.isfinite(label))):
                raise EvaluationError(f"label for horizon {horizon} is missing inside the evaluation window")
            if missing_value_policy == "error" and bool(np.any(base_mask & ~np.isfinite(values))):
                raise EvaluationError("factor values are missing inside the evaluation window")
            daily_ic: list[float] = []
            daily_rank_ic: list[float] = []
            daily_long_short: list[float] = []
            valid_dates = 0
            previous_layer_members: dict[int, frozenset[int]] | None = None
            previous_layer_date: str | None = None
            for date_id, rows in enumerate(rows_by_date):
                mask = base_mask[rows] & np.isfinite(values[rows]) & np.isfinite(label[rows])
                valid_rows = rows[mask]
                record: dict[str, object] = {
                    "trade_date": row_space.trade_dates[date_id],
                    "horizon": int(horizon),
                    "count": int(len(valid_rows)),
                    "ic": None,
                    "rank_ic": None,
                    "long_short": None,
                    "missing_reason": None,
                }
                if len(valid_rows) < definition.evaluation.minimum_breadth:
                    record["missing_reason"] = "insufficient_breadth"
                    daily_records.append(record)
                    previous_layer_members = None
                    previous_layer_date = None
                    continue
                factor_values = values[valid_rows]
                label_values = label[valid_rows]
                ic = _correlation(factor_values, label_values)
                factor_ranks = rank_average(factor_values, (np.arange(len(valid_rows), dtype=np.int64),))
                label_ranks = rank_average(label_values, (np.arange(len(valid_rows), dtype=np.int64),))
                rank_ic = _correlation(factor_ranks, label_ranks)
                if ic is None:
                    record["missing_reason"] = "zero_variance_or_numeric"
                else:
                    daily_ic.append(ic)
                    valid_dates += 1
                    record["ic"] = ic
                if rank_ic is not None:
                    daily_rank_ic.append(rank_ic)
                    record["rank_ic"] = rank_ic
                order = _stable_descending_order(valid_rows, values, row_space)
                buckets = np.array_split(order, definition.evaluation.quantiles)
                current_layer_members = {
                    bucket: frozenset(int(row_space.asset_id_by_row[row]) for row in bucket_rows)
                    for bucket, bucket_rows in enumerate(buckets, start=1)
                }
                layer_values: list[float | None] = []
                for bucket, bucket_rows in enumerate(buckets, start=1):
                    layer_return = _mean(label[bucket_rows].tolist()) if len(bucket_rows) else None
                    layer_values.append(layer_return)
                    current_members = current_layer_members[bucket]
                    previous_members = (
                        previous_layer_members.get(bucket) if previous_layer_members is not None else None
                    )
                    retained_count = (
                        len(current_members & previous_members)
                        if previous_members is not None and current_members
                        else None
                    )
                    membership_turnover = (
                        float(1.0 - retained_count / len(current_members))
                        if retained_count is not None and current_members
                        else None
                    )
                    layer_records.append(
                        {
                            "trade_date": row_space.trade_dates[date_id],
                            "horizon": int(horizon),
                            "layer": bucket,
                            "quantile": bucket,
                            "count": int(len(bucket_rows)),
                            "equal_weight_return": layer_return,
                            "forward_return": layer_return,
                            "previous_trade_date": previous_layer_date,
                            "previous_count": len(previous_members) if previous_members is not None else None,
                            "retained_count": retained_count,
                            "membership_turnover": membership_turnover,
                        }
                    )
                if len(layer_values) >= 2 and layer_values[0] is not None and layer_values[-1] is not None:
                    long_short = float(layer_values[0] - layer_values[-1])
                    daily_long_short.append(long_short)
                    record["long_short"] = long_short
                record["layers"] = layer_values
                daily_records.append(record)
                previous_layer_members = current_layer_members
                previous_layer_date = row_space.trade_dates[date_id]
            metrics.append(
                FactorMetrics(
                    horizon=int(horizon),
                    mean_ic=_mean(daily_ic),
                    mean_rank_ic=_mean(daily_rank_ic),
                    ic_ir=_ir(daily_ic),
                    rank_ic_ir=_ir(daily_rank_ic),
                    mean_long_short=_mean(daily_long_short),
                    valid_dates=valid_dates,
                    total_dates=total_dates,
                    coverage=float(valid_dates / total_dates) if total_dates else 0.0,
                    positive_ic_ratio=(
                        float(sum(value > 0 for value in daily_ic) / len(daily_ic)) if daily_ic else None
                    ),
                )
            )
        selected_objective = objective or QualificationObjective()
        classification, invalid_reasons = selected_objective.classify(tuple(metrics))
        layer_analysis = build_layer_analysis(layer_records)
        horizon_decay = build_horizon_decay(metrics, layer_analysis)
        causality_payload = _causality_payload(
            causality, feature_store_sealed=feature_store.sealed, label_store_sealed=label_store.sealed
        )
        if classification == "Passed" and causality_payload["status"] != "passed":
            classification = "Invalid"
            invalid_reasons = tuple((*invalid_reasons, f"causality_{causality_payload['status']}"))
        return FactorRunResult(
            run_contract=run_contract,
            factor_definition=definition,
            metrics=tuple(metrics),
            daily_records=tuple(daily_records),
            layer_records=tuple(layer_records),
            factor_records=tuple(factor_records),
            causality=causality_payload,
            exposure_report=exposure_report,
            layer_analysis=layer_analysis,
            horizon_decay=horizon_decay,
            classification=classification,
            invalid_reasons=invalid_reasons,
        )


__all__ = ["FactorEvaluator", "build_horizon_decay", "build_layer_analysis"]
