"""前日调整后的资金轮换。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "前日调整后的资金轮换",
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
    "hypothesis": "只跟踪前一日回落而今日出现封板的活跃股，避免延续昨日急涨的拥挤。市场级买盘突然扩大时优先前期相对落后的股票。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "只跟踪前一日回落而今日出现封板的活跃股，避免延续昨日急涨的拥挤。市场级买盘突然扩大时优先前期相对落后的股票。",
    "alternative": "下跌频率可替代前一日涨跌来描述阶段卖压。",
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
        stock_ids = panel.stock_id_by_row
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        common_trend = _session_mean(panel, return_20)
        relative_weakness = return_20 - common_trend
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
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        macro_surge = ((burst_volume > 0.28) & (breadth_today > 0.79)).astype(float)
        recent_surge = stock_rolling(macro_surge, stock_ids, 18, mode="max")
        return_3 = np.expm1(stock_rolling(log_return, stock_ids, 3) * 3)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_previous_return": previous_return,
                "factor_liquidity_rank": liquidity_rank,
                "factor_relative_volume_20": relative_volume_20,
                "factor_gap": gap,
                "factor_weekday": weekday,
                "factor_severe_fraction": severe_fraction,
                "factor_return_8": return_8,
                "factor_daily_return": daily_return,
                "factor_turnover_breadth": turnover_breadth,
                "factor_breadth_today": breadth_today,
                "factor_relative_weakness": relative_weakness,
                "factor_return_20": return_20,
                "factor_relative_amount_20": relative_amount_20,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_return_10": return_10,
                "factor_recent_surge": recent_surge,
                "factor_return_3": return_3,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        previous_return = panel.column("factor_previous_return")
        liquidity_rank = panel.column("factor_liquidity_rank")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        gap = panel.column("factor_gap")
        weekday = panel.column("factor_weekday")
        severe_fraction = panel.column("factor_severe_fraction")
        return_8 = panel.column("factor_return_8")
        daily_return = panel.column("factor_daily_return")
        turnover_breadth = panel.column("factor_turnover_breadth")
        breadth_today = panel.column("factor_breadth_today")
        relative_weakness = panel.column("factor_relative_weakness")
        return_20 = panel.column("factor_return_20")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        return_10 = panel.column("factor_return_10")
        recent_surge = panel.column("factor_recent_surge")
        return_3 = panel.column("factor_return_3")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                ceiling_close
                & (previous_return < 0.004)
                & (liquidity_rank > 0.844)
                & (relative_volume_20 < 4.3)
                & (gap < 0.11)
                & (weekday != 1)
            )
            | ((severe_fraction > 0.048) & (return_8 < -0.12) & (daily_return < -0.058))
            | (
                (turnover_breadth > 0.255)
                & (breadth_today > 0.80)
                & (relative_weakness < 0.02)
                & (return_20 < 0.08)
                & (daily_return > 0.044)
                & (relative_amount_20 < 1.96)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 6),
            (burst_age >= 1) & ((from_burst_open > 0.0038) | (burst_age >= 2)),
            (return_10 > 0.24) | ((recent_surge < 1) & (breadth_today > 0.67) & (return_3 > 0.035)),
        )
        priority = np.where(
            ceiling_close,
            0.90 * liquid_scale - 2.5 * previous_return - 0.16 * relative_volume_20,
            -5.6 * return_20 - 0.63 * price_level - 0.85 * relative_weakness,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
