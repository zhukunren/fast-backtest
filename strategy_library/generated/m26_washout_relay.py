"""恐慌修复与低溢价封板。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "恐慌修复与低溢价封板",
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
        "float_share",
        "pre_close",
        "up_limit",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "up_limit"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "全市场抛压翌日减轻或成交量普遍扩张时，寻找低位收回跌幅的股票。平时按成交额和跳空幅度选择触及交易所涨停价的活跃股，脉冲后的价格兑现与市场反弹分别退出。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "全市场抛压翌日减轻或成交量普遍扩张时，寻找低位收回跌幅的股票。平时按成交额和跳空幅度选择触及交易所涨停价的活跃股，脉冲后的价格兑现与市场反弹分别退出。",
    "alternative": "两日的市场日内收益差也可衡量修复。",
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
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        loss_fraction = _session_mean(panel, severe_loss)
        panic_yesterday = np.where(previous_session, stock_shift(loss_fraction, stock_ids, 1), np.nan)
        log_return = np.log(safe_divide(close, prior_close))
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        relief_pulse = (burst_volume > 0.26) & (breadth_today > 0.80)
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
        relief_window = stock_rolling(relief_pulse.astype(float), stock_ids, 17, mode="max")
        return_3 = np.expm1(stock_rolling(log_return, stock_ids, 3) * 3)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        float_shares = panel.column("float_share")
        known_float = np.where(previous_session, stock_shift(float_shares, stock_ids, 1), np.nan)
        float_value = known_float * prior_close
        float_size = np.log(np.where(float_value > 0, float_value, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_relative_volume_20": relative_volume_20,
                "factor_weekday": weekday,
                "factor_breadth_today": breadth_today,
                "factor_panic_yesterday": panic_yesterday,
                "factor_return_5": return_5,
                "factor_close_location": close_location,
                "factor_relief_pulse": relief_pulse,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_return_10": return_10,
                "factor_relief_window": relief_window,
                "factor_return_3": return_3,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
                "factor_float_size": float_size,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        weekday = panel.column("factor_weekday")
        breadth_today = panel.column("factor_breadth_today")
        panic_yesterday = panel.column("factor_panic_yesterday")
        return_5 = panel.column("factor_return_5")
        close_location = panel.column("factor_close_location")
        relief_pulse = panel.column("factor_relief_pulse")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        return_10 = panel.column("factor_return_10")
        relief_window = panel.column("factor_relief_window")
        return_3 = panel.column("factor_return_3")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        float_size = panel.column("factor_float_size")
        buy = (
            (
                ceiling_close
                & (liquidity_rank > 0.904)
                & (previous_return < 0.028)
                & (gap < 0.12)
                & (relative_volume_20 < 4.15)
                & ((weekday != 1) | (breadth_today > 0.815))
            )
            | ((panic_yesterday > 0.245) & (breadth_today > 0.67) & (return_5 < -0.055) & (close_location > 0.56))
            | (
                relief_pulse
                & (return_20 < 0.068)
                & (daily_return > 0.045)
                & (close_location > 0.56)
                & (relative_volume_20 < 1.91)
            )
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0038) | (burst_age >= 2)),
            (return_10 > 0.245) | ((relief_window < 1) & (breadth_today > 0.62) & (return_3 > 0.021)),
        )
        priority = np.where(
            ceiling_close,
            liquid_scale - 0.25 * relative_volume_20 - 1.25 * gap,
            np.where(
                relief_pulse,
                -5.65 * return_20 - 0.63 * price_level + 0.44 * close_location,
                -6.0 * return_5 - 3.0 * return_20 - 0.28 * float_size + 0.4 * close_location,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
