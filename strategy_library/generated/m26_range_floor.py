"""箱体突破与短期修复。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "箱体突破与短期修复",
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
    "hypothesis": "选择近月涨幅受限、今日封板且放量适中的活跃股票，偏好从整理区间启动的突破，承接弱或价格恢复时退出。市场集中抛售或广泛放量后，同时考察前期回撤股票的反弹机会，按其价格和量能特征排序并跟踪修复。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "选择近月涨幅受限、今日封板且放量适中的活跃股票，偏好从整理区间启动的突破，承接弱或价格恢复时退出。市场集中抛售或广泛放量后，同时考察前期回撤股票的反弹机会，按其价格和量能特征排序并跟踪修复。",
    "alternative": "可用相对长期高点的回撤替代箱体位置。",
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
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        high_adj = high * adjustment
        rolling_high_20 = stock_rolling(high_adj, stock_ids, 20, mode="max")
        low_adj = low * adjustment
        rolling_low_20 = stock_rolling(low_adj, stock_ids, 20, mode="min")
        range_position = safe_divide(adjusted - rolling_low_20, rolling_high_20 - rolling_low_20)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        liquidity_wave = (turnover_breadth > 0.26) & (breadth_today > 0.785)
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
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_limit_close": limit_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_return_20": return_20,
                "factor_previous_return": previous_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_gap": gap,
                "factor_severe_fraction": severe_fraction,
                "factor_range_position": range_position,
                "factor_return_10": return_10,
                "factor_daily_return": daily_return,
                "factor_liquidity_wave": liquidity_wave,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_wave_recent": wave_recent,
                "factor_breadth_today": breadth_today,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        limit_close = panel.column("factor_limit_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        return_20 = panel.column("factor_return_20")
        previous_return = panel.column("factor_previous_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        gap = panel.column("factor_gap")
        severe_fraction = panel.column("factor_severe_fraction")
        range_position = panel.column("factor_range_position")
        return_10 = panel.column("factor_return_10")
        daily_return = panel.column("factor_daily_return")
        liquidity_wave = panel.column("factor_liquidity_wave")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        wave_recent = panel.column("factor_wave_recent")
        breadth_today = panel.column("factor_breadth_today")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                limit_close
                & (liquidity_rank > 0.905)
                & (return_20 < 0.52)
                & (previous_return < 0.082)
                & (relative_volume_20 < 3.35)
                & (gap < 0.085)
            )
            | ((severe_fraction > 0.044) & (range_position < 0.28) & (return_10 < -0.12) & (daily_return < -0.046))
            | (
                liquidity_wave
                & (return_20 < 0.07)
                & (daily_return > 0.04)
                & (relative_volume_20 < 1.92)
                & (range_position < 0.83)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.004) | (from_burst_open < -0.076) | (burst_age >= 4)),
            ((wave_recent < 1) & (range_position > 0.71) & (breadth_today > 0.60)) | (return_10 > 0.245),
        )
        priority = np.where(
            limit_close,
            liquid_scale - 0.7 * return_20 - 0.20 * relative_volume_20,
            np.where(
                liquidity_wave,
                -5.7 * return_20 - 0.65 * price_level - 0.65 * range_position,
                -6.7 * return_10 - 0.6 * price_level - 0.8 * range_position,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
