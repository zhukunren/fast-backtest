"""涨停板封单的次级扩散。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct22_price_limit",
    "hypothesis": "按触及法定涨停价与收盘封板的横截面比例识别投机情绪变化，选前期触板后换手或尚未封板的股票。",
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
        "up_limit",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name", "up_limit"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "涨停板封单的次级扩散",
    "hypothesis": "按触及法定涨停价与收盘封板的横截面比例识别投机情绪变化，选前期触板后换手或尚未封板的股票。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}


def _date_average(dates, sample, values):
    keep = sample & np.isfinite(values)
    size = int(dates.max()) + 1 if dates.size else 0
    total = np.bincount(dates[keep], weights=values[keep], minlength=size)
    count = np.bincount(dates[keep], minlength=size)
    return safe_divide(total, count)


def _indicator(condition, observed):
    return np.where(np.isfinite(observed), condition, np.nan)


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
        factor = panel.column("adj_factor")
        price = close * factor
        ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
        m_ret20 = _date_average(dates, sample, ret20)
        ceiling = panel.column("up_limit")
        high = panel.column("high")
        hit_up = (high >= ceiling * 0.999) & (ceiling > prev * 1.07)
        m_up = _date_average(dates, sample, _indicator(hit_up, ceiling))
        last_hit = stock_shift(stock_rolling(_indicator(hit_up, ceiling), ids, 5, mode="max"), ids, 1)
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        open_price = panel.column("open")
        body = safe_divide(close, open_price) - 1
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        float_shares = panel.column("float_share")
        turn = safe_divide(volume, float_shares * 10000)
        turn5 = stock_rolling(turn, ids, 5)
        m_body = _date_average(dates, sample, body)
        sealed = (close >= ceiling * 0.999) & (ceiling > prev * 1.07)
        upper = safe_divide(high - np.maximum(close, open_price), prev)
        market_first = (m_up > 0.007) & (m_ret20 < 0)
        setup_first = (last_hit < 1) & (r > 0.015) & (r < 0.095) & (loc > 0.53)
        rank_first = body + 0.55 * r - 0.4 * ret5 - 0.6 * turn5
        market_second = (m_up > 0.007) & (m_body > 0.005)
        setup_second = hit_up & ~sealed & (loc > 0.45)
        rank_second = -upper - 0.5 * ret5 + 0.15 * body
        eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
        count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
        days_first = _space_events(market_first & (count_first >= 4), 33)
        eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
        count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
        days_second = _space_events(market_second & (count_second >= 4), 19)
        event_type = _select_event_type(days_first, days_second, 20, 12)[dates]
        first_entry = eligible_first & (event_type == 1)
        second_entry = eligible_second & (event_type == 2)
        entry = first_entry | second_entry
        priority = np.where(first_entry, rank_first, rank_second)
        rows = np.arange(panel.row_count)
        origin = np.maximum.accumulate(np.where(entry, rows, -1))
        index = np.maximum(origin, 0)
        same_stock = (origin >= 0) & (ids[index] == ids)
        first_origin = first_entry[index]
        max_age = np.where(first_origin, 20, 12)
        exit_event = same_stock & (rows - origin >= max_age)
        exit_event |= (same_stock & ~first_origin) & ((upper > 0.045) | (r < -0.08) | sealed)
        reference = np.minimum(index + 1, rows)
        visible = same_stock & (rows - origin >= 2)
        relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
        profit_limit = np.where(first_origin, np.inf, 0.08)
        loss_limit = np.where(first_origin, np.inf, 0.14)
        exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
        return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        sell = panel.column("exit_event")
        return SignalBatch(
            buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
        )
