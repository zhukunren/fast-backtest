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
    tables = compute_factor_evaluation_tables(
        panel_df,
        factor_col=factor_col,
        horizons=horizons,
        quantiles=quantiles,
        min_cross_section_size=min_cross_section_size,
        direction=direction,
    )
    summary = summarize_factor_evaluation(
        tables["panel"],
        daily_rankic=tables["daily_rankic"],
        daily_quantile_profile=tables["daily_quantile_profile"],
        factor_col=factor_col,
        horizons=horizons,
    )
    return summary, {
        "daily_rankic": tables["daily_rankic"],
        "quantile_returns": tables["quantile_returns"],
    }


def evaluate_factor_panel_splits(
    panel_df: pd.DataFrame,
    *,
    split_boundaries: dict[str, str],
    factor_col: str = "factor_score",
    horizons: tuple[int, ...] = (1, 5, 10, 20),
    quantiles: int = 5,
    min_cross_section_size: int = 5,
    direction: str = "higher_better",
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, pd.DataFrame]]:
    tables = compute_factor_evaluation_tables(
        panel_df,
        factor_col=factor_col,
        horizons=horizons,
        quantiles=quantiles,
        min_cross_section_size=min_cross_section_size,
        direction=direction,
    )
    panel = tables["panel"]
    daily_rankic = tables["daily_rankic"]
    quantile_returns = tables["quantile_returns"]
    daily_quantile_profile = tables["daily_quantile_profile"]

    overall_summary = summarize_factor_evaluation(
        panel,
        daily_rankic=daily_rankic,
        daily_quantile_profile=daily_quantile_profile,
        factor_col=factor_col,
        horizons=horizons,
    )
    artifact_tables = {
        "overall_daily_rankic": daily_rankic,
        "overall_quantile_returns": quantile_returns,
    }

    train_end = pd.to_datetime(split_boundaries["train_end_time"], errors="raise").normalize()
    validation_end = pd.to_datetime(split_boundaries["validation_end_time"], errors="raise").normalize()
    split_masks = {
        "train": panel["trade_date"] <= train_end,
        "validation": (panel["trade_date"] > train_end) & (panel["trade_date"] <= validation_end),
        "test": panel["trade_date"] > validation_end,
    }
    split_summaries: dict[str, dict[str, Any]] = {}
    for split_name, panel_mask in split_masks.items():
        split_panel = panel.loc[panel_mask].copy()
        split_rankic = _filter_daily_table(daily_rankic, split_panel)
        split_quantile = _filter_daily_table(quantile_returns, split_panel)
        split_profile = _filter_daily_table(daily_quantile_profile, split_panel)
        split_summaries[split_name] = summarize_factor_evaluation(
            split_panel,
            daily_rankic=split_rankic,
            daily_quantile_profile=split_profile,
            factor_col=factor_col,
            horizons=horizons,
        )
        artifact_tables[f"{split_name}_daily_rankic"] = split_rankic
        artifact_tables[f"{split_name}_quantile_returns"] = split_quantile

    return overall_summary, split_summaries, artifact_tables


def compute_factor_evaluation_tables(
    panel_df: pd.DataFrame,
    *,
    factor_col: str = "factor_score",
    horizons: tuple[int, ...] = (1, 5, 10, 20),
    quantiles: int = 5,
    min_cross_section_size: int = 5,
    direction: str = "higher_better",
) -> dict[str, pd.DataFrame]:
    if not isinstance(panel_df, pd.DataFrame) or panel_df.empty:
        return {
            "panel": pd.DataFrame(),
            "daily_rankic": pd.DataFrame(),
            "quantile_returns": pd.DataFrame(),
            "daily_quantile_profile": pd.DataFrame(),
        }

    panel = panel_df.copy()
    panel = panel.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)
    panel["trade_date"] = pd.to_datetime(panel["trade_date"], errors="raise").dt.normalize()
    panel[factor_col] = pd.to_numeric(panel[factor_col], errors="coerce")
    for horizon in horizons:
        ret_col = f"fwd_return_{int(horizon)}d"
        if ret_col in panel.columns:
            panel[ret_col] = pd.to_numeric(panel[ret_col], errors="coerce")

    daily_rankic_frames: list[pd.DataFrame] = []
    quantile_frames: list[pd.DataFrame] = []
    profile_frames: list[pd.DataFrame] = []

    for horizon in horizons:
        ret_col = f"fwd_return_{int(horizon)}d"
        if ret_col not in panel.columns:
            continue
        daily_rankic_frames.append(
            _compute_daily_rankic_table(
                panel,
                factor_col=factor_col,
                ret_col=ret_col,
                horizon=int(horizon),
                min_cross_section_size=min_cross_section_size,
                direction=direction,
            )
        )
        quantile_df, profile_df = _compute_quantile_tables(
            panel,
            factor_col=factor_col,
            ret_col=ret_col,
            horizon=int(horizon),
            quantiles=quantiles,
            min_cross_section_size=min_cross_section_size,
            direction=direction,
        )
        quantile_frames.append(quantile_df)
        profile_frames.append(profile_df)

    return {
        "panel": panel,
        "daily_rankic": _concat_or_empty(daily_rankic_frames),
        "quantile_returns": _concat_or_empty(quantile_frames),
        "daily_quantile_profile": _concat_or_empty(profile_frames),
    }


def summarize_factor_evaluation(
    panel: pd.DataFrame,
    *,
    daily_rankic: pd.DataFrame,
    daily_quantile_profile: pd.DataFrame,
    factor_col: str,
    horizons: tuple[int, ...],
) -> dict[str, Any]:
    if not isinstance(panel, pd.DataFrame) or panel.empty:
        return {
            "row_count": 0,
            "coverage_ratio": 0.0,
            "date_count": 0,
            "factor_column": factor_col,
            "horizons": {},
        }

    coverage_ratio = float(panel[factor_col].notna().mean()) if len(panel) > 0 else 0.0
    date_count = int(panel["trade_date"].nunique())
    horizon_summary: dict[str, Any] = {}

    for horizon in horizons:
        ret_col = f"fwd_return_{int(horizon)}d"
        if ret_col not in panel.columns:
            continue
        rankic_values = _numeric_values_for_horizon(daily_rankic, horizon=int(horizon), column="rankic")
        spread_values = _numeric_values_for_horizon(
            daily_quantile_profile,
            horizon=int(horizon),
            column="quantile_spread",
        )
        monotonicity_values = _numeric_values_for_horizon(
            daily_quantile_profile,
            horizon=int(horizon),
            column="monotonicity",
        )
        rankic_mean = float(np.mean(rankic_values)) if len(rankic_values) else 0.0
        rankic_std = float(np.std(rankic_values, ddof=0)) if len(rankic_values) else 0.0
        icir = rankic_mean / rankic_std if rankic_std > 0 else 0.0
        positive_ratio = float(np.mean(rankic_values > 0.0)) if len(rankic_values) else 0.0
        horizon_summary[str(int(horizon))] = {
            "rankic_mean": float(rankic_mean),
            "rankic_std": float(rankic_std),
            "icir": float(icir),
            "positive_ratio": float(positive_ratio),
            "sample_days": int(len(rankic_values)),
            "quantile_spread_mean": float(np.mean(spread_values)) if len(spread_values) else 0.0,
            "monotonicity_mean": float(np.mean(monotonicity_values)) if len(monotonicity_values) else 0.0,
        }

    return {
        "row_count": int(len(panel)),
        "coverage_ratio": float(coverage_ratio),
        "date_count": int(date_count),
        "factor_column": factor_col,
        "horizons": horizon_summary,
    }


def _compute_daily_rankic_table(
    panel: pd.DataFrame,
    *,
    factor_col: str,
    ret_col: str,
    horizon: int,
    min_cross_section_size: int,
    direction: str,
) -> pd.DataFrame:
    valid = panel.loc[:, ["trade_date", factor_col, ret_col]].dropna().copy()
    if valid.empty:
        return pd.DataFrame(columns=["trade_date", "horizon", "rankic", "valid_count"])

    valid["__factor_rank"] = valid.groupby("trade_date", sort=False)[factor_col].rank(method="average")
    valid["__return_rank"] = valid.groupby("trade_date", sort=False)[ret_col].rank(method="average")
    valid["__x2"] = valid["__factor_rank"] * valid["__factor_rank"]
    valid["__y2"] = valid["__return_rank"] * valid["__return_rank"]
    valid["__xy"] = valid["__factor_rank"] * valid["__return_rank"]

    stats = valid.groupby("trade_date", sort=False).agg(
        valid_count=(factor_col, "size"),
        sum_x=("__factor_rank", "sum"),
        sum_y=("__return_rank", "sum"),
        sum_x2=("__x2", "sum"),
        sum_y2=("__y2", "sum"),
        sum_xy=("__xy", "sum"),
    )
    n = stats["valid_count"].astype(float)
    numerator = n * stats["sum_xy"] - stats["sum_x"] * stats["sum_y"]
    denom_x = n * stats["sum_x2"] - stats["sum_x"] * stats["sum_x"]
    denom_y = n * stats["sum_y2"] - stats["sum_y"] * stats["sum_y"]
    denominator = np.sqrt(denom_x * denom_y)
    rankic = numerator / denominator.replace(0.0, np.nan)
    if direction == "lower_better":
        rankic = -rankic

    out = stats.loc[:, ["valid_count"]].copy()
    out["rankic"] = rankic
    out = out.loc[(out["valid_count"] >= int(min_cross_section_size)) & out["rankic"].notna()].reset_index()
    if out.empty:
        return pd.DataFrame(columns=["trade_date", "horizon", "rankic", "valid_count"])
    out["horizon"] = int(horizon)
    out["rankic"] = out["rankic"].astype(float)
    out["valid_count"] = out["valid_count"].astype(int)
    return out.loc[:, ["trade_date", "horizon", "rankic", "valid_count"]]


def _compute_quantile_tables(
    panel: pd.DataFrame,
    *,
    factor_col: str,
    ret_col: str,
    horizon: int,
    quantiles: int,
    min_cross_section_size: int,
    direction: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    valid = panel.loc[:, ["trade_date", factor_col, ret_col]].dropna().copy()
    if valid.empty:
        return _empty_quantile_returns(), _empty_quantile_profile()

    eligible_min = max(int(min_cross_section_size), int(quantiles))
    counts = valid.groupby("trade_date", sort=False).size()
    eligible_dates = counts.loc[counts >= eligible_min].index
    if len(eligible_dates) == 0:
        return _empty_quantile_returns(), _empty_quantile_profile()
    valid = valid.loc[valid["trade_date"].isin(eligible_dates)].copy()

    valid["__factor_for_quantile"] = pd.to_numeric(valid[factor_col], errors="coerce")
    if direction == "lower_better":
        valid["__factor_for_quantile"] = -valid["__factor_for_quantile"]
    rank_pct = valid.groupby("trade_date", sort=False)["__factor_for_quantile"].rank(method="first", pct=True)
    valid["quantile"] = np.ceil(rank_pct * float(quantiles)).clip(lower=1, upper=int(quantiles)).astype(int)

    means = (
        valid.groupby(["trade_date", "quantile"], sort=True)[ret_col]
        .mean()
        .reset_index()
        .rename(columns={ret_col: "mean_forward_return"})
    )
    if means.empty:
        return _empty_quantile_returns(), _empty_quantile_profile()
    means["horizon"] = int(horizon)
    quantile_returns = means.loc[:, ["trade_date", "horizon", "quantile", "mean_forward_return"]].copy()

    profile = _compute_daily_quantile_profile(means, horizon=int(horizon))
    return quantile_returns, profile


def _compute_daily_quantile_profile(means: pd.DataFrame, *, horizon: int) -> pd.DataFrame:
    sorted_means = means.sort_values(["trade_date", "quantile"], kind="mergesort").reset_index(drop=True)
    grouped = sorted_means.groupby("trade_date", sort=False)
    spread = grouped["mean_forward_return"].agg(lambda values: float(values.iloc[-1] - values.iloc[0]))

    corr_base = sorted_means.loc[:, ["trade_date", "quantile", "mean_forward_return"]].copy()
    corr_base["__x"] = corr_base.groupby("trade_date", sort=False)["quantile"].rank(method="average")
    corr_base["__y"] = corr_base.groupby("trade_date", sort=False)["mean_forward_return"].rank(method="average")
    corr_base["__x2"] = corr_base["__x"] * corr_base["__x"]
    corr_base["__y2"] = corr_base["__y"] * corr_base["__y"]
    corr_base["__xy"] = corr_base["__x"] * corr_base["__y"]
    stats = corr_base.groupby("trade_date", sort=False).agg(
        count=("__x", "size"),
        y_nunique=("__y", "nunique"),
        sum_x=("__x", "sum"),
        sum_y=("__y", "sum"),
        sum_x2=("__x2", "sum"),
        sum_y2=("__y2", "sum"),
        sum_xy=("__xy", "sum"),
    )
    n = stats["count"].astype(float)
    numerator = n * stats["sum_xy"] - stats["sum_x"] * stats["sum_y"]
    denom_x = n * stats["sum_x2"] - stats["sum_x"] * stats["sum_x"]
    denom_y = n * stats["sum_y2"] - stats["sum_y"] * stats["sum_y"]
    denominator = np.sqrt(denom_x * denom_y)
    monotonicity = numerator / denominator.replace(0.0, np.nan)
    monotonicity = monotonicity.where((stats["count"] >= 2) & (stats["y_nunique"] >= 2))

    out = pd.DataFrame(
        {
            "trade_date": spread.index,
            "horizon": int(horizon),
            "quantile_spread": spread.to_numpy(dtype=float),
            "monotonicity": monotonicity.reindex(spread.index).to_numpy(dtype=float),
        }
    )
    return out


def _concat_or_empty(frames: list[pd.DataFrame]) -> pd.DataFrame:
    non_empty = [frame for frame in frames if isinstance(frame, pd.DataFrame) and not frame.empty]
    if not non_empty:
        return pd.DataFrame()
    return pd.concat(non_empty, ignore_index=True)


def _empty_quantile_returns() -> pd.DataFrame:
    return pd.DataFrame(columns=["trade_date", "horizon", "quantile", "mean_forward_return"])


def _empty_quantile_profile() -> pd.DataFrame:
    return pd.DataFrame(columns=["trade_date", "horizon", "quantile_spread", "monotonicity"])


def _numeric_values_for_horizon(table: pd.DataFrame, *, horizon: int, column: str) -> np.ndarray:
    if not isinstance(table, pd.DataFrame) or table.empty or column not in table.columns or "horizon" not in table.columns:
        return np.array([], dtype=float)
    values = pd.to_numeric(table.loc[table["horizon"] == int(horizon), column], errors="coerce").dropna()
    return values.to_numpy(dtype=float)


def _filter_daily_table(table: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(table, pd.DataFrame) or table.empty or panel.empty or "trade_date" not in table.columns:
        return table.iloc[0:0].copy() if isinstance(table, pd.DataFrame) else pd.DataFrame()
    dates = set(pd.to_datetime(panel["trade_date"], errors="raise").dt.normalize().unique())
    trade_dates = pd.to_datetime(table["trade_date"], errors="raise").dt.normalize()
    return table.loc[trade_dates.isin(dates)].copy()
