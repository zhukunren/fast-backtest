from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _evaluate_daily_rankic(
    group: pd.DataFrame,
    *,
    factor_col: str,
    ret_col: str,
    min_cross_section_size: int,
    direction: str,
) -> tuple[float | None, int]:
    valid = group[[factor_col, ret_col]].dropna()
    count = int(len(valid))
    if count < min_cross_section_size:
        return None, count
    if int(valid[factor_col].nunique()) < 2 or int(valid[ret_col].nunique()) < 2:
        return None, count
    rankic = valid[factor_col].corr(valid[ret_col], method="spearman")
    if pd.isna(rankic):
        return None, count
    if direction == "lower_better":
        rankic = -rankic
    return float(rankic), count


def _assign_quantiles(
    group: pd.DataFrame,
    *,
    factor_col: str,
    quantiles: int,
    direction: str,
) -> pd.Series:
    valid = pd.to_numeric(group[factor_col], errors="coerce")
    if direction == "lower_better":
        valid = -valid
    rank_pct = valid.rank(method="first", pct=True)
    quantile = np.ceil(rank_pct * float(quantiles))
    quantile = pd.Series(quantile, index=group.index).clip(lower=1, upper=quantiles)
    return quantile.astype("Int64")


def _evaluate_quantile_profile(
    group: pd.DataFrame,
    *,
    factor_col: str,
    ret_col: str,
    quantiles: int,
    direction: str,
    min_cross_section_size: int,
) -> tuple[list[dict[str, Any]], float | None, float | None]:
    valid = group[[factor_col, ret_col]].dropna().copy()
    if int(len(valid)) < max(min_cross_section_size, quantiles):
        return [], None, None
    valid["quantile"] = _assign_quantiles(
        valid,
        factor_col=factor_col,
        quantiles=quantiles,
        direction=direction,
    )
    valid = valid.dropna(subset=["quantile"])
    if valid.empty:
        return [], None, None

    means = (
        valid.groupby("quantile", sort=True)[ret_col]
        .mean()
        .reset_index()
        .rename(columns={ret_col: "mean_forward_return"})
    )
    rows: list[dict[str, Any]] = []
    for _, row in means.iterrows():
        rows.append(
            {
                "quantile": int(row["quantile"]),
                "mean_forward_return": float(row["mean_forward_return"]),
            }
        )
    if means.empty:
        return rows, None, None

    top_val = float(means["mean_forward_return"].iloc[-1])
    bottom_val = float(means["mean_forward_return"].iloc[0])
    spread = top_val - bottom_val
    monotonicity = None
    if int(len(means)) >= 2 and int(means["mean_forward_return"].nunique()) >= 2:
        monotonicity = means["quantile"].corr(means["mean_forward_return"], method="spearman")
        if pd.isna(monotonicity):
            monotonicity = None
    return rows, float(spread), float(monotonicity) if monotonicity is not None else None


def evaluate_factor_panel(
    panel_df: pd.DataFrame,
    *,
    factor_col: str = "factor_score",
    horizons: tuple[int, ...] = (1, 5, 10, 20),
    quantiles: int = 5,
    min_cross_section_size: int = 5,
    direction: str = "higher_better",
) -> tuple[dict[str, Any], dict[str, pd.DataFrame]]:
    if not isinstance(panel_df, pd.DataFrame) or panel_df.empty:
        return {
            "row_count": 0,
            "coverage_ratio": 0.0,
            "date_count": 0,
            "factor_column": factor_col,
            "horizons": {},
        }, {
            "daily_rankic": pd.DataFrame(),
            "quantile_returns": pd.DataFrame(),
        }

    panel = panel_df.copy()
    panel = panel.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)
    panel[factor_col] = pd.to_numeric(panel[factor_col], errors="coerce")

    coverage_ratio = float(panel[factor_col].notna().mean()) if len(panel) > 0 else 0.0
    date_count = int(panel["trade_date"].nunique())

    horizon_summary: dict[str, Any] = {}
    daily_rankic_rows: list[dict[str, Any]] = []
    quantile_rows: list[dict[str, Any]] = []

    for horizon in horizons:
        ret_col = f"fwd_return_{int(horizon)}d"
        if ret_col not in panel.columns:
            continue
        rankic_values: list[float] = []
        spread_values: list[float] = []
        monotonicity_values: list[float] = []
        sample_days = 0

        for trade_date, group in panel.groupby("trade_date", sort=False):
            rankic, valid_count = _evaluate_daily_rankic(
                group,
                factor_col=factor_col,
                ret_col=ret_col,
                min_cross_section_size=min_cross_section_size,
                direction=direction,
            )
            if rankic is not None:
                sample_days += 1
                rankic_values.append(rankic)
                daily_rankic_rows.append(
                    {
                        "trade_date": pd.Timestamp(trade_date).strftime("%Y-%m-%d"),
                        "horizon": int(horizon),
                        "rankic": float(rankic),
                        "valid_count": int(valid_count),
                    }
                )

            q_rows, spread, monotonicity = _evaluate_quantile_profile(
                group,
                factor_col=factor_col,
                ret_col=ret_col,
                quantiles=quantiles,
                direction=direction,
                min_cross_section_size=min_cross_section_size,
            )
            for item in q_rows:
                item["trade_date"] = pd.Timestamp(trade_date).strftime("%Y-%m-%d")
                item["horizon"] = int(horizon)
                quantile_rows.append(item)
            if spread is not None:
                spread_values.append(float(spread))
            if monotonicity is not None:
                monotonicity_values.append(float(monotonicity))

        rankic_mean = float(np.mean(rankic_values)) if rankic_values else 0.0
        rankic_std = float(np.std(rankic_values, ddof=0)) if rankic_values else 0.0
        icir = rankic_mean / rankic_std if rankic_std > 0 else 0.0
        positive_ratio = float(np.mean(np.array(rankic_values) > 0.0)) if rankic_values else 0.0
        horizon_summary[str(int(horizon))] = {
            "rankic_mean": float(rankic_mean),
            "rankic_std": float(rankic_std),
            "icir": float(icir),
            "positive_ratio": float(positive_ratio),
            "sample_days": int(sample_days),
            "quantile_spread_mean": float(np.mean(spread_values)) if spread_values else 0.0,
            "monotonicity_mean": float(np.mean(monotonicity_values)) if monotonicity_values else 0.0,
        }

    return {
        "row_count": int(len(panel)),
        "coverage_ratio": float(coverage_ratio),
        "date_count": int(date_count),
        "factor_column": factor_col,
        "horizons": horizon_summary,
    }, {
        "daily_rankic": pd.DataFrame(daily_rankic_rows),
        "quantile_returns": pd.DataFrame(quantile_rows),
    }
