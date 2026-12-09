"""大盘与小盘资金流的相对变化。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "大盘与小盘资金流的相对变化",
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
        "down_limit",
        "net_mf_amount",
        "pre_close",
        "total_share",
        "up_limit",
    ],
    "price_columns": ["adj_factor", "amount", "down_limit", "net_mf_amount", "pre_close", "total_share", "up_limit"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "比较上一日已可见的大市值和小市值群体资金流。在资金更偏向一侧时，筛选对应市值组中尚未抢先上涨的股票。前日触及正式跌停、今日市场上涨且个股出现承接时，独立检验恢复交易后的价格修复。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "比较上一日已可见的大市值和小市值群体资金流。在资金更偏向一侧时，筛选对应市值组中尚未抢先上涨的股票。前日触及正式跌停、今日市场上涨且个股出现承接时，独立检验恢复交易后的价格修复。",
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
        total_shares = panel.column("total_share")
        stock_ids = panel.stock_id_by_row
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        known_shares = np.where(previous_session, stock_shift(total_shares, stock_ids, 1), np.nan)
        size_value = known_shares * prior_close
        size = np.log(np.where(size_value > 0, size_value, np.nan))
        size_rank = _session_rank(panel, size)
        money_flow = panel.column("net_mf_amount")
        amount = panel.column("amount")
        prior_flow_ratio = np.where(
            previous_session, stock_shift(safe_divide(money_flow * 10.0, amount), stock_ids, 1), np.nan
        )
        big_small_flow = _session_mean(panel, np.where(size_rank > 0.82, prior_flow_ratio, np.nan)) - _session_mean(
            panel, np.where(size_rank < 0.18, prior_flow_ratio, np.nan)
        )
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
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
        additional_market = (breadth_today > 0.56) & (market_return > 0.004)
        lower_limit = panel.column("down_limit")
        floor_close = (
            np.isfinite(lower_limit)
            & (lower_limit > 0)
            & (np.abs(close - lower_limit) < 0.0051)
            & (daily_return < -0.155)
        )
        prior_floor = previous_session & (stock_shift(floor_close.astype(float), stock_ids, 1) > 0.5)
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        prior_special_observation = previous_session & (stock_shift(prior_floor.astype(float), stock_ids, 1) > 0.5)
        special_reference_day = (
            pd.Series(np.where(prior_special_observation, date_ids, np.nan))
            .groupby(stock_ids, sort=False)
            .ffill()
            .to_numpy()
        )
        special_age = date_ids - special_reference_day
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        adjusted_open = open_px * adjustment
        special_ref_price = (
            pd.Series(np.where(prior_special_observation, adjusted_open, np.nan))
            .groupby(stock_ids, sort=False)
            .ffill()
            .to_numpy()
        )
        special_move = safe_divide(adjusted, special_ref_price) - 1.0
        observed_next = previous_session & (stock_shift(price_event.astype(float), stock_ids, 1) > 0.5)
        observed_day = (
            pd.Series(np.where(observed_next, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_age = date_ids - observed_day
        observed_open = (
            pd.Series(np.where(observed_next, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_move = safe_divide(adjusted, observed_open) - 1.0
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 17, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        price_level = np.log(np.where(close > 0, close, np.nan))
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        volatility_20 = stock_rolling(daily_return, stock_ids, 20, mode="std")
        return FeatureBatch(
            columns={
                "factor_price_event": price_event,
                "factor_big_small_flow": big_small_flow,
                "factor_size_rank": size_rank,
                "factor_liquidity_rank": liquidity_rank,
                "factor_previous_return": previous_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_gap": gap,
                "factor_weekday": weekday,
                "factor_wave_event": wave_event,
                "factor_daily_return": daily_return,
                "factor_return_20": return_20,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_additional_market": additional_market,
                "factor_prior_floor": prior_floor,
                "factor_close_location": close_location,
                "factor_special_age": special_age,
                "factor_special_move": special_move,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_wave_window": wave_window,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_price_level": price_level,
                "factor_liquid_scale": liquid_scale,
                "factor_volatility_20": volatility_20,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        price_event = panel.column("factor_price_event")
        big_small_flow = panel.column("factor_big_small_flow")
        size_rank = panel.column("factor_size_rank")
        liquidity_rank = panel.column("factor_liquidity_rank")
        previous_return = panel.column("factor_previous_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        gap = panel.column("factor_gap")
        weekday = panel.column("factor_weekday")
        wave_event = panel.column("factor_wave_event")
        daily_return = panel.column("factor_daily_return")
        return_20 = panel.column("factor_return_20")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        additional_market = panel.column("factor_additional_market")
        prior_floor = panel.column("factor_prior_floor")
        close_location = panel.column("factor_close_location")
        special_age = panel.column("factor_special_age")
        special_move = panel.column("factor_special_move")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        wave_window = panel.column("factor_wave_window")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        price_level = panel.column("factor_price_level")
        liquid_scale = panel.column("factor_liquid_scale")
        volatility_20 = panel.column("factor_volatility_20")
        buy = (
            (
                price_event
                & (
                    (((big_small_flow > 0) & (size_rank > 0.52)) | ((big_small_flow <= 0) & (size_rank < 0.82)))
                    & (liquidity_rank > 0.81)
                    & (previous_return < 0.008)
                    & (relative_volume_20 < 4.45)
                    & (gap < 0.125)
                    & (weekday != 1)
                )
            )
            | (wave_event & ((daily_return > 0.043) & (return_20 < 0.07) & (relative_volume_20 < 1.93)))
            | (stress_event & ((daily_return < -0.053) & (return_10 < -0.115)))
        ) | (
            additional_market
            & (prior_floor & (daily_return > -0.025) & (daily_return < 0.092) & (close_location > 0.50))
        )
        sell = np.where(
            (special_age >= 0) & (special_age <= 5),
            (special_age >= 1) & ((special_move > 0.005) | (special_age >= 3)),
            np.where(
                (event_age >= 0) & (event_age <= 7),
                (event_age >= 1) & ((event_move > 0.0035) | (event_age >= 2)),
                (return_10 > 0.245) | ((wave_window < 1) & (breadth_today > 0.66) & (return_5 > 0.035)),
            ),
        )
        priority = np.where(
            additional_market
            & (prior_floor & (daily_return > -0.025) & (daily_return < 0.092) & (close_location > 0.50)),
            -4.0 * return_10 - 0.55 * price_level + 0.65 * close_location,
            np.where(
                price_event,
                0.84 * liquid_scale + 0.6 * np.sign(big_small_flow) * size_rank - 2.05 * previous_return,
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
