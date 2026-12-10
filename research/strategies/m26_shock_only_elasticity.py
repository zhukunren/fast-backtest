"""市场清算与量能突变的弹性修复。"""

from __future__ import annotations

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "市场清算与量能突变的弹性修复",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "pre_close"],
    "price_columns": ["pre_close"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "只在全市场显著清算或上涨伴随普遍放量时配置，选择前期回撤较深、历史波动能支持修复的股票。市场事件的观察期结束或个股充分反弹时退出。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "只在全市场显著清算或上涨伴随普遍放量时配置，选择前期回撤较深、历史波动能支持修复的股票。市场事件的观察期结束或个股充分反弹时退出。",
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
        volume = panel.column("volume")
        stock_ids = panel.stock_id_by_row
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        wave_event = (burst_volume > 0.24) & (breadth_today > 0.79)
        log_return = np.log(safe_divide(close, prior_close))
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        severe_loss = np.where(np.isfinite(daily_return), (daily_return < -0.055).astype(float), np.nan)
        loss_fraction = _session_mean(panel, severe_loss)
        positive_20 = np.where(np.isfinite(return_20), (return_20 > 0).astype(float), np.nan)
        breadth_20 = _session_mean(panel, positive_20)
        stress_event = (severe_fraction > 0.033) | ((loss_fraction > 0.235) & (breadth_20 < 0.42))
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        macro_shock = (severe_fraction > 0.036).astype(float)
        recent_shock = stock_rolling(macro_shock, stock_ids, 16, mode="max")
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 20, mode="max")
        price_level = np.log(np.where(close > 0, close, np.nan))
        volatility_20 = stock_rolling(daily_return, stock_ids, 20, mode="std")
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_daily_return": daily_return,
                "factor_return_20": return_20,
                "factor_relative_volume_20": relative_volume_20,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_recent_shock": recent_shock,
                "factor_wave_window": wave_window,
                "factor_price_level": price_level,
                "factor_volatility_20": volatility_20,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        daily_return = panel.column("factor_daily_return")
        return_20 = panel.column("factor_return_20")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        recent_shock = panel.column("factor_recent_shock")
        wave_window = panel.column("factor_wave_window")
        price_level = panel.column("factor_price_level")
        volatility_20 = panel.column("factor_volatility_20")
        buy = (wave_event & ((daily_return > 0.055) & (return_20 < 0.065) & (relative_volume_20 < 2.3))) | (
            stress_event & ((return_10 < -0.115) & (daily_return < -0.053) & (daily_return > -0.197))
        )
        sell = ((recent_shock < 1) & (wave_window < 1)) | (return_10 > 0.26)
        priority = np.where(
            wave_event,
            -5.9 * return_20 - 0.69 * price_level + 3.1 * volatility_20,
            -7.2 * return_10 - 0.65 * price_level + 4.0 * volatility_20,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
