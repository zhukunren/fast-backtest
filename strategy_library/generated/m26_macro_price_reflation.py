"""低价股参与的价格再膨胀。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "低价股参与的价格再膨胀",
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
    "hypothesis": "全市场放量而低成交股票也普遍上涨时，专注低价群体的重新定价。极端普跌时按相同群体的卖压强度布局修复。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "全市场放量而低成交股票也普遍上涨时，专注低价群体的重新定价。极端普跌时按相同群体的卖压强度布局修复。",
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
        volume = panel.column("volume")
        stock_ids = panel.stock_id_by_row
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        date_ids = panel.date_id_by_row
        normal_volume_breadth = (
            pd.Series(burst_volume)
            .groupby(date_ids, sort=True)
            .first()
            .sort_index()
            .shift(1)
            .rolling(20, min_periods=20)
            .mean()
            .reindex(date_ids)
            .to_numpy()
        )
        volume_burst_ratio = safe_divide(burst_volume, normal_volume_breadth)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        small_cash_breadth = _session_mean(
            panel,
            np.where((liquidity_rank < 0.25) & np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan),
        )
        wave_event = (volume_burst_ratio > 2.10) & (burst_volume > 0.185) & (small_cash_breadth > 0.79)
        price_rank = _session_rank(panel, close)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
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
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        stress_event = ((relative_market_panic > 3.2) & (loss_fraction > 0.16)) | (severe_fraction > 0.044)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        price_event = ((volume_burst_ratio > 2.10) & (burst_volume > 0.185) & (small_cash_breadth > 0.79)) | (
            ((relative_market_panic > 3.2) & (loss_fraction > 0.16)) | (severe_fraction > 0.044)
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
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_price_rank": price_rank,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_breadth_today": breadth_today,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        price_rank = panel.column("factor_price_rank")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        breadth_today = panel.column("factor_breadth_today")
        price_level = panel.column("factor_price_level")
        buy = (
            wave_event
            & ((price_rank < 0.50) & (return_20 < 0.064) & (daily_return > 0.04) & (relative_volume_20 < 2.0))
        ) | (stress_event & ((price_rank < 0.43) & (return_10 < -0.115) & (daily_return < -0.053)))
        sell = (event_age >= 1) & (
            (event_move > 0.22)
            | (event_age >= 16)
            | ((event_move < -0.115) & (breadth_today < 0.22) & (event_age >= 3))
        )
        priority = np.where(
            wave_event,
            -5.65 * return_20 - 1.05 * price_level - 0.2 * relative_volume_20,
            -6.6 * return_10 - 1.18 * price_level,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
