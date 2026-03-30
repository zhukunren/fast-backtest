from __future__ import annotations

import numpy as np
import pandas as pd

from core.market_rules import infer_limit_percent_series, resolve_main_limit_percent
from research.common.board_leader_common import (
    build_index_time_ok,
    build_top_board_time_ok_factory,
    run_board_leader_strategy,
)
from strategies.generated._manual_support import finalize_score, make_strategy_meta


STRATEGY_META = make_strategy_meta(
    use_index_timing=True,
    use_board_timing=True,
    require_board_member=True,
    portfolio_num_j=3,
    portfolio_num_i=2,
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        stock_code,
        index_code="399006.SZ",
        ret10_min=-0.03,
        ret20_min=-0.05,
    )


build_board_time_ok = build_top_board_time_ok_factory(
    top_n=3,
    score_mode="thrust",
    ret_3_min=0.015,
    ret_5_min=0.025,
    intraday_min=0.0,
)


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    base_main_pct = resolve_main_limit_percent()
    name_series = df["stock_name"] if "stock_name" in df.columns else None
    limit_pct_percent = infer_limit_percent_series(
        df["stock_code"].astype(str),
        base_main_pct=base_main_pct,
        name_series=name_series,
    )
    limit_pct = limit_pct_percent / 100.0

    df["ma5"] = df["close"].rolling(5, min_periods=5).mean()
    df["ma10"] = df["close"].rolling(10, min_periods=10).mean()
    df["ma20"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma60"] = df["close"].rolling(60, min_periods=60).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_2"] = df["close"].pct_change(2)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["rolling_high_20"] = df["high"].rolling(20, min_periods=20).max()
    df["pullback_from_high_20"] = df["close"] / df["rolling_high_20"] - 1.0
    df["dist_ma5"] = df["close"] / df["ma5"] - 1.0
    df["dist_ma10"] = df["close"] / df["ma10"] - 1.0
    df["dist_ma20"] = df["close"] / df["ma20"] - 1.0
    df["trend_spread"] = df["ma10"] / df["ma20"] - 1.0
    df["vol_ma20"] = df["volume"].rolling(20, min_periods=20).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["confirm_strength"] = df["close"] / df["open"] - 1.0

    prev_close = df["close"].shift(1)
    df["limit_touch"] = (
        df["high"] / prev_close - 1.0 >= (limit_pct - 0.004)
    ).fillna(False)
    df["limitup_gene_count"] = (
        df["limit_touch"].shift(1).rolling(30, min_periods=1).sum()
    )


def _score(df: pd.DataFrame) -> None:
    gene_score = df["limitup_gene_count"].clip(lower=0.0, upper=3.0)
    trend_score = df["ret_60"].clip(lower=-0.10, upper=1.20)
    pullback_score = (-df["pullback_from_high_20"].shift(1)).clip(lower=0.0, upper=0.20)
    confirm_score = df["confirm_strength"].clip(lower=-0.03, upper=0.08)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    raw_score = (
        0.80 * gene_score
        + 1.00 * trend_score
        + 0.80 * pullback_score
        + 0.70 * confirm_score
        + 0.50 * close_score
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma10"] > df["ma20"])
        & (df["ma20"] > df["ma60"])
        & (df["ret_20"] >= 0.10)
        & (df["ret_60"] >= 0.20)
        & (df["trend_spread"] > 0.0)
    )
    setup_raw = (
        (df["limitup_gene_count"] >= 1.0)
        & (df["pullback_from_high_20"] >= -0.18)
        & (df["pullback_from_high_20"] <= -0.03)
        & (
            (df["dist_ma5"].abs() <= 0.03)
            | (df["dist_ma10"].abs() <= 0.04)
            | (df["dist_ma20"] >= -0.03)
        )
    )
    confirm_ok = (
        (df["confirm_strength"] >= 0.005)
        & (df["close_pos"] >= 0.60)
        & (df["ret_1"] >= 0.0)
        & (df["vol_ratio"] >= 0.80)
        & (df["vol_ratio"] <= 2.50)
    )
    buy_cond = trend_ok & setup_raw.shift(1).fillna(False) & confirm_ok

    time_exit = buy_cond.shift(5)
    take_profit = (df["ret_3"] >= 0.060) | (df["dist_ma5"] >= 0.08)
    stop_loss = (df["ret_2"] <= -0.050) | (df["close"] < df["ma10"])
    sell_cond = time_exit | take_profit | stop_loss
    return buy_cond, sell_cond


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return run_board_leader_strategy(
        df,
        strategy_meta=STRATEGY_META,
        build_time_ok=build_time_ok,
        build_board_time_ok=build_board_time_ok,
        indicators_block=_indicators,
        score_block=_score,
        conditions_block=_conditions,
    )


