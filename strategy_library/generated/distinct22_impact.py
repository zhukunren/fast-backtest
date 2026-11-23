"""非流动性冲击消退。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct22_impact",
    "hypothesis": "比较每单位成交额对应的价格变动与个股自身基线，并观察市场价格冲击的同步变化。",
    "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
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
        "float_share",
        "pre_close",
        "stock_name",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "非流动性冲击消退",
    "hypothesis": "比较每单位成交额对应的价格变动与个股自身基线，并观察市场价格冲击的同步变化。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}


def _date_average(dates, sample, values):
    keep = sample & np.isfinite(values)
    size = int(dates.max()) + 1 if dates.size else 0
    total = np.bincount(dates[keep], weights=values[keep], minlength=size)
    count = np.bincount(dates[keep], minlength=size)
    return safe_divide(total, count)


def _prior_mean(values, days):
    return pd.Series(values).shift(1).rolling(days, min_periods=days).mean().to_numpy()


def _space_events(qualifies, min_sessions):
    """Observe a new portfolio signal only after the previous event's observation interval."""
    accepted = np.zeros(len(qualifies), dtype=bool)
    next_open = 0
    for session in np.flatnonzero(qualifies):
        if session >= next_open:
            accepted[session] = True
            next_open = session + min_sessions
    return accepted


def _select_event_type(first, second, first_window, second_window):
    """Choose a non-overlapping observation window. The first condition breaks same-date ties."""
    event_type = np.zeros(len(first), dtype=np.int8)
    available = 0
    for day in np.flatnonzero(first | second):
        if day < available:
            continue
        if first[day]:
            event_type[day] = 1
            available = day + first_window + 1
        else:
            event_type[day] = 2
            available = day + second_window + 1
    return event_type


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        # Panel rows are in stock_code/trade_date order. Date IDs are chronological.
        ids = panel.stock_id_by_row
        dates = panel.date_id_by_row
        volume = panel.column("volume")
        prev = panel.column("pre_close")
        close = panel.column("close")
        r = safe_divide(close, prev) - 1
        sample = (volume > 0) & np.isfinite(r) & (prev > 0)
        if panel.universe_eligible is not None:
            sample &= panel.universe_eligible
        amount = panel.column("amount")
        amt20 = stock_rolling(amount, ids, 20)
        normal_name = (
            pd.Series(panel.column("stock_name"), dtype="string")
            .str.match(r"^(?!.*(?:ST|退))\S+", case=False, na=False)
            .to_numpy(dtype=bool)
        )
        liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
        impact = safe_divide(np.abs(r), np.maximum(amount, 1)) * 1000000
        impact_rel = safe_divide(stock_rolling(impact, ids, 3), stock_shift(stock_rolling(impact, ids, 20), ids, 3))
        m_impact = _date_average(dates, sample, np.minimum(impact_rel, 8))
        factor = panel.column("adj_factor")
        price = close * factor
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        m_ret5 = _date_average(dates, sample, ret5)
        ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
        m_cash_ratio = safe_divide(
            _date_average(dates, sample, amount), _prior_mean(_date_average(dates, sample, amount), 15)
        )
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        float_shares = panel.column("float_share")
        turn = safe_divide(volume, float_shares * 10000)
        turn5 = stock_rolling(turn, ids, 5)
        market_first = (m_impact > 1.35) & (m_ret5 < 0)
        setup_first = (impact_rel < 0.9) & (ret5 < 0.06) & (r > -0.09)
        rank_first = -impact_rel - 3 * ret3
        market_second = (m_impact < 0.78) & (m_cash_ratio > 1.15)
        setup_second = (impact_rel > 0.6) & (impact_rel < 2.3) & (ret3 < 0.06) & (loc > 0.44)
        rank_second = -turn5 - 0.6 * ret5 - 0.05 * impact_rel
        eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
        count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
        days_first = _space_events(market_first & (count_first >= 4), 11)
        eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
        count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
        days_second = _space_events(market_second & (count_second >= 4), 26)
        event_type = _select_event_type(days_first, days_second, 7, 16)[dates]
        first_entry = eligible_first & (event_type == 1)
        second_entry = eligible_second & (event_type == 2)
        entry = first_entry | second_entry
        priority = np.where(first_entry, rank_first, rank_second)
        rows = np.arange(panel.row_count)
        origin = np.maximum.accumulate(np.where(entry, rows, -1))
        index = np.maximum(origin, 0)
        same_stock = (origin >= 0) & (ids[index] == ids)
        first_origin = first_entry[index]
        max_age = np.where(first_origin, 7, 16)
        exit_event = same_stock & (rows - origin >= max_age)
        exit_event |= (same_stock & ~first_origin) & ((r > 0.045) & (impact_rel > 1.1))
        reference = np.minimum(index + 1, rows)
        visible = same_stock & (rows - origin >= 2)
        relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
        profit_limit = np.where(first_origin, 0.04, np.inf)
        loss_limit = np.where(first_origin, 0.16, np.inf)
        exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
        return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        sell = panel.column("exit_event")
        return SignalBatch(
            buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
        )
