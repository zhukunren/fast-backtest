"""广度修复与活跃首板。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "广度修复与活跃首板",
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
    "hypothesis": "市场当日广度有支撑时参与首板，若市场出现广泛两位数跌幅则买入深度回撤后出现承接的股票；分别以价格修复或市场广度回暖兑现。同时观察全市场集中大跌和成交量广泛扩张两种市况，跟随深跌股票的修复。按成交活跃度和个股形态排序，分别兑现价格脉冲与市场反弹。对周二收盘触发的个股突破采用更严格的入场日程，以调整跨周中持有的敞口。账户回撤扩大时逐级收缩新仓。",
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.095,
        "danger_dd": -0.155,
        "lock_dd": -0.225,
        "dd_ratios": [1.0, 0.94, 0.81, 0.68],
    },
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "市场当日广度有支撑时参与首板，若市场出现广泛两位数跌幅则买入深度回撤后出现承接的股票；分别以价格修复或市场广度回暖兑现。同时观察全市场集中大跌和成交量广泛扩张两种市况，跟随深跌股票的修复。按成交活跃度和个股形态排序，分别兑现价格脉冲与市场反弹。对周二收盘触发的个股突破采用更严格的入场日程，以调整跨周中持有的敞口。账户回撤扩大时逐级收缩新仓。",
    "alternative": "也可按成交额衡量交易拥挤度。",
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
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        volume = panel.column("volume")
        stock_ids = panel.stock_id_by_row
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        return_3 = np.expm1(stock_rolling(log_return, stock_ids, 3) * 3)
        recovery_width = _session_mean(panel, np.where(np.isfinite(return_3), (return_3 > 0.04).astype(float), np.nan))
        market_demand = (burst_volume > 0.268) & (breadth_today > 0.81) & (recovery_width > 0.24)
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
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
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        demand_window = stock_rolling(market_demand.astype(float), stock_ids, 18, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        session_return = safe_divide(close, open_px) - 1.0
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_limit_close": limit_close,
                "factor_weekday": weekday,
                "factor_breadth_today": breadth_today,
                "factor_relative_volume_20": relative_volume_20,
                "factor_liquidity_rank": liquidity_rank,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_severe_fraction": severe_fraction,
                "factor_return_8": return_8,
                "factor_daily_return": daily_return,
                "factor_close_location": close_location,
                "factor_market_demand": market_demand,
                "factor_return_20": return_20,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_return_10": return_10,
                "factor_demand_window": demand_window,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_session_return": session_return,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        limit_close = panel.column("factor_limit_close")
        weekday = panel.column("factor_weekday")
        breadth_today = panel.column("factor_breadth_today")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        liquidity_rank = panel.column("factor_liquidity_rank")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        severe_fraction = panel.column("factor_severe_fraction")
        return_8 = panel.column("factor_return_8")
        daily_return = panel.column("factor_daily_return")
        close_location = panel.column("factor_close_location")
        market_demand = panel.column("factor_market_demand")
        return_20 = panel.column("factor_return_20")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        return_10 = panel.column("factor_return_10")
        demand_window = panel.column("factor_demand_window")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        session_return = panel.column("factor_session_return")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                limit_close
                & ((weekday != 1) | ((breadth_today > 0.81) & (relative_volume_20 < 1.6)))
                & (liquidity_rank > 0.913)
                & (breadth_today > 0.23)
                & (previous_return < 0.080)
                & (relative_volume_20 < 3.42)
                & (gap < 0.105)
            )
            | ((severe_fraction > 0.044) & (return_8 < -0.12) & (daily_return < -0.054) & (close_location > 0.09))
            | (
                market_demand
                & (return_20 < 0.068)
                & (daily_return > 0.041)
                & (relative_volume_20 < 1.89)
                & (close_location > 0.53)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (from_burst_open < -0.073) | (burst_age >= 4)),
            (return_10 > 0.25) | ((demand_window < 1) & (breadth_today > 0.67) & (return_5 > 0.04)),
        )
        priority = np.where(
            limit_close,
            liquid_scale - 0.24 * relative_volume_20 + 0.64 * session_return,
            np.where(
                market_demand,
                -5.75 * return_20 - 0.61 * price_level + 0.57 * close_location,
                -6.7 * return_8 - 0.62 * price_level + 0.74 * close_location,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
