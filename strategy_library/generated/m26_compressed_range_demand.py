"""波幅收敛后的需求突变。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "波幅收敛后的需求突变",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adj_factor",
        "amount",
        "pre_close",
        "up_limit",
    ],
    "price_columns": ["adj_factor", "amount", "pre_close", "up_limit"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "用封板前已知的日均振幅和近月区间识别整理状态，捕捉成交突然活跃的突破。市场普跌后重拾买盘时，则寻找前期波幅较大、当日价格回升的股票。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "用封板前已知的日均振幅和近月区间识别整理状态，捕捉成交突然活跃的突破。市场普跌后重拾买盘时，则寻找前期波幅较大、当日价格回升的股票。",
    "alternative": "可用收益率标准差衡量整理期波动。",
}


def _session_mean(panel: PanelView, values: np.ndarray) -> np.ndarray:
    """Average finite observations within each eligible closing-date cross-section."""
    days = panel.date_id_by_row
    valid = np.isfinite(values)
    if panel.universe_eligible is not None:
        valid = valid & panel.universe_eligible
    counts = np.bincount(days, weights=valid.astype(float))
    totals = np.bincount(days, weights=np.where(valid, values, 0.0))
    means = np.divide(totals, counts, out=np.full(len(counts), np.nan), where=counts > 0)
    return means[days]


def _session_rank(panel: PanelView, values: np.ndarray) -> np.ndarray:
    """Ascending percentile among eligible finite values on this date, with averaged ties."""
    valid = np.isfinite(values)
    if panel.universe_eligible is not None:
        valid = valid & panel.universe_eligible
    sample = pd.Series(np.where(valid, values, np.nan))
    return sample.groupby(panel.date_id_by_row, sort=False).rank(method="average", pct=True).to_numpy()


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        # The panel is sorted by stock_code and trade_date before stock-local windows.
        official_up = panel.column("up_limit")
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        ceiling_close = (
            np.isfinite(official_up)
            & (official_up > 0)
            & (np.abs(close - official_up) < 0.0051)
            & (daily_return > 0.155)
        )
        amount = panel.column("amount")
        stock_ids = panel.stock_id_by_row
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        high = panel.column("high")
        low = panel.column("low")
        range_pct = safe_divide(high - low, prior_close)
        range_pct_mean_10 = stock_rolling(range_pct, stock_ids, 10)
        pre_burst_range = stock_shift(range_pct_mean_10, stock_ids, 1)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        adjustment = panel.column("adj_factor")
        high_adj = high * adjustment
        rolling_high_20 = stock_rolling(high_adj, stock_ids, 20, mode="max")
        low_adj = low * adjustment
        rolling_low_20 = stock_rolling(low_adj, stock_ids, 20, mode="min")
        swing_width = safe_divide(rolling_high_20, rolling_low_20) - 1.0
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        after_burst = (previous_return > 0.175) & (previous_return < 0.209)
        burst_reference_day = (
            pd.Series(np.where(after_burst, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        burst_age = date_ids - burst_reference_day
        adjusted = close * adjustment
        adjusted_open = open_px * adjustment
        burst_open_reference = (
            pd.Series(np.where(after_burst, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        from_burst_open = safe_divide(adjusted, burst_open_reference) - 1.0
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        macro_surge = ((burst_volume > 0.28) & (breadth_today > 0.79)).astype(float)
        recent_surge = stock_rolling(macro_surge, stock_ids, 18, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        positive_5 = np.where(np.isfinite(return_5), (return_5 > 0).astype(float), np.nan)
        breadth_5 = _session_mean(panel, positive_5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_pre_burst_range": pre_burst_range,
                "factor_return_20": return_20,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_weekday": weekday,
                "factor_severe_fraction": severe_fraction,
                "factor_return_8": return_8,
                "factor_daily_return": daily_return,
                "factor_swing_width": swing_width,
                "factor_turnover_breadth": turnover_breadth,
                "factor_breadth_today": breadth_today,
                "factor_relative_amount_20": relative_amount_20,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_return_10": return_10,
                "factor_recent_surge": recent_surge,
                "factor_breadth_5": breadth_5,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        pre_burst_range = panel.column("factor_pre_burst_range")
        return_20 = panel.column("factor_return_20")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        weekday = panel.column("factor_weekday")
        severe_fraction = panel.column("factor_severe_fraction")
        return_8 = panel.column("factor_return_8")
        daily_return = panel.column("factor_daily_return")
        swing_width = panel.column("factor_swing_width")
        turnover_breadth = panel.column("factor_turnover_breadth")
        breadth_today = panel.column("factor_breadth_today")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        return_10 = panel.column("factor_return_10")
        recent_surge = panel.column("factor_recent_surge")
        breadth_5 = panel.column("factor_breadth_5")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                ceiling_close
                & (liquidity_rank > 0.86)
                & (pre_burst_range < 0.085)
                & (return_20 < 0.51)
                & (previous_return < 0.075)
                & (gap < 0.115)
                & (weekday != 1)
            )
            | ((severe_fraction > 0.045) & (return_8 < -0.12) & (daily_return < -0.065) & (swing_width > 0.22))
            | (
                (turnover_breadth > 0.255)
                & (breadth_today > 0.79)
                & (return_20 < 0.065)
                & (daily_return > 0.04)
                & (relative_amount_20 < 1.95)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (burst_age >= 2)),
            (return_10 > 0.24) | ((recent_surge < 1) & (breadth_5 > 0.62) & (return_5 > 0.038)),
        )
        priority = np.where(
            ceiling_close,
            liquid_scale - 2.5 * pre_burst_range - 0.48 * swing_width,
            -5.85 * return_20 - 0.63 * price_level + 0.45 * swing_width,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
