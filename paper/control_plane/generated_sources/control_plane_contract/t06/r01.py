import pandas as pd

from strategy_utils import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "gap_down_fast_reclaim",
    "hypothesis": "A stock that quickly closes back above the pre-gap close after a downward opening gap may exhibit short-term recovery momentum; a renewed close below that reference invalidates the recovery.",
    "sort_spec": [{"field": "score", "ascending": False}],
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["stock_code", "trade_date", "open", "close"],
    "universe_assumption": "A-share daily bars with one row per stock and trade date; suspended or otherwise untradable securities should be filtered by the upstream universe.",
    "validation": "Verify signals on fixed date slices and confirm that each purchase follows a downward gap within five trading sessions, closes above the corresponding pre-gap close, and exits on a subsequent close below it.",
    "expected_market_regimes": ["broad-market rebound", "range-bound market", "short-lived panic reversal"],
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()

    grouped = df.groupby("stock_code", sort=False)
    previous_close = grouped["close"].shift(1)
    previous_day_close = grouped["close"].shift(1)
    gap_down = (df["open"] / previous_close - 1.0) <= -0.02

    row_number = grouped.cumcount()
    gap_reference = previous_close.where(gap_down).groupby(df["stock_code"], sort=False).ffill()
    gap_row = row_number.where(gap_down).groupby(df["stock_code"], sort=False).ffill()
    gap_age = row_number - gap_row
    previous_reference = gap_reference.groupby(df["stock_code"], sort=False).shift(1)

    fast_window = gap_age.between(0, 5)
    reclaim_cross = (df["close"] >= gap_reference) & (
        previous_day_close < previous_reference
    )
    buy_cond = (fast_window & reclaim_cross & gap_reference.notna()).fillna(False)

    breakdown_cross = (df["close"] < gap_reference) & (
        previous_day_close >= previous_reference
    )
    sell_cond = (breakdown_cross & gap_reference.notna()).fillna(False)

    gap_depth = (1.0 - df["open"] / gap_reference).clip(lower=0.0)
    reclaim_strength = (df["close"] / gap_reference - 1.0).clip(lower=0.0)
    speed_bonus = ((5.0 - gap_age.clip(lower=0.0, upper=5.0)) / 5.0).fillna(0.0)
    df["score"] = (
        100.0 * gap_depth.fillna(0.0)
        + 100.0 * reclaim_strength.fillna(0.0)
        + speed_bonus
    ).astype(float)

    return finalize_signals(df, buy_cond, sell_cond)
