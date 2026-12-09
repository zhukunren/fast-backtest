"""前日资金流与当日封板。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "前日资金流与当日封板",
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
        "net_mf_amount",
        "pre_close",
        "up_limit",
    ],
    "price_columns": ["adj_factor", "amount", "net_mf_amount", "pre_close", "up_limit"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "上一交易日的资金流没有明显撤出且今日出现封板时，选择兼具流动性和买盘的股票，观察强势日后几日的价格修复。用交易所当日涨停价确认个股突破（同时使用上一日可见的资金流）。强势股从次日开盘的公开价格参照获得修复时兑现，额外等待一个交易日，集中大跌和普遍放量的反弹以市场广度退出。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "上一交易日的资金流没有明显撤出且今日出现封板时，选择兼具流动性和买盘的股票，观察强势日后几日的价格修复。用交易所当日涨停价确认个股突破（同时使用上一日可见的资金流）。强势股从次日开盘的公开价格参照获得修复时兑现，额外等待一个交易日，集中大跌和普遍放量的反弹以市场广度退出。",
    "alternative": "资金流可用多日平滑值观察持续性。",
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
        money_flow = panel.column("net_mf_amount")
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        prior_flow_ratio = np.where(
            previous_session, stock_shift(safe_divide(money_flow * 10.0, amount), stock_ids, 1), np.nan
        )
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        recovery_setup = (
            (turnover_breadth > 0.245)
            & (breadth_today > 0.79)
            & (daily_return > 0.045)
            & (return_20 < 0.066)
            & (relative_volume_20 < 1.95)
            & (prior_flow_ratio > -0.095)
        )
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
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        market_wave = (burst_volume > 0.255) & (breadth_today > 0.79)
        market_wave_active = stock_rolling(market_wave.astype(float), stock_ids, 17, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_prior_flow_ratio": prior_flow_ratio,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_relative_volume_20": relative_volume_20,
                "factor_weekday": weekday,
                "factor_severe_fraction": severe_fraction,
                "factor_return_10": return_10,
                "factor_daily_return": daily_return,
                "factor_recovery_setup": recovery_setup,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_market_wave_active": market_wave_active,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_return_20": return_20,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        prior_flow_ratio = panel.column("factor_prior_flow_ratio")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        weekday = panel.column("factor_weekday")
        severe_fraction = panel.column("factor_severe_fraction")
        return_10 = panel.column("factor_return_10")
        daily_return = panel.column("factor_daily_return")
        recovery_setup = panel.column("factor_recovery_setup")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        market_wave_active = panel.column("factor_market_wave_active")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        return_20 = panel.column("factor_return_20")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                ceiling_close
                & (liquidity_rank > 0.90)
                & (prior_flow_ratio > -0.115)
                & (previous_return < 0.10)
                & (gap < 0.125)
                & (relative_volume_20 < 3.9)
                & ((weekday != 1) | (prior_flow_ratio > 0.075))
            )
            | ((severe_fraction > 0.042) & (return_10 < -0.115) & (daily_return < -0.052) & (prior_flow_ratio > -0.13))
            | recovery_setup
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (burst_age >= 2)),
            (return_10 > 0.25) | ((market_wave_active < 1) & (breadth_today > 0.67) & (return_5 > 0.035)),
        )
        priority = np.where(
            ceiling_close,
            liquid_scale + 1.45 * prior_flow_ratio - 0.20 * relative_volume_20,
            np.where(
                recovery_setup,
                -5.7 * return_20 - 0.64 * price_level - 0.22 * relative_volume_20,
                -6.3 * return_10 - 0.65 * price_level + 1.4 * prior_flow_ratio,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
