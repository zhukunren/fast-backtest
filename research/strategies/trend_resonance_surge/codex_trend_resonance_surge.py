"""Dual-Horizon Trend Resonance and Pullback Surge Strategy.

Trading Hypothesis:
- In healthy market regimes (market breadth >= 40% and breadth >= MA10(breadth) * 0.98),
  leading high-beta growth stocks (ChiNext 300/301 and STAR 688) exhibiting strong
  trend alignment (Close > MA5 > MA20 > MA60, 20-day return > 20%) and institutional
  capital inflow (mf_ratio > 4%, volume > 1.25 * vol_ma20) generate strong forward upward drift.
- To prevent signal stacking and overlapping state, new buy signals are strictly isolated:
  a stock can only trigger if no buy signal occurred in the preceding 5 trading days.
- Cross-Sectional Conviction Filter:
  On each trading day, only the Top 4 highest-priority candidates are granted buy permissions.
  This prevents lower-conviction candidates (rank >= 5) from diluting portfolio returns and capital.
- Precision Holding-Day Runner-Calibrated Exit:
  - Day 1: bought at today's open. Chinese T+1 prevents selling on day 1.
  - Day 2 (buy_s2): entry at open_s1. Quick profit lock if return in [+0.8%, +5.5%);
    if return >= +5.5%, let the high-velocity runner ride to day 3; cut loss if return <= -7.5%.
  - Day 3 (buy_s3): entry at open_s2. Profit lock if return in [+0.5%, +6.5%);
    if return >= +6.5%, let the super-runner ride to day 4; cut loss if return <= -7.5%.
  - Day 4 (buy_s4): entry at open_s3. Profit lock if return >= +0.5%; cut loss if return <= -7.5%.
  - Day 5 (buy_s5): entry at open_s4. Mandatory time-stop exit to release capital and rotate slots.
- Capacity: portfolio_num_j=2, portfolio_num_i=4 (8 slots > 6 slots).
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
    "name": "codex_trend_resonance_surge",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 4,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}

STRATEGY_DESCRIPTION = {
    "hypothesis": "Dual-horizon trend resonance with isolated impulse entry, Top-4 daily conviction truncation, and multi-tier runner profit taking in liquid growth leaders",
    "profile": {
        "buy_logic": "In favorable regime (breadth>=40% & >=MA10), buy isolated ChiNext/STAR uptrend leaders (Close>MA5>MA20>MA60, ret_20>20%) with institutional inflow (mf_ratio>4%, vol>1.25x), strictly limited to daily Top 4 conviction",
        "sell_logic": "Multi-tier runner holding-day exit: day 2 quick profit [+0.8%, +5.5%) with runner release (>=5.5%), day 3 [+0.5%, +6.5%) with super-runner release (>=6.5%), day 4 (>=0.5%), stop loss (-7.5%), day 5 time stop",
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
    amount = out["amount"].to_numpy(dtype=np.float64)
    net_mf = out["net_mf_amount"].to_numpy(dtype=np.float64)

    ma5 = stock_rolling(close, stock_ids, 5, mode="mean")
    ma10 = stock_rolling(close, stock_ids, 10, mode="mean")
    ma20 = stock_rolling(close, stock_ids, 20, mode="mean")
    ma60 = stock_rolling(close, stock_ids, 60, mode="mean")
    vol_ma20 = stock_rolling(volume, stock_ids, 20, mode="mean")

    ret_1 = stock_pct_change(close, stock_ids, 1)
    ret_5 = stock_pct_change(close, stock_ids, 5)
    ret_20 = stock_pct_change(close, stock_ids, 20)

    # Cross-sectional market breadth: percentage of stocks above MA20
    above_ma20 = np.where(np.isfinite(close) & np.isfinite(ma20), (close > ma20).astype(np.float64), np.nan)
    out["above_ma20"] = above_ma20

    daily_b = out.groupby("trade_date")["above_ma20"].mean().to_frame("breadth")
    daily_b["b_ma10"] = daily_b["breadth"].rolling(10, min_periods=5).mean()
    daily_b["regime_ok"] = (daily_b["breadth"] >= 0.40) & (daily_b["breadth"] >= daily_b["b_ma10"] * 0.98)

    out["regime_ok"] = out["trade_date"].map(daily_b["regime_ok"]).fillna(False).to_numpy(dtype=bool)

    # ChiNext (300/301) and STAR Market (688)
    is_growth_board = out["stock_code"].str.startswith(("300", "301", "688")).to_numpy(dtype=bool)

    # Money flow ratio (ten thousand CNY / thousand CNY -> * 10)
    mf_ratio = safe_divide(net_mf * 10.0, amount + 1e-4)

    valid_data = (
        np.isfinite(close)
        & np.isfinite(open_p)
        & np.isfinite(high)
        & np.isfinite(low)
        & np.isfinite(ma5)
        & np.isfinite(ma20)
        & np.isfinite(ma60)
        & np.isfinite(vol_ma20)
        & np.isfinite(ret_1)
        & np.isfinite(ret_5)
        & np.isfinite(ret_20)
        & (volume > 0)
        & (amount > 50000.0)  # > 50M CNY daily turnover
    )

    regime_ok = out["regime_ok"].to_numpy(dtype=bool)

    # Raw candidate setup:
    # 1. Broad regime ok (breadth >= 40%)
    # 2. ChiNext / STAR board
    # 3. Established uptrend (Close > MA5 > MA20 > MA60, ret_20 > 20%)
    # 4. Active positive volume and capital inflow (mf_ratio > 4%, vol > 1.25x)
    # 5. Daily gain positive but not limit-up (+2.5% to +12%)
    raw_setup = (
        valid_data
        & regime_ok
        & is_growth_board
        & (close > ma5)
        & (ma5 > ma20)
        & (ma20 > ma60)
        & (ret_20 > 0.20)
        & (ret_1 > 0.025)
        & (ret_1 < 0.12)
        & (volume > 1.25 * vol_ma20)
        & (mf_ratio > 0.04)
    )

    # Signal Isolation: prevent consecutive repeated triggers
    setup_s1 = stock_shift(raw_setup.astype(np.float64), stock_ids, 1) > 0.5
    setup_s2 = stock_shift(raw_setup.astype(np.float64), stock_ids, 2) > 0.5
    setup_s3 = stock_shift(raw_setup.astype(np.float64), stock_ids, 3) > 0.5
    setup_s4 = stock_shift(raw_setup.astype(np.float64), stock_ids, 4) > 0.5
    setup_s5 = stock_shift(raw_setup.astype(np.float64), stock_ids, 5) > 0.5

    buy_isolated = raw_setup & (~setup_s1) & (~setup_s2) & (~setup_s3) & (~setup_s4) & (~setup_s5)

    # Shifted buy triggers for precision holding-day tracking
    buy_s1 = stock_shift(buy_isolated.astype(np.float64), stock_ids, 1) > 0.5
    buy_s2 = stock_shift(buy_isolated.astype(np.float64), stock_ids, 2) > 0.5
    buy_s3 = stock_shift(buy_isolated.astype(np.float64), stock_ids, 3) > 0.5
    buy_s4 = stock_shift(buy_isolated.astype(np.float64), stock_ids, 4) > 0.5
    buy_s5 = stock_shift(buy_isolated.astype(np.float64), stock_ids, 5) > 0.5

    # Shifted opens for exact entry price tracking
    open_s1 = stock_shift(open_p, stock_ids, 1)
    open_s2 = stock_shift(open_p, stock_ids, 2)
    open_s3 = stock_shift(open_p, stock_ids, 3)
    open_s4 = stock_shift(open_p, stock_ids, 4)

    vol_ratio = safe_divide(volume, vol_ma20 + 1e-4)

    # Candidate Priority:
    # Rank by 20-day momentum, money flow intensity, and volume surge
    priority = np.where(
        valid_data,
        np.clip(ret_20, 0.20, 0.80) * 2.5 + np.clip(mf_ratio, 0.0, 0.30) * 5.0 + np.clip(vol_ratio, 1.0, 3.0) * 0.5,
        -999.0,
    )
    priority = np.where(np.isfinite(priority), priority, -999.0)

    # Daily Rank Filter: restrict buy signals strictly to Top 4 candidates of each day
    out["candidate_priority"] = priority
    cand_score = np.where(valid_data & buy_isolated, priority, -999999.0)
    out["_cand_score"] = cand_score
    daily_rank = out.groupby("trade_date")["_cand_score"].rank(ascending=False, method="first")
    is_top4 = (daily_rank <= 4) & (cand_score > -900000.0)

    out["valid_data"] = valid_data
    out["buy_isolated"] = buy_isolated
    out["buy_top4"] = is_top4.to_numpy(dtype=bool)
    out["buy_s1"] = buy_s1
    out["buy_s2"] = buy_s2
    out["buy_s3"] = buy_s3
    out["buy_s4"] = buy_s4
    out["buy_s5"] = buy_s5
    out["open_s1"] = open_s1
    out["open_s2"] = open_s2
    out["open_s3"] = open_s3
    out["open_s4"] = open_s4
    out["ret_20"] = ret_20
    out["mf_ratio"] = mf_ratio
    out["vol_ratio"] = vol_ratio

    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()

    close = out["close"].to_numpy(dtype=np.float64)
    open_p = out["open"].to_numpy(dtype=np.float64)

    valid_data = out["valid_data"].to_numpy(dtype=bool)
    buy_top4 = out["buy_top4"].to_numpy(dtype=bool)

    buy_s1 = out["buy_s1"].to_numpy(dtype=bool)
    buy_s2 = out["buy_s2"].to_numpy(dtype=bool)
    buy_s3 = out["buy_s3"].to_numpy(dtype=bool)
    buy_s4 = out["buy_s4"].to_numpy(dtype=bool)
    buy_s5 = out["buy_s5"].to_numpy(dtype=bool)

    open_s1 = out["open_s1"].to_numpy(dtype=np.float64)
    open_s2 = out["open_s2"].to_numpy(dtype=np.float64)
    open_s3 = out["open_s3"].to_numpy(dtype=np.float64)
    open_s4 = out["open_s4"].to_numpy(dtype=np.float64)

    buy_mask = valid_data & buy_top4

    # Multi-tier Runner Holding-Day Exits:
    # Day 2 of holding: buy_s2 is True. Entry was open_s1.
    # Lock in quick profit in [+0.8%, +5.5%), let runners (>= +5.5%) ride to day 3. Stop loss <= -7.5%.
    ret_d2 = safe_divide(close - open_s1, open_s1)
    exit_d2 = buy_s2 & ((ret_d2 <= -0.075) | ((ret_d2 >= 0.008) & (ret_d2 < 0.055)))

    # Day 3 of holding: buy_s3 is True. Entry was open_s2.
    # Lock in profit in [+0.5%, +6.5%), let super-runners (>= +6.5%) ride to day 4. Stop loss <= -7.5%.
    ret_d3 = safe_divide(close - open_s2, open_s2)
    exit_d3 = buy_s3 & ((ret_d3 <= -0.075) | ((ret_d3 >= 0.005) & (ret_d3 < 0.065)))

    # Day 4 of holding: buy_s4 is True. Entry was open_s3.
    # Take profit if >= +0.5%, stop loss <= -7.5%.
    ret_d4 = safe_divide(close - open_s3, open_s3)
    exit_d4 = buy_s4 & ((ret_d4 <= -0.075) | (ret_d4 >= 0.005))

    # Day 5 of holding: buy_s5 is True. Time stop mandatory exit.
    exit_d5 = buy_s5

    sell_mask = valid_data & (exit_d2 | exit_d3 | exit_d4 | exit_d5) & (~buy_mask)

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
