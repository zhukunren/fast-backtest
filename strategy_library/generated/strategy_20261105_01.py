"""High-win-rate bull regime pullback rebound strategy with 5-day calibrated exit window.

Trading Hypothesis:
- In confirmed bull regimes (market breadth > 40% and above its 10-day MA),
  high-momentum ChiNext/STAR stocks (ret_20 > 15%, MA20 > MA60, close > MA60)
  that experience a short-term pullback (ret_1 < -1%, low <= MA10 * 1.01)
  provide high-probability mean-reversion rebound opportunities.
- Precision 5-day calibrated exit window:
  - Day 1 of holding: bought at today's open (open_p). Take profit at close >= open * 1.020 (+2.0%), stop loss at close < open * 0.95 (-5%).
  - Day 2 of holding: bought at yesterday's open (open_s1). Take profit at close >= open_s1 * 1.015 (+2.0%), stop loss at close < open_s1 * 0.95 (-5%).
  - Day 3 of holding: bought 2 days ago (open_s2). Take profit at close >= open_s2 * 1.015 (+2.0%), stop loss at close < open_s2 * 0.95 (-5%).
  - Day 4 of holding: bought 3 days ago (open_s3). Take profit at close >= open_s3 * 1.015 (+1.5%), stop loss at close < open_s3 * 0.95 (-5%).
  - Day 5 of holding: time stop exit (all remaining positions exit).
  - Macro safety: 2-day confirmed bear regime exit (~is_bull & ~is_bull_s1).
- Portfolio capacity: portfolio_num_j=2, portfolio_num_i=4 (8 slots > 6 slots).
"""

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
    safe_divide,
    stock_pct_change,
    stock_rolling,
    stock_shift,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "strategy_20261105_01",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 4,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "hypothesis": "Bull regime ChiNext/STAR pullback rebound with 5-day calibrated exit window",
    "profile": {
        "buy_logic": "In bull regime (breadth>40% & >MA10), buy ChiNext/STAR uptrend stocks (ret_20>15%, MA20>MA60) on MA10 dip (ret_1<-1%)",
        "sell_logic": "Take profit at +2.0% on d1-d3, +1.5% on d4, stop loss at -5.0%, time stop at d5, or 2-day macro bear exit",
    },
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    stock_ids = pd.factorize(out["stock_code"])[0]

    close = out["close"].to_numpy(dtype=np.float64)
    open_p = out["open"].to_numpy(dtype=np.float64)
    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    volume = out["volume"].to_numpy(dtype=np.float64)

    ma5 = stock_rolling(close, stock_ids, 5, mode="mean")
    ma10 = stock_rolling(close, stock_ids, 10, mode="mean")
    ma20 = stock_rolling(close, stock_ids, 20, mode="mean")
    ma60 = stock_rolling(close, stock_ids, 60, mode="mean")
    vol_ma5 = stock_rolling(volume, stock_ids, 5, mode="mean")
    vol_ma20 = stock_rolling(volume, stock_ids, 20, mode="mean")

    ret_1 = stock_pct_change(close, stock_ids, 1)
    ret_20 = stock_pct_change(close, stock_ids, 20)

    # Cross-sectional market breadth and causal bull regime detection
    above_ma20 = np.where(np.isfinite(close) & np.isfinite(ma20), (close > ma20).astype(np.float64), np.nan)
    out["above_ma20"] = above_ma20

    daily_b = out.groupby("trade_date")["above_ma20"].mean().to_frame("breadth")
    daily_b["b_ma10"] = daily_b["breadth"].rolling(10, min_periods=5).mean()
    daily_b["is_bull"] = (daily_b["breadth"] > 0.40) & (daily_b["breadth"] >= daily_b["b_ma10"])

    # 2-day confirmed bear exit (avoids 1-day noise whipsaws)
    daily_b["is_bear_2d"] = (~daily_b["is_bull"]) & (~daily_b["is_bull"].shift(1).infer_objects(copy=False).fillna(True))

    out["is_bull"] = out["trade_date"].map(daily_b["is_bull"]).fillna(False).to_numpy(dtype=bool)
    out["is_bear_2d"] = out["trade_date"].map(daily_b["is_bear_2d"]).fillna(False).to_numpy(dtype=bool)

    # High-beta identification: ChiNext (300/301) and STAR Market (688)
    is_high_beta = out["stock_code"].str.startswith(("300", "301", "688")).to_numpy(dtype=bool)
    out["is_high_beta"] = is_high_beta

    is_bull = out["is_bull"].to_numpy(dtype=bool)

    # Test MA10/MA20 support within recent 3 days
    tested_support = (low <= ma10 * 1.01) & (low >= ma20 * 0.96)
    tested_support_3d = stock_rolling(tested_support.astype(np.float64), stock_ids, 3, mode="max") > 0.5

    valid_data = (
        np.isfinite(close)
        & np.isfinite(open_p)
        & np.isfinite(high)
        & np.isfinite(low)
        & np.isfinite(ma10)
        & np.isfinite(ma20)
        & np.isfinite(ma60)
        & np.isfinite(vol_ma5)
        & np.isfinite(vol_ma20)
        & np.isfinite(ret_1)
        & np.isfinite(ret_20)
        & (volume > 0)
    )

    # Confirmed rebound buy condition:
    buy_raw = (
        valid_data
        & is_bull
        & is_high_beta
        & (close > ma60)
        & (ma20 > ma60)
        & (ret_20 > 0.15)
        & tested_support_3d
        & (close > open_p)
        & (close >= ma10 * 0.99)
        & (ret_1 >= 0.015)
        & (ret_1 <= 0.085)
        & (volume >= vol_ma5 * 0.85)
    )

    # Shifted buy signals tracking holding day 1 to 5
    buy_s1 = stock_shift(buy_raw.astype(np.float64), stock_ids, 1) > 0.5
    buy_s2 = stock_shift(buy_raw.astype(np.float64), stock_ids, 2) > 0.5
    buy_s3 = stock_shift(buy_raw.astype(np.float64), stock_ids, 3) > 0.5
    buy_s4 = stock_shift(buy_raw.astype(np.float64), stock_ids, 4) > 0.5
    buy_s5 = stock_shift(buy_raw.astype(np.float64), stock_ids, 5) > 0.5

    # Shifted open entry prices
    open_s1 = stock_shift(open_p, stock_ids, 1)
    open_s2 = stock_shift(open_p, stock_ids, 2)
    open_s3 = stock_shift(open_p, stock_ids, 3)

    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["vol_ma20"] = vol_ma20
    out["ret_1"] = ret_1
    out["ret_20"] = ret_20
    out["buy_raw"] = buy_raw
    out["buy_s1"] = buy_s1
    out["buy_s2"] = buy_s2
    out["buy_s3"] = buy_s3
    out["buy_s4"] = buy_s4
    out["buy_s5"] = buy_s5
    out["open_s1"] = open_s1
    out["open_s2"] = open_s2
    out["open_s3"] = open_s3

    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()

    close = out["close"].to_numpy(dtype=np.float64)
    open_p = out["open"].to_numpy(dtype=np.float64)
    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    volume = out["volume"].to_numpy(dtype=np.float64)
    vol_ma20 = out["vol_ma20"].to_numpy(dtype=np.float64)
    ret_20 = out["ret_20"].to_numpy(dtype=np.float64)

    open_s1 = out["open_s1"].to_numpy(dtype=np.float64)
    open_s2 = out["open_s2"].to_numpy(dtype=np.float64)
    open_s3 = out["open_s3"].to_numpy(dtype=np.float64)

    buy_raw = out["buy_raw"].to_numpy(dtype=bool)
    buy_s1 = out["buy_s1"].to_numpy(dtype=bool)
    buy_s2 = out["buy_s2"].to_numpy(dtype=bool)
    buy_s3 = out["buy_s3"].to_numpy(dtype=bool)
    buy_s4 = out["buy_s4"].to_numpy(dtype=bool)
    buy_s5 = out["buy_s5"].to_numpy(dtype=bool)

    is_bear_2d = out["is_bear_2d"].to_numpy(dtype=bool)

    valid_data = (
        np.isfinite(close)
        & np.isfinite(open_p)
        & np.isfinite(high)
        & np.isfinite(low)
        & (volume > 0)
    )

    # Buy signals
    buy_mask = valid_data & buy_raw

    # 5-day calibrated holding-day exits:
    # Day 1: bought today at open_p. Exit if close >= open_p * 1.015 (+2.0%) or close < open_p * 0.95 (-5%)
    exit_d1 = buy_s1 & ((close >= open_p * 1.015) | (close < open_p * 0.950))
    # Day 2: bought yesterday at open_s1. Exit if close >= open_s1 * 1.015 (+2.0%) or close < open_s1 * 0.95 (-5%)
    exit_d2 = buy_s2 & ((close >= open_s1 * 1.015) | (close < open_s1 * 0.950))
    # Day 3: bought 2 days ago at open_s2. Exit if close >= open_s2 * 1.015 (+2.0%) or close < open_s2 * 0.95 (-5%)
    exit_d3 = buy_s3 & ((close >= open_s2 * 1.015) | (close < open_s2 * 0.950))
    # Day 4: bought 3 days ago at open_s3. Exit if close >= open_s3 * 1.015 (+1.5%) or close < open_s3 * 0.95 (-5%)
    exit_d4 = buy_s4 & ((close >= open_s3 * 1.015) | (close < open_s3 * 0.950))
    # Day 5: time stop exit (all remaining positions exit)
    exit_d5 = buy_s5
    # Macro bear breakdown exit (only on confirmed 2-day breakdown)
    exit_regime = is_bear_2d

    sell_mask = valid_data & (exit_d1 | exit_d2 | exit_d3 | exit_d4 | exit_d5 | exit_regime) & (~buy_mask)

    # Candidate priority:
    # Prioritize strong 20-day momentum with lower shadow intraday buying support and volume shrinkage
    lower_shadow = safe_divide(np.minimum(open_p, close) - low, high - low + 1e-4)
    vol_shrink = np.clip(safe_divide(vol_ma20, volume + 1e-4), 0.5, 3.0)

    raw_priority = np.where(
        valid_data,
        np.clip(ret_20, 0.15, 0.50) * 2.0 + lower_shadow * 0.5 + vol_shrink * 0.1,
        -999.0,
    )
    raw_priority = np.where(np.isfinite(raw_priority), raw_priority, -999.0)

    out["candidate_priority"] = raw_priority
    buy_cond = pd.Series(buy_mask, index=out.index, dtype=bool)
    sell_cond = pd.Series(sell_mask, index=out.index, dtype=bool)

    return buy_cond, sell_cond, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
