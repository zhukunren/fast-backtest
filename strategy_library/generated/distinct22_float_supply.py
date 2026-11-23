"""流通股本扩张后的承接。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct22_float_supply",
    "hypothesis": "独立观察流通股本阶跃变化，并排除同日复权因子变动，以价格与成交判断新增供给的消化程度。",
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
        "net_mf_amount",
        "pre_close",
        "stock_name",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "net_mf_amount", "pre_close", "stock_name"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "流通股本扩张后的承接",
    "hypothesis": "独立观察流通股本阶跃变化，并排除同日复权因子变动，以价格与成交判断新增供给的消化程度。",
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
        ex_move = safe_divide(factor, stock_shift(factor, ids, 1)) - 1
        float_shares = panel.column("float_share")
        float_jump = safe_divide(float_shares, stock_shift(float_shares, ids, 1)) - 1
        float_event = _indicator((float_jump > 0.045) & (float_jump < 4) & (np.abs(ex_move) < 0.001), float_jump)
        m_unlock = _date_average(dates, sample, float_event)
        m_return = _date_average(dates, sample, r)
        unlock10 = stock_rolling(float_event, ids, 10, mode="max")
        unlock_spread = _date_average(dates, sample, np.where(unlock10 > 0, r, np.nan)) - m_return
        recent_float = stock_rolling(float_event, ids, 5, mode="max")
        price = close * factor
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
        flow_cash = panel.column("net_mf_amount")
        flow = safe_divide(10 * flow_cash, amount)
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        unlock20 = stock_rolling(float_event, ids, 20, mode="max")
        open_price = panel.column("open")
        body = safe_divide(close, open_price) - 1
        turn = safe_divide(volume, float_shares * 10000)
        turn_base = safe_divide(turn, stock_shift(stock_rolling(turn, ids, 20), ids, 1))
        market_first = (m_unlock > 0) & (unlock_spread < -0.01)
        setup_first = (recent_float > 0) & (ret5 < 0.015) & (r > -0.12)
        rank_first = -ret5 - 0.5 * ret20
        market_second = (m_unlock > 0) & (unlock_spread > 0.01)
        setup_second = (unlock20 > 0) & (loc > 0.55) & (flow > 0)
        rank_second = flow + 0.45 * body - 0.35 * ret5
        eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
        count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
        days_first = _space_events(market_first & (count_first >= 2), 23)
        eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
        count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
        days_second = _space_events(market_second & (count_second >= 2), 11)
        event_type = _select_event_type(days_first, days_second, 14, 10)[dates]
        first_entry = eligible_first & (event_type == 1)
        second_entry = eligible_second & (event_type == 2)
        entry = first_entry | second_entry
        priority = np.where(first_entry, rank_first, rank_second)
        rows = np.arange(panel.row_count)
        origin = np.maximum.accumulate(np.where(entry, rows, -1))
        index = np.maximum(origin, 0)
        same_stock = (origin >= 0) & (ids[index] == ids)
        first_origin = first_entry[index]
        max_age = np.where(first_origin, 14, 10)
        exit_event = same_stock & (rows - origin >= max_age)
        exit_event |= (same_stock & ~first_origin) & ((turn_base > 1.7) & (r > 0.025))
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
