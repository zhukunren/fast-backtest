import pandas as pd

from strategy_helpers import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "stable_liquidity_medium_strength",
    "hypothesis": "Among consistently liquid A-shares, stocks with positive medium-term momentum and trend confirmation tend to continue outperforming when their short-term return and RSI are not overheated.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 20,
    "portfolio_num_i": 5,
    "required_fields": ["trade_date", "close", "volume", "amount"],
    "universe_assumption": "A-share daily bars prefiltered for listing status, tradability, and basic liquidity; amount is comparable through time for each stock.",
    "validation": "Use walk-forward tests with point-in-time universes, transaction costs, limit-up/down and suspension constraints; compare fixed-date top-N selections and liquidity buckets.",
    "expected_market_regimes": ["broad or selective uptrends", "medium-term momentum markets", "stable-liquidity markets"],
}


def trade_function(df):
    data = preprocess_ohlcv(df).copy()
    data = data.sort_values("trade_date", kind="mergesort").reset_index(drop=True)

    close = pd.to_numeric(data["close"], errors="coerce")
    amount = pd.to_numeric(data["amount"], errors="coerce")

    ret_1d = close.pct_change(1)
    momentum_60d = close.pct_change(60)
    short_return_5d = close.pct_change(5)
    ma_20 = close.rolling(20, min_periods=20).mean()
    ma_60 = close.rolling(60, min_periods=60).mean()

    amount_mean_20 = amount.rolling(20, min_periods=20).mean()
    amount_std_20 = amount.rolling(20, min_periods=20).std(ddof=0)
    amount_cv_20 = amount_std_20.div(amount_mean_20.where(amount_mean_20 > 0))

    gains = ret_1d.clip(lower=0).rolling(14, min_periods=14).mean()
    losses = (-ret_1d.clip(upper=0)).rolling(14, min_periods=14).mean()
    rsi_14 = 100 * gains.div(gains + losses).fillna(0.5)

    trend_strength = close.div(ma_60).sub(1)
    liquidity_stability = amount_cv_20.rsub(1).clip(lower=-1, upper=1)
    heat_penalty = short_return_5d.clip(lower=0)
    data["score"] = (
        0.55 * momentum_60d
        + 0.25 * trend_strength
        + 0.20 * liquidity_stability
        - 0.35 * heat_penalty
    ).replace([float("inf"), float("-inf")], pd.NA).fillna(-1.0)

    buy_cond = (
        (amount_mean_20 > 0)
        & (amount_cv_20 <= 0.65)
        & (momentum_60d > 0.08)
        & (close > ma_20)
        & (ma_20 > ma_60)
        & short_return_5d.between(-0.03, 0.10)
        & rsi_14.between(50, 70)
    ).fillna(False)

    sell_cond = (
        (close < ma_20)
        | (momentum_60d < 0)
        | (short_return_5d > 0.16)
        | (rsi_14 > 78)
        | (amount_cv_20 > 1.0)
    ).fillna(False)

    return finalize_signals(data, buy_cond, sell_cond)
