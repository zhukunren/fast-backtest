"""First volatility-base breakout in 20%-limit growth shares under strong breadth."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "goal_2024_3x3_seed62",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "hypothesis": "In strong market breadth, 20%-limit growth shares forming a narrow volatility base can produce higher-quality continuation when the first closing breakout is supported by sufficient turnover and a restrained opening gap.",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "profile": {
        "summary": "A volatility-base breakout in ChiNext/STAR stocks, filtered by all-market breadth, minimum turnover and a capped opening gap; `amount` is measured in CNY thousands. A slower alternative is a longer 30-session base.",
        "buy_logic": "Require broad participation and a rising 20/60-session trend, recent range and return-volatility compression, then the first close above the prior 20-session high with sufficient turnover and no excessive opening gap.",
    }
}


def _features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    by = df.groupby("stock_code", sort=False, observed=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    open_ = pd.to_numeric(df["open"], errors="coerce")
    high = pd.to_numeric(df["high"], errors="coerce")
    low = pd.to_numeric(df["low"], errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    amount_thousand = pd.to_numeric(df["amount"], errors="coerce")
    prior_close = by["close"].shift(1).astype(float)
    ma20 = by["close"].transform(lambda s: s.rolling(20, min_periods=16).mean())
    ma60 = by["close"].transform(lambda s: s.rolling(60, min_periods=45).mean())
    ma60_lag = by["close"].transform(lambda s: s.shift(15).rolling(60, min_periods=45).mean())
    high20 = by["high"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).max())
    prior_high20 = by["high"].transform(lambda s: s.shift(2).rolling(20, min_periods=16).max())
    low20 = by["low"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).min())
    ret1 = by["close"].pct_change()
    ret20 = by["close"].pct_change(20)
    ret60 = by["close"].pct_change(60)
    vol10 = ret1.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).std())
    vol40 = ret1.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(40, min_periods=30).std()
    )
    daily_range = (high - low) / close.replace(0, np.nan)
    range10 = daily_range.groupby(df["stock_code"], sort=False).transform(lambda s: s.rolling(10, min_periods=8).mean())
    range40 = daily_range.groupby(df["stock_code"], sort=False).transform(
        lambda s: s.shift(10).rolling(40, min_periods=30).mean()
    )
    volume_mean = by["volume"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).mean())
    above20 = (close > ma20).where(ma20.notna())
    breadth20_by_date = above20.groupby(df["trade_date"], sort=False).mean().sort_index()
    breadth20 = df["trade_date"].map(breadth20_by_date)
    out["prior_close"] = prior_close
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["ma60_lag"] = ma60_lag
    out["high20"] = high20
    out["prior_high20"] = prior_high20
    out["low20"] = low20
    out["ret20"] = ret20
    out["ret60"] = ret60
    out["vol10"] = vol10
    out["vol40"] = vol40
    out["range10"] = range10
    out["range40"] = range40
    out["volume_ratio"] = volume / volume_mean.replace(0, np.nan)
    out["amount_cny"] = amount_thousand * 1000.0
    out["amount_20d_median_cny"] = (
        by["amount"].transform(lambda s: s.shift(1).rolling(20, min_periods=16).median()) * 1000.0
    )
    out["gap_return"] = open_ / prior_close.replace(0, np.nan) - 1
    out["close_location"] = (close - low) / (high - low).replace(0, np.nan)
    out["close_vs_high20"] = close / high20.replace(0, np.nan) - 1
    out["breadth20"] = breadth20
    out["growth_board"] = df["stock_code"].astype(str).str.startswith(("300", "301", "688"))
    return out


def _signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    strong_market = out["breadth20"] > 0.56
    trend = (
        (out["close"] > out["ma20"])
        & (out["ma20"] > out["ma60"])
        & (out["ma60"] > out["ma60_lag"] * 1.01)
        & (out["ret60"] > 0.06)
    )
    quiet_base = (
        (out["range10"] < out["range40"] * 0.78)
        & (out["vol10"] < out["vol40"] * 0.80)
        & (out["close"] > out["low20"] * 1.08)
        & (out["close_vs_high20"] < 0.03)
    )
    first_close_break = (out["close"] > out["high20"]) & (out["prior_close"] <= out["prior_high20"])
    turnover_ok = (out["amount_cny"] > 120_000_000) & (out["amount_cny"] > out["amount_20d_median_cny"] * 1.15)
    gap_and_close = (
        out["gap_return"].between(-0.005, 0.045)
        & (out["close"] > out["open"])
        & (out["close_location"] > 0.78)
        & (out["close"] > out["prior_close"] * 1.02)
    )
    buy = (
        out["growth_board"]
        & strong_market
        & trend
        & quiet_base
        & first_close_break
        & turnover_ok
        & gap_and_close
        & out["volume_ratio"].between(1.2, 4.0)
    )
    sell = (out["close"] < out["ma20"] * 0.96) | (out["close"] < out["high20"] * 0.88)
    out["candidate_priority"] = (
        out["ret60"].clip(-0.2, 0.8).fillna(-1) * 0.30
        + out["ret20"].clip(-0.2, 0.4).fillna(-1) * 0.25
        + out["breadth20"].fillna(0) * 0.15
        + out["volume_ratio"].clip(0, 4).fillna(0) * 0.08
        + out["close_location"].fillna(0) * 0.12
        - out["vol10"].clip(upper=0.15).fillna(0.15) * 0.25
    )
    return buy.fillna(False), sell.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _signals)
