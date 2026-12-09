"""市场回升中的上下行参与不对称。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "市场回升中的上下行参与不对称",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adj_factor",
        "pre_close",
    ],
    "price_columns": ["adj_factor", "pre_close"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "在市场普遍回升时挑选历史上行参与度较高但近期仍深度回撤的股票，集中清算时按下行参与度与跌幅观察反弹弹性。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "在市场普遍回升时挑选历史上行参与度较高但近期仍深度回撤的股票，集中清算时按下行参与度与跌幅观察反弹弹性。",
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
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        market_return = _session_mean(panel, daily_return)
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        loss_fraction = _session_mean(panel, severe_loss)
        date_ids = panel.date_id_by_row
        normal_loss_breadth = (
            pd.Series(loss_fraction)
            .groupby(date_ids, sort=True)
            .first()
            .sort_index()
            .shift(1)
            .rolling(20, min_periods=20)
            .mean()
            .reindex(date_ids)
            .to_numpy()
        )
        relative_market_panic = safe_divide(loss_fraction, normal_loss_breadth + 0.01)
        rally_fraction = _session_mean(
            panel, np.where(np.isfinite(daily_return), (daily_return > 0.065).astype(float), np.nan)
        )
        normal_jump_breadth = (
            pd.Series(rally_fraction)
            .groupby(date_ids, sort=True)
            .first()
            .sort_index()
            .shift(1)
            .rolling(20, min_periods=20)
            .mean()
            .reindex(date_ids)
            .to_numpy()
        )
        jump_density_ratio = safe_divide(rally_fraction, normal_jump_breadth + 0.001)
        wave_event = (
            (market_return > 0.021)
            & (breadth_today > 0.73)
            & ((relative_market_panic > 0.7) | (jump_density_ratio > 2.3))
        )
        log_return = np.log(safe_divide(close, prior_close))
        stock_ids = panel.stock_id_by_row
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        stock_on_up_days = np.where(
            np.isfinite(daily_return) & np.isfinite(market_return),
            np.where(market_return > 0, daily_return, 0.0),
            np.nan,
        )
        positive_market_leg = np.maximum(market_return, 0.0)
        up_capture = safe_divide(
            stock_rolling(stock_on_up_days, stock_ids, 30), stock_rolling(positive_market_leg, stock_ids, 30)
        )
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        market_return_week_before = (
            pd.Series(market_return)
            .groupby(date_ids, sort=True)
            .first()
            .sort_index()
            .shift(1)
            .rolling(5, min_periods=5)
            .mean()
            .reindex(date_ids)
            .to_numpy()
        )
        stress_event = (severe_fraction > 0.043) & (market_return_week_before < 0.004)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        stock_on_down_days = np.where(
            np.isfinite(daily_return) & np.isfinite(market_return),
            np.where(market_return < 0, daily_return, 0.0),
            np.nan,
        )
        negative_market_leg = np.minimum(market_return, 0.0)
        down_capture = safe_divide(
            stock_rolling(stock_on_down_days, stock_ids, 30), stock_rolling(negative_market_leg, stock_ids, 30)
        )
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        price_event = (
            (market_return > 0.021)
            & (breadth_today > 0.73)
            & ((relative_market_panic > 0.7) | (jump_density_ratio > 2.3))
        ) | ((severe_fraction > 0.043) & (market_return_week_before < 0.004))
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
        capture_balance = up_capture - down_capture
        prior_capture_balance = np.where(previous_session, stock_shift(capture_balance, stock_ids, 1), np.nan)
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_up_capture": up_capture,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_down_capture": down_capture,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_breadth_today": breadth_today,
                "factor_price_level": price_level,
                "factor_prior_capture_balance": prior_capture_balance,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        up_capture = panel.column("factor_up_capture")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        down_capture = panel.column("factor_down_capture")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        breadth_today = panel.column("factor_breadth_today")
        price_level = panel.column("factor_price_level")
        prior_capture_balance = panel.column("factor_prior_capture_balance")
        buy = (wave_event & ((return_20 < -0.13) & (daily_return > 0.045) & (up_capture > 0.73))) | (
            stress_event & ((return_10 < -0.13) & (daily_return < -0.056) & (down_capture > 0.82))
        )
        sell = (event_age >= 1) & (
            (event_move > 0.18)
            | (event_age >= 13)
            | ((event_move < -0.115) & (breadth_today < 0.22) & (event_age >= 3))
        )
        priority = np.where(
            wave_event,
            -5.55 * return_20 - 0.65 * price_level + 0.46 * np.clip(prior_capture_balance, -2, 2),
            -6.4 * return_10 - 0.65 * price_level + 0.5 * np.clip(down_capture, 0, 3),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
