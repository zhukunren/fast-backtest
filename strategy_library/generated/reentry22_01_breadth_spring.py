"""恐慌后的广度反弹。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "reentry22_01_breadth_spring",
    "hypothesis": "用收盘涨幅和短期相对折价筛选反弹股，以总市值和短期涨跌幅排序。市场触发日之间设置观察间隔，以减少同一波行情中的重复暴露。",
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
        "stock_name",
    ],
    "price_columns": ["amount", "pre_close", "adj_factor", "total_share", "stock_name"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "sort_spec": ["-priority"],
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "title": "恐慌后的广度反弹",
    "hypothesis": "用收盘涨幅和短期相对折价筛选反弹股，以总市值和短期涨跌幅排序。市场触发日之间设置观察间隔，以减少同一波行情中的重复暴露。",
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
        stock_name = panel.column("stock_name")
        normal_name = (
            pd.Series(stock_name, dtype="string")
            .str.match(r"^(?!.*(?:ST|退))\S+", case=False, na=False)
            .to_numpy(dtype=bool)
        )
        close = panel.column("close")
        prev = panel.column("pre_close")
        day_return = safe_divide(close, prev) - 1.0
        open_price = panel.column("open")
        body = safe_divide(close, open_price) - 1.0
        low = panel.column("low")
        high = panel.column("high")
        location = safe_divide(close - low, high - low)
        total_shares = panel.column("total_share")
        size = np.log(np.where(total_shares * close > 0, total_shares * close, np.nan))
        mean_amount = stock_rolling(amount, ids, 20)
        volume = panel.column("volume")
        market_sample = (volume > 0) & np.isfinite(day_return) & (prev > 0)
        sample = market_sample if panel.universe_eligible is None else market_sample & panel.universe_eligible
        breadth = _daily_share(dates, sample, day_return > 0)
        adjustment = panel.column("adj_factor")
        price = close * adjustment
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1.0
        weak5 = _daily_share(dates, sample & np.isfinite(ret5), ret5 < -0.08)
        gap = safe_divide(open_price, prev) - 1.0
        market_gap = _daily_mean(dates, sample, gap)
        market_body = _daily_mean(dates, sample, body)
        market_location = _daily_mean(dates, sample, location)
        market_trigger = (((weak5 > 0.20) & (breadth > 0.80)) | ((breadth > 0.93) & (market_location > 0.79))) | (
            (market_gap < -0.004) & (market_body > 0.012) & (breadth > 0.71)
        )
        pattern = (ret5 < 0.065) & (day_return > 0.012) & (location > 0.58)
        priority = -size - 2.5 * ret5 + body
        qualified = sample & pattern & (mean_amount > 12000) & (amount > 5000) & np.isfinite(priority) & normal_name
        count = np.bincount(dates[qualified], minlength=len(market_trigger))
        sessions = _spaced_events(market_trigger & (count >= 4), 10)
        entry = qualified & sessions[dates]
        # Keep the exit active on later stock sessions if the first sale cannot execute.
        rows = np.arange(panel.row_count)
        latest = np.maximum.accumulate(np.where(entry, rows, -1))
        same_stock = (latest >= 0) & (ids[np.maximum(latest, 0)] == ids)
        exit_setup = same_stock & (rows - latest >= 9)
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
        sell = exit_setup | (available & ((excursion >= 0.14) | (excursion <= -0.14)))
        return SignalBatch(buy_raw=entry.copy(), sell_raw=sell, columns={"priority": priority.copy()})
