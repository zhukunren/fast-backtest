"""高成交额下的低流通换手。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "高成交额下的低流通换手",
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
    "hypothesis": "当成交金额较高但流通股换手较低时，以价格突破确认需求，减少对纯高换手标的的暴露。市场整体扩张时优先选择换手尚不拥挤的回升股。交易段胜率不足，在短暂回落但有日内承接时延长修复观察。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "当成交金额较高但流通股换手较低时，以价格突破确认需求，减少对纯高换手标的的暴露。市场整体扩张时优先选择换手尚不拥挤的回升股。交易段胜率不足，在短暂回落但有日内承接时延长修复观察。",
    "alternative": "同类成交需求也可以按相对成交额衡量。",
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
        price_event = ceiling_close
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        stock_ids = panel.stock_id_by_row
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        volume = panel.column("volume")
        float_shares = panel.column("float_share")
        known_float = np.where(previous_session, stock_shift(float_shares, stock_ids, 1), np.nan)
        cash_turnover = safe_divide(volume, known_float * 10000.0)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        wave_event = (burst_volume > 0.25) & (breadth_today > 0.79)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        stress_event = severe_fraction > 0.047
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        market_return = _session_mean(panel, daily_return)
        additional_market = (market_return > 0.027) & (breadth_today > 0.70)
        additional_window = stock_rolling(additional_market.astype(float), stock_ids, 13, mode="max")
        observed_next = previous_session & (stock_shift(price_event.astype(float), stock_ids, 1) > 0.5)
        observed_day = (
            pd.Series(np.where(observed_next, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_age = date_ids - observed_day
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        adjusted_open = open_px * adjustment
        observed_open = (
            pd.Series(np.where(observed_next, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_move = safe_divide(adjusted, observed_open) - 1.0
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 17, mode="max")
        price_level = np.log(np.where(close > 0, close, np.nan))
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        volatility_20 = stock_rolling(daily_return, stock_ids, 20, mode="std")
        return FeatureBatch(
            columns={
                "factor_price_event": price_event,
                "factor_gap": gap,
                "factor_previous_return": previous_return,
                "factor_cash_turnover": cash_turnover,
                "factor_liquidity_rank": liquidity_rank,
                "factor_relative_volume_20": relative_volume_20,
                "factor_weekday": weekday,
                "factor_wave_event": wave_event,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_additional_market": additional_market,
                "factor_additional_window": additional_window,
                "factor_event_age": event_age,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_event_move": event_move,
                "factor_close_location": close_location,
                "factor_wave_window": wave_window,
                "factor_price_level": price_level,
                "factor_liquid_scale": liquid_scale,
                "factor_volatility_20": volatility_20,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        price_event = panel.column("factor_price_event")
        gap = panel.column("factor_gap")
        previous_return = panel.column("factor_previous_return")
        cash_turnover = panel.column("factor_cash_turnover")
        liquidity_rank = panel.column("factor_liquidity_rank")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        weekday = panel.column("factor_weekday")
        wave_event = panel.column("factor_wave_event")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        additional_market = panel.column("factor_additional_market")
        additional_window = panel.column("factor_additional_window")
        event_age = panel.column("factor_event_age")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        event_move = panel.column("factor_event_move")
        close_location = panel.column("factor_close_location")
        wave_window = panel.column("factor_wave_window")
        price_level = panel.column("factor_price_level")
        liquid_scale = panel.column("factor_liquid_scale")
        volatility_20 = panel.column("factor_volatility_20")
        buy = (
            (
                price_event
                & (gap < 0.079)
                & (previous_return < 0.005)
                & (
                    (cash_turnover < 0.13)
                    & (liquidity_rank > 0.83)
                    & (previous_return < 0.012)
                    & (gap < 0.135)
                    & (relative_volume_20 < 4.6)
                    & (weekday != 1)
                )
            )
            | (
                wave_event
                & ((cash_turnover < 0.11) & (return_20 < 0.065) & (daily_return > 0.042) & (relative_volume_20 < 1.92))
            )
            | (stress_event & ((daily_return < -0.053) & (return_10 < -0.115)))
        ) | (additional_market & ((return_20 < -0.16) & (daily_return > 0.055) & (relative_volume_20 < 1.98)))
        sell = np.where(
            (additional_window > 0) & ~((event_age >= 0) & (event_age <= 7)),
            (return_10 > 0.215) | ((breadth_today < 0.19) & (return_5 < -0.075)),
            np.where(
                (event_age >= 0) & (event_age <= 7),
                (event_age >= 1)
                & (
                    (event_move > 0.0035)
                    | ((event_age >= 2) & ((event_move < -0.055) | (close_location < 0.32)))
                    | (event_age >= 3)
                ),
                (return_10 > 0.245) | ((wave_window < 1) & (breadth_today > 0.66) & (return_5 > 0.035)),
            ),
        )
        priority = np.where(
            (additional_market & ((return_20 < -0.16) & (daily_return > 0.055) & (relative_volume_20 < 1.98)))
            & ~price_event,
            -4.6 * return_20 - 0.61 * price_level + 1.3 * daily_return,
            np.where(
                price_event,
                0.85 * liquid_scale - 2.85 * cash_turnover - 0.17 * relative_volume_20,
                np.where(
                    wave_event,
                    -5.7 * return_20 - 0.64 * price_level + 0.42 * close_location,
                    -6.2 * return_10 - 0.60 * price_level + 2.0 * volatility_20,
                ),
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
