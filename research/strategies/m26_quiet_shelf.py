"""温和放量的首板延续。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "温和放量的首板延续",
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
    "hypothesis": "温和放量的活跃股首板和市场放量普涨时的缩量滞涨股具有不同的修复节奏。前者观察三日承接，后者持有到普涨窗口结束或反弹充分。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "温和放量的活跃股首板和市场放量普涨时的缩量滞涨股具有不同的修复节奏。前者观察三日承接，后者持有到普涨窗口结束或反弹充分。",
    "alternative": "成交额相对长期均值也能度量缩量。",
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
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        log_return = np.log(safe_divide(close, prior_close))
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
        macro_surge = ((burst_volume > 0.28) & (breadth_today > 0.79)).astype(float)
        recent_surge = stock_rolling(macro_surge, stock_ids, 18, mode="max")
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_limit_close": limit_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_relative_volume_20": relative_volume_20,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_burst_volume": burst_volume,
                "factor_breadth_today": breadth_today,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_recent_surge": recent_surge,
                "factor_return_10": return_10,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        limit_close = panel.column("factor_limit_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        burst_volume = panel.column("factor_burst_volume")
        breadth_today = panel.column("factor_breadth_today")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        recent_surge = panel.column("factor_recent_surge")
        return_10 = panel.column("factor_return_10")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            limit_close
            & (liquidity_rank > 0.913)
            & (relative_volume_20 < 2.62)
            & (previous_return < 0.066)
            & (gap < 0.095)
        ) | (
            (burst_volume > 0.27)
            & (breadth_today > 0.80)
            & (return_20 < 0.035)
            & (daily_return > 0.04)
            & (relative_volume_20 < 1.8)
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 6),
            (burst_age >= 1) & ((from_burst_open > 0.0037) | (from_burst_open < -0.075) | (burst_age >= 3)),
            (recent_surge < 1) | (return_10 > 0.23),
        )
        priority = np.where(
            limit_close,
            liquid_scale - 0.35 * relative_volume_20 + 1.5 * gap,
            -5.0 * return_20 - 0.6 * relative_volume_20 - 0.5 * price_level,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
