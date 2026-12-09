"""创业板新代码群体的需求扩散。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "创业板新代码群体的需求扩散",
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
    "hypothesis": "用 301 代码股票的上涨占比衡量较新群体的参与度，再在固定股票池中选择成交足够且前一日仍弱的价格突破。市场普遍回升时，将此前深度回撤、当日有实际承接并且成交尚未失控的股票加入观察。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "用 301 代码股票的上涨占比衡量较新群体的参与度，再在固定股票池中选择成交足够且前一日仍弱的价格突破。市场普遍回升时，将此前深度回撤、当日有实际承接并且成交尚未失控的股票加入观察。",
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
        new_growth_board = pd.Series(panel.column("stock_code"), copy=False).str.startswith("301").to_numpy(dtype=bool)
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        new_growth_adv = _session_mean(panel, np.where(new_growth_board, positive_day, np.nan))
        stock_ids = panel.stock_id_by_row
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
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
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        star_board = pd.Series(panel.column("stock_code"), copy=False).str.startswith("688").to_numpy(dtype=bool)
        star_return = _session_mean(panel, np.where(star_board, daily_return, np.nan))
        growth_return = _session_mean(panel, np.where(~star_board, daily_return, np.nan))
        own_board_return = np.where(star_board, star_return, growth_return)
        breadth_today = _session_mean(panel, positive_day)
        wave_event = (burst_volume > 0.251) & (own_board_return > 0.023) & (breadth_today > 0.76)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        own_board_month = stock_rolling(own_board_return, stock_ids, 20) * 20.0
        relative_board_month = return_20 - own_board_month
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        stress_event = severe_fraction > 0.046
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
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 18, mode="max")
        price_level = np.log(np.where(close > 0, close, np.nan))
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        own_board_week = stock_rolling(own_board_return, stock_ids, 5) * 5.0
        relative_board_week = return_5 - own_board_week
        return FeatureBatch(
            columns={
                "factor_price_event": price_event,
                "factor_new_growth_adv": new_growth_adv,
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
                "factor_additional_market": additional_market,
                "factor_additional_window": additional_window,
                "factor_event_age": event_age,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_event_move": event_move,
                "factor_wave_window": wave_window,
                "factor_price_level": price_level,
                "factor_liquid_scale": liquid_scale,
                "factor_relative_board_week": relative_board_week,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        price_event = panel.column("factor_price_event")
        new_growth_adv = panel.column("factor_new_growth_adv")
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
        additional_market = panel.column("factor_additional_market")
        additional_window = panel.column("factor_additional_window")
        event_age = panel.column("factor_event_age")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        event_move = panel.column("factor_event_move")
        wave_window = panel.column("factor_wave_window")
        price_level = panel.column("factor_price_level")
        liquid_scale = panel.column("factor_liquid_scale")
        relative_board_week = panel.column("factor_relative_board_week")
        buy = (
            (
                price_event
                & (
                    (new_growth_adv > 0.50)
                    & (previous_return < 0.019)
                    & (liquidity_rank > 0.8)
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
        ) | (additional_market & ((return_20 < -0.16) & (daily_return > 0.055) & (relative_volume_20 < 1.98)))
        sell = np.where(
            (additional_window > 0) & ~((event_age >= 0) & (event_age <= 7)),
            (return_10 > 0.215) | ((breadth_today < 0.19) & (return_5 < -0.075)),
            np.where(
                (event_age >= 0) & (event_age <= 7),
                (event_age >= 1) & ((event_move > 0.0035) | (event_age >= 3)),
                (return_10 > 0.245) | ((wave_window < 1) & (breadth_today > 0.66) & (return_5 > 0.035)),
            ),
        )
        priority = np.where(
            (additional_market & ((return_20 < -0.16) & (daily_return > 0.055) & (relative_volume_20 < 1.98)))
            & ~price_event,
            -4.6 * return_20 - 0.61 * price_level + 1.3 * daily_return,
            np.where(
                price_event,
                0.84 * liquid_scale + 0.64 * new_growth_adv - 2.05 * previous_return,
                np.where(
                    wave_event,
                    -5.1 * return_20 - 0.62 * price_level - 0.75 * relative_board_month,
                    -6.0 * return_10 - 0.61 * price_level - 0.75 * relative_board_week,
                ),
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
