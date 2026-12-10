"""高位突破封板的价格承接。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "高位突破封板的价格承接",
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
    ],
    "price_columns": ["adj_factor", "amount", "pre_close"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "在此前二十日高点附近形成温和放量封板时，跟踪流动性优秀的突破股票。市场集中抛售或广泛放量后，同时考察前期回撤股票的反弹机会，按其价格和量能特征排序并跟踪修复。回撤加深时按策略声明逐级降低新仓敞口。",
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.085,
        "danger_dd": -0.16,
        "lock_dd": -0.23,
        "dd_ratios": [1, 0.9, 0.67, 0.46],
    },
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "在此前二十日高点附近形成温和放量封板时，跟踪流动性优秀的突破股票。市场集中抛售或广泛放量后，同时考察前期回撤股票的反弹机会，按其价格和量能特征排序并跟踪修复。回撤加深时按策略声明逐级降低新仓敞口。",
    "alternative": "趋势斜率可以替代与历史高点的距离。",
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
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        limit_close = (daily_return > 0.185) & (daily_return < 0.205) & (close_location > 0.96)
        amount = panel.column("amount")
        stock_ids = panel.stock_id_by_row
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        high_adj = high * adjustment
        old_high_20 = stock_shift(stock_rolling(high_adj, stock_ids, 20, mode="max"), stock_ids, 1)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        liquidity_wave = (burst_volume > 0.25) & (breadth_today > 0.795)
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        low_adj = low * adjustment
        low_rebound3 = safe_divide(adjusted, stock_rolling(low_adj, stock_ids, 3, mode="min")) - 1.0
        after_burst = (previous_return > 0.175) & (previous_return < 0.209)
        burst_reference_day = (
            pd.Series(np.where(after_burst, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        burst_age = date_ids - burst_reference_day
        adjusted_open = open_px * adjustment
        burst_open_reference = (
            pd.Series(np.where(after_burst, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        from_burst_open = safe_divide(adjusted, burst_open_reference) - 1.0
        wave_recent = stock_rolling(liquidity_wave.astype(float), stock_ids, 18, mode="max")
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        positive_10 = np.where(np.isfinite(return_10), (return_10 > 0).astype(float), np.nan)
        breadth_10 = _session_mean(panel, positive_10)
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_limit_close": limit_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_adjusted": adjusted,
                "factor_old_high_20": old_high_20,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_relative_volume_20": relative_volume_20,
                "factor_severe_fraction": severe_fraction,
                "factor_return_8": return_8,
                "factor_daily_return": daily_return,
                "factor_liquidity_wave": liquidity_wave,
                "factor_return_20": return_20,
                "factor_low_rebound3": low_rebound3,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_wave_recent": wave_recent,
                "factor_breadth_10": breadth_10,
                "factor_return_5": return_5,
                "factor_return_10": return_10,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        limit_close = panel.column("factor_limit_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        adjusted = panel.column("factor_adjusted")
        old_high_20 = panel.column("factor_old_high_20")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        severe_fraction = panel.column("factor_severe_fraction")
        return_8 = panel.column("factor_return_8")
        daily_return = panel.column("factor_daily_return")
        liquidity_wave = panel.column("factor_liquidity_wave")
        return_20 = panel.column("factor_return_20")
        low_rebound3 = panel.column("factor_low_rebound3")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        wave_recent = panel.column("factor_wave_recent")
        breadth_10 = panel.column("factor_breadth_10")
        return_5 = panel.column("factor_return_5")
        return_10 = panel.column("factor_return_10")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                limit_close
                & (liquidity_rank > 0.905)
                & (adjusted > old_high_20 * 0.99)
                & (previous_return < 0.082)
                & (gap < 0.09)
                & (relative_volume_20 < 3.35)
            )
            | ((severe_fraction > 0.046) & (return_8 < -0.11) & (daily_return < -0.055))
            | (
                liquidity_wave
                & (return_20 < 0.065)
                & (daily_return > 0.042)
                & (relative_volume_20 < 1.98)
                & (low_rebound3 > 0.045)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (from_burst_open < -0.07) | (burst_age >= 3)),
            ((wave_recent < 1) & (breadth_10 > 0.62) & (return_5 > 0.035)) | (return_10 > 0.24),
        )
        priority = np.where(
            limit_close,
            liquid_scale + 0.56 * safe_divide(adjusted, old_high_20) - 0.18 * relative_volume_20,
            np.where(
                liquidity_wave,
                -5.65 * return_20 - 0.61 * price_level + 0.75 * low_rebound3,
                -6.5 * return_8 - 0.50 * price_level + 0.8 * low_rebound3,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
