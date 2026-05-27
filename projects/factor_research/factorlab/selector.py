from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .schema import FactorRegistryEntry


def choose_primary_horizon(horizons: Iterable[int | str]) -> str:
    values: list[int] = []
    for item in horizons:
        try:
            value = int(item)
        except Exception:
            continue
        if value > 0:
            values.append(value)
    if not values:
        return ""
    unique = sorted(set(values))
    if 5 in unique:
        return "5"
    return str(unique[0])


def _get_validation_metric(summary: dict[str, Any], *, primary_horizon: str, metric: str) -> float:
    splits = dict(summary.get("splits") or {})
    validation = dict(splits.get("validation") or {})
    horizons = dict(validation.get("horizons") or {})
    horizon_summary = dict(horizons.get(str(primary_horizon)) or {})
    try:
        return float(horizon_summary.get(metric, 0.0) or 0.0)
    except Exception:
        return 0.0


def evaluate_factor_quality_gates(
    summary: dict[str, Any],
    *,
    min_validation_rankic: float = 0.0,
    min_validation_icir: float = 0.0,
    min_coverage_ratio: float = 0.0,
    max_corr_with_pool: float = 0.95,
) -> dict[str, Any]:
    overall = dict(summary.get("overall") or {})
    splits = dict(summary.get("splits") or {})
    validation = dict(splits.get("validation") or {})
    primary_horizon = str(summary.get("primary_horizon") or choose_primary_horizon(summary.get("horizons") or ()))

    coverage_ratio = validation.get("coverage_ratio", overall.get("coverage_ratio", summary.get("coverage_ratio", 0.0)))
    try:
        coverage_ratio = float(coverage_ratio)
    except Exception:
        coverage_ratio = 0.0

    validation_rankic = _get_validation_metric(summary, primary_horizon=primary_horizon, metric="rankic_mean")
    validation_icir = _get_validation_metric(summary, primary_horizon=primary_horizon, metric="icir")

    pool_corr = dict(summary.get("correlation_with_pool") or {}).get("max_abs_spearman", 0.0)
    try:
        pool_corr = float(pool_corr)
    except Exception:
        pool_corr = 0.0

    failures: list[str] = []
    if coverage_ratio < float(min_coverage_ratio):
        failures.append(
            f"coverage_ratio_below_threshold: value={coverage_ratio:.6f} threshold={float(min_coverage_ratio):.6f}"
        )
    if validation_rankic < float(min_validation_rankic):
        failures.append(
            f"validation_rankic_below_threshold: value={validation_rankic:.6f} threshold={float(min_validation_rankic):.6f}"
        )
    if validation_icir < float(min_validation_icir):
        failures.append(
            f"validation_icir_below_threshold: value={validation_icir:.6f} threshold={float(min_validation_icir):.6f}"
        )
    if pool_corr > float(max_corr_with_pool):
        failures.append(
            f"corr_with_pool_above_threshold: value={pool_corr:.6f} threshold={float(max_corr_with_pool):.6f}"
        )

    return {
        "passed": not failures,
        "failures": failures,
        "primary_horizon": primary_horizon,
        "checks": {
            "coverage_ratio": {
                "value": coverage_ratio,
                "threshold": float(min_coverage_ratio),
            },
            "validation_rankic": {
                "value": validation_rankic,
                "threshold": float(min_validation_rankic),
            },
            "validation_icir": {
                "value": validation_icir,
                "threshold": float(min_validation_icir),
            },
            "corr_with_pool": {
                "value": pool_corr,
                "threshold": float(max_corr_with_pool),
            },
        },
    }


def estimate_factor_pool_correlation(
    panel_df: pd.DataFrame,
    *,
    registry_entries: Iterable[FactorRegistryEntry],
    candidate_ref: str = "",
    factor_col: str = "factor_score",
    artifact_key: str = "panel_csv",
    min_overlap: int = 30,
) -> dict[str, Any]:
    if not isinstance(panel_df, pd.DataFrame) or panel_df.empty or factor_col not in panel_df.columns:
        return {
            "compared_factor_count": 0,
            "max_abs_spearman": 0.0,
            "most_similar_factor_ref": "",
            "most_similar_factor_name": "",
            "overlap_rows": 0,
        }

    candidate = panel_df.loc[:, ["trade_date", "stock_code", factor_col]].copy()
    candidate["trade_date"] = pd.to_datetime(candidate["trade_date"], errors="raise").dt.normalize()
    candidate[factor_col] = pd.to_numeric(candidate[factor_col], errors="coerce")

    compared_factor_count = 0
    best_abs_corr = 0.0
    best_ref = ""
    best_name = ""
    best_overlap = 0

    for entry in registry_entries:
        if candidate_ref and str(entry.factor_ref) == str(candidate_ref):
            continue

        artifact_raw = str(entry.artifacts.get(artifact_key, "") or "").strip()
        if not artifact_raw:
            continue
        artifact_path = Path(artifact_raw)
        if not artifact_path.is_absolute():
            artifact_path = artifact_path.resolve()
        if not artifact_path.exists():
            continue

        ref_df = pd.read_csv(artifact_path)
        if not {"trade_date", "stock_code", "factor_score"}.issubset(ref_df.columns):
            continue

        ref_df = ref_df.loc[:, ["trade_date", "stock_code", "factor_score"]].copy()
        ref_df["trade_date"] = pd.to_datetime(ref_df["trade_date"], errors="raise").dt.normalize()
        ref_df["factor_score"] = pd.to_numeric(ref_df["factor_score"], errors="coerce")

        merged = candidate.merge(
            ref_df.rename(columns={"factor_score": "pool_factor_score"}),
            on=["trade_date", "stock_code"],
            how="inner",
            sort=False,
        )
        valid = merged[[factor_col, "pool_factor_score"]].dropna()
        if int(len(valid)) < int(min_overlap):
            continue
        if int(valid[factor_col].nunique()) < 2 or int(valid["pool_factor_score"].nunique()) < 2:
            continue

        corr = valid[factor_col].corr(valid["pool_factor_score"], method="spearman")
        if pd.isna(corr):
            continue

        compared_factor_count += 1
        abs_corr = abs(float(corr))
        if abs_corr > best_abs_corr:
            best_abs_corr = abs_corr
            best_ref = str(entry.factor_ref)
            best_name = str(entry.factor_name)
            best_overlap = int(len(valid))

    return {
        "compared_factor_count": int(compared_factor_count),
        "max_abs_spearman": float(best_abs_corr),
        "most_similar_factor_ref": best_ref,
        "most_similar_factor_name": best_name,
        "overlap_rows": int(best_overlap),
    }
