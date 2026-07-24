from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import (
    DIRECTION_BUY,
    DIRECTION_NONE,
    DIRECTION_SELL,
    RISK_COL_NEXT_UP_LIMIT_OK,
    SIGNAL_COL_BUY,
    SIGNAL_COL_BUY_RAW,
    SIGNAL_COL_DIRECTION,
    SIGNAL_COL_SELL,
    SIGNAL_COL_SELL_RAW,
)
from core.dataframe_utils import (
    normalize_columns,
    parse_trade_date,
    validate_no_duplicate_dates,
    validate_required_columns,
)
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails
from strategy_library._timing_helpers import resolve_main_limit_percent_for_strategy
from trading.market_rules import infer_limit_percent_series


STRATEGY_META = {
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "pbqr_score_xs",
            "rank_col": "pbqr_rank",
            "pct_col": "pbqr_pct_rank",
            "count_col": "pbqr_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "burst_score_xs",
            "rank_col": "burst_rank",
            "pct_col": "burst_pct_rank",
            "count_col": "burst_rank_count",
            "ascending": False,
        },
    ],
    "market_aggregate_specs": [
        {"source_col": "mf_growth_is_up", "output_col": "pos_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_strong", "output_col": "strong_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_limit_like", "output_col": "limit_ratio", "agg": "mean"},
        {"source_col": "mf_growth_ret_5", "output_col": "median_ret_5", "agg": "median"},
        {"source_col": "mf_growth_ret_20", "output_col": "median_ret_20", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}


STRATEGY_SEMANTICS = {
    "style": "post_burst_hybrid_reclaim",
    "holding_period": "1-5 trading days",
    "market": "A-share growth boards",
    "timeframe": "daily",
    "core_signal": "combine post-burst high-flag digestion with same-day burst reclaim under supportive breadth",
}


STRATEGY_DESCRIPTION = {
    "entry": (
        "A recent sponsorship bar can be reclaimed through a tight high flag, while selected fresh "
        "burst days are also allowed. Two close-position dead zones are excluded after production-path tuning."
    ),
    "exit": "Two/three-day profit checks, failed-flag stop, moving-average stop, and short time exit.",
    "ranking": "Hybrid post-burst quality and burst sponsorship score with daily cross-sectional ranks.",
    "data": "Uses only OHLCV and amount from the local panel; no index DB or money-flow fields are required.",
}


STRATEGY_LIMITS = {
    "max_rolling_window": 120,
    "max_conditions": 80,
}


FEATURE_COLUMNS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "ma120",
    "high20_prev",
    "high60_prev",
    "vol_ma20",
    "amount_ma20",
    "vol_ratio",
    "amount_ratio",
    "gap_pct",
    "dev_ma5",
    "dev_ma10",
    "dev_ma20",
    "ma5_slope3",
    "ma10_slope5",
    "high_prox20",
    "high_prox60",
    "pullback20",
    "pullback60",
    "amount_ratio_5_20",
    "range_ma5",
    "quiet_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "lower_shadow_pct",
    "burst_seed",
    "seed_lookback",
    "seed_ret_1",
    "seed_ret_3",
    "seed_ret_5",
    "seed_close_pos",
    "seed_vol_ratio",
    "seed_power",
    "flag_quality",
    "regime_score",
    "pbqr_score_xs",
    "pbqr_score",
    "pbqr_rank",
    "pbqr_pct_rank",
    "burst_score_xs",
    "burst_score",
    "burst_rank",
    "burst_pct_rank",
    "pos_ratio",
    "strong_ratio",
    "limit_ratio",
    "median_ret_5",
    "median_ret_20",
)
MARKET_FEATURE_SOURCE_COLUMNS = (
    "mf_growth_is_up",
    "mf_growth_is_strong",
    "mf_growth_is_limit_like",
    "mf_growth_ret_5",
    "mf_growth_ret_20",
)
MARKET_RANK_SOURCE_COLUMNS = (
    "pbqr_score_xs",
    "burst_score_xs",
)
_PANEL_SORTED_ATTR = "_codex_pbqr_sorted_stock_code_trade_date"


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_shifted_rolling_max(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return (
        shifted.groupby(panel["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .max()
        .reset_index(level=0, drop=True)
    )


def _prepare_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    validate_no_duplicate_dates(out)
    validate_required_columns(out)
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def _add_single_stock_features(df: pd.DataFrame) -> pd.DataFrame:
    prev_close = df["close"].shift(1)
    df["ret_1"] = df["close"] / prev_close - 1.0
    df["ret_2"] = df["close"].pct_change(2)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_10"] = df["close"].pct_change(10)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["prev_ret_1"] = df["ret_1"].shift(1)
    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma120"] = df["close"].rolling(120, min_periods=120).mean()
    df["high20_prev"] = df["high"].shift(1).rolling(20, min_periods=20).max()
    df["high60_prev"] = df["high"].shift(1).rolling(60, min_periods=60).max()
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["amount_ma20"] = df["amount"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["amount_ratio"] = (df["amount"] / df["amount_ma20"]).replace([np.inf, -np.inf], np.nan)
    _add_candle_features(df)
    _add_seed_features(df)
    _add_default_breadth_features(df)
    _add_research_features(df, add_cross_sectional_ranks=False)
    return df


def _add_candle_features(df: pd.DataFrame) -> None:
    candle_range = (df["high"] - df["low"]).replace(0.0, np.nan)
    prev_close = df["close"].shift(1)
    df["range_pct"] = ((df["high"] - df["low"]) / prev_close).replace([np.inf, -np.inf], np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0.0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    df["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)


def _add_seed_features(df: pd.DataFrame) -> None:
    burst_seed = (
        (df["ret_1"].between(0.085, 0.19))
        & (df["close_pos"] >= 0.70)
        & (df["upper_shadow_pct"] <= 0.28)
        & (df["vol_ratio"] >= 1.00)
        & (df["amount_ma20"] >= 3000.0)
    )
    df["burst_seed"] = burst_seed.fillna(False).astype(bool)
    seed_recent = df["burst_seed"].shift(1).rolling(5, min_periods=1).max().fillna(False).astype(bool)
    df["seed_lookback"] = seed_recent
    for col in ("ret_1", "ret_3", "ret_5", "close_pos", "vol_ratio"):
        seed_value = df[col].where(df["burst_seed"])
        df[f"seed_{col}"] = seed_value.shift(1).rolling(5, min_periods=1).max()


def _add_default_breadth_features(df: pd.DataFrame) -> None:
    defaults = {
        "pos_ratio": 0.50,
        "strong_ratio": 0.05,
        "limit_ratio": 0.02,
        "median_ret_5": 0.0,
        "median_ret_20": 0.0,
    }
    for col, value in defaults.items():
        if col not in df.columns:
            df[col] = value


def _stock_group_key(df: pd.DataFrame) -> pd.Series:
    if "stock_code" in df.columns:
        return df["stock_code"]
    return pd.Series("__single__", index=df.index)


def _add_research_features(df: pd.DataFrame, *, add_cross_sectional_ranks: bool) -> None:
    group_key = _stock_group_key(df)
    grouped = df.groupby(group_key, sort=False)
    prev_close = grouped["close"].shift(1)
    df["gap_pct"] = df["open"] / prev_close - 1.0
    df["dev_ma5"] = df["close"] / df["ma5"] - 1.0
    df["dev_ma10"] = df["close"] / df["ma10"] - 1.0
    df["dev_ma20"] = df["close"] / df["ma20"] - 1.0
    df["ma5_slope3"] = df["ma5"] / grouped["ma5"].shift(3) - 1.0
    df["ma10_slope5"] = df["ma10"] / grouped["ma10"].shift(5) - 1.0
    df["high_prox20"] = df["close"] / df["high20_prev"] - 1.0
    df["high_prox60"] = df["close"] / df["high60_prev"] - 1.0
    df["pullback20"] = df["high_prox20"]
    df["pullback60"] = df["high_prox60"]
    df["amount_ratio_5_20"] = (
        grouped["amount"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True) / df["amount_ma20"]
    ).replace([np.inf, -np.inf], np.nan)
    df["range_ma5"] = (
        df["range_pct"].groupby(group_key, sort=False).rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    )
    df["quiet_ratio"] = (df["range_pct"] / df["range_ma5"]).replace([np.inf, -np.inf], np.nan)
    df["seed_power"] = (
        3.0 * df["seed_ret_1"].clip(lower=0.0, upper=0.20)
        + 1.5 * df["seed_ret_3"].clip(lower=0.0, upper=0.45)
        + 1.0 * df["seed_ret_5"].clip(lower=0.0, upper=0.70)
        + 0.6 * df["seed_close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * np.log1p(df["seed_vol_ratio"].clip(lower=0.0, upper=8.0))
    )
    df["flag_quality"] = (
        1.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 1.0 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        - 2.5 * df["range_pct"].clip(lower=0.0, upper=0.12)
        - 0.25 * df["vol_ratio"].clip(lower=0.0, upper=4.0)
        + 0.9 * df["dev_ma10"].clip(lower=-0.08, upper=0.20)
        + 0.8 * df["ma5_slope3"].clip(lower=-0.08, upper=0.12)
    )
    df["regime_score"] = (
        1.0 * df["pos_ratio"].clip(lower=0.0, upper=1.0)
        + 2.2 * df["strong_ratio"].clip(lower=0.0, upper=0.25)
        + 4.0 * df["limit_ratio"].clip(lower=0.0, upper=0.12)
        + 4.0 * df["median_ret_5"].clip(lower=-0.08, upper=0.12)
        + 2.0 * df["median_ret_20"].clip(lower=-0.15, upper=0.25)
    )
    df["pbqr_score_xs"] = (
        1.35 * df["seed_power"].fillna(0.0)
        + 1.20 * df["flag_quality"].fillna(0.0)
        + 0.85 * df["ret_20"].clip(lower=-0.10, upper=0.90).fillna(0.0)
        + 0.45 * df["ret_60"].clip(lower=-0.20, upper=1.80).fillna(0.0)
        - 0.25 * df["amount_ratio"].clip(lower=0.0, upper=6.0).fillna(0.0)
    )
    df["pbqr_score"] = df["pbqr_score_xs"] + 0.40 * df["regime_score"].fillna(0.0)
    df["burst_score_xs"] = (
        5.0 * df["ret_1"].clip(lower=0.0, upper=0.20).fillna(0.0)
        + 2.5 * df["ret_3"].clip(lower=-0.05, upper=0.55).fillna(0.0)
        + 1.8 * df["ret_5"].clip(lower=-0.05, upper=0.80).fillna(0.0)
        + 0.9 * df["ret_20"].clip(lower=-0.10, upper=1.20).fillna(0.0)
        + 0.9 * df["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.35 * np.log1p(df["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
    )
    df["burst_score"] = df["burst_score_xs"] + 0.55 * df["regime_score"].fillna(0.0)
    if add_cross_sectional_ranks:
        df["pbqr_rank"] = df.groupby("trade_date", sort=False)["pbqr_score"].rank(ascending=False, method="first")
        df["pbqr_pct_rank"] = df.groupby("trade_date", sort=False)["pbqr_score"].rank(
            ascending=False,
            pct=True,
            method="first",
        )
        df["burst_rank"] = df.groupby("trade_date", sort=False)["burst_score"].rank(ascending=False, method="first")
        df["burst_pct_rank"] = df.groupby("trade_date", sort=False)["burst_score"].rank(
            ascending=False,
            pct=True,
            method="first",
        )
    else:
        for col in ("pbqr_rank", "pbqr_pct_rank", "burst_rank", "burst_pct_rank"):
            if col not in df.columns:
                df[col] = np.nan


def _add_market_aggregate_source_features(df: pd.DataFrame) -> None:
    code_text = df["stock_code"].astype(str)
    growth_universe = code_text.str.startswith(("300", "301", "688"))
    ret_1 = pd.to_numeric(df["ret_1"], errors="coerce")
    ret_5 = pd.to_numeric(df["ret_5"], errors="coerce")
    ret_20 = pd.to_numeric(df["ret_20"], errors="coerce")
    df["mf_growth_is_up"] = np.where(growth_universe, (ret_1 > 0.0).astype(float), np.nan)
    df["mf_growth_is_strong"] = np.where(growth_universe, (ret_1 > 0.05).astype(float), np.nan)
    df["mf_growth_is_limit_like"] = np.where(growth_universe, (ret_1 > 0.095).astype(float), np.nan)
    df["mf_growth_ret_5"] = ret_5.where(growth_universe)
    df["mf_growth_ret_20"] = ret_20.where(growth_universe)


def _add_panel_breadth_features(out: pd.DataFrame) -> None:
    code_text = out["stock_code"].astype(str)
    growth_universe = code_text.str.startswith(("300", "301", "688"))
    breadth_base = out.loc[growth_universe, ["trade_date", "ret_1", "ret_5", "ret_20"]].copy()
    grouped = breadth_base.groupby("trade_date", sort=False)
    breadth = grouped.agg(
        pos_ratio=("ret_1", lambda s: float((s > 0.0).mean())),
        strong_ratio=("ret_1", lambda s: float((s > 0.05).mean())),
        limit_ratio=("ret_1", lambda s: float((s > 0.095).mean())),
        median_ret_5=("ret_5", "median"),
        median_ret_20=("ret_20", "median"),
    )
    for col in ("pos_ratio", "strong_ratio", "limit_ratio", "median_ret_5", "median_ret_20"):
        out[col] = out["trade_date"].map(breadth[col]).astype(float)


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _prepare_frame(df)
    out = _add_single_stock_features(out)
    _add_market_aggregate_source_features(out)
    return out.loc[:, ["trade_date", "stock_code", *MARKET_RANK_SOURCE_COLUMNS, *MARKET_FEATURE_SOURCE_COLUMNS]].copy()


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(_PANEL_SORTED_ATTR) is True
    out = panel.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    if already_sorted:
        if not isinstance(out.index, pd.RangeIndex):
            out = out.reset_index(drop=True)
    else:
        out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    validate_required_columns(out)
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")

    dup = out.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if bool(dup.any()):
        sample = out.loc[dup, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = close / prev_close - 1.0
    out["ret_2"] = close / grouped["close"].shift(2) - 1.0
    out["ret_3"] = close / grouped["close"].shift(3) - 1.0
    out["ret_5"] = close / grouped["close"].shift(5) - 1.0
    out["ret_10"] = close / grouped["close"].shift(10) - 1.0
    out["ret_20"] = close / grouped["close"].shift(20) - 1.0
    out["ret_60"] = close / grouped["close"].shift(60) - 1.0
    out["prev_ret_1"] = out["ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    out["ma5"] = _group_rolling_mean(grouped, "close", 5)
    out["ma10"] = _group_rolling_mean(grouped, "close", 10)
    out["ma20"] = _group_rolling_mean(grouped, "close", 20)
    out["ma60"] = _group_rolling_mean(grouped, "close", 60)
    out["ma120"] = _group_rolling_mean(grouped, "close", 120)
    out["high20_prev"] = _group_shifted_rolling_max(out, grouped, "high", 20)
    out["high60_prev"] = _group_shifted_rolling_max(out, grouped, "high", 60)
    out["vol_ma20"] = _group_rolling_mean(grouped, "volume", 20)
    out["amount_ma20"] = _group_rolling_mean(grouped, "amount", 20)
    out["vol_ratio"] = (out["volume"] / out["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    out["amount_ratio"] = (out["amount"] / out["amount_ma20"]).replace([np.inf, -np.inf], np.nan)
    _add_candle_features(out)
    _add_seed_features(out)
    _add_market_aggregate_source_features(out)
    _add_panel_breadth_features(out)
    _add_research_features(out, add_cross_sectional_ranks=True)
    out.attrs[_PANEL_SORTED_ATTR] = True
    return out


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    breadth_ok = (
        (df["pos_ratio"] >= 0.42)
        & (df["strong_ratio"] >= 0.018)
        & (df["strong_ratio"] <= 0.22)
        & (df["limit_ratio"] <= 0.18)
        & (df["median_ret_5"] >= -0.06)
        & (df["median_ret_20"] >= -0.12)
    )
    close_pos_band = (
        df["close_pos"].between(0.780, 0.838)
        | df["close_pos"].between(0.864, 0.885)
        | df["close_pos"].between(0.930, 0.960)
    )
    high_flag = (
        breadth_ok
        & df["seed_lookback"].fillna(False).astype(bool)
        & df["ret_1"].between(-0.025, 0.055)
        & (df["range_pct"] <= 0.045)
        & close_pos_band
        & (df["upper_shadow_pct"] <= 0.34)
        & (df["vol_ratio"] <= 1.20)
        & (df["close"] >= df["ma10"] * 0.97)
        & df["ret_20"].between(0.02, 0.90)
        & (df["amount_ma20"] >= 4000.0)
        & (df["pbqr_rank"] <= 8.0)
    )
    burst_reclaim = (
        breadth_ok
        & df["ret_1"].between(0.085, 0.19)
        & (df["ret_3"] >= 0.12)
        & df["ret_5"].between(0.18, 0.72)
        & (df["prev_ret_1"] >= -0.03)
        & (df["close"] > df["high20_prev"] * 0.985)
        & (df["close"] > df["ma10"])
        & (df["ma5"] >= df["ma10"] * 0.995)
        & close_pos_band
        & (df["body_pct"] >= 0.25)
        & (df["upper_shadow_pct"] <= 0.26)
        & (df["vol_ratio"] >= 1.0)
        & (df["amount_ma20"] >= 3500.0)
        & (df["burst_rank"] <= 13.0)
    )
    code_text = df["stock_code"].astype(str)
    growth_board = code_text.str.startswith(("300", "301", "688"))
    buy_cond = (high_flag | burst_reclaim) & growth_board

    recent_buy = buy_cond.groupby(df["stock_code"], sort=False).shift(1, fill_value=False)
    recent_buy = (
        recent_buy.groupby(df["stock_code"], sort=False)
        .rolling(3, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    buy_cond = buy_cond & (recent_buy.fillna(0.0) <= 0.0)

    score = pd.Series(
        np.maximum(
            df["pbqr_score"].to_numpy(dtype="float64", copy=False),
            df["burst_score"].to_numpy(dtype="float64", copy=False) + 1.0,
        ),
        index=df.index,
    )

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(4, fill_value=False)
    take_profit = (df["ret_2"] >= 0.005) | (df["ret_3"] >= 0.065)
    stop_loss = (df["ret_3"] <= -0.055) | (df["close"] < df["ma10"] * 0.965)
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    return buy_bool, sell_cond, score


def _next_open_by_stock(out: pd.DataFrame) -> np.ndarray:
    next_open = np.full(len(out), np.nan, dtype="float64")
    open_arr = out["open"].to_numpy(dtype="float64", copy=False)
    for positions in out.groupby("stock_code", sort=False).indices.values():
        idx = np.asarray(positions, dtype=np.intp)
        if len(idx) > 1:
            next_open[idx[:-1]] = open_arr[idx[1:]]
    return next_open


def _finalize_panel_signals(out: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    buy_raw = pd.Series(buy_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    sell_raw = pd.Series(sell_cond, index=out.index, copy=False).fillna(False).to_numpy(dtype=bool, copy=False)
    next_open = _next_open_by_stock(out)
    close_arr = out["close"].to_numpy(dtype="float64", copy=True)
    close_arr[close_arr == 0.0] = np.nan
    next_open_chg_pct = (next_open / close_arr - 1.0) * 100.0
    name_series = out["stock_name"] if "stock_name" in out.columns else None
    limit_pct = infer_limit_percent_series(
        out["stock_code"].astype(str),
        base_main_pct=resolve_main_limit_percent_for_strategy(),
        name_series=name_series,
    ).to_numpy(dtype="float64", copy=False)
    next_up_limit_ok = next_open_chg_pct < limit_pct
    buy_trade = np.logical_and(buy_raw, next_up_limit_ok)

    out[RISK_COL_NEXT_UP_LIMIT_OK] = next_up_limit_ok
    out[SIGNAL_COL_BUY_RAW] = buy_raw
    out[SIGNAL_COL_SELL_RAW] = sell_raw
    out[SIGNAL_COL_BUY] = buy_trade
    out[SIGNAL_COL_SELL] = sell_raw
    direction = np.full(len(out), DIRECTION_NONE, dtype=object)
    direction[buy_trade] = DIRECTION_BUY
    direction[sell_raw] = DIRECTION_SELL
    out[SIGNAL_COL_DIRECTION] = direction
    return out


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if not all(col in panel.columns for col in FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    if panel.attrs.get(_PANEL_SORTED_ATTR) is True:
        out = panel.copy()
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out = _finalize_panel_signals(out, buy_cond, sell_cond)
    keep_cols = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "score",
        RISK_COL_NEXT_UP_LIMIT_OK,
        SIGNAL_COL_BUY_RAW,
        SIGNAL_COL_SELL_RAW,
        SIGNAL_COL_BUY,
        SIGNAL_COL_SELL,
        SIGNAL_COL_DIRECTION,
    ]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_PANEL_SORTED_ATTR] = True
    return result


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    """Post-burst high-flag strategy; all shifts/rolling run after trade_date sorting."""
    out = _prepare_frame(df)
    if not all(col in out.columns for col in FEATURE_COLUMNS):
        out = _add_single_stock_features(out)
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    # === SIGNAL BLOCK BEGIN (DO NOT EDIT) ===
    out = apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])
    # === SIGNAL BLOCK END ===

    return out


Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    strategy_semantics=STRATEGY_SEMANTICS,
    strategy_description=STRATEGY_DESCRIPTION,
    strategy_limits=STRATEGY_LIMITS,
    build_market_features=build_market_features,
    build_panel_features=build_panel_features,
    build_panel_signals=build_panel_signals,
)
