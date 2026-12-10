"""成交份额切换后的回升。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "成交份额切换后的回升",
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
    "hypothesis": "所属板的参与度与全市场成交扩张共同确认资金回流，按板内落后幅度及成交份额重新排序。局部清算需有整体市场压力佐证。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "所属板的参与度与全市场成交扩张共同确认资金回流，按板内落后幅度及成交份额重新排序。局部清算需有整体市场压力佐证。",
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


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        # The panel is sorted by stock_code and trade_date before stock-local windows.
        amount = panel.column("amount")
        stock_ids = panel.stock_id_by_row
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        date_ids = panel.date_id_by_row
        normal_cash_wave = (
            pd.Series(turnover_breadth)
            .groupby(date_ids, sort=True)
            .first()
            .sort_index()
            .shift(1)
            .rolling(20, min_periods=20)
            .mean()
            .reindex(date_ids)
            .to_numpy()
        )
        cash_burst_ratio = safe_divide(turnover_breadth, normal_cash_wave)
        star_board = pd.Series(panel.column("stock_code"), copy=False).str.startswith("688").to_numpy(dtype=bool)
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        star_adv = _session_mean(panel, np.where(star_board, positive_day, np.nan))
        growth_adv = _session_mean(panel, np.where(~star_board, positive_day, np.nan))
        own_board_adv = np.where(star_board, star_adv, growth_adv)
        breadth_today = _session_mean(panel, positive_day)
        wave_event = (
            (cash_burst_ratio > 2.05) & (turnover_breadth > 0.19) & (own_board_adv > 0.77) & (breadth_today > 0.68)
        )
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
        market_return = _session_mean(panel, daily_return)
        stress_event = (own_loss > 0.275) & ((severe_fraction > 0.029) | (market_return < -0.034))
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        price_event = (
            (cash_burst_ratio > 2.05) & (turnover_breadth > 0.19) & (own_board_adv > 0.77) & (breadth_today > 0.68)
        ) | ((own_loss > 0.275) & ((severe_fraction > 0.029) | (market_return < -0.034)))
        observed_next = previous_session & (stock_shift(price_event.astype(float), stock_ids, 1) > 0.5)
        observed_day = (
            pd.Series(np.where(observed_next, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_age = date_ids - observed_day
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        open_px = panel.column("open")
        adjusted_open = open_px * adjustment
        observed_open = (
            pd.Series(np.where(observed_next, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        event_move = safe_divide(adjusted, observed_open) - 1.0
        price_level = np.log(np.where(close > 0, close, np.nan))
        star_amount_part = _session_mean(
            panel, np.where(np.isfinite(amount), np.where(star_board, amount, 0.0), np.nan)
        )
        all_cash = _session_mean(panel, amount)
        star_cash_share = safe_divide(star_amount_part, all_cash)
        own_cash_share = np.where(star_board, star_cash_share, 1.0 - star_cash_share)
        cash_share_increment = own_cash_share - stock_rolling(own_cash_share, stock_ids, 20)
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        own_board_week = stock_rolling(own_board_return, stock_ids, 5) * 5.0
        relative_board_week = return_5 - own_board_week
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_relative_board_month": relative_board_month,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_relative_amount_20": relative_amount_20,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_breadth_today": breadth_today,
                "factor_price_level": price_level,
                "factor_cash_share_increment": cash_share_increment,
                "factor_relative_board_week": relative_board_week,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        relative_board_month = panel.column("factor_relative_board_month")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        breadth_today = panel.column("factor_breadth_today")
        price_level = panel.column("factor_price_level")
        cash_share_increment = panel.column("factor_cash_share_increment")
        relative_board_week = panel.column("factor_relative_board_week")
        buy = (
            wave_event
            & (
                (relative_board_month < 0.04)
                & (return_20 < 0.075)
                & (daily_return > 0.044)
                & (relative_amount_20 < 2.03)
            )
        ) | (stress_event & ((return_10 < -0.115) & (daily_return < -0.051)))
        sell = (event_age >= 1) & (
            (event_move > 0.16)
            | (event_age >= 14)
            | ((event_move < -0.115) & (breadth_today < 0.22) & (event_age >= 3))
        )
        priority = np.where(
            wave_event,
            -4.85 * return_20 - 1.05 * relative_board_month - 0.62 * price_level + 1.4 * cash_share_increment,
            -6.1 * return_10 - 0.6 * price_level - 0.8 * relative_board_week,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
