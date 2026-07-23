import pandas as pd

from strategy_helpers import preprocess_ohlcv, finalize_signals


STRATEGY_META = {
    "name": "gap_down_fast_reclaim",
    "hypothesis": "A stock that quickly closes back above the pre-gap close after a meaningful downward opening gap may exhibit short-term reversal strength; the thesis is invalidated when it subsequently closes below that reclaimed level.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "open", "close"],
    "universe_assumption": "Applied independently to each A-share instrument with daily, forward-adjusted OHLCV data; suspended or otherwise untradable sessions should be removed by the upstream universe.",
    "validation": "Use walk-forward tests with execution no earlier than the next tradable bar, and compare gap thresholds, reclaim windows, transaction costs, limit-price constraints, and delisting/survivorship handling.",
    "expected_market_regimes": ["short-term panic reversals", "range-bound markets", "broad market recoveries"]
}


def trade_function(df):
    df = preprocess_ohlcv(df)
    df = df.sort_values("trade_date", kind="mergesort").copy()

    previous_close = df["close"].shift(1)
    gap_ratio = df["open"] / previous_close - 1.0
    gap_event = previous_close.notna() & (gap_ratio <= -0.03)

    buy_cond = pd.Series(False, index=df.index, dtype=bool)
    sell_cond = pd.Series(False, index=df.index, dtype=bool)
    score = pd.Series(0.0, index=df.index, dtype=float)

    active_level = None
    gap_size = 0.0
    sessions_since_gap = 0
    holding = False

    for pos, idx in enumerate(df.index):
        close_value = df.at[idx, "close"]

        if holding:
            if pd.notna(close_value) and close_value < active_level:
                sell_cond.at[idx] = True
                holding = False
                active_level = None
                gap_size = 0.0
                sessions_since_gap = 0
            continue

        if bool(gap_event.iloc[pos]):
            active_level = float(previous_close.iloc[pos])
            gap_size = max(0.0, -float(gap_ratio.iloc[pos]))
            sessions_since_gap = 0

        if active_level is None:
            continue

        sessions_since_gap += 1
        if pd.notna(close_value) and close_value >= active_level:
            buy_cond.at[idx] = True
            holding = True
            reclaim_strength = float(close_value) / active_level - 1.0
            speed_bonus = (4.0 - sessions_since_gap) / 3.0
            score.at[idx] = gap_size + reclaim_strength + max(0.0, speed_bonus)
        elif sessions_since_gap >= 3:
            active_level = None
            gap_size = 0.0
            sessions_since_gap = 0

    df["score"] = score
    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    return finalize_signals(df, buy_cond, sell_cond)
