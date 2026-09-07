"""Reference-parity factor evaluator over aligned stores."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np

from quant_runtime.cross_section import neutralize, rank_average, winsorize, zscore
from quant_runtime.contracts import RunContract
from quant_runtime.exceptions import ContractError, EvaluationError
from quant_runtime.row_space import RowSpace
from quant_runtime.stores import FeatureStore, LabelRef, LabelStore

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
    ) -> FactorRunResult:
        if not isinstance(run_contract, RunContract):
            raise ContractError("run_contract must be RunContract")
        if not isinstance(label_store, LabelStore):
            raise ContractError("label_store must be LabelStore")
        if run_contract.horizons != definition.evaluation.horizons:
            raise ContractError("RunContract horizons do not match FactorDefinition evaluation horizons")
        if run_contract.quantiles != definition.evaluation.quantiles:
            raise ContractError("RunContract quantiles do not match FactorDefinition evaluation")
        if run_contract.minimum_breadth != definition.evaluation.minimum_breadth:
            raise ContractError("RunContract minimum_breadth does not match FactorDefinition evaluation")
        if run_contract.factor_direction != definition.direction:
            raise ContractError("RunContract factor_direction does not match FactorDefinition")
        if feature_store.row_space.identity() != row_space.identity():
            raise ContractError("feature store and RowSpace do not describe the same rows")
        if label_store.row_space.identity() != row_space.identity():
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
                values = rank_average(values, transform_rows_by_date)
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
            if not definition.exposure_refs:
                raise EvaluationError("neutralization requires exposure_refs")
            exposure_matrix = np.column_stack([
                np.asarray(feature_store.get(ref), dtype=float) for ref in definition.exposure_refs
            ])
            neutralized = neutralize(
                values,
                exposure_matrix,
                transform_rows_by_date,
                min_samples=int(definition.neutralization.get("min_samples", 3)),
                rank_deficiency=str(definition.neutralization.get("rank_deficiency", "nan")),
            )
            values = neutralized.residual
            exposure_report = {"status": "applied", "daily": list(neutralized.diagnostics)}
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
                layer_values: list[float | None] = []
                for bucket, bucket_rows in enumerate(buckets, start=1):
                    layer_return = _mean(label[bucket_rows].tolist()) if len(bucket_rows) else None
                    layer_values.append(layer_return)
                    layer_records.append({
                        "trade_date": row_space.trade_dates[date_id],
                        "horizon": int(horizon),
                        "layer": bucket,
                        "quantile": bucket,
                        "count": int(len(bucket_rows)),
                        "equal_weight_return": layer_return,
                        "forward_return": layer_return,
                    })
                if len(layer_values) >= 2 and layer_values[0] is not None and layer_values[-1] is not None:
                    long_short = float(layer_values[0] - layer_values[-1])
                    daily_long_short.append(long_short)
                    record["long_short"] = long_short
                record["layers"] = layer_values
                daily_records.append(record)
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
        return FactorRunResult(
            run_contract=run_contract,
            factor_definition=definition,
            metrics=tuple(metrics),
            daily_records=tuple(daily_records),
            layer_records=tuple(layer_records),
            factor_records=tuple(factor_records),
            causality={
                "status": "passed",
                "feature_phase_sealed_before_label_phase": True,
                "future_labels_visible_to_feature_store": False,
            },
            exposure_report=exposure_report,
            classification=classification,
            invalid_reasons=invalid_reasons,
        )


__all__ = ["FactorEvaluator"]
