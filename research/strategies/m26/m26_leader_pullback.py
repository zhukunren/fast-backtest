"""活跃龙头首板回补。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "活跃龙头首板回补",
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
    "hypothesis": "流动性靠前的股票出现温和放量首板时，偏好既具中期相对强度、前一日又未急涨的股票。市场集中抛售或广泛放量后，同时考察前期回撤股票的反弹机会，按其价格和量能特征排序并跟踪修复。对于连续封板的强势股票及普涨日低位重新放量的股票，保留趋势延续机会。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "流动性靠前的股票出现温和放量首板时，偏好既具中期相对强度、前一日又未急涨的股票。市场集中抛售或广泛放量后，同时考察前期回撤股票的反弹机会，按其价格和量能特征排序并跟踪修复。对于连续封板的强势股票及普涨日低位重新放量的股票，保留趋势延续机会。",
    "alternative": "历史高点距离可以描述相对强度。",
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
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        loss_fraction = _session_mean(panel, severe_loss)
        log_return = np.log(safe_divide(close, prior_close))
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        return_60 = np.expm1(stock_rolling(log_return, stock_ids, 60) * 60)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        liquidity_wave = (turnover_breadth > 0.26) & (breadth_today > 0.79)
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        modest_streak = np.where(previous_session, stock_shift(previous_return, stock_ids, 1), np.nan)
        serial_leader = limit_close & (previous_return > 0.185) & (modest_streak > 0.185)
        revival_push = (daily_return > 0.105) & (return_20 < 0.10) & (liquidity_rank > 0.82) & (breadth_today > 0.72)
        after_burst = (previous_return > 0.175) & (previous_return < 0.209)
        burst_reference_day = (
            pd.Series(np.where(after_burst, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        burst_age = date_ids - burst_reference_day
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        adjusted_open = open_px * adjustment
        burst_open_reference = (
            pd.Series(np.where(after_burst, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        from_burst_open = safe_divide(adjusted, burst_open_reference) - 1.0
        wave_recent = stock_rolling(liquidity_wave.astype(float), stock_ids, 17, mode="max")
        return_3 = np.expm1(stock_rolling(log_return, stock_ids, 3) * 3)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_limit_close": limit_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_relative_volume_20": relative_volume_20,
                "factor_loss_fraction": loss_fraction,
                "factor_return_5": return_5,
                "factor_return_60": return_60,
                "factor_daily_return": daily_return,
                "factor_liquidity_wave": liquidity_wave,
                "factor_return_20": return_20,
                "factor_serial_leader": serial_leader,
                "factor_revival_push": revival_push,
                "factor_close_location": close_location,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_wave_recent": wave_recent,
                "factor_breadth_today": breadth_today,
                "factor_return_3": return_3,
                "factor_return_10": return_10,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        limit_close = panel.column("factor_limit_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        loss_fraction = panel.column("factor_loss_fraction")
        return_5 = panel.column("factor_return_5")
        return_60 = panel.column("factor_return_60")
        daily_return = panel.column("factor_daily_return")
        liquidity_wave = panel.column("factor_liquidity_wave")
        return_20 = panel.column("factor_return_20")
        serial_leader = panel.column("factor_serial_leader")
        revival_push = panel.column("factor_revival_push")
        close_location = panel.column("factor_close_location")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        wave_recent = panel.column("factor_wave_recent")
        breadth_today = panel.column("factor_breadth_today")
        return_3 = panel.column("factor_return_3")
        return_10 = panel.column("factor_return_10")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                limit_close
                & (liquidity_rank > 0.925)
                & (previous_return < 0.082)
                & (gap < 0.091)
                & (relative_volume_20 < 3.35)
            )
            | ((loss_fraction > 0.27) & (return_5 < -0.085) & (return_60 > -0.35) & (daily_return < -0.052))
            | (liquidity_wave & (return_20 < 0.065) & (daily_return > 0.04) & (relative_volume_20 < 1.89))
            | (serial_leader & (gap < 0.18) & (relative_volume_20 < 3.2))
            | (revival_push & (close_location > 0.70) & (return_5 < 0.20) & (relative_volume_20 < 2.6))
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1)
            & (((from_burst_open > 0.004) & ~limit_close) | (from_burst_open < -0.072) | (burst_age >= 4)),
            ((wave_recent < 1) & (breadth_today > 0.56) & (return_3 > 0.025)) | (return_10 > 0.24),
        )
        priority = np.where(
            limit_close,
            liquid_scale + 0.35 * np.log1p(np.maximum(return_60, -0.99)) - 0.20 * relative_volume_20,
            np.where(
                liquidity_wave,
                -5.6 * return_20 - 0.67 * price_level + 0.35 * return_60,
                -6.4 * return_5 - 0.45 * price_level + 0.65 * return_60,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
