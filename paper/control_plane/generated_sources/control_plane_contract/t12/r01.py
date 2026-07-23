import pandas as pd

from strategy_utils import finalize_signals, preprocess_ohlcv


STRATEGY_META = {
    "name": "return_volume_amount_synchronous_acceleration",
    "hypothesis": "Stocks whose recent return, volume, and turnover amount all accelerate together, while avoiding extreme one-day gains, may exhibit persistent but not yet overheated momentum.",
    "sort_spec": {"column": "score", "ascending": False},
    "portfolio_num_j": 10,
    "portfolio_num_i": 1,
    "required_fields": ["trade_date", "close", "volume", "amount"],
    "universe_assumption": "A-share daily bars with comparable, positive volume and amount data; the upstream universe handles eligibility and tradability filters.",
    "validation": "Use chronological walk-forward validation and compare top-score portfolios with an eligible-universe benchmark, including turnover and transaction costs; separately test limit-up and high-volatility periods.",
    "expected_market_regimes": ["broad momentum", "liquidity expansion", "risk-on recovery"],
}


def trade_function(df):
    out = preprocess_ohlcv(df)
    out = out.sort_values("trade_date", kind="mergesort").copy()
    out["daily_return"] = out["close"].pct_change(fill_method=None)

    out = out.sort_values("trade_date", kind="mergesort")
    out["return_recent"] = out["close"].pct_change(3, fill_method=None)
    out = out.sort_values("trade_date", kind="mergesort")
    out["return_prior"] = out["return_recent"].shift(3)
    out["return_accel"] = out["return_recent"] - out["return_prior"]

    out = out.sort_values("trade_date", kind="mergesort")
    out["volume_recent"] = out["volume"].rolling(3, min_periods=3).mean()
    out = out.sort_values("trade_date", kind="mergesort")
    out["volume_prior"] = out["volume_recent"].shift(3)
    out["volume_accel"] = out["volume_recent"].div(out["volume_prior"].where(out["volume_prior"] > 0)) - 1.0

    out = out.sort_values("trade_date", kind="mergesort")
    out["amount_recent"] = out["amount"].rolling(3, min_periods=3).mean()
    out = out.sort_values("trade_date", kind="mergesort")
    out["amount_prior"] = out["amount_recent"].shift(3)
    out["amount_accel"] = out["amount_recent"].div(out["amount_prior"].where(out["amount_prior"] > 0)) - 1.0

    out["score"] = (
        out["return_accel"].clip(-0.20, 0.20) * 5.0
        + out["volume_accel"].clip(-1.0, 3.0)
        + out["amount_accel"].clip(-1.0, 3.0)
    ).fillna(0.0)

    buy_cond = (
        (out["return_recent"] > 0)
        & (out["return_accel"] > 0)
        & (out["volume_accel"] > 0)
        & (out["amount_accel"] > 0)
        & (out["daily_return"] > 0)
        & (out["daily_return"] <= 0.07)
    ).fillna(False)
    sell_cond = (
        (out["return_accel"] <= 0)
        | (out["volume_accel"] <= 0)
        | (out["amount_accel"] <= 0)
        | (out["daily_return"] > 0.09)
    ).fillna(False)
    return finalize_signals(out, buy_cond, sell_cond)
