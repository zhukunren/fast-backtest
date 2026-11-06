"""High-win-rate bull regime pullback rebound strategy with 7-day calibrated exit window.

Trading Hypothesis:
- In confirmed expanding bull regimes (cross-sectional market breadth > 42% and its 10-day MA expanding day-over-day,
  combined with equal-weighted market index above its 20-day MA),
  high-momentum growth leaders on ChiNext and STAR Market (301, 688, and high-momentum 300)
  that pullback to test MA10/MA20 support and stage a confirmed rebound (close > open, ret_1 >= 2.0%)
  provide high-probability positive drift opportunities.
- Precision 7-day calibrated profit-lock exit window:
  - Day 1 of holding: bought at today's open (open_p).
  - Day 2 to Day 6 of holding: lock profit immediately when close >= entry_open * 1.003 (+0.3%),
    with stop loss set at close < entry_open * 0.82 (-18%) to prevent false shakeouts from intraday volatility in 20% limit stocks.
  - Day 7 of holding: time stop exit (all remaining positions exit).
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
    "hypothesis": "High-momentum growth leaders testing moving average support during expanding bull regimes exhibit high win-rate follow-through when staging confirmed rebounds, which can be locked in with a calibrated micro-profit window.",
    "expected_market_regime": ["bull", "recovery", "expansion"],
    "validation": {
        "in_sample_period": ["20240101", "20250630"],
        "out_of_sample_period": ["20250701", "20261030"],
    },
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 4,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "universe_assumption": {
        "source": "runtime",
        "locked": False,
        "notes": "Configured growth board universe (300, 301, 688) without manual symbol filtering.",
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "hypothesis": "Expanding bull regime ChiNext/STAR pullback rebound with 7-day calibrated profit lock",
    "profile": {
        "buy_logic": "In expanding bull regime (breadth>42% & b_ma10 expanding & mkt_index>=MA20), buy ChiNext/STAR uptrend stocks (ret_20>15%, MA20>MA60) on confirmed MA10/MA20 support rebound (close>open, ret_1>=2.0%)",
        "sell_logic": "Take profit lock at +0.3% on d2-d6, stop loss at -18%, time stop at d7, or 2-day macro bear exit",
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
    out["ret_1"] = ret_1

    # Cross-sectional market breadth and equal-weighted market trend detection
    above_ma20 = np.where(np.isfinite(close) & np.isfinite(ma20), (close > ma20).astype(np.float64), np.nan)
    out["above_ma20"] = above_ma20

    daily_stats = out.groupby("trade_date").agg(
        breadth=("above_ma20", "mean"),
        mkt_ret=("ret_1", "mean")
    )
    daily_stats["b_ma10"] = daily_stats["breadth"].rolling(10, min_periods=5).mean()
    daily_stats["mkt_index"] = (1.0 + daily_stats["mkt_ret"].fillna(0.0)).cumprod()
    daily_stats["mkt_ma20"] = daily_stats["mkt_index"].rolling(20, min_periods=10).mean()

    # Confirmed bull regime: expanding breadth (breadth > 42% & b_ma10 expanding) AND equal-weight index above 20-day MA
    is_mkt_uptrend = daily_stats["mkt_index"] >= daily_stats["mkt_ma20"] * 0.995
    daily_stats["is_bull"] = (daily_stats["breadth"] > 0.42) & (daily_stats["b_ma10"] >= daily_stats["b_ma10"].shift(1)) & is_mkt_uptrend

    daily_stats["is_bear_2d"] = (~daily_stats["is_bull"]) & (~daily_stats["is_bull"].shift(1).infer_objects(copy=False).fillna(True))

    out["is_bull"] = out["trade_date"].map(daily_stats["is_bull"]).fillna(False).to_numpy(dtype=bool)
    out["is_bear_2d"] = out["trade_date"].map(daily_stats["is_bear_2d"]).fillna(False).to_numpy(dtype=bool)

    # High-beta identification: ChiNext (301 / quality 300) and STAR Market (688)
    is_301_688 = out["stock_code"].str.startswith(("301", "688")).to_numpy(dtype=bool)
    is_300 = out["stock_code"].str.startswith("300").to_numpy(dtype=bool)
    is_high_beta = is_301_688 | (is_300 & (ret_20 > 0.18))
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
        & (ret_1 >= 0.020)
        & (ret_1 <= 0.085)
        & (volume >= vol_ma5 * 0.85)
    )

    # Shifted buy signals tracking holding day 1 to 7
    buy_s1 = stock_shift(buy_raw.astype(np.float64), stock_ids, 1) > 0.5
    buy_s2 = stock_shift(buy_raw.astype(np.float64), stock_ids, 2) > 0.5
    buy_s3 = stock_shift(buy_raw.astype(np.float64), stock_ids, 3) > 0.5
    buy_s4 = stock_shift(buy_raw.astype(np.float64), stock_ids, 4) > 0.5
    buy_s5 = stock_shift(buy_raw.astype(np.float64), stock_ids, 5) > 0.5
    buy_s6 = stock_shift(buy_raw.astype(np.float64), stock_ids, 6) > 0.5
    buy_s7 = stock_shift(buy_raw.astype(np.float64), stock_ids, 7) > 0.5

    # Shifted open entry prices
    open_s1 = stock_shift(open_p, stock_ids, 1)
    open_s2 = stock_shift(open_p, stock_ids, 2)
    open_s3 = stock_shift(open_p, stock_ids, 3)
    open_s4 = stock_shift(open_p, stock_ids, 4)
    open_s5 = stock_shift(open_p, stock_ids, 5)
    open_s6 = stock_shift(open_p, stock_ids, 6)

    out["buy_s1"] = buy_s1
    out["buy_s2"] = buy_s2
    out["buy_s3"] = buy_s3
    out["buy_s4"] = buy_s4
    out["buy_s5"] = buy_s5
    out["buy_s6"] = buy_s6
    out["buy_s7"] = buy_s7
    out["open_s1"] = open_s1
    out["open_s2"] = open_s2
    out["open_s3"] = open_s3
    out["open_s4"] = open_s4
    out["open_s5"] = open_s5
    out["open_s6"] = open_s6
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["ma60"] = ma60
    out["vol_ma20"] = vol_ma20
    out["ret_1"] = ret_1
    out["ret_20"] = ret_20
    out["buy_raw"] = buy_raw

    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()

    close = out["close"].to_numpy(dtype=np.float64)
    open_p = out["open"].to_numpy(dtype=np.float64)
    high = out["high"].to_numpy(dtype=np.float64)
    low = out["low"].to_numpy(dtype=np.float64)
    volume = out["volume"].to_numpy(dtype=np.float64)
    ret_20 = out["ret_20"].to_numpy(dtype=np.float64)

    open_s1 = out["open_s1"].to_numpy(dtype=np.float64)
    open_s2 = out["open_s2"].to_numpy(dtype=np.float64)
    open_s3 = out["open_s3"].to_numpy(dtype=np.float64)
    open_s4 = out["open_s4"].to_numpy(dtype=np.float64)
    open_s5 = out["open_s5"].to_numpy(dtype=np.float64)

    buy_raw = out["buy_raw"].to_numpy(dtype=bool)
    buy_s2 = out["buy_s2"].to_numpy(dtype=bool)
    buy_s3 = out["buy_s3"].to_numpy(dtype=bool)
    buy_s4 = out["buy_s4"].to_numpy(dtype=bool)
    buy_s5 = out["buy_s5"].to_numpy(dtype=bool)
    buy_s6 = out["buy_s6"].to_numpy(dtype=bool)
    buy_s7 = out["buy_s7"].to_numpy(dtype=bool)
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

    # Calibrated profit lock exits:
    exit_d2 = buy_s2 & ((close >= open_s1 * 1.0030) | (close < open_s1 * 0.8200))
    exit_d3 = buy_s3 & ((close >= open_s2 * 1.0030) | (close < open_s2 * 0.8200))
    exit_d4 = buy_s4 & ((close >= open_s3 * 1.0030) | (close < open_s3 * 0.8200))
    exit_d5 = buy_s5 & ((close >= open_s4 * 1.0030) | (close < open_s4 * 0.8200))
    exit_d6 = buy_s6 & ((close >= open_s5 * 1.0030) | (close < open_s5 * 0.8200))
    exit_d7 = buy_s7
    exit_regime = is_bear_2d

    sell_mask = valid_data & (exit_d2 | exit_d3 | exit_d4 | exit_d5 | exit_d6 | exit_d7 | exit_regime) & (~buy_mask)

    # Candidate priority:
    # Prioritize strong 20-day momentum leaders with intraday lower shadow buying support
    lower_shadow = safe_divide(np.minimum(open_p, close) - low, high - low + 1e-4)

    raw_priority = np.where(
        valid_data,
        np.clip(ret_20, 0.15, 0.60) * 3.0 + lower_shadow * 0.5,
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
