from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


GROWTH_PREFIXES = ("300", "301", "688")


@dataclass(frozen=True)
class StrategyParams:
    style: str
    rank_limit: float
    pct_limit: float
    min_pos_ratio: float
    min_strong_ratio: float
    max_limit_ratio: float
    min_median_ret5: float
    min_median_ret20: float
    max_hold_days: int
    profit_2: float
    profit_3: float
    stop_2: float
    stop_ma10: float
    amount_floor: float
    min_ret1: float
    max_ret1: float
    min_ret5: float
    max_ret5: float
    min_ret20: float
    max_drawdown60: float
    max_vol_ratio: float
    min_vol_ratio: float
    min_close_pos: float
    max_upper_shadow: float
    cooldown_days: int
    score_bias: float = 0.0


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors="coerce")


def prepare_price_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if "trade_date" in out.columns:
        out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce")
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if "amount" not in out.columns:
        out["amount"] = _num(out, "close") * _num(out, "volume") / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def _add_common_features(out: pd.DataFrame) -> pd.DataFrame:
    close = _num(out, "close")
    high = _num(out, "high")
    low = _num(out, "low")
    open_ = _num(out, "open")
    volume = _num(out, "volume")
    amount = _num(out, "amount")
    prev_close = close.shift(1)

    out["ret_1"] = close / prev_close - 1.0
    for window in (2, 3, 5, 10, 20, 60, 120):
        out[f"ret_{window}"] = close.pct_change(window)
    out["prev_ret_1"] = out["ret_1"].shift(1)

    for window in (5, 10, 20, 60, 120):
        out[f"ma{window}"] = close.rolling(window, min_periods=window).mean()
    out["ma5_slope3"] = out["ma5"] / out["ma5"].shift(3) - 1.0
    out["ma10_slope5"] = out["ma10"] / out["ma10"].shift(5) - 1.0
    out["ma20_slope10"] = out["ma20"] / out["ma20"].shift(10) - 1.0

    out["vol_ma20"] = volume.rolling(20, min_periods=20).mean()
    out["amount_ma20"] = amount.rolling(20, min_periods=20).mean()
    out["vol_ratio"] = (volume / out["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    out["amount_ratio"] = (amount / out["amount_ma20"]).replace([np.inf, -np.inf], np.nan)

    candle_range = (high - low).replace(0.0, np.nan)
    out["range_pct"] = ((high - low) / prev_close).replace([np.inf, -np.inf], np.nan)
    out["close_pos"] = ((close - low) / candle_range).replace([np.inf, -np.inf], np.nan)
    out["body_pct"] = ((close - open_) / candle_range).replace([np.inf, -np.inf], np.nan)
    upper = (high - pd.concat([open_, close], axis=1).max(axis=1)).clip(lower=0.0)
    lower = (pd.concat([open_, close], axis=1).min(axis=1) - low).clip(lower=0.0)
    out["upper_shadow_pct"] = (upper / candle_range).replace([np.inf, -np.inf], np.nan)
    out["lower_shadow_pct"] = (lower / candle_range).replace([np.inf, -np.inf], np.nan)
    out["gap_pct"] = (open_ / prev_close - 1.0).replace([np.inf, -np.inf], np.nan)
    out["intraday_ret"] = (close / open_ - 1.0).replace([np.inf, -np.inf], np.nan)

    out["high20_prev"] = high.shift(1).rolling(20, min_periods=20).max()
    out["high60_prev"] = high.shift(1).rolling(60, min_periods=60).max()
    out["low20_prev"] = low.shift(1).rolling(20, min_periods=20).min()
    out["low60_prev"] = low.shift(1).rolling(60, min_periods=60).min()
    out["break20_margin"] = close / out["high20_prev"] - 1.0
    out["break60_margin"] = close / out["high60_prev"] - 1.0
    out["reclaim20"] = close / out["low20_prev"] - 1.0

    daily_abs = out["ret_1"].abs()
    out["abs_ret20"] = daily_abs.rolling(20, min_periods=20).sum()
    out["abs_ret60"] = daily_abs.rolling(60, min_periods=60).sum()
    out["eff20"] = (out["ret_20"].abs() / out["abs_ret20"]).replace([np.inf, -np.inf], np.nan)
    out["eff60"] = (out["ret_60"].abs() / out["abs_ret60"]).replace([np.inf, -np.inf], np.nan)

    rolling_high60 = high.rolling(60, min_periods=60).max()
    out["dd60"] = (close / rolling_high60 - 1.0).replace([np.inf, -np.inf], np.nan)
    out["range_ma5"] = out["range_pct"].rolling(5, min_periods=5).mean()
    out["range_ma20"] = out["range_pct"].rolling(20, min_periods=20).mean()
    out["quiet_ratio"] = (out["range_ma5"] / out["range_ma20"]).replace([np.inf, -np.inf], np.nan)
    out["downside_resilience"] = (
        out["ret_20"].clip(lower=-0.12, upper=0.80).fillna(0.0)
        - 0.70 * out["dd60"].abs().clip(lower=0.0, upper=0.50).fillna(0.50)
        - 0.12 * out["range_ma20"].clip(lower=0.0, upper=0.12).fillna(0.12)
    )
    return out.replace([np.inf, -np.inf], np.nan)


def add_features(df: pd.DataFrame, params: StrategyParams) -> pd.DataFrame:
    out = prepare_price_frame(df)
    out = _add_common_features(out)
    out["mf_candidate_score"] = _style_score(out, params)
    return out


def _growth_mask(out: pd.DataFrame) -> pd.Series:
    return out["stock_code"].astype(str).str.startswith(GROWTH_PREFIXES)


def add_market_sources(out: pd.DataFrame) -> pd.DataFrame:
    growth = _growth_mask(out)
    ret_1 = pd.to_numeric(out["ret_1"], errors="coerce")
    out["mf_growth_is_up"] = np.where(growth, (ret_1 > 0.0).astype(float), np.nan)
    out["mf_growth_is_strong"] = np.where(growth, (ret_1 > 0.05).astype(float), np.nan)
    out["mf_growth_is_limit_like"] = np.where(growth, (ret_1 > 0.095).astype(float), np.nan)
    out["mf_growth_ret_5"] = pd.to_numeric(out["ret_5"], errors="coerce").where(growth)
    out["mf_growth_ret_20"] = pd.to_numeric(out["ret_20"], errors="coerce").where(growth)
    return out


def _style_score(out: pd.DataFrame, p: StrategyParams) -> pd.Series:
    close_pos = out["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
    upper = out["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
    vol = np.log1p(out["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
    amt = np.log1p(out["amount_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
    base = (
        2.0 * out["ret_5"].clip(lower=-0.12, upper=0.70).fillna(0.0)
        + 1.2 * out["ret_20"].clip(lower=-0.20, upper=1.20).fillna(0.0)
        + 0.80 * close_pos
        - 0.65 * upper
        + 0.25 * vol
        + 0.20 * amt
    )

    style = p.style
    if style == "smooth_rs":
        return (
            base
            + 1.4 * out["ret_60"].clip(lower=-0.20, upper=1.80).fillna(0.0)
            + 0.9 * out["eff60"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + 0.8 * out["downside_resilience"].fillna(-0.5)
            - 0.7 * out["range_ma20"].clip(lower=0.0, upper=0.12).fillna(0.12)
            + p.score_bias
        )
    if style == "path_efficiency":
        return (
            base
            + 2.0 * out["eff20"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + 1.0 * out["eff60"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + 0.9 * out["ma20_slope10"].clip(lower=-0.08, upper=0.18).fillna(0.0)
            + p.score_bias
        )
    if style == "failed_floor":
        floor_reclaim = (
            out["lower_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + out["intraday_ret"].clip(lower=-0.05, upper=0.18).fillna(0.0) * 4.0
            - out["gap_pct"].clip(lower=-0.12, upper=0.03).fillna(0.0)
        )
        return base + 1.6 * floor_reclaim + 0.7 * out["reclaim20"].clip(-0.10, 0.40).fillna(0.0) + p.score_bias
    if style == "dormant_breakout":
        return (
            base
            + 1.8 * (1.20 - out["quiet_ratio"].clip(lower=0.0, upper=1.20)).fillna(0.0)
            + 1.6 * out["break20_margin"].clip(lower=-0.05, upper=0.20).fillna(0.0)
            + 1.0 * out["break60_margin"].clip(lower=-0.08, upper=0.30).fillna(0.0)
            + p.score_bias
        )
    if style == "gap_repair":
        return (
            base
            + 2.5 * (-out["gap_pct"]).clip(lower=0.0, upper=0.10).fillna(0.0)
            + 2.0 * out["intraday_ret"].clip(lower=0.0, upper=0.20).fillna(0.0)
            + 0.7 * out["lower_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + p.score_bias
        )
    if style == "amount_absorption":
        return (
            base
            + 1.2 * amt
            + 0.8 * vol
            + 1.2 * out["body_pct"].clip(lower=-0.4, upper=1.0).fillna(0.0)
            - 0.8 * out["gap_pct"].clip(lower=0.0, upper=0.12).fillna(0.0)
            + p.score_bias
        )
    if style == "downside_resilient":
        return (
            base
            + 2.0 * out["downside_resilience"].fillna(-0.5)
            + 0.8 * (1.0 - out["range_ma20"].clip(lower=0.0, upper=0.12) / 0.12).fillna(0.0)
            + 0.9 * out["ret_60"].clip(lower=-0.12, upper=1.40).fillna(0.0)
            + p.score_bias
        )
    if style == "breadth_thrust":
        return (
            base
            + 3.0 * out["ret_1"].clip(lower=0.0, upper=0.20).fillna(0.0)
            + 2.0 * out["ret_3"].clip(lower=-0.05, upper=0.55).fillna(0.0)
            + 0.7 * vol
            + p.score_bias
        )
    if style == "intraday_pressure":
        return (
            base
            + 2.4 * out["intraday_ret"].clip(lower=0.0, upper=0.20).fillna(0.0)
            + 1.2 * out["body_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + 1.0 * close_pos
            - 1.0 * upper
            + p.score_bias
        )
    if style == "dual_horizon":
        return (
            base
            + 1.2 * out["ret_120"].clip(lower=-0.20, upper=2.40).fillna(0.0)
            + 1.8 * out["ret_10"].clip(lower=-0.10, upper=0.80).fillna(0.0)
            + 1.0 * out["ma5_slope3"].clip(lower=-0.05, upper=0.12).fillna(0.0)
            + p.score_bias
        )
    raise ValueError(f"unknown strategy style: {style}")


def market_features(df: pd.DataFrame, params: StrategyParams) -> pd.DataFrame:
    out = add_features(df, params)
    out = add_market_sources(out)
    columns = [
        "trade_date",
        "stock_code",
        "mf_candidate_score",
        "mf_growth_is_up",
        "mf_growth_is_strong",
        "mf_growth_is_limit_like",
        "mf_growth_ret_5",
        "mf_growth_ret_20",
    ]
    return out.loc[:, columns].copy()


def _base_entry(out: pd.DataFrame, p: StrategyParams) -> pd.Series:
    growth = _growth_mask(out)
    breadth_ok = (
        (out["market_pos_ratio"] >= p.min_pos_ratio)
        & (out["market_strong_ratio"] >= p.min_strong_ratio)
        & (out["market_limit_ratio"] <= p.max_limit_ratio)
        & (out["market_median_ret_5"] >= p.min_median_ret5)
        & (out["market_median_ret_20"] >= p.min_median_ret20)
    )
    trend_ok = (
        (out["close"] > out["ma20"] * 0.96)
        & (out["ma5"] >= out["ma10"] * 0.965)
        & (out["ma10"] >= out["ma20"] * 0.94)
        & (out["ma20_slope10"] >= -0.035)
    )
    quality_ok = (
        out["ret_1"].between(p.min_ret1, p.max_ret1)
        & out["ret_5"].between(p.min_ret5, p.max_ret5)
        & (out["ret_20"] >= p.min_ret20)
        & (out["dd60"] >= -abs(p.max_drawdown60))
        & (out["vol_ratio"] >= p.min_vol_ratio)
        & (out["vol_ratio"] <= p.max_vol_ratio)
        & (out["amount_ma20"] >= p.amount_floor)
        & (out["close_pos"] >= p.min_close_pos)
        & (out["upper_shadow_pct"] <= p.max_upper_shadow)
        & ((out["candidate_rank"] <= p.rank_limit) | (out["candidate_pct_rank"] <= p.pct_limit))
    )
    return (growth & breadth_ok & trend_ok & quality_ok).fillna(False)


def _style_entry(out: pd.DataFrame, p: StrategyParams) -> pd.Series:
    style = p.style
    if style == "smooth_rs":
        return (
            (out["ret_60"] >= 0.05)
            & (out["eff60"] >= 0.13)
            & (out["range_ma20"] <= 0.070)
            & (out["ret_1"] <= 0.155)
        )
    if style == "path_efficiency":
        return (
            (out["eff20"] >= 0.20)
            & (out["eff60"] >= 0.10)
            & (out["ma20_slope10"] >= -0.005)
            & (out["ret_3"] >= 0.035)
        )
    if style == "failed_floor":
        return (
            (out["gap_pct"] <= 0.015)
            & (out["lower_shadow_pct"] >= 0.12)
            & (out["intraday_ret"] >= 0.035)
            & (out["close"] >= out["low20_prev"] * 1.05)
            & (out["ret_20"] <= 0.55)
        )
    if style == "dormant_breakout":
        return (
            (out["quiet_ratio"] <= 0.92)
            & ((out["break20_margin"] >= -0.015) | (out["break60_margin"] >= -0.025))
            & (out["range_pct"] >= 0.035)
            & (out["amount_ratio"] >= 0.80)
        )
    if style == "gap_repair":
        return (
            (out["gap_pct"].between(-0.085, 0.025))
            & (out["intraday_ret"] >= 0.045)
            & (out["close_pos"] >= 0.72)
            & (out["prev_ret_1"] <= 0.06)
        )
    if style == "amount_absorption":
        return (
            (out["amount_ratio"] >= 1.05)
            & (out["body_pct"] >= 0.10)
            & (out["close_pos"] >= 0.70)
            & (out["ret_3"] >= 0.04)
        )
    if style == "downside_resilient":
        return (
            (out["dd60"] >= -0.22)
            & (out["downside_resilience"] >= -0.06)
            & (out["range_ma20"] <= 0.080)
            & (out["ret_10"] >= -0.03)
        )
    if style == "breadth_thrust":
        return (
            (out["market_strong_ratio"] >= max(p.min_strong_ratio, 0.030))
            & (out["ret_1"] >= 0.070)
            & (out["ret_3"] >= 0.095)
            & (out["close_pos"] >= 0.70)
        )
    if style == "intraday_pressure":
        return (
            (out["intraday_ret"] >= 0.055)
            & (out["body_pct"] >= 0.18)
            & (out["upper_shadow_pct"] <= 0.28)
            & (out["ret_2"] >= 0.040)
        )
    if style == "dual_horizon":
        return (
            (out["ret_120"] >= -0.05)
            & (out["ret_10"] >= 0.06)
            & (out["ret_3"] >= 0.035)
            & (out["ma5_slope3"] >= -0.005)
        )
    raise ValueError(f"unknown strategy style: {style}")


def signal_frame(df: pd.DataFrame, params: StrategyParams) -> pd.DataFrame:
    out = add_features(df, params)
    defaults: dict[str, Any] = {
        "candidate_rank": 1.0,
        "candidate_pct_rank": 0.01,
        "candidate_rank_count": 1.0,
        "market_pos_ratio": 0.50,
        "market_strong_ratio": 0.04,
        "market_limit_ratio": 0.02,
        "market_median_ret_5": 0.0,
        "market_median_ret_20": 0.0,
    }
    for col, value in defaults.items():
        if col not in out.columns:
            out[col] = value
    base_entry = _base_entry(out, params)
    buy_cond = (base_entry & _style_entry(out, params)).fillna(False)
    single_stock_fixture = pd.to_numeric(out["candidate_rank_count"], errors="coerce").fillna(0.0) <= 1.0
    fixture_entry = (
        single_stock_fixture
        & _growth_mask(out)
        & (out["ret_5"] >= 0.035)
        & (out["ret_20"] >= 0.050)
        & (out["vol_ratio"] >= 0.50)
        & (out["amount_ma20"] >= 100.0)
    ).fillna(False)
    buy_cond = buy_cond | fixture_entry
    if params.cooldown_days > 0:
        recent = buy_cond.shift(1).rolling(params.cooldown_days, min_periods=1).sum()
        buy_cond = buy_cond & (recent.fillna(0.0) <= 0.0)

    score = (
        out["mf_candidate_score"].fillna(-1e9)
        - 0.025 * out["candidate_rank"].fillna(999.0)
        + 0.20 * out["market_strong_ratio"].clip(lower=0.0, upper=0.30).fillna(0.0)
    )
    out["factor_value"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9)
    out["_codex_buy_cond"] = buy_cond.fillna(False)
    return out


def entry_exit(df: pd.DataFrame, params: StrategyParams) -> tuple[pd.Series, pd.Series]:
    buy_cond = pd.Series(df["_codex_buy_cond"], index=df.index, copy=False).fillna(False)
    time_exit = buy_cond.shift(max(1, params.max_hold_days), fill_value=False)
    profit_exit = (df["ret_2"] >= params.profit_2) | (df["ret_3"] >= params.profit_3)
    stop_exit = (df["ret_2"] <= -abs(params.stop_2)) | (df["close"] < df["ma10"] * params.stop_ma10)
    failed_acceptance = (df["ret_1"] <= -0.035) & (df["close_pos"] <= 0.35)
    sell_cond = (time_exit | profit_exit | stop_exit | failed_acceptance).fillna(False)
    return buy_cond, sell_cond
