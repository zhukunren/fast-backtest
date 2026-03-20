from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.generated._manual_support import finalize_score, make_strategy_meta, run_template_strategy
from strategies.strategy_utils import read_index_cached


STRATEGY_META = make_strategy_meta(
    sort_spec=["-score", "-close_pos"],
    use_index_timing=True,
    use_board_timing=False,
    portfolio_num_j=5,
    portfolio_num_i=2,
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    from config import get_config
    from data import compute_trade_date_offset

    cfg = get_config()
    start_date = str(cfg.backtest.start_time)
    end_date = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days > 0:
        start_date, end_date = compute_trade_date_offset(
            start_date,
            end_date,
            offset_days,
            exchange=cfg.tushare.exchange,
            cal_start=cfg.tushare.trade_cal_start,
            cal_end=cfg.tushare.trade_cal_end,
            allow_clamp=True,
            stock_code=stock_code,
        )

    index_df = read_index_cached(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "amount", "high", "low", "open"],
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["time_ok"] = (
        (index_df["ret10"] > -0.10) & (index_df["ret20"] > -0.15)
    ).fillna(False).astype(bool)
    return index_df


def _indicators(df: pd.DataFrame) -> None:
    price_range = (df["high"] - df["low"]).replace(0, np.nan)
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(6, min_periods=6).mean()
    loss = (-delta.clip(upper=0)).rolling(6, min_periods=6).mean()
    rs = gain / loss

    df["ma_fast"] = df["close"].rolling(20, min_periods=20).mean()
    df["ma_mid"] = df["close"].rolling(60, min_periods=60).mean()
    df["ma_slow"] = df["close"].rolling(120, min_periods=120).mean()
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_5"] = df["close"].pct_change(5)
    df["ret_20"] = df["close"].pct_change(20)
    df["ret_60"] = df["close"].pct_change(60)
    df["vol_ma_30"] = df["volume"].rolling(30, min_periods=30).mean()
    df["vol_ratio"] = (df["volume"] / df["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]
    df["body_pct"] = ((df["close"] - df["open"]).abs() / price_range).clip(lower=0.0, upper=1.0)
    df["lower_shadow_pct"] = (
        (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0.0) / price_range
    )
    df["upper_shadow_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0) / price_range
    )
    df["close_pos"] = ((df["close"] - df["low"]) / price_range).clip(lower=0.0, upper=1.0)
    df["rsi_6"] = 100 - (100 / (1 + rs))


def _score(df: pd.DataFrame) -> None:
    drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    body_score = df["body_pct"].clip(lower=0.0, upper=1.0)
    close_score = df["close_pos"].clip(lower=0.0, upper=1.0)
    range_score = df["range_pct"].clip(lower=0.0, upper=0.18)
    rsi_reset = ((65.0 - df["rsi_6"]).clip(lower=0.0, upper=30.0)) / 30.0
    lower_penalty = df["lower_shadow_pct"].clip(lower=0.0, upper=1.0)
    upper_penalty = df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    raw_score = (
        0.8 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.6 * body_score
        + 0.9 * close_score
        + 0.1 * range_score
        + 0.3 * rsi_reset
        - 0.4 * lower_penalty
        - 1.0 * upper_penalty
    )
    finalize_score(df, raw_score)


def _conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    trend_ok = (
        (df["ma_fast"] > df["ma_mid"])
        & (df["ma_mid"] > df["ma_slow"])
        & (df["ret_60"] > 0.04)
    )
    drop_ok = (
        (df["ret_1"] <= -0.028)
        & (df["ret_1"] >= -0.048)
    )
    range_ok = (df["range_pct"] >= 0.060) & (df["range_pct"] <= 0.120)
    shape_ok = (
        (df["body_pct"] >= 0.28)
        & (df["close_pos"] >= 0.55)
        & (df["lower_shadow_pct"] <= 0.18)
        & (df["upper_shadow_pct"] <= 0.24)
    )
    volume_ok = (
        (df["vol_ratio"] >= 1.50)
        & (df["vol_ratio"] <= 3.00)
        & (df["rsi_6"] <= 60)
    )
    buy_cond = trend_ok & drop_ok & range_ok & shape_ok & volume_ok

    time_exit = buy_cond.shift(4)
    take_profit = (df["ret_1"] >= 0.012) | (df["ret_3"] >= 0.026)
    stop_loss = (df["ret_1"] <= -0.042) | (df["ret_3"] <= -0.050) | (df["close"] < df["ma_fast"])
    sell_cond = time_exit | take_profit | stop_loss
    return buy_cond, sell_cond


def trade_function(df: pd.DataFrame) -> pd.DataFrame:
    return run_template_strategy(
        df,
        strategy_meta=STRATEGY_META,
        build_time_ok=build_time_ok,
        indicators_block=_indicators,
        score_block=_score,
        conditions_block=_conditions,
    )
