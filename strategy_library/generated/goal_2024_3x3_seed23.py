"""Float-cap adjusted turnover acceleration with price momentum confirmation."""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "goal_2024_3x3_seed23",
    "required_fields": [
        "trade_date", "stock_code", "open", "high", "low", "close", "volume",
        "amount", "float_share",
    ],
    "price_columns": ["amount", "float_share"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "Trend continuation confirmed by acceleration in cash turnover relative to prior float market value; a volume-only breakout is an alternative.",
        "buy_logic": "Require a medium-term price trend and breakout, then confirm with rising float-cap-adjusted turnover. float_share is lagged one session; amount is measured in thousands of CNY.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False, observed=True)
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    amount_thousand = df["amount"].astype(float)

    ma10 = grouped["close"].transform(lambda s: s.rolling(10, min_periods=8).mean())
    ma20 = grouped["close"].transform(lambda s: s.rolling(20, min_periods=15).mean())
    ma60 = grouped["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    prior_high10 = grouped["high"].transform(lambda s: s.shift(1).rolling(10, min_periods=8).max())
    ret20 = grouped["close"].pct_change(20)
    ret60 = grouped["close"].pct_change(60)
    ret3 = grouped["close"].pct_change(3)
    daily_ret = grouped["close"].pct_change()
    vol20 = daily_ret.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).std()
    )

    # amount is CNY thousands; float_share is ten-thousand shares. Lag both share count
    # and price denominator one bar: (amount*1e3)/(shares*1e4*price).
    prior_float_share = grouped["float_share"].shift(1).astype(float)
    prior_close = grouped["close"].shift(1).astype(float)
    float_market_value_thousand_cny = prior_float_share * 10.0 * prior_close
    turnover_fraction = amount_thousand / float_market_value_thousand_cny.replace(0, np.nan)
    turnover_5 = turnover_fraction.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.rolling(5, min_periods=4).mean()
    )
    turnover_20 = turnover_fraction.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean()
    )
    turnover_acceleration = turnover_5 / turnover_20.replace(0, np.nan)

    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["prior_high10"] = prior_high10
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["ret3"] = ret3
    out["volatility20"] = vol20
    out["turnover_fraction_5"] = turnover_5
    out["turnover_acceleration"] = turnover_acceleration
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    trend = (out["close"] > out["ma20"]) & (out["ma20"] > out["ma60"])
    breakout = (out["close"] > out["prior_high10"]) & (out["ret20"] > 0.08) & (out["ret60"] > 0.15)
    turnover_confirm = out["turnover_acceleration"].between(1.20, 2.8) & out["turnover_fraction_5"].between(0.005, 0.08)
    buy = trend & breakout & turnover_confirm
    sell = (out["close"] < out["ma20"] * 0.97) | ((out["ret3"] < -0.07) & (out["close"] < out["ma10"]))
    out["candidate_priority"] = (
        out["ret60"].fillna(-1) * 0.55
        + out["ret20"].fillna(-1) * 0.25
        + np.log1p(out["turnover_acceleration"].clip(lower=0, upper=4).fillna(0)) * 0.10
        + out["close_location"].fillna(0) * 0.05
        - out["volatility20"].fillna(0.1) * 1.2
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        from strategies.api import compute_feature_batch
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        from strategies.api import compute_signal_batch
        return compute_signal_batch(panel, _signals)
