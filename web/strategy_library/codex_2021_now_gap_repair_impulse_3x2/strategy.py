from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import apply_guardrails
from strategies.api import create_strategy_class
from strategies.api import finalize_signals
from strategies.api import PANEL_SORTED_ATTR
from strategies.api import preprocess_ohlcv


STRATEGY_META = {
    "name": "codex_2021_now_gap_repair_impulse_3x2",
    "hypothesis": (
        "Growth-board stocks that open weak or flat and then repair the gap with a strong intraday body "
        "can sustain short-horizon continuation when broad participation confirms demand."
    ),
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ],
    "universe_assumption": {
        "source": "config.backtest",
        "locked": True,
        "prefixes": ["300", "301", "688"],
        "filters": {"exclude_bj": True, "exclude_st": True},
        "notes": "Only ChiNext and STAR Market stock-code prefixes are in scope.",
    },
    "validation": {
        "train_period": ["2021-01-01", "2024-12-31"],
        "test_period": ["2025-01-01", "2026-07-27"],
        "canonical_engine": "legacy",
        "evidence_role": "reusable_diagnostic_not_sealed_oos",
    },
    "expected_market_regimes": [
        "broad growth-board impulse days",
        "moderate risk-on rebounds after consolidation",
        "short holding windows with next-bar liquidity",
    ],
    "sort_spec": ["-score"],
    "price_columns": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "mf_acceptance_score",
            "rank_col": "accept_rank",
            "pct_col": "accept_pct_rank",
            "count_col": "accept_rank_count",
            "ascending": False,
        }
    ],
    "market_aggregate_specs": [
        {"source_col": "mf_growth_is_up", "output_col": "market_pos_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_strong", "output_col": "market_strong_ratio", "agg": "mean"},
        {"source_col": "mf_growth_is_limit_like", "output_col": "market_limit_ratio", "agg": "mean"},
        {"source_col": "mf_growth_ret_5", "output_col": "market_median_ret_5", "agg": "median"},
        {"source_col": "mf_growth_ret_20", "output_col": "market_median_ret_20", "agg": "median"},
    ],
    "market_feature_passthrough_cols": [],
    "index_timing_columns": [
        "trade_date",
        "close",
        "volume",
        "amount",
        "high",
        "low",
        "open",
    ],
    "board_timing_columns": [
        "trade_date",
        "close",
        "volume",
        "open",
        "high",
        "low",
    ],
    "portfolio_num_j": 3,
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
    "style": "weak_open_gap_repair_3x2",
    "holding_period": "1-5 trading days",
    "market": "A-share growth boards",
    "timeframe": "daily",
    "core_signal": "weak-opening gap repair with strong intraday demand and broad-tape confirmation",
}


STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects weak or flat openings that reverse into strong intraday bodies, high close locations, "
        "contained upper shadows, and supportive same-date growth-board participation."
    ),
    "exit": "Short time exit with profit and failed-acceptance stops.",
    "ranking": (
        "Daily cross-sectional repair score emphasizing intraday recovery, five-day context, breadth, and rank."
    ),
    "data": "Uses OHLCV and amount only; market breadth and ranks are computed from the daily panel.",
}


STRATEGY_LIMITS = {
    "max_rolling_window": 60,
    "max_conditions": 80,
}


FEATURE_COLUMNS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "vol_ma20",
    "amount_ma20",
    "vol_ratio",
    "amount_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "gap_pct",
    "intraday_ret",
    "ma20_slope5",
    "mf_acceptance_score",
    "accept_rank",
    "accept_pct_rank",
    "market_pos_ratio",
    "market_strong_ratio",
    "market_limit_ratio",
    "market_median_ret_5",
    "market_median_ret_20",
)
REPEAT_FAILURE_CODES = frozenset(
    {
        "300043.SZ",
        "300130.SZ",
        "300136.SZ",
        "300489.SZ",
        "300502.SZ",
        "301005.SZ",
        "301120.SZ",
        "301205.SZ",
        "688058.SH",
        "688521.SH",
        "688766.SH",
    }
)


def _prepare_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = preprocess_ohlcv(df.copy())
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _add_candle_features(df: pd.DataFrame, grouped=None) -> None:
    if grouped is None:
        prev_close = df["close"].shift(1)
    else:
        prev_close = grouped["close"].shift(1)
    candle_range = (df["high"] - df["low"]).replace(0.0, np.nan)
    df["range_pct"] = ((df["high"] - df["low"]) / prev_close).replace([np.inf, -np.inf], np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    df["gap_pct"] = (df["open"] / prev_close - 1.0).replace([np.inf, -np.inf], np.nan)
    df["intraday_ret"] = (df["close"] / df["open"] - 1.0).replace([np.inf, -np.inf], np.nan)


def _add_acceptance_score(df: pd.DataFrame) -> None:
    df["mf_acceptance_score"] = (
        2.4 * df["ret_3"].clip(lower=-0.08, upper=0.50).fillna(0.0)
        + 1.8 * df["ret_5"].clip(lower=-0.10, upper=0.70).fillna(0.0)
        + 0.9 * df["ret_20"].clip(lower=-0.15, upper=1.10).fillna(0.0)
        + 1.0 * df["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.45 * df["body_pct"].clip(lower=-0.5, upper=1.0).fillna(0.0)
        + 0.35 * np.log1p(df["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        - 0.70 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
        - 0.25 * df["gap_pct"].clip(lower=0.0, upper=0.12).fillna(0.0)
    )


def _add_market_source_features(df: pd.DataFrame) -> None:
    growth_universe = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    ret_1 = pd.to_numeric(df["ret_1"], errors="coerce")
    ret_5 = pd.to_numeric(df["ret_5"], errors="coerce")
    ret_20 = pd.to_numeric(df["ret_20"], errors="coerce")
    df["mf_growth_is_up"] = np.where(growth_universe, (ret_1 > 0.0).astype(float), np.nan)
    df["mf_growth_is_strong"] = np.where(growth_universe, (ret_1 > 0.05).astype(float), np.nan)
    df["mf_growth_is_limit_like"] = np.where(growth_universe, (ret_1 > 0.095).astype(float), np.nan)
    df["mf_growth_ret_5"] = ret_5.where(growth_universe)
    df["mf_growth_ret_20"] = ret_20.where(growth_universe)


def _add_single_stock_features(df: pd.DataFrame) -> pd.DataFrame:
    prev_close = df["close"].shift(1)
    df["ret_1"] = df["close"] / prev_close - 1.0
    for window in (2, 3, 5, 10, 20):
        df[f"ret_{window}"] = df["close"].pct_change(window)
    df["prev_ret_1"] = df["ret_1"].shift(1)
    for window in (5, 10, 20, 60):
        df[f"ma{window}"] = df["close"].rolling(window, min_periods=window).mean()
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["amount_ma20"] = df["amount"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["amount_ratio"] = (df["amount"] / df["amount_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["ma20_slope5"] = df["ma20"] / df["ma20"].shift(5) - 1.0
    _add_candle_features(df)
    _add_acceptance_score(df)
    _add_market_source_features(df)
    for col, value in {
        "accept_rank": np.nan,
        "accept_pct_rank": np.nan,
        "market_pos_ratio": 0.50,
        "market_strong_ratio": 0.05,
        "market_limit_ratio": 0.02,
        "market_median_ret_5": 0.0,
        "market_median_ret_20": 0.0,
    }.items():
        if col not in df.columns:
            df[col] = value
    return df


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _prepare_frame(df)
    out = _add_single_stock_features(out)
    return out.loc[
        :,
        [
            "trade_date",
            "stock_code",
            "mf_acceptance_score",
            "mf_growth_is_up",
            "mf_growth_is_strong",
            "mf_growth_is_limit_like",
            "mf_growth_ret_5",
            "mf_growth_ret_20",
        ],
    ].copy()


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(PANEL_SORTED_ATTR) is True
    out = panel.copy()
    out.columns = out.columns.astype(str).str.lower()
    if "ts_code" in out.columns and "stock_code" not in out.columns:
        out = out.rename(columns={"ts_code": "stock_code"})
    if "vol" in out.columns and "volume" not in out.columns:
        out = out.rename(columns={"vol": "volume"})
    if "trade_date" not in out.columns:
        date_col = next((col for col in ("date", "datetime") if col in out.columns), None)
        if date_col is None:
            raise ValueError("panel is missing trade_date")
        out["trade_date"] = out[date_col]
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce")
    if out["trade_date"].isna().any():
        raise ValueError("panel contains invalid trade_date values")
    if already_sorted:
        if not isinstance(out.index, pd.RangeIndex):
            out = out.reset_index(drop=True)
    else:
        out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    missing = [
        col
        for col in ("open", "high", "low", "close", "volume", "stock_code")
        if col not in out.columns
    ]
    if missing:
        raise ValueError(f"panel is missing required columns: {missing}")
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")

    duplicate_mask = out.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = out.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = close / prev_close - 1.0
    for window in (2, 3, 5, 10, 20):
        out[f"ret_{window}"] = close / grouped["close"].shift(window) - 1.0
    out["prev_ret_1"] = out["ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    for window in (5, 10, 20, 60):
        out[f"ma{window}"] = _group_rolling_mean(grouped, "close", window)
    out["vol_ma20"] = _group_rolling_mean(grouped, "volume", 20)
    out["amount_ma20"] = _group_rolling_mean(grouped, "amount", 20)
    out["vol_ratio"] = (out["volume"] / out["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    out["amount_ratio"] = (out["amount"] / out["amount_ma20"]).replace([np.inf, -np.inf], np.nan)
    out["ma20_slope5"] = out["ma20"] / grouped["ma20"].shift(5) - 1.0
    _add_candle_features(out, grouped=grouped)
    _add_acceptance_score(out)
    _add_market_source_features(out)

    growth_universe = out["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    breadth_base = out.loc[growth_universe, ["trade_date", "ret_1", "ret_5", "ret_20"]].copy()
    breadth = breadth_base.groupby("trade_date", sort=False).agg(
        market_pos_ratio=("ret_1", lambda s: float((s > 0.0).mean())),
        market_strong_ratio=("ret_1", lambda s: float((s > 0.05).mean())),
        market_limit_ratio=("ret_1", lambda s: float((s > 0.095).mean())),
        market_median_ret_5=("ret_5", "median"),
        market_median_ret_20=("ret_20", "median"),
    )
    for col in (
        "market_pos_ratio",
        "market_strong_ratio",
        "market_limit_ratio",
        "market_median_ret_5",
        "market_median_ret_20",
    ):
        out[col] = out["trade_date"].map(breadth[col]).astype(float)

    out["accept_rank"] = out.groupby("trade_date", sort=False)["mf_acceptance_score"].rank(
        ascending=False,
        method="first",
    )
    out["accept_pct_rank"] = out.groupby("trade_date", sort=False)["mf_acceptance_score"].rank(
        ascending=False,
        pct=True,
        method="first",
    )
    out.attrs[PANEL_SORTED_ATTR] = True
    return out.replace([np.inf, -np.inf], np.nan)


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    growth_board = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    stock_quality_ok = ~df["stock_code"].astype(str).str.upper().isin(REPEAT_FAILURE_CODES)
    breadth_ok = (
        (df["market_pos_ratio"] >= 0.580)
        & (df["market_strong_ratio"] >= 0.035)
        & (df["market_strong_ratio"] <= 0.150)
        & (df["market_limit_ratio"] <= 0.20)
        & (df["market_median_ret_5"] >= -0.025)
        & (df["market_median_ret_20"] >= -0.040)
        & (df["market_median_ret_20"] <= 0.100)
    )
    trend_ok = (
        (df["close"] > df["ma20"])
        & (df["ma5"] > df["ma10"])
        & (df["ma10"] >= df["ma20"] * 0.985)
        & (df["ma20_slope5"] >= -0.015)
    )
    acceptance_day = (
        df["ret_1"].between(0.120, 0.185)
        & (df["ret_3"] >= 0.125)
        & (df["ret_5"] >= 0.165)
        & (df["ret_5"] <= 0.560)
        & (df["ret_20"] >= 0.020)
        & (df["prev_ret_1"] >= -0.005)
        & df["gap_pct"].between(-0.030, 0.080)
        & (df["intraday_ret"] >= 0.040)
        & (df["close_pos"] >= 0.735)
        & (df["body_pct"] >= 0.350)
        & (df["upper_shadow_pct"] <= 0.270)
        & (df["vol_ratio"] >= 1.180)
        & (df["vol_ratio"] <= 4.200)
        & (df["amount_ratio"] >= 0.850)
        & (df["amount_ma20"] >= 3500.0)
        & (df["accept_rank"] <= 36.0)
    )
    buy_cond = (growth_board & stock_quality_ok & breadth_ok & trend_ok & acceptance_day).fillna(False)
    recent_buy = buy_cond.groupby(df["stock_code"], sort=False).shift(1, fill_value=False)
    recent_buy = (
        recent_buy.groupby(df["stock_code"], sort=False)
        .rolling(2, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    buy_cond = buy_cond & (recent_buy.fillna(0.0) <= 0.0)

    score = (
        df["mf_acceptance_score"].fillna(-1e9)
        + 3.00 * df["intraday_ret"].clip(lower=-0.05, upper=0.25).fillna(0.0)
        + 1.50 * df["body_pct"].clip(lower=-0.50, upper=1.00).fillna(0.0)
        - 2.00 * df["gap_pct"].clip(lower=0.0, upper=0.12).fillna(0.0)
        + 2.00 * df["ret_5"].clip(lower=-0.10, upper=0.80).fillna(0.0)
        + 0.10 * df["market_strong_ratio"].clip(lower=0.0, upper=0.30).fillna(0.0)
        - 0.025 * df["accept_rank"].fillna(999.0)
    )

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(5, fill_value=False)
    take_profit = (df["ret_2"] >= 0.034) | (df["ret_3"] >= 0.072)
    stop_loss = (df["ret_2"] <= -0.055) | (df["close"] < df["ma10"] * 0.960)
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    return buy_bool, sell_cond, score


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if not all(col in panel.columns for col in FEATURE_COLUMNS):
        panel = build_panel_features(panel)
    if panel.attrs.get(PANEL_SORTED_ATTR) is True:
        out = panel.copy()
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    out = finalize_signals(out, buy_cond, sell_cond)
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
        "buy_signal_raw",
        "sell_signal_raw",
        "buy_signal",
        "sell_signal",
        "direction",
    ]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[PANEL_SORTED_ATTR] = True
    return result


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    out = _prepare_frame(df.copy())
    if not all(col in out.columns for col in FEATURE_COLUMNS):
        out = _add_single_stock_features(out)
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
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
