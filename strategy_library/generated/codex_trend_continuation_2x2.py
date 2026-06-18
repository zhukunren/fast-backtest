"""Trend continuation strategy generated from the V1 template contract.

The style is cross-sectional trend continuation after a controlled pause.  It
does not use sharp-drop rebound entries; candidates must already be in a strong
medium-term uptrend before a mild consolidation is accepted.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_no_duplicate_dates
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META: dict[str, Any] = {
    "sort_spec": ["-score", "+trend_rank", "-quality_score"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "trend_feature",
            "rank_col": "trend_rank",
            "pct_col": "trend_pct_rank",
            "count_col": "trend_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "quality_feature",
            "rank_col": "quality_rank",
            "pct_col": "quality_pct_rank",
            "count_col": "quality_rank_count",
            "ascending": False,
        },
    ],
    "market_feature_passthrough_cols": [
        "ret_3",
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_10",
        "ma_20",
        "ma_60",
        "pos_20",
        "pos_60",
        "vol_20",
        "amount_ma20",
        "volume_ratio_5",
        "breadth_ma20",
        "breadth_ret20",
        "market_ret5_median",
        "market_ret20_median",
    ],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}

STRATEGY_SEMANTICS: dict[str, Any] = {
    "style": "cross_sectional_trend_continuation",
    "timeframe": "daily",
    "holding_period": "short",
    "entry_family": "strong trend with mild consolidation",
}

STRATEGY_DESCRIPTION: dict[str, Any] = {
    "entry": (
        "Buy only when the stock is already in a medium-term uptrend, remains close "
        "to its 20-day high, avoids a one-day blow-off move, and ranks well in the "
        "market by trend quality."
    ),
    "exit": "Exit on staged profit taking, a wide protective stop, or a fixed maximum hold.",
    "sorting": "Prioritize composite trend score, then cross-sectional trend rank and quality score.",
    "risk": "Filters illiquid names, unstable volatility regimes, and overextended one-day spikes.",
}

STRATEGY_LIMITS: dict[str, Any] = {
    "max_rolling_window": 60,
    "max_rolling_calls": 20,
    "max_indicators": 40,
    "max_conditions": 30,
}

PARAMS: dict[str, float | int] = {
    "min_ret_10": 0.06,
    "min_ret_20": 0.25,
    "min_ret_60": 0.20,
    "min_ret_1": -0.015,
    "max_ret_1": 0.06,
    "min_pos_20": 0.70,
    "max_pos_20": 0.98,
    "min_dist_high_20": -0.06,
    "min_vol_20": 0.004,
    "max_vol_20": 0.16,
    "min_amount_ma20": 8000.0,
    "max_trend_rank": 40,
    "take_profit": 0.04,
    "stop_loss": -0.10,
    "max_hold_signal_days": 10,
    "min_breadth_ma20": 0.45,
    "min_breadth_ret20": 0.40,
    "min_market_ret5_median": -0.02,
    "min_market_ret20_median": 0.034,
}

_REQUIRED_PRICE_COLUMNS = {
    COL_TRADE_DATE,
    COL_STOCK_CODE,
    "open",
    "high",
    "low",
    "close",
    "volume",
}


def _normalize_price_frame(df: pd.DataFrame, *, panel: bool) -> pd.DataFrame:
    out = normalize_columns(df.copy())
    out = parse_trade_date(out)
    missing = sorted(_REQUIRED_PRICE_COLUMNS - set(out.columns), key=str.casefold)
    if missing:
        raise ValueError(f"strategy input missing required columns: {missing}")
    out[COL_STOCK_CODE] = out[COL_STOCK_CODE].astype(str).str.strip().str.upper()
    sort_cols = [COL_STOCK_CODE, COL_TRADE_DATE] if panel else [COL_TRADE_DATE]
    out = out.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    if not panel:
        validate_no_duplicate_dates(out)
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    if "amount" in out.columns:
        out["amount"] = pd.to_numeric(out["amount"], errors="coerce")
    else:
        out["amount"] = out["close"] * out["volume"]
    return out


def _group_rolling_mean(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_rolling_max(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).max().reset_index(level=0, drop=True)


def _group_rolling_min(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).min().reset_index(level=0, drop=True)


def _group_rolling_std(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).std().reset_index(level=0, drop=True)


def _add_features(df: pd.DataFrame, *, panel: bool) -> pd.DataFrame:
    out = _normalize_price_frame(df, panel=panel)
    grouped = out.groupby(COL_STOCK_CODE, sort=False)
    close = grouped["close"]
    high = grouped["high"]
    low = grouped["low"]
    volume = grouped["volume"]
    amount = grouped["amount"]

    out["ret_1"] = close.pct_change(1)
    out["ret_2"] = close.pct_change(2)
    out["ret_3"] = close.pct_change(3)
    out["ret_5"] = close.pct_change(5)
    out["ret_10"] = close.pct_change(10)
    out["ret_20"] = close.pct_change(20)
    out["ret_60"] = close.pct_change(60)

    out["ma_5"] = _group_rolling_mean(close, 5)
    out["ma_10"] = _group_rolling_mean(close, 10)
    out["ma_20"] = _group_rolling_mean(close, 20)
    out["ma_60"] = _group_rolling_mean(close, 60)

    out["high_20"] = _group_rolling_max(high, 20)
    out["low_20"] = _group_rolling_min(low, 20)
    out["high_60"] = _group_rolling_max(high, 60)
    out["low_60"] = _group_rolling_min(low, 60)
    out["vol_20"] = _group_rolling_std(grouped["ret_1"], 20)
    out["amount_ma20"] = _group_rolling_mean(amount, 20)
    out["volume_ma5"] = _group_rolling_mean(volume, 5)
    out["volume_ma20"] = _group_rolling_mean(volume, 20)

    range_20 = (out["high_20"] - out["low_20"]).replace(0.0, np.nan)
    range_60 = (out["high_60"] - out["low_60"]).replace(0.0, np.nan)
    out["pos_20"] = ((out["close"] - out["low_20"]) / range_20).replace([np.inf, -np.inf], np.nan)
    out["pos_60"] = ((out["close"] - out["low_60"]) / range_60).replace([np.inf, -np.inf], np.nan)
    out["dist_high_20"] = (out["close"] / out["high_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["volume_ratio_5"] = (out["volume_ma5"] / out["volume_ma20"]).replace([np.inf, -np.inf], np.nan)

    liquidity = np.log1p(out["amount_ma20"].clip(lower=0.0)) / 14.0
    trend_slope = (out["ma_20"] / out["ma_60"] - 1.0).replace([np.inf, -np.inf], np.nan)
    near_high = (1.0 + out["dist_high_20"].clip(lower=-0.25, upper=0.0)).fillna(0.0)
    volume_balance = (out["volume_ratio_5"] - 1.0).clip(lower=-0.45, upper=1.2).fillna(0.0)

    out["trend_feature"] = (
        1.15 * out["ret_20"].clip(lower=-0.20, upper=0.80)
        + 0.85 * out["ret_60"].clip(lower=-0.20, upper=2.00)
        + 0.35 * out["ret_5"].clip(lower=-0.12, upper=0.30)
        + 0.55 * trend_slope.clip(lower=-0.10, upper=0.80)
        + 0.35 * out["pos_20"].clip(lower=0.0, upper=1.0)
        + 0.18 * liquidity.clip(lower=0.0, upper=1.5)
        - 0.90 * out["vol_20"].clip(lower=0.0, upper=0.20)
    )
    out["quality_feature"] = (
        0.45 * out["ret_20"].clip(lower=-0.20, upper=0.80)
        + 0.35 * near_high
        + 0.20 * out["pos_60"].clip(lower=0.0, upper=1.0)
        + 0.12 * volume_balance
        + 0.10 * liquidity.clip(lower=0.0, upper=1.5)
        - 0.70 * out["vol_20"].clip(lower=0.0, upper=0.20)
    )
    for col in ("trend_feature", "quality_feature"):
        out[col] = pd.to_numeric(out[col], errors="coerce").replace([np.inf, -np.inf], np.nan)
    return out


def _attach_cross_section_ranks(panel: pd.DataFrame) -> pd.DataFrame:
    out = panel.copy()
    for spec in STRATEGY_META["market_rank_specs"]:
        feature_col = str(spec["feature_col"])
        rank_col = str(spec["rank_col"])
        pct_col = str(spec["pct_col"])
        count_col = str(spec["count_col"])
        ascending = bool(spec["ascending"])
        if feature_col not in out.columns:
            out[rank_col] = math.nan
            out[pct_col] = math.nan
            out[count_col] = math.nan
            continue

        part = out.loc[
            out[feature_col].notna(),
            [COL_TRADE_DATE, COL_STOCK_CODE, feature_col],
        ].copy()
        if part.empty:
            out[rank_col] = math.nan
            out[pct_col] = math.nan
            out[count_col] = math.nan
            continue

        part = part.sort_values(
            [COL_TRADE_DATE, feature_col, COL_STOCK_CODE],
            ascending=[True, ascending, True],
            kind="mergesort",
        ).reset_index(drop=True)
        grouped = part.groupby(COL_TRADE_DATE, sort=False)
        counts = grouped[COL_STOCK_CODE].transform("size").astype("int64")
        ranks = grouped.cumcount().astype("int64") + 1
        part[rank_col] = ranks
        part[count_col] = counts
        part[pct_col] = ranks.astype("float64") / counts.astype("float64")

        drop_cols = [col for col in (rank_col, pct_col, count_col) if col in out.columns]
        if drop_cols:
            out = out.drop(columns=drop_cols)
        out = out.merge(
            part.loc[:, [COL_TRADE_DATE, COL_STOCK_CODE, rank_col, pct_col, count_col]],
            on=[COL_TRADE_DATE, COL_STOCK_CODE],
            how="left",
            sort=False,
        )
    return out.sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True)


def _build_score(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    trend_rank = pd.to_numeric(out.get("trend_rank"), errors="coerce")
    quality_rank = pd.to_numeric(out.get("quality_rank"), errors="coerce")
    trend_count = pd.to_numeric(out.get("trend_rank_count"), errors="coerce").replace(0.0, np.nan)
    quality_count = pd.to_numeric(out.get("quality_rank_count"), errors="coerce").replace(0.0, np.nan)
    trend_pct = trend_rank / trend_count
    quality_pct = quality_rank / quality_count

    out["quality_score"] = (
        0.55 * pd.to_numeric(out["quality_feature"], errors="coerce").fillna(-1e9)
        + 0.35 * pd.to_numeric(out["trend_feature"], errors="coerce").fillna(-1e9)
        - 0.12 * pd.to_numeric(out["vol_20"], errors="coerce").fillna(0.20)
    )
    out["score"] = (
        1000.0 * pd.to_numeric(out["trend_feature"], errors="coerce").fillna(-1e9)
        + 220.0 * pd.to_numeric(out["quality_feature"], errors="coerce").fillna(-1e9)
        - 35.0 * trend_pct.fillna(1.0)
        - 12.0 * quality_pct.fillna(1.0)
        + 4.0 * pd.to_numeric(out["ret_5"], errors="coerce").fillna(0.0).clip(lower=-0.10, upper=0.20)
    )
    out["score"] = out["score"].replace([np.inf, -np.inf], np.nan).fillna(-1e12)
    out["quality_score"] = out["quality_score"].replace([np.inf, -np.inf], np.nan).fillna(-1e12)
    return out


def _build_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _build_score(df)
    p = PARAMS
    trend_rank = pd.to_numeric(out.get("trend_rank"), errors="coerce")

    enough_history = out["ma_60"].notna() & out["ret_60"].notna()
    structure_ok = (
        (out["close"] > out["ma_20"])
        & (out["ma_20"] > out["ma_60"])
    )
    trend_ok = (
        (out["ret_10"] >= float(p["min_ret_10"]))
        & (out["ret_20"] >= float(p["min_ret_20"]))
        & (out["ret_60"] >= float(p["min_ret_60"]))
    )
    day_shape_ok = out["ret_1"].between(float(p["min_ret_1"]), float(p["max_ret_1"]), inclusive="both")
    position_ok = out["pos_20"].between(float(p["min_pos_20"]), float(p["max_pos_20"]), inclusive="both")
    high_tight_ok = pd.to_numeric(out["dist_high_20"], errors="coerce").fillna(-1.0) >= float(p["min_dist_high_20"])
    volatility_ok = out["vol_20"].between(float(p["min_vol_20"]), float(p["max_vol_20"]), inclusive="both")
    liquidity_ok = pd.to_numeric(out["amount_ma20"], errors="coerce").fillna(0.0) >= float(p["min_amount_ma20"])
    rank_ok = trend_rank.le(int(p["max_trend_rank"])).fillna(False)
    breadth_ma20 = pd.to_numeric(out.get("breadth_ma20", 1.0), errors="coerce").fillna(1.0)
    breadth_ret20 = pd.to_numeric(out.get("breadth_ret20", 1.0), errors="coerce").fillna(1.0)
    market_ret5 = pd.to_numeric(out.get("market_ret5_median", 0.0), errors="coerce").fillna(0.0)
    market_ret20 = pd.to_numeric(out.get("market_ret20_median", 0.0), errors="coerce").fillna(0.0)
    market_ok = (
        (breadth_ma20 >= float(p["min_breadth_ma20"]))
        & (breadth_ret20 >= float(p["min_breadth_ret20"]))
        & (market_ret5 >= float(p["min_market_ret5_median"]))
        & (market_ret20 >= float(p["min_market_ret20_median"]))
    )

    buy_cond = (
        enough_history
        & structure_ok
        & trend_ok
        & day_shape_ok
        & position_ok
        & high_tight_ok
        & volatility_ok
        & liquidity_ok
        & rank_ok
        & market_ok
    ).fillna(False)

    grouped = out.groupby(COL_STOCK_CODE, sort=False)
    take_profit = float(p["take_profit"])
    stop_loss = float(p["stop_loss"])
    max_hold = max(2, int(p["max_hold_signal_days"]))
    sell_cond = pd.Series(False, index=out.index)
    for age in range(2, max_hold + 1):
        prior_buy = buy_cond.groupby(out[COL_STOCK_CODE], sort=False).shift(age).eq(True)
        entry_open = grouped["open"].shift(age - 1)
        trade_ret = (out["close"] / entry_open - 1.0).replace([np.inf, -np.inf], np.nan)
        exit_now = (trade_ret >= take_profit) | (trade_ret <= stop_loss) | (age == max_hold)
        sell_cond |= (prior_buy & exit_now.fillna(False))
    out["entry_gate"] = buy_cond.astype(bool)
    return buy_cond.fillna(False), sell_cond.fillna(False), out


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _add_features(df, panel=False)
    feature_cols = [
        str(item["feature_col"])
        for item in STRATEGY_META["market_rank_specs"]
        if str(item.get("feature_col", "")).strip()
    ]
    passthrough = [str(col) for col in STRATEGY_META.get("market_feature_passthrough_cols", [])]
    return_cols = [COL_TRADE_DATE, COL_STOCK_CODE]
    return_cols.extend(col for col in feature_cols if col not in return_cols)
    return_cols.extend(col for col in passthrough if col not in return_cols)
    return out.loc[:, return_cols].copy()


def build_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    out = _add_features(panel, panel=True)
    out = _attach_cross_section_ranks(out)
    by_date = out.groupby(COL_TRADE_DATE, sort=False)
    out["breadth_ma20"] = (out["close"] > out["ma_20"]).astype("float64").groupby(out[COL_TRADE_DATE], sort=False).transform("mean")
    out["breadth_ret20"] = (out["ret_20"] > 0.0).astype("float64").groupby(out[COL_TRADE_DATE], sort=False).transform("mean")
    out["market_ret5_median"] = by_date["ret_5"].transform("median")
    out["market_ret20_median"] = by_date["ret_20"].transform("median")
    return out


def _finalize_panel_signals(panel: pd.DataFrame, buy_cond: pd.Series, sell_cond: pd.Series) -> pd.DataFrame:
    work = panel.copy()
    work["__buy_cond__"] = pd.Series(buy_cond, index=work.index).fillna(False).astype(bool)
    work["__sell_cond__"] = pd.Series(sell_cond, index=work.index).fillna(False).astype(bool)
    parts: list[pd.DataFrame] = []
    for _code, group in work.groupby(COL_STOCK_CODE, sort=False):
        part = group.drop(columns=["__buy_cond__", "__sell_cond__"]).copy()
        group_buy = group["__buy_cond__"]
        group_sell = group["__sell_cond__"]
        parts.append(apply_guardrails(part, group_buy, group_sell, STRATEGY_META["sort_spec"]))
    if not parts:
        return pd.DataFrame(columns=[COL_TRADE_DATE, COL_STOCK_CODE, "direction"])
    return pd.concat(parts, ignore_index=True).sort_values(
        [COL_STOCK_CODE, COL_TRADE_DATE],
        kind="mergesort",
    ).reset_index(drop=True)


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if "trend_rank" not in panel.columns or "quality_rank" not in panel.columns:
        panel = build_panel_features(panel)
    buy_cond, sell_cond, out = _build_conditions(panel)
    return _finalize_panel_signals(out, buy_cond, sell_cond)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    out = _add_features(df, panel=False)
    buy_cond, sell_cond, out = _build_conditions(out)
    return apply_guardrails(out, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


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
