"""周末前收盘需求与市场反转。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "周末前收盘需求与市场反转",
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
    "hypothesis": "在周后段关注成交活跃、尚未连续急涨的封板股票，利用收盘需求观察下一交易周的延续；市场发生集中清算或普遍放量时，独立参与前期深跌标的的修复。周一仅参与此前未上涨的股票重新取得买盘的情形。周后段的单一涨停价以真实成交额验证其供需特征。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "在周后段关注成交活跃、尚未连续急涨的封板股票，利用收盘需求观察下一交易周的延续；市场发生集中清算或普遍放量时，独立参与前期深跌标的的修复。周一仅参与此前未上涨的股票重新取得买盘的情形。周后段的单一涨停价以真实成交额验证其供需特征。",
    "alternative": "也可用逐日成交额增幅刻画收盘需求。",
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
        weekday = pd.DatetimeIndex(panel.column("trade_date")).dayofweek.to_numpy(dtype=np.int8)
        open_px = panel.column("open")
        session_return = safe_divide(close, open_px) - 1.0
        stock_ids = panel.stock_id_by_row
        prior_body = stock_shift(session_return, stock_ids, 1)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        date_ids = panel.date_id_by_row
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        previous_return = np.where(previous_session, stock_shift(daily_return, stock_ids, 1), np.nan)
        volume = panel.column("volume")
        volume_mean_20 = stock_rolling(volume, stock_ids, 20)
        relative_volume_20 = safe_divide(volume, volume_mean_20)
        gap = safe_divide(open_px, prior_close) - 1.0
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        log_return = np.log(safe_divide(close, prior_close))
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        relative_amount_20 = safe_divide(amount, amount_mean_20)
        turnover_breadth = _session_mean(
            panel, np.where(np.isfinite(relative_amount_20), (relative_amount_20 > 1.60).astype(float), np.nan)
        )
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        high = panel.column("high")
        low = panel.column("low")
        single_price_up = ceiling_close & (high == low)
        late_week = weekday >= 3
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
        burst_volume = _session_mean(
            panel, np.where(np.isfinite(relative_volume_20), (relative_volume_20 > 1.55).astype(float), np.nan)
        )
        macro_surge = ((burst_volume > 0.28) & (breadth_today > 0.79)).astype(float)
        recent_surge = stock_rolling(macro_surge, stock_ids, 18, mode="max")
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        liquid_scale = np.log(np.maximum(amount_mean_20, 1.0))
        market_return = _session_mean(panel, daily_return)
        price_level = np.log(np.where(close > 0, close, np.nan))
        volatility_20 = stock_rolling(daily_return, stock_ids, 20, mode="std")
        return FeatureBatch(
            columns={
                "factor_ceiling_close": ceiling_close,
                "factor_weekday": weekday,
                "factor_prior_body": prior_body,
                "factor_liquidity_rank": liquidity_rank,
                "factor_previous_return": previous_return,
                "factor_relative_volume_20": relative_volume_20,
                "factor_gap": gap,
                "factor_severe_fraction": severe_fraction,
                "factor_return_10": return_10,
                "factor_daily_return": daily_return,
                "factor_turnover_breadth": turnover_breadth,
                "factor_breadth_today": breadth_today,
                "factor_return_20": return_20,
                "factor_relative_amount_20": relative_amount_20,
                "factor_single_price_up": single_price_up,
                "factor_late_week": late_week,
                "factor_burst_age": burst_age,
                "factor_from_burst_open": from_burst_open,
                "factor_recent_surge": recent_surge,
                "factor_return_5": return_5,
                "factor_liquid_scale": liquid_scale,
                "factor_market_return": market_return,
                "factor_price_level": price_level,
                "factor_volatility_20": volatility_20,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        ceiling_close = panel.column("factor_ceiling_close")
        weekday = panel.column("factor_weekday")
        prior_body = panel.column("factor_prior_body")
        liquidity_rank = panel.column("factor_liquidity_rank")
        previous_return = panel.column("factor_previous_return")
        relative_volume_20 = panel.column("factor_relative_volume_20")
        gap = panel.column("factor_gap")
        severe_fraction = panel.column("factor_severe_fraction")
        return_10 = panel.column("factor_return_10")
        daily_return = panel.column("factor_daily_return")
        turnover_breadth = panel.column("factor_turnover_breadth")
        breadth_today = panel.column("factor_breadth_today")
        return_20 = panel.column("factor_return_20")
        relative_amount_20 = panel.column("factor_relative_amount_20")
        single_price_up = panel.column("factor_single_price_up")
        late_week = panel.column("factor_late_week")
        burst_age = panel.column("factor_burst_age")
        from_burst_open = panel.column("factor_from_burst_open")
        recent_surge = panel.column("factor_recent_surge")
        return_5 = panel.column("factor_return_5")
        liquid_scale = panel.column("factor_liquid_scale")
        market_return = panel.column("factor_market_return")
        price_level = panel.column("factor_price_level")
        volatility_20 = panel.column("factor_volatility_20")
        buy = (
            (
                ceiling_close
                & ((weekday >= 3) | ((weekday == 0) & (prior_body < -0.005)))
                & (liquidity_rank > 0.79)
                & (previous_return < -0.001)
                & (relative_volume_20 < 4.45)
                & (gap < 0.13)
            )
            | ((severe_fraction > 0.045) & (return_10 < -0.12) & (daily_return < -0.056))
            | (
                (turnover_breadth > 0.245)
                & (breadth_today > 0.785)
                & (return_20 < 0.071)
                & (daily_return > 0.042)
                & (relative_amount_20 < 1.94)
            )
            | (single_price_up & late_week & (liquidity_rank < 0.9) & (relative_volume_20 < 2.8))
        )
        sell = np.where(
            (burst_age >= 0) & (burst_age <= 7),
            (burst_age >= 1) & ((from_burst_open > 0.0035) | (burst_age >= 2)),
            (return_10 > 0.24) | ((recent_surge < 1) & (breadth_today > 0.68) & (return_5 > 0.035)),
        )
        priority = np.where(
            ceiling_close,
            0.9 * liquid_scale - 2.9 * prior_body - 0.17 * relative_volume_20,
            np.where(
                market_return > 0,
                -5.8 * return_20 - 0.65 * price_level,
                -6.2 * return_10 - 0.61 * price_level + 2.5 * volatility_20,
            ),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
