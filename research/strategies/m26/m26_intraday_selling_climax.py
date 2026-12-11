"""盘中承接后封板。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "盘中承接后封板",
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
    "hypothesis": "以盘中下探并最终封板观察抛压消化，优先成交活跃且放量可控的股票。逐日核对交易所公布的涨停价，强势事件后用次日开盘为价格参照，限制等待修复的时间。市场集中抛售或放量转强时，另按前期跌幅参与反弹。组合回撤扩大时调低新仓敞口。",
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.14,
        "danger_dd": -0.205,
        "lock_dd": -0.26,
        "dd_ratios": [1.0, 0.94, 0.83, 0.68],
    },
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "以盘中下探并最终封板观察抛压消化，优先成交活跃且放量可控的股票。逐日核对交易所公布的涨停价，强势事件后用次日开盘为价格参照，限制等待修复的时间。市场集中抛售或放量转强时，另按前期跌幅参与反弹。组合回撤扩大时调低新仓敞口。",
    "alternative": "收盘相对于日内低点的位置也可衡量抛压。",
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
        amount = panel.column("amount")
        stock_ids = panel.stock_id_by_row
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        open_px = panel.column("open")
        session_return = safe_divide(close, open_px) - 1.0
        high = panel.column("high")
        low = panel.column("low")
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        gap = safe_divide(open_px, prior_close) - 1.0
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_8 = np.expm1(stock_rolling(log_return, stock_ids, 8) * 8)
        positive_ms = np.where(np.isfinite(session_return), (session_return > 0).astype(float), np.nan)
        green_intraday = _session_mean(panel, positive_ms)
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        average_price = safe_divide(amount * 1000.0, volume)
        vwap_discount = safe_divide(close, average_price) - 1.0
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        response_setup = (
            (green_intraday > 0.76)
            & (burst_volume > 0.25)
            & (breadth_today > 0.77)
            & (vwap_discount > 0.001)
            & (return_20 < 0.065)
            & (relative_volume_20 < 1.94)
            & (daily_return > 0.043)
        )
        after_burst = (previous_return > 0.175) & (previous_return < 0.209)
        burst_reference_day = (
            pd.Series(np.where(after_burst, date_ids, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        burst_age = date_ids - burst_reference_day
        adjustment = panel.column("adj_factor")
        adjusted = close * adjustment
        adjusted_open = open_px * adjustment
        burst_open_reference = (
            pd.Series(np.where(after_burst, adjusted_open, np.nan)).groupby(stock_ids, sort=False).ffill().to_numpy()
        )
        from_burst_open = safe_divide(adjusted, burst_open_reference) - 1.0
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        liquidity_wave = (burst_volume > 0.25) & (green_intraday > 0.75) & (breadth_today > 0.76)
        wave_recent = stock_rolling(liquidity_wave.astype(float), stock_ids, 17, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        lower_shadow = safe_divide(np.minimum(close, open_px) - low, prior_close)
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_liquidity_rank": liquidity_rank,
                "factor_session_return": session_return,
                "factor_high": high.copy(),
                "factor_low": low.copy(),
                "factor_previous_return": previous_return,
                "factor_gap": gap,
                "factor_relative_volume_20": relative_volume_20,
                "factor_weekday": weekday,
                "factor_severe_fraction": severe_fraction,
                "factor_return_8": return_8,
                "factor_response_setup": response_setup,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_return_10": return_10,
                "factor_wave_recent": wave_recent,
                "factor_breadth_today": breadth_today,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_vwap_discount": vwap_discount,
                "factor_lower_shadow": lower_shadow,
                "factor_return_20": return_20,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        liquidity_rank = panel.column("factor_liquidity_rank")
        session_return = panel.column("factor_session_return")
        high = panel.column("factor_high")
        low = panel.column("factor_low")
        previous_return = panel.column("factor_previous_return")
        gap = panel.column("factor_gap")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        weekday = panel.column("factor_weekday")
        severe_fraction = panel.column("factor_severe_fraction")
        return_8 = panel.column("factor_return_8")
        response_setup = panel.column("factor_response_setup")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        return_10 = panel.column("factor_return_10")
        wave_recent = panel.column("factor_wave_recent")
        breadth_today = panel.column("factor_breadth_today")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        vwap_discount = panel.column("factor_vwap_discount")
        lower_shadow = panel.column("factor_lower_shadow")
        return_20 = panel.column("factor_return_20")
        price_level = panel.column("factor_price_level")
        buy = (
            (
                ceiling_close
                & (liquidity_rank > 0.855)
                & ((session_return > 0.12) | (high == low))
                & (previous_return < 0.018)
                & (gap < 0.127)
                & (relative_volume_20 < 4.1)
                & ((weekday != 1) | (session_return > 0.16))
            )
            | ((severe_fraction > 0.044) & (return_8 < -0.11) & (session_return < -0.043))
            | response_setup
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (burst_age >= 2)),
            (return_10 > 0.245) | ((wave_recent < 1) & (breadth_today > 0.66) & (return_5 > 0.035)),
        )
        priority = np.where(
            ceiling_close,
            liquid_scale + 2.5 * vwap_discount + 0.8 * lower_shadow - 0.19 * relative_volume_20,
            np.where(
                response_setup,
                -5.8 * return_20 - 0.64 * price_level + 2.45 * vwap_discount,
                -6.35 * return_8 - 0.6 * price_level - 2.2 * session_return,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
