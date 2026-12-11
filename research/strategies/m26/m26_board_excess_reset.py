"""剔除整体涨跌后的前日压力。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "剔除整体涨跌后的前日压力",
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
    "hypothesis": "前一交易日个股收益落后于整个市场，今日所属板又呈现买盘时，观察差异化回补。入场只用当时可见的市场和个股数据。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "前一交易日个股收益落后于整个市场，今日所属板又呈现买盘时，观察差异化回补。入场只用当时可见的市场和个股数据。",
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
        market_return = _session_mean(panel, daily_return)
        relative_stock_return = daily_return - market_return
        stock_ids = panel.stock_id_by_row
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        prior_board_excess = np.where(previous_session, stock_shift(relative_stock_return, stock_ids, 1), np.nan)
        star_board = pd.Series(panel.column("stock_code"), copy=False).str.startswith("688").to_numpy(dtype=bool)
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        star_adv = _session_mean(panel, np.where(star_board, positive_day, np.nan))
        growth_adv = _session_mean(panel, np.where(~star_board, positive_day, np.nan))
        own_board_adv = np.where(star_board, star_adv, growth_adv)
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        open_px = panel.column("open")
        gap = safe_divide(open_px, prior_close) - 1.0
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        volume_expansion_flag = np.where(
            np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan
        )
        star_volume_breadth = _session_mean(panel, np.where(star_board, volume_expansion_flag, np.nan))
        growth_volume_breadth = _session_mean(panel, np.where(~star_board, volume_expansion_flag, np.nan))
        own_volume_breadth = np.where(star_board, star_volume_breadth, growth_volume_breadth)
        star_amount_part = _session_mean(
            panel, np.where(np.isfinite(amount), np.where(star_board, amount, 0.0), np.nan)
        )
        all_cash = _session_mean(panel, amount)
        star_cash_share = safe_divide(star_amount_part, all_cash)
        own_cash_share = np.where(star_board, star_cash_share, 1.0 - star_cash_share)
        cash_share_increment = own_cash_share - stock_rolling(own_cash_share, stock_ids, 20)
        wave_event = (own_volume_breadth > 0.28) & (own_board_adv > 0.79) & (cash_share_increment > -0.024)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        star_return = _session_mean(panel, np.where(star_board, daily_return, np.nan))
        growth_return = _session_mean(panel, np.where(~star_board, daily_return, np.nan))
        own_board_return = np.where(star_board, star_return, growth_return)
        own_board_month = stock_rolling(own_board_return, stock_ids, 20) * 20.0
        relative_board_month = return_20 - own_board_month
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        star_loss = _session_mean(panel, np.where(star_board, severe_loss, np.nan))
        growth_loss = _session_mean(panel, np.where(~star_board, severe_loss, np.nan))
        own_loss = np.where(star_board, star_loss, growth_loss)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        stress_event = (own_loss > 0.29) & ((severe_fraction > 0.028) | (market_return < -0.036))
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        observed_next = previous_session & (stock_shift(price_event.astype(float), stock_ids, 1) > 0.5)
        observed_day = (
            pd.Series(np.where(observed_next, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_age = date_ids - observed_day
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        adjusted_open = open_px * adjustment
        observed_open = (
            pd.Series(np.where(observed_next, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_move = safe_divide(adjusted, observed_open) - 1.0
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 19, mode="max")
        breadth_today = _session_mean(panel, positive_day)
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        price_level = np.log(np.where(close > 0, close, np.nan))
        own_board_week = stock_rolling(own_board_return, stock_ids, 5) * 5.0
        relative_board_week = return_5 - own_board_week
        return FeatureBatch(
            columns={
                "factor_price_event": price_event,
                "factor_prior_board_excess": prior_board_excess,
                "factor_own_board_adv": own_board_adv,
                "factor_previous_return": previous_return,
                "factor_liquidity_rank": liquidity_rank,
                "factor_relative_amount_20": relative_amount_20,
                "factor_gap": gap,
                "factor_weekday": weekday,
                "factor_wave_event": wave_event,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_relative_board_month": relative_board_month,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_wave_window": wave_window,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
                "factor_relative_board_week": relative_board_week,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        price_event = panel.column("factor_price_event")
        prior_board_excess = panel.column("factor_prior_board_excess")
        own_board_adv = panel.column("factor_own_board_adv")
        previous_return = panel.column("factor_previous_return")
        liquidity_rank = panel.column("factor_liquidity_rank")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        gap = panel.column("factor_gap")
        weekday = panel.column("factor_weekday")
        wave_event = panel.column("factor_wave_event")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        relative_board_month = panel.column("factor_relative_board_month")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        wave_window = panel.column("factor_wave_window")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        relative_board_week = panel.column("factor_relative_board_week")
        buy = (
            (
                price_event
                & (
                    (prior_board_excess < -0.004)
                    & (own_board_adv > 0.40)
                    & (previous_return < 0.045)
                    & (liquidity_rank > 0.845)
                    & (relative_amount_20 < 4.55)
                    & (gap < 0.13)
                    & (weekday != 1)
                )
            )
            | (
                wave_event
                & (
                    (return_20 < 0.065)
                    & (daily_return > 0.046)
                    & (relative_volume_20 < 1.93)
                    & (relative_board_month < 0.09)
                )
            )
            | (stress_event & ((daily_return < -0.053) & (return_10 < -0.115)))
        )
        sell = np.where(
            (event_age >= 0) & (event_age <= 7),
            (event_age >= 1) & ((event_move > 0.0035) | (event_age >= 2)),
            (return_10 > 0.245) | ((wave_window < 1) & (breadth_today > 0.66) & (return_5 > 0.035)),
        )
        priority = np.where(
            price_event,
            0.85 * liquid_scale - 2.85 * prior_board_excess - 0.9 * previous_return,
            np.where(
                wave_event,
                -5.1 * return_20 - 0.62 * price_level - 0.75 * relative_board_month,
                -6.0 * return_10 - 0.61 * price_level - 0.75 * relative_board_week,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
