"""强涨家数扩张中的供给弹性。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "强涨家数扩张中的供给弹性",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adj_factor",
        "float_share",
        "pre_close",
    ],
    "price_columns": ["adj_factor", "float_share", "pre_close"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "强涨股票家数相对常态倍增时，比较流通换手尚可控的回升股票。用市场事件后的公开价格参照限制持有时间。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "强涨股票家数相对常态倍增时，比较流通换手尚可控的回升股票。用市场事件后的公开价格参照限制持有时间。",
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
        rally_fraction = _session_mean(
            panel, np.where(np.isfinite(daily_return), (daily_return > 0.065).astype(float), np.nan)
        )
        date_ids = panel.date_id_by_row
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
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        wave_event = (jump_density_ratio > 2.75) & (rally_fraction > 0.071) & (breadth_today > 0.69)
        log_return = np.log(safe_divide(close, prior_close))
        stock_ids = panel.stock_id_by_row
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        volume = panel.column("volume")
        float_shares = panel.column("float_share")
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        known_float = np.where(previous_session, stock_shift(float_shares, stock_ids, 1), np.nan)
        cash_turnover = safe_divide(volume, known_float * 10000.0)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        loss_fraction = _session_mean(panel, severe_loss)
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
        stress_event = (severe_fraction > 0.041) | ((relative_market_panic > 3.4) & (loss_fraction > 0.16))
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        price_event = ((jump_density_ratio > 2.75) & (rally_fraction > 0.071) & (breadth_today > 0.69)) | (
            (severe_fraction > 0.041) | ((relative_market_panic > 3.4) & (loss_fraction > 0.16))
        )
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
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_cash_turnover": cash_turnover,
                "factor_stress_event": stress_event,
                "factor_return_8": return_8,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_breadth_today": breadth_today,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        cash_turnover = panel.column("factor_cash_turnover")
        stress_event = panel.column("factor_stress_event")
        return_8 = panel.column("factor_return_8")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        breadth_today = panel.column("factor_breadth_today")
        price_level = panel.column("factor_price_level")
        buy = (wave_event & ((return_20 < 0.055) & (daily_return > 0.048) & (cash_turnover < 0.155))) | (
            stress_event & ((return_8 < -0.11) & (daily_return < -0.056))
        )
        sell = (event_age >= 1) & (
            (event_move > 0.19)
            | (event_age >= 15)
            | ((event_move < -0.115) & (breadth_today < 0.22) & (event_age >= 3))
        )
        priority = np.where(
            wave_event,
            -5.7 * return_20 - 0.60 * price_level - 1.8 * cash_turnover,
            -6.6 * return_8 - 0.67 * price_level - 1.1 * cash_turnover,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
