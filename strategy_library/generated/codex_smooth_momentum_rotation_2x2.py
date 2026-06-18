"""Smooth momentum rotation strategy for the V1 daily TopN contract.

The style is cooled trend continuation: candidates must already be in a strong
medium-term uptrend, but the entry avoids one-day overheated moves and ranks the
smoothest high-momentum names across the whole eligible universe.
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
    "sort_spec": ["-score", "+smooth_rank", "-smooth_feature"],
    "use_market_features": True,
    "market_rank_specs": [
        {
            "feature_col": "smooth_feature",
            "rank_col": "smooth_rank",
            "pct_col": "smooth_pct_rank",
            "count_col": "smooth_rank_count",
            "ascending": False,
        },
        {
            "feature_col": "cool_feature",
            "rank_col": "cool_rank",
            "pct_col": "cool_pct_rank",
            "count_col": "cool_rank_count",
            "ascending": False,
        },
    ],
    "market_feature_passthrough_cols": [
        "ret_1",
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_20",
        "ma_60",
        "pos_20",
        "pos_60",
        "vol_20",
        "amount_ma20",
        "market_ret5_median",
        "market_ret20_median",
    ],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 9,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}

STRATEGY_SEMANTICS: dict[str, Any] = {
    "style": "smooth_momentum_rotation",
    "timeframe": "daily",
    "holding_period": "short",
    "entry_family": "cooled cross-sectional momentum",
}

STRATEGY_DESCRIPTION: dict[str, Any] = {
    "entry": (
        "Buy the strongest smooth medium-term momentum names after a non-overheated "
        "signal day, filtered by liquidity, volatility, market breadth proxy and "
        "top cross-sectional rank."
    ),
    "exit": "Exit after historical signal age reaches a profit target, stop, or fixed maximum holding window.",
    "sorting": "Rank by a smooth momentum composite, then cross-sectional rank and raw feature strength.",
    "risk": "The strategy emits raw buy and sell intent only; execution, costs and slot allocation stay in the framework.",
}

STRATEGY_LIMITS: dict[str, Any] = {
    "max_rolling_window": 60,
    "max_rolling_calls": 30,
    "max_indicators": 55,
    "max_conditions": 35,
}

PARAMS: dict[str, float | int] = {
    "max_smooth_rank": 20,
    "min_ret_20": 0.25,
    "min_ret_60": 0.05,
    "min_ret_1": -0.05,
    "max_ret_1": 0.09,
    "min_pos_20": 0.50,
    "max_vol_20": 0.09,
    "min_amount_ma20": 8000.0,
    "min_market_ret5_median": -0.04,
    "min_market_ret20_median": -0.04,
    "take_profit": 0.05,
    "stop_loss": -0.09,
    "max_hold_signal_days": 8,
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


def _best_pct_rank(df: pd.DataFrame, column: str, *, ascending: bool) -> pd.Series:
    rank = df.groupby(COL_TRADE_DATE, sort=False)[column].rank(
        pct=True,
        ascending=ascending,
        method="first",
    )
    return (1.0 - rank).clip(lower=0.0, upper=1.0)


def _add_features(df: pd.DataFrame, *, panel: bool) -> pd.DataFrame:
    out = _normalize_price_frame(df, panel=panel)
    grouped = out.groupby(COL_STOCK_CODE, sort=False)
    close = grouped["close"]
    high = grouped["high"]
    low = grouped["low"]
    amount = grouped["amount"]

    out["ret_1"] = close.pct_change(1)
    out["ret_5"] = close.pct_change(5)
    out["ret_20"] = close.pct_change(20)
    out["ret_60"] = close.pct_change(60)
    out["ma_20"] = _rolling_mean(close, 20)
    out["ma_60"] = _rolling_mean(close, 60)
    out["high_20"] = _rolling_max(high, 20)
    out["low_20"] = _rolling_min(low, 20)
    out["high_60"] = _rolling_max(high, 60)
    out["low_60"] = _rolling_min(low, 60)
    out["vol_20"] = _rolling_std(grouped["ret_1"], 20)
    out["amount_ma20"] = _rolling_mean(amount, 20)

    range_20 = (out["high_20"] - out["low_20"]).replace(0.0, np.nan)
    range_60 = (out["high_60"] - out["low_60"]).replace(0.0, np.nan)
    out["pos_20"] = ((out["close"] - out["low_20"]) / range_20).replace([np.inf, -np.inf], np.nan)
    out["pos_60"] = ((out["close"] - out["low_60"]) / range_60).replace([np.inf, -np.inf], np.nan)

    if panel:
        out["ret20_best_pct"] = _best_pct_rank(out, "ret_20", ascending=False)
        out["ret60_best_pct"] = _best_pct_rank(out, "ret_60", ascending=False)
        out["ret5_best_pct"] = _best_pct_rank(out, "ret_5", ascending=False)
        out["pos20_best_pct"] = _best_pct_rank(out, "pos_20", ascending=False)
        out["vol20_best_pct"] = _best_pct_rank(out, "vol_20", ascending=True)
        out["amount_best_pct"] = _best_pct_rank(out, "amount_ma20", ascending=False)
        out["ret1_cool_pct"] = _best_pct_rank(out, "ret_1", ascending=True)
    else:
        out["ret20_best_pct"] = out["ret_20"].clip(lower=-0.20, upper=1.20)
        out["ret60_best_pct"] = out["ret_60"].clip(lower=-0.20, upper=2.00)
        out["ret5_best_pct"] = out["ret_5"].clip(lower=-0.12, upper=0.40)
        out["pos20_best_pct"] = out["pos_20"].clip(lower=0.0, upper=1.0)
        out["vol20_best_pct"] = (1.0 - (out["vol_20"] / 0.12)).clip(lower=0.0, upper=1.0)
        out["amount_best_pct"] = (np.log1p(out["amount_ma20"].clip(lower=0.0)) / 14.0).clip(0.0, 1.5)
        out["ret1_cool_pct"] = (1.0 - out["ret_1"].clip(lower=-0.08, upper=0.12).abs() / 0.12).clip(0.0, 1.0)

    out["smooth_feature"] = (
        1.10 * out["ret20_best_pct"]
        + 0.80 * out["ret60_best_pct"]
        + 0.60 * out["pos20_best_pct"]
        + 0.50 * out["vol20_best_pct"]
        + 0.40 * out["ret5_best_pct"]
        + 0.20 * out["amount_best_pct"]
        + 0.20 * out["ret1_cool_pct"]
    )
    out["cool_feature"] = (
        0.60 * out["ret20_best_pct"]
        + 0.45 * out["ret1_cool_pct"]
        + 0.35 * out["vol20_best_pct"]
        + 0.25 * out["pos20_best_pct"]
    )
    for col in ("smooth_feature", "cool_feature"):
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
    smooth_rank = pd.to_numeric(out.get("smooth_rank"), errors="coerce")
    rank_count = pd.to_numeric(out.get("smooth_rank_count"), errors="coerce").replace(0.0, np.nan)
    rank_score = (1.0 - (smooth_rank / rank_count)).clip(lower=0.0, upper=1.0).fillna(0.0)
    smooth = pd.to_numeric(out.get("smooth_feature"), errors="coerce").fillna(-1e9)
    cool = pd.to_numeric(out.get("cool_feature"), errors="coerce").fillna(-1e9)
    out["score"] = (
        3.0 * rank_score
        + 0.80 * smooth.clip(lower=-1.0, upper=5.0)
        + 0.35 * cool.clip(lower=-1.0, upper=3.0)
        + 0.20 * out["ret_20"].clip(lower=-0.20, upper=1.20).fillna(0.0)
    ).replace([np.inf, -np.inf], np.nan).fillna(-1e9)
    return out


def _build_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _build_score(df)
    p = PARAMS
    smooth_rank = pd.to_numeric(out.get("smooth_rank"), errors="coerce")
    market_ret5 = pd.to_numeric(out.get("market_ret5_median", 0.0), errors="coerce").fillna(0.0)
    market_ret20 = pd.to_numeric(out.get("market_ret20_median", 0.0), errors="coerce").fillna(0.0)

    history_ok = out["ret_60"].notna() & out["ma_60"].notna()
    structure_ok = (out["close"] > out["ma_20"]) & (out["ma_20"] > out["ma_60"])
    momentum_ok = (out["ret_20"] >= float(p["min_ret_20"])) & (out["ret_60"] >= float(p["min_ret_60"]))
    cool_day_ok = out["ret_1"].between(float(p["min_ret_1"]), float(p["max_ret_1"]), inclusive="both")
    position_ok = pd.to_numeric(out["pos_20"], errors="coerce").fillna(0.0) >= float(p["min_pos_20"])
    volatility_ok = pd.to_numeric(out["vol_20"], errors="coerce").between(0.0, float(p["max_vol_20"]), inclusive="both")
    liquidity_ok = pd.to_numeric(out["amount_ma20"], errors="coerce").fillna(0.0) >= float(p["min_amount_ma20"])
    rank_ok = smooth_rank.le(int(p["max_smooth_rank"])).fillna(False)
    market_ok = (
        (market_ret5 >= float(p["min_market_ret5_median"]))
        & (market_ret20 >= float(p["min_market_ret20_median"]))
    )

    buy_cond = (
        history_ok
        & structure_ok
        & momentum_ok
        & cool_day_ok
        & position_ok
        & volatility_ok
        & liquidity_ok
        & rank_ok
        & market_ok
    ).fillna(False)

    grouped = out.groupby(COL_STOCK_CODE, sort=False)
    max_hold = max(2, int(p["max_hold_signal_days"]))
    take_profit = float(p["take_profit"])
    stop_loss = float(p["stop_loss"])
    sell_cond = pd.Series(False, index=out.index)
    for age in range(2, max_hold + 1):
        prior_buy = buy_cond.groupby(out[COL_STOCK_CODE], sort=False).shift(age).eq(True)
        entry_open = grouped["open"].shift(age - 1)
        trade_ret = (out["close"] / entry_open - 1.0).replace([np.inf, -np.inf], np.nan)
        exit_now = (trade_ret >= take_profit) | (trade_ret <= stop_loss) | (age == max_hold)
        sell_cond |= prior_buy & exit_now.fillna(False)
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
    return pd.concat(parts, ignore_index=True).sort_values(
        [COL_STOCK_CODE, COL_TRADE_DATE],
        kind="mergesort",
    ).reset_index(drop=True)


def build_panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
    needed = {"smooth_rank", "market_ret20_median", "score"}
    if needed.issubset(panel.columns):
        out = panel.sort_values([COL_STOCK_CODE, COL_TRADE_DATE], kind="mergesort").reset_index(drop=True).copy()
    else:
        out = build_panel_features(panel)
    buy_cond, sell_cond, scored = _build_conditions(out)
    return _finalize_panel_signals(scored, buy_cond, sell_cond)


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    out = _add_features(df, panel=False)
    if "smooth_rank" not in out.columns:
        out["smooth_rank"] = 1.0
        out["smooth_rank_count"] = 1.0
        out["smooth_pct_rank"] = 1.0
    if "cool_rank" not in out.columns:
        out["cool_rank"] = 1.0
        out["cool_rank_count"] = 1.0
        out["cool_pct_rank"] = 1.0
    buy_cond, sell_cond, scored = _build_conditions(out)
    return apply_guardrails(scored, buy_cond, sell_cond, STRATEGY_META["sort_spec"])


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
