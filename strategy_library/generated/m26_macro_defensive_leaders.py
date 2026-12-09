"""市场恐慌修复中的相对强势股。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "市场恐慌修复中的相对强势股",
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
    "hypothesis": "市场从极低广度反弹时，优先选所属板内中期相对抗跌、短期仍有回补空间的股票，检验强势股与普跌修复之间的差异。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": "市场从极低广度反弹时，优先选所属板内中期相对抗跌、短期仍有回补空间的股票，检验强势股与普跌修复之间的差异。",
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
        positive_day = np.where(np.isfinite(daily_return), (daily_return > 0).astype(float), np.nan)
        breadth_today = _session_mean(panel, positive_day)
        date_ids = panel.date_id_by_row
        recent_market_floor = (
            pd.Series(breadth_today)
            .groupby(date_ids, sort=True)
            .first()
            .sort_index()
            .shift(1)
            .rolling(7, min_periods=7)
            .min()
            .reindex(date_ids)
            .to_numpy()
        )
        market_return = _session_mean(panel, daily_return)
        wave_event = (recent_market_floor < 0.14) & (breadth_today > 0.77) & (market_return > 0.022)
        log_return = np.log(safe_divide(close, prior_close))
        stock_ids = panel.stock_id_by_row
        return_20 = np.expm1(stock_rolling(log_return, stock_ids, 20) * 20)
        star_board = pd.Series(panel.column("stock_code"), copy=False).str.startswith("688").to_numpy(dtype=bool)
        star_return = _session_mean(panel, np.where(star_board, daily_return, np.nan))
        growth_return = _session_mean(panel, np.where(~star_board, daily_return, np.nan))
        own_board_return = np.where(star_board, star_return, growth_return)
        own_board_month = stock_rolling(own_board_return, stock_ids, 20) * 20.0
        relative_board_month = return_20 - own_board_month
        return_5 = np.expm1(stock_rolling(log_return, stock_ids, 5) * 5)
        amount = panel.column("amount")
        amount_mean_20 = stock_rolling(amount, stock_ids, 20)
        liquidity_rank = _session_rank(panel, amount_mean_20)
        sell_climax = np.where(np.isfinite(daily_return), (daily_return < -0.10).astype(float), np.nan)
        severe_fraction = _session_mean(panel, sell_climax)
        stress_event = severe_fraction > 0.055
        return_10 = np.expm1(stock_rolling(log_return, stock_ids, 10) * 10)
        stock_on_up_days = np.where(
            np.isfinite(daily_return) & np.isfinite(market_return),
            np.where(market_return > 0, daily_return, 0.0),
            np.nan,
        )
        positive_market_leg = np.maximum(market_return, 0.0)
        up_capture = safe_divide(
            stock_rolling(stock_on_up_days, stock_ids, 30), stock_rolling(positive_market_leg, stock_ids, 30)
        )
        stock_on_down_days = np.where(
            np.isfinite(daily_return) & np.isfinite(market_return),
            np.where(market_return < 0, daily_return, 0.0),
            np.nan,
        )
        negative_market_leg = np.minimum(market_return, 0.0)
        down_capture = safe_divide(
            stock_rolling(stock_on_down_days, stock_ids, 30), stock_rolling(negative_market_leg, stock_ids, 30)
        )
        capture_balance = up_capture - down_capture
        previous_session = date_ids - stock_shift(date_ids, stock_ids, 1) == 1
        prior_capture_balance = np.where(previous_session, stock_shift(capture_balance, stock_ids, 1), np.nan)
        price_event = ((recent_market_floor < 0.14) & (breadth_today > 0.77) & (market_return > 0.022)) | (
            severe_fraction > 0.055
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
        price_level = np.log(np.where(close > 0, close, np.nan))
        return FeatureBatch(
            columns={
                "factor_wave_event": wave_event,
                "factor_relative_board_month": relative_board_month,
                "factor_return_5": return_5,
                "factor_daily_return": daily_return,
                "factor_liquidity_rank": liquidity_rank,
                "factor_stress_event": stress_event,
                "factor_return_10": return_10,
                "factor_prior_capture_balance": prior_capture_balance,
                "factor_event_age": event_age,
                "factor_event_move": event_move,
                "factor_breadth_today": breadth_today,
                "factor_liquid_scale": liquid_scale,
                "factor_price_level": price_level,
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        wave_event = panel.column("factor_wave_event")
        relative_board_month = panel.column("factor_relative_board_month")
        return_5 = panel.column("factor_return_5")
        daily_return = panel.column("factor_daily_return")
        liquidity_rank = panel.column("factor_liquidity_rank")
        stress_event = panel.column("factor_stress_event")
        return_10 = panel.column("factor_return_10")
        prior_capture_balance = panel.column("factor_prior_capture_balance")
        event_age = panel.column("factor_event_age")
        event_move = panel.column("factor_event_move")
        breadth_today = panel.column("factor_breadth_today")
        liquid_scale = panel.column("factor_liquid_scale")
        price_level = panel.column("factor_price_level")
        buy = (
            wave_event
            & ((relative_board_month > 0.025) & (return_5 < 0.076) & (daily_return > 0.044) & (liquidity_rank > 0.56))
        ) | (stress_event & ((return_10 < -0.095) & (daily_return < -0.047) & (prior_capture_balance > -0.35)))
        sell = (event_age >= 1) & (
            (event_move > 0.16)
            | (event_age >= 10)
            | ((event_move < -0.115) & (breadth_today < 0.22) & (event_age >= 3))
        )
        priority = np.where(
            wave_event,
            1.1 * relative_board_month - 3.35 * return_5 + 0.28 * liquid_scale + 1.25 * daily_return,
            -5.9 * return_10 - 0.53 * price_level + 0.42 * np.clip(prior_capture_balance, -2, 2),
        )
        finite = np.isfinite(priority)
        return SignalBatch(
            buy_raw=buy & finite, sell_raw=sell, columns={"candidate_priority": np.where(finite, priority, 0.0)}
        )
