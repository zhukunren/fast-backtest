"""成交均价背离后的供给释放。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "成交均价背离后的供给释放",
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
    "hypothesis": "比较昨日收盘与昨日成交均价以及今日的收盘溢价，选择先有抛压后出现真实封板的活跃股票。普遍放量时，另选价格回到当日均价之上的中期滞涨股。当日整天只有涨停价时，用真实成交量和昨日涨幅确认单价交易中的买盘。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "比较昨日收盘与昨日成交均价以及今日的收盘溢价，选择先有抛压后出现真实封板的活跃股票。普遍放量时，另选价格回到当日均价之上的中期滞涨股。当日整天只有涨停价时，用真实成交量和昨日涨幅确认单价交易中的买盘。",
    "alternative": "日内高低区间也能描述尾盘承接力度。",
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
        volume = panel.column("volume")
        average_price = safe_divide(amount * 1000.0, volume)
        vwap_discount = safe_divide(close, average_price) - 1.0
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        past_vwap_discount = np.where(previous_session, stock_shift(vwap_discount, stock_ids, 1), np.nan)
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        high = panel.column("high")
        low = panel.column("low")
        single_price_up = ceiling_close & (high == low)
        after_burst = (previous_return > 0.175) & (previous_return < 0.209)
        burst_reference_day = (
            pd.Series(np.where(after_burst, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        burst_age = date_ids - burst_reference_day
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        open_px = panel.column("open")
        adjusted_open = open_px * adjustment
        burst_open_reference = (
            pd.Series(np.where(after_burst, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        from_burst_open = safe_divide(adjusted, burst_open_reference) - 1.0
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        macro_surge = ((burst_volume > 0.28) & (breadth_today > 0.79)).astype(float)
        recent_surge = stock_rolling(macro_surge, stock_ids, 18, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_past_vwap_discount": past_vwap_discount,
                "factor_vwap_discount": vwap_discount,
                "factor_previous_return": previous_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_weekday": weekday,
                "factor_turnover_breadth": turnover_breadth,
                "factor_breadth_today": breadth_today,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_relative_amount_20": relative_amount_20,
                "factor_severe_fraction": severe_fraction,
                "factor_return_10": return_10,
                "factor_single_price_up": single_price_up,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_recent_surge": recent_surge,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        past_vwap_discount = panel.column("factor_past_vwap_discount")
        vwap_discount = panel.column("factor_vwap_discount")
        previous_return = panel.column("factor_previous_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        weekday = panel.column("factor_weekday")
        turnover_breadth = panel.column("factor_turnover_breadth")
        breadth_today = panel.column("factor_breadth_today")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        severe_fraction = panel.column("factor_severe_fraction")
        return_10 = panel.column("factor_return_10")
        single_price_up = panel.column("factor_single_price_up")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        recent_surge = panel.column("factor_recent_surge")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                ceiling_close
                & (liquidity_rank > 0.845)
                & (past_vwap_discount < -0.005)
                & (vwap_discount > 0.004)
                & (previous_return < 0.010)
                & (relative_volume_20 < 5.0)
                & (weekday != 1)
            )
            | (
                (turnover_breadth > 0.25)
                & (breadth_today > 0.785)
                & (return_20 < 0.055)
                & (vwap_discount > 0.003)
                & (daily_return > 0.04)
                & (relative_amount_20 < 1.93)
            )
            | ((severe_fraction > 0.045) & (return_10 < -0.13) & (vwap_discount < -0.012))
            | (
                single_price_up
                & (liquidity_rank > 0.69)
                & (previous_return < 0.06)
                & (relative_volume_20 < 2.35)
                & (weekday != 1)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (burst_age >= 2)),
            (return_10 > 0.24) | ((recent_surge < 1) & (vwap_discount > 0.006) & (return_5 > 0.028)),
        )
        priority = np.where(
            ceiling_close,
            1.05 * liquid_scale + 3.7 * vwap_discount - 1.8 * previous_return - 2.0 * past_vwap_discount,
            -5.65 * return_20 - 0.62 * price_level + 2.5 * vwap_discount,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
