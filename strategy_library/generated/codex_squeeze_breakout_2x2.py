"""Volatility squeeze breakout strategy generated from the V1 contract.

This is a different style from the high-tight trend continuation strategy: the
entry looks for a compressed 10-day range and volatility contraction, then buys
the first close breaking above the prior 20-day high in a supportive market.
"""
from __future__ import annotations

from typing import Any

import math
import numpy as np
import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_no_duplicate_dates
from strategies.factory import create_strategy_class
from strategies.templates.guardrails import apply_guardrails


STRATEGY_META: dict[str, Any] = {
    "sort_spec": ["-score", "+squeeze_rank", "-breakout_quality"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "squeeze_feature",
            "rank_col": "squeeze_rank",
            "pct_col": "squeeze_pct_rank",
            "count_col": "squeeze_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "breakout_feature",
            "rank_col": "breakout_rank",
            "pct_col": "breakout_pct_rank",
            "count_col": "breakout_rank_count",
            "ascending": False,
        },
    ],
    "market_feature_passthrough_cols": [
        "ret_1",
        "ret_5",
        "ret_10",
        "ret_20",
        "ret_60",
        "ma_20",
        "ma_60",
        "vol_20",
        "amount_ma20",
        "volume_ratio_5",
        "squeeze_10_60",
        "vol_squeeze",
        "break20",
        "close_pos_day",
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
    "style": "volatility_squeeze_breakout",
    "timeframe": "daily",
    "holding_period": "short",
    "entry_family": "range compression breakout",
}

STRATEGY_DESCRIPTION: dict[str, Any] = {
    "entry": (
        "Buy compressed stocks whose 10-day range and volatility have contracted, "
        "then close above the previous 20-day high with acceptable volume in a "
        "supportive market breadth regime."
    ),
    "exit": "Exit on short profit target, protective stop, or maximum holding age.",
    "sorting": "Prioritize tight compression plus clean breakout quality.",
    "risk": "Market breadth filter avoids weak broad tapes; no sharp-drop rebound entry is used.",
}

STRATEGY_LIMITS: dict[str, Any] = {
    "max_rolling_window": 60,
    "max_rolling_calls": 30,
    "max_indicators": 60,
    "max_conditions": 40,
}

PARAMS: dict[str, float | int] = {
    "max_squeeze_10_60": 0.35,
    "max_vol_squeeze": 1.05,
    "min_break20": 0.005,
    "min_ret_1": 0.015,
    "max_ret_1": 0.11,
    "min_close_pos_day": 0.55,
    "min_volume_ratio_5": 0.90,
    "max_ret_20": 9.0,
    "max_ret_60": 1.20,
    "min_vol_20": 0.004,
    "max_vol_20": 0.16,
    "min_amount_ma20": 8000.0,
    "min_breadth_ma20": 0.45,
    "min_breadth_ret20": 0.40,
    "min_market_ret5_median": -0.02,
    "min_market_ret20_median": 0.034,
    "take_profit": 0.04,
    "stop_loss": -0.10,
    "max_hold_signal_days": 10,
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


def _rolling_mean(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _rolling_max(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).max().reset_index(level=0, drop=True)


def _rolling_min(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
    return grouped.rolling(window, min_periods=window).min().reset_index(level=0, drop=True)


def _rolling_std(grouped: pd.core.groupby.generic.SeriesGroupBy, window: int) -> pd.Series:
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
    out["ret_5"] = close.pct_change(5)
    out["ret_10"] = close.pct_change(10)
    out["ret_20"] = close.pct_change(20)
    out["ret_60"] = close.pct_change(60)
    out["ma_20"] = _rolling_mean(close, 20)
    out["ma_60"] = _rolling_mean(close, 60)
    out["high_10"] = _rolling_max(high, 10)
    out["low_10"] = _rolling_min(low, 10)
    out["high_20"] = _rolling_max(high, 20)
    out["high_60"] = _rolling_max(high, 60)
    out["low_60"] = _rolling_min(low, 60)
    out["vol_10"] = _rolling_std(grouped["ret_1"], 10)
    out["vol_20"] = _rolling_std(grouped["ret_1"], 20)
    out["vol_60"] = _rolling_std(grouped["ret_1"], 60)
    out["amount_ma20"] = _rolling_mean(amount, 20)
    out["volume_ma5"] = _rolling_mean(volume, 5)
    out["volume_ma20"] = _rolling_mean(volume, 20)

    out["prev_high_20"] = grouped["high_20"].shift(1)
    out["range_10_pct"] = (out["high_10"] / out["low_10"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["range_60_pct"] = (out["high_60"] / out["low_60"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["squeeze_10_60"] = (out["range_10_pct"] / out["range_60_pct"]).replace([np.inf, -np.inf], np.nan)
    out["vol_squeeze"] = (out["vol_10"] / out["vol_60"]).replace([np.inf, -np.inf], np.nan)
    day_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["close_pos_day"] = ((out["close"] - out["low"]) / day_range).replace([np.inf, -np.inf], np.nan)
    out["break20"] = (out["close"] / out["prev_high_20"] - 1.0).replace([np.inf, -np.inf], np.nan)
    out["volume_ratio_5"] = (out["volume_ma5"] / out["volume_ma20"]).replace([np.inf, -np.inf], np.nan)

    tightness = (1.0 - out["squeeze_10_60"].clip(lower=0.0, upper=1.5)).fillna(-1.0)
    vol_contract = (1.0 - out["vol_squeeze"].clip(lower=0.0, upper=1.5)).fillna(-1.0)
    breakout = out["break20"].clip(lower=-0.05, upper=0.15).fillna(-0.05)
    volume_boost = (out["volume_ratio_5"] - 0.9).clip(lower=-0.4, upper=1.0).fillna(0.0)
    trend_context = (
        0.25 * out["ret_20"].clip(lower=-0.20, upper=0.80).fillna(0.0)
        + 0.15 * out["ret_60"].clip(lower=-0.20, upper=1.20).fillna(0.0)
    )
    out["squeeze_feature"] = 1.15 * tightness + 0.75 * vol_contract + 1.40 * breakout + 0.25 * volume_boost + trend_context
    out["breakout_feature"] = 1.80 * breakout + 0.40 * volume_boost + 0.35 * out["close_pos_day"].clip(0.0, 1.0).fillna(0.0) + trend_context
    out["squeeze_feature"] = out["squeeze_feature"].replace([np.inf, -np.inf], np.nan)
    out["breakout_feature"] = out["breakout_feature"].replace([np.inf, -np.inf], np.nan)
    return out


def _attach_cross_section_ranks(panel: pd.DataFrame) -> pd.DataFrame:
    out = panel.copy()
    for spec in STRATEGY_META["market_rank_specs"]:
        feature_col = str(spec["feature_col"])
        rank_col = str(spec["rank_col"])
        pct_col = str(spec["pct_col"])
        count_col = str(spec["count_col"])
        ascending = bool(spec["ascending"])
        part = out.loc[out[feature_col].notna(), [COL_TRADE_DATE, COL_STOCK_CODE, feature_col]].copy()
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
    squeeze_rank = pd.to_numeric(out.get("squeeze_rank"), errors="coerce")
    breakout_rank = pd.to_numeric(out.get("breakout_rank"), errors="coerce")
    squeeze_count = pd.to_numeric(out.get("squeeze_rank_count"), errors="coerce").replace(0.0, np.nan)
    breakout_count = pd.to_numeric(out.get("breakout_rank_count"), errors="coerce").replace(0.0, np.nan)
    squeeze_pct = (squeeze_rank / squeeze_count).fillna(1.0)
    breakout_pct = (breakout_rank / breakout_count).fillna(1.0)
    out["breakout_quality"] = (
        0.70 * pd.to_numeric(out["breakout_feature"], errors="coerce").fillna(-1e9)
        + 0.30 * pd.to_numeric(out["squeeze_feature"], errors="coerce").fillna(-1e9)
    )
    out["score"] = (
        1000.0 * pd.to_numeric(out["squeeze_feature"], errors="coerce").fillna(-1e9)
        + 350.0 * pd.to_numeric(out["breakout_feature"], errors="coerce").fillna(-1e9)
        - 30.0 * squeeze_pct
        - 10.0 * breakout_pct
    )
    out["score"] = out["score"].replace([np.inf, -np.inf], np.nan).fillna(-1e12)
    out["breakout_quality"] = out["breakout_quality"].replace([np.inf, -np.inf], np.nan).fillna(-1e12)
    return out


def _build_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _build_score(df)
    p = PARAMS
    market_ok = (
        (pd.to_numeric(out.get("breadth_ma20", 1.0), errors="coerce").fillna(1.0) >= float(p["min_breadth_ma20"]))
        & (pd.to_numeric(out.get("breadth_ret20", 1.0), errors="coerce").fillna(1.0) >= float(p["min_breadth_ret20"]))
        & (pd.to_numeric(out.get("market_ret5_median", 0.0), errors="coerce").fillna(0.0) >= float(p["min_market_ret5_median"]))
        & (pd.to_numeric(out.get("market_ret20_median", 0.0), errors="coerce").fillna(0.0) >= float(p["min_market_ret20_median"]))
    )
    buy_cond = (
        out["ma_60"].notna()
        & (pd.to_numeric(out["amount_ma20"], errors="coerce").fillna(0.0) >= float(p["min_amount_ma20"]))
        & out["vol_20"].between(float(p["min_vol_20"]), float(p["max_vol_20"]), inclusive="both")
        & (out["squeeze_10_60"] <= float(p["max_squeeze_10_60"]))
        & (out["vol_squeeze"] <= float(p["max_vol_squeeze"]))
        & (out["break20"] >= float(p["min_break20"]))
        & out["ret_1"].between(float(p["min_ret_1"]), float(p["max_ret_1"]), inclusive="both")
        & (out["close_pos_day"] >= float(p["min_close_pos_day"]))
        & (out["volume_ratio_5"] >= float(p["min_volume_ratio_5"]))
        & (out["ret_20"] <= float(p["max_ret_20"]))
        & (out["ret_60"] <= float(p["max_ret_60"]))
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
        sell_cond |= prior_buy & exit_now.fillna(False)
    out["entry_gate"] = buy_cond.astype(bool)
    return buy_cond.fillna(False), sell_cond.fillna(False), out


def build_market_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _add_features(df, panel=False)
    feature_cols = [str(item["feature_col"]) for item in STRATEGY_META["market_rank_specs"]]
    passthrough = [str(col) for col in STRATEGY_META.get("market_feature_passthrough_cols", [])]
    return_cols = [COL_TRADE_DATE, COL_STOCK_CODE]
    return_cols.extend(col for col in feature_cols if col not in return_cols)
    return_cols.extend(col for col in passthrough if col not in return_cols)
    missing = [col for col in return_cols if col not in out.columns]
    if missing:
        raise ValueError(f"build_market_features missing declared columns: {missing}")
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
        parts.append(apply_guardrails(part, group["__buy_cond__"], group["__sell_cond__"], STRATEGY_META["sort_spec"]))
    if not parts:
        return pd.DataFrame(columns=[COL_TRADE_DATE, COL_STOCK_CODE, "direction"])
    return pd.concat(parts, ignore_index=True).sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True)


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    if "squeeze_rank" not in panel.columns or "breadth_ma20" not in panel.columns:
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
