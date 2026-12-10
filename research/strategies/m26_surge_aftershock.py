"""封板脉冲与后续承接。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "封板脉冲与后续承接",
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
    "hypothesis": "近期强势脉冲少且前一日涨幅温和时，跟踪活跃股的封板需求。周后段另考察连续强势而开盘溢价受控的股票，市场集中大跌或普遍放量时捕捉低位修复。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "近期强势脉冲少且前一日涨幅温和时，跟踪活跃股的封板需求。周后段另考察连续强势而开盘溢价受控的股票，市场集中大跌或普遍放量时捕捉低位修复。",
    "alternative": "连续创高次数也可识别近期活跃股。",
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
        strong_day = np.where(np.isfinite(daily_return), (daily_return > 0.145).astype(float), np.nan)
        surges_20 = stock_rolling(strong_day, stock_ids, 20, mode="sum")
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        up_peak_20 = stock_rolling(daily_return, stock_ids, 20, mode="max")
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        response_setup = (
            (burst_volume > 0.253)
            & (breadth_today > 0.775)
            & (return_20 < 0.071)
            & (daily_return > 0.043)
            & (relative_volume_20 < 1.90)
            & (surges_20 < 3)
        )
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        limit_close = (daily_return > 0.185) & (daily_return < 0.205) & (close_location > 0.96)
        modest_streak = np.where(previous_session, stock_shift(previous_return, stock_ids, 1), np.nan)
        serial_leader = limit_close & (previous_return > 0.185) & (modest_streak > 0.185)
        late_week = weekday >= 3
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
        rally_fraction = _session_mean(
            panel, np.where(np.isfinite(daily_return), (daily_return > 0.065).astype(float), np.nan)
        )
        liquidity_wave = (burst_volume > 0.245) & (breadth_today > 0.77) & (rally_fraction > 0.065)
        wave_recent = stock_rolling(liquidity_wave.astype(float), stock_ids, 18, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_surges_20": surges_20,
                "factor_previous_return": previous_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_gap": gap,
                "factor_weekday": weekday,
                "factor_breadth_today": breadth_today,
                "factor_severe_fraction": severe_fraction,
                "factor_return_8": return_8,
                "factor_daily_return": daily_return,
                "factor_up_peak_20": up_peak_20,
                "factor_response_setup": response_setup,
                "factor_serial_leader": serial_leader,
                "factor_late_week": late_week,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_return_10": return_10,
                "factor_wave_recent": wave_recent,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_return_20": return_20,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        surges_20 = panel.column("factor_surges_20")
        previous_return = panel.column("factor_previous_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        gap = panel.column("factor_gap")
        weekday = panel.column("factor_weekday")
        breadth_today = panel.column("factor_breadth_today")
        severe_fraction = panel.column("factor_severe_fraction")
        return_8 = panel.column("factor_return_8")
        daily_return = panel.column("factor_daily_return")
        up_peak_20 = panel.column("factor_up_peak_20")
        response_setup = panel.column("factor_response_setup")
        serial_leader = panel.column("factor_serial_leader")
        late_week = panel.column("factor_late_week")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        return_10 = panel.column("factor_return_10")
        wave_recent = panel.column("factor_wave_recent")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        return_20 = panel.column("factor_return_20")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                ceiling_close
                & (liquidity_rank > 0.86)
                & (surges_20 <= 2)
                & (previous_return < 0.026)
                & (relative_volume_20 < 4.25)
                & (gap < 0.128)
                & ((weekday != 1) | (surges_20 < 2) & (breadth_today > 0.77))
            )
            | ((severe_fraction > 0.045) & (return_8 < -0.11) & (daily_return < -0.052) & (up_peak_20 > 0.035))
            | response_setup
            | (serial_leader & late_week & (gap < 0.145) & (relative_volume_20 < 2.8))
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (burst_age >= 3)),
            (return_10 > 0.245) | ((wave_recent < 1) & (breadth_today > 0.66) & (return_5 > 0.035)),
        )
        priority = np.where(
            ceiling_close,
            liquid_scale - 0.20 * surges_20 + 2.0 * previous_return - 0.21 * relative_volume_20,
            np.where(
                response_setup,
                -5.65 * return_20 - 0.65 * price_level + 0.42 * up_peak_20,
                -6.3 * return_8 + 1.9 * up_peak_20 - 0.55 * price_level,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
