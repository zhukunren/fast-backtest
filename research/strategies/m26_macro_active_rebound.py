"""极端市场后的高成交弹性。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "极端市场后的高成交弹性",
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
    "hypothesis": "以高成交额群体的上涨广度确认整体市场转向，重点跟踪有资金容量、当日弹性较强的深度回撤标的。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "以高成交额群体的上涨广度确认整体市场转向，重点跟踪有资金容量、当日弹性较强的深度回撤标的。",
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
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        market_return = _session_mean(panel, daily_return)
        amount = panel.column("amount")
        stock_ids = panel.stock_id_by_row
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        large_cash_breadth = _session_mean(
            panel,
            np.where((liquidity_rank > 0.9) & np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan),
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        wave_event = (market_return > 0.025) & (large_cash_breadth > 0.75) & (breadth_today > 0.69)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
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
        stress_event = (loss_fraction > 0.245) & (relative_market_panic > 2.65)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        price_event = ((market_return > 0.025) & (large_cash_breadth > 0.75) & (breadth_today > 0.69)) | (
            (loss_fraction > 0.245) & (relative_market_panic > 2.65)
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
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_liquidity_rank": liquidity_rank,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_relative_amount_20": relative_amount_20,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_breadth_today": breadth_today,
                "factor_liquid_scale": liquid_scale,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        liquidity_rank = panel.column("factor_liquidity_rank")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        breadth_today = panel.column("factor_breadth_today")
        liquid_scale = panel.column("factor_liquid_scale")
        buy = (
            wave_event
            & ((liquidity_rank > 0.75) & (return_20 < -0.066) & (daily_return > 0.060) & (relative_amount_20 < 2.7))
        ) | (stress_event & ((liquidity_rank > 0.71) & (return_10 < -0.135) & (daily_return < -0.065)))
        sell = (event_age >= 1) & (
            (event_move > 0.19)
            | (event_age >= 12)
            | ((event_move < -0.115) & (breadth_today < 0.22) & (event_age >= 3))
        )
        priority = np.where(
            wave_event,
            -5.3 * return_20 + 0.28 * liquid_scale + 2.35 * daily_return,
            -6.6 * return_10 + 0.23 * liquid_scale - 1.9 * daily_return,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
