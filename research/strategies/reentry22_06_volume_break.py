"""放量突破整理区。"""

import numpy as np

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "reentry22_06_volume_break",
    "hypothesis": "选择相对于近期成交放量、收盘靠近短期突破水平或已站上均线的股票。市场触发日之间设置观察间隔，以减少同一波行情中的重复暴露。",
    "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "pre_close",
        "adj_factor",
        "total_share",
    ],
    "price_columns": ["amount", "pre_close", "adj_factor", "total_share"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "sort_spec": ["-priority"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "title": "放量突破整理区",
    "hypothesis": "选择相对于近期成交放量、收盘靠近短期突破水平或已站上均线的股票。市场触发日之间设置观察间隔，以减少同一波行情中的重复暴露。",
}


def _daily_mean(dates, sample, values):
    """Equal-weight finite, eligible observations on each chronological date ID."""
    valid = sample & np.isfinite(values)
    length = int(dates.max()) + 1 if dates.size else 0
    counts = np.bincount(dates[valid], minlength=length)
    totals = np.bincount(dates[valid], weights=values[valid], minlength=length)
    return safe_divide(totals, counts)


def _daily_share(dates, sample, condition):
    return _daily_mean(dates, sample, condition.astype(float))


def _spaced_events(active, cooldown):
    """Keep the first qualifying event after each fixed observation interval."""
    accepted = np.zeros(len(active), dtype=bool)
    next_allowed = 0
    for day in np.flatnonzero(active):
        if day >= next_allowed:
            accepted[day] = True
            next_allowed = day + cooldown
    return accepted


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        # The framework supplies stable stock_code/trade_date order and chronological date IDs.
        ids = panel.stock_id_by_row
        dates = panel.date_id_by_row
        amount = panel.column("amount")
        close = panel.column("close")
        adjustment = panel.column("adj_factor")
        price = close * adjustment
        low = panel.column("low")
        high = panel.column("high")
        location = safe_divide(close - low, high - low)
        total_shares = panel.column("total_share")
        size = np.log(np.where(total_shares * close > 0, total_shares * close, np.nan))
        mean_amount = stock_rolling(amount, ids, 20)
        volume = panel.column("volume")
        relative_vol = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
        peak10 = stock_shift(stock_rolling(high * adjustment, ids, 10, mode="max"), ids, 1)
        prev = panel.column("pre_close")
        day_return = safe_divide(close, prev) - 1.0
        market_sample = (volume > 0) & np.isfinite(day_return) & (prev > 0)
        sample = market_sample if panel.universe_eligible is None else market_sample & panel.universe_eligible
        breadth = _daily_share(dates, sample, day_return > 0)
        panic = _daily_share(dates, sample, day_return < -0.05)
        ma20 = stock_rolling(price, ids, 20)
        trend = _daily_share(dates, sample & np.isfinite(ma20), price > ma20)
        ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1.0
        market_trigger = (trend > 0.39) & (breadth < 0.42) & (panic < 0.09)
        pattern = (price > peak10 * 0.99) & (price > ma20) & (relative_vol > 1.15) & (location > 0.65)
        priority = -size + (price / peak10 - 1) - 0.25 * ret20
        qualified = sample & pattern & (mean_amount > 12000) & (amount > 5000) & np.isfinite(priority)
        count = np.bincount(dates[qualified], minlength=len(market_trigger))
        sessions = _spaced_events(market_trigger & (count >= 4), 26)
        entry = qualified & sessions[dates]
        exit_setup = stock_shift(entry, ids, 25) > 0
        return FeatureBatch(
            columns={"entry_setup": entry & np.isfinite(priority), "exit_setup": exit_setup, "setup_priority": priority}
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_setup")
        exit_setup = panel.column("exit_setup")
        priority = panel.column("setup_priority")
        # A pattern's following open becomes observable on that session. Reference every
        # qualifying pattern independently of whether the account selected the stock.
        ids = panel.stock_id_by_row
        rows = np.arange(panel.row_count)
        next_session = stock_shift(entry, ids, 1) > 0
        anchor = np.maximum.accumulate(np.where(next_session, rows, -1))
        available = (anchor >= 0) & (ids[np.maximum(anchor, 0)] == ids) & (rows > anchor)
        opened = panel.column("open")[np.maximum(anchor, 0)]
        excursion = safe_divide(panel.column("close"), opened) - 1.0
        sell = exit_setup | (available & ((excursion >= 0.07) | (excursion <= -0.12)))
        return SignalBatch(buy_raw=entry.copy(), sell_raw=sell, columns={"priority": priority.copy()})
