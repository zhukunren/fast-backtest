"""恐慌复苏中的成交扩散。"""

from __future__ import annotations

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "恐慌复苏中的成交扩散",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "pre_close"],
    "price_columns": ["amount", "pre_close"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "从普遍抛售后的日内转强或全市场成交扩张中寻找买点。按前期跌幅和成交额尚未扩张的程度选择个股，以市场广度恢复作为退出条件。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "从普遍抛售后的日内转强或全市场成交扩张中寻找买点。按前期跌幅和成交额尚未扩张的程度选择个股，以市场广度恢复作为退出条件。",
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
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        positive_20 = np.where(np.isfinite(return_20), (return_20 > 0).astype(float), np.nan)
        breadth_20 = _session_mean(panel, positive_20)
        breadth_month_floor = stock_rolling(breadth_20, stock_ids, 10, mode="min")
        market_return = _session_mean(panel, daily_return)
        wave_event = ((turnover_breadth > 0.245) & (breadth_today > 0.79)) | (
            (breadth_month_floor < 0.16) & (market_return > 0.025)
        )
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        loss_fraction = _session_mean(panel, severe_loss)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        panic_yesterday = np.where(previous_session, stock_shift(loss_fraction, stock_ids, 1), np.nan)
        stress_event = (panic_yesterday > 0.15) & (breadth_today > 0.60)
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 17, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        positive_5 = np.where(np.isfinite(return_5), (return_5 > 0).astype(float), np.nan)
        breadth_5 = _session_mean(panel, positive_5)
        return_3 = np.expm1(stock_rolling(log_return, stock_ids, 3) * 3)
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_daily_return": daily_return,
                "factor_return_20": return_20,
                "factor_relative_volume_20": relative_volume_20,
                "factor_stress_event": stress_event,
                "factor_return_8": return_8,
                "factor_close_location": close_location,
                "factor_return_10": return_10,
                "factor_wave_window": wave_window,
                "factor_breadth_5": breadth_5,
                "factor_return_3": return_3,
                "factor_price_level": price_level,
                "factor_relative_amount_20": relative_amount_20,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        daily_return = panel.column("factor_daily_return")
        return_20 = panel.column("factor_return_20")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        stress_event = panel.column("factor_stress_event")
        return_8 = panel.column("factor_return_8")
        close_location = panel.column("factor_close_location")
        return_10 = panel.column("factor_return_10")
        wave_window = panel.column("factor_wave_window")
        breadth_5 = panel.column("factor_breadth_5")
        return_3 = panel.column("factor_return_3")
        price_level = panel.column("factor_price_level")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        buy = (wave_event & ((daily_return > 0.042) & (return_20 < 0.063) & (relative_volume_20 < 1.91))) | (
            stress_event & ((return_8 < -0.072) & (close_location > 0.55))
        )
        sell = (return_10 > 0.24) | ((wave_window < 1) & (breadth_5 > 0.65) & (return_3 > 0.03))
        priority = np.where(
            wave_event,
            -5.85 * return_20 - 0.65 * price_level - 0.35 * relative_amount_20,
            -6.7 * return_8 - 0.69 * price_level + 0.6 * close_location,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
