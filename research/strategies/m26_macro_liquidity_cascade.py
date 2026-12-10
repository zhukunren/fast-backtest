"""清算压力与流动性级联修复。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "清算压力与流动性级联修复",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "pre_close"],
    "price_columns": ["pre_close"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
    "hypothesis": "仅在下跌压力远超日常水平或全市场放量倍数显著升高时建仓。按近期跌幅、价格和日内修复强度选择个股，等待市场冲击充分消退。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "仅在下跌压力远超日常水平或全市场放量倍数显著升高时建仓。按近期跌幅、价格和日内修复强度选择个股，等待市场冲击充分消退。",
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
        close = panel.column("close")
        prior_close = panel.column("pre_close")
        daily_return = safe_divide(close, prior_close) - 1.0
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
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
        wave_event = ((volume_burst_ratio > 2.25) & (burst_volume > 0.18) & (breadth_today > 0.77)) | (
            (jump_density_ratio > 3.0) & (rally_fraction > 0.085) & (breadth_today > 0.73)
        )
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
        stress_event = ((relative_market_panic > 3.6) & (loss_fraction > 0.14)) | (severe_fraction > 0.043)
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        wave_window = stock_rolling(wave_event.astype(float), stock_ids, 19, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        price_level = np.log(np.where(close > 0, close, np.nan))
        high = panel.column("high")
        low = panel.column("low")
        close_location = safe_divide(close - low, high - low)
        volatility_20 = stock_rolling(daily_return, stock_ids, 20, mode="std")
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_return_20": return_20,
                "factor_daily_return": daily_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_wave_window": wave_window,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_price_level": price_level,
                "factor_close_location": close_location,
                "factor_volatility_20": volatility_20,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        return_20 = panel.column("factor_return_20")
        daily_return = panel.column("factor_daily_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        wave_window = panel.column("factor_wave_window")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        price_level = panel.column("factor_price_level")
        close_location = panel.column("factor_close_location")
        volatility_20 = panel.column("factor_volatility_20")
        buy = (wave_event & ((return_20 < 0.07) & (daily_return > 0.047) & (relative_volume_20 < 2.05))) | (
            stress_event & ((return_10 < -0.115) & (daily_return < -0.05) & (daily_return > -0.196))
        )
        sell = (return_10 > 0.245) | ((wave_window < 1) & (breadth_today > 0.65) & (return_5 > 0.035))
        priority = np.where(
            wave_event,
            -5.85 * return_20 - 0.65 * price_level + 0.4 * close_location,
            -6.7 * return_10 - 0.68 * price_level + 2.3 * volatility_20,
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
