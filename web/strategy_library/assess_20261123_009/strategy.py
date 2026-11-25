"""高成交额下跌累积。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct100_dollar_volume_reversal",
    "hypothesis": "用成交金额增长与收跌的连续组合估计价格冲击，在卖量减弱时寻找修复。",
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
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "高成交额下跌累积",
    "hypothesis": "用成交金额增长与收跌的连续组合估计价格冲击，在卖量减弱时寻找修复。",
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
        open_price = panel.column("open")
        body = safe_divide(close, open_price) - 1
        m_body = _date_average(dates, sample, body)
        m_cash_ratio = safe_divide(
            _date_average(dates, sample, amount), _prior_mean(_date_average(dates, sample, amount), 15)
        )
        factor = panel.column("adj_factor")
        price = close * factor
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        m_ret5 = _date_average(dates, sample, ret5)
        amt_ratio = safe_divide(amount, stock_shift(stock_rolling(amount, ids, 20), ids, 1))
        dollar_reversal = stock_rolling(_indicator((r < 0) & (amt_ratio > 1.1), amt_ratio), ids, 3)
        sales_pressure = _date_average(dates, sample, np.minimum(dollar_reversal, 1))
        flow_cash = panel.column("net_mf_amount")
        flow = safe_divide(10 * flow_cash, amount)
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        m_return = _date_average(dates, sample, r)
        mbar = m_return[dates]
        mavg20 = stock_rolling(mbar, ids, 20)
        beta20 = safe_divide(
            stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
            stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
        )
        part_beta = np.clip(beta20, -2.0, 4.0)
        beta_idio = r - beta20 * mbar
        idio10 = stock_rolling(beta_idio, ids, 10)
        idio5 = stock_rolling(beta_idio, ids, 5)
        resid_recent = idio5 - idio10
        float_shares = panel.column("float_share")
        turn = safe_divide(volume, float_shares * 10000)
        turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
        turn5 = stock_rolling(turn, ids, 5)
        vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
        lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
        market_first = (
            (sales_pressure > _prior_mean(sales_pressure, 16) * 1.12)
            & (m_body > 0.01)
            & (m_ret5 < 0.035)
            & (m_cash_ratio > 0.98)
        )
        setup_first = (
            (turn_z > 0.2)
            & (loc > 0.58)
            & (r > -0.055)
            & (ret5 < 0.13)
            & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
        )
        rank_first = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (turn_z / 28 + 0.4 * body - 0.6 * ret5)
        market_second = (sales_pressure > _prior_mean(sales_pressure, 16) * 1.12) & (m_return > 0.016)
        setup_second = (
            (turn < 0.065)
            & (ret5 < 0.09)
            & (vol_ratio < 1.4)
            & (r < 0.085)
            & ((part_beta < 0.94) & (loc > 0.51) & (ret5 < 0.115) & (turn5 < 0.07))
        )
        rank_second = (
            -0.015 * part_beta - 0.65 * ret5 + 0.55 * body - 0.7 * turn5 + (-turn5 - 0.85 * ret5 - 0.4 * lossvol)
        )
        eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
        count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
        days_first = _space_events(market_first & (count_first >= 8), 11)
        eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
        count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
        days_second = _space_events(market_second & (count_second >= 8), 10)
        event_type = _select_event_type(days_first, days_second, 10, 9)[dates]
        first_entry = eligible_first & (event_type == 1)
        second_entry = eligible_second & (event_type == 2)
        entry = first_entry | second_entry
        priority = np.where(first_entry, rank_first, rank_second)
        rows = np.arange(panel.row_count)
        origin = np.maximum.accumulate(np.where(entry, rows, -1))
        index = np.maximum(origin, 0)
        same_stock = (origin >= 0) & (ids[index] == ids)
        first_origin = first_entry[index]
        max_age = np.where(first_origin, 10, 9)
        exit_event = same_stock & (rows - origin >= max_age)
        exit_event |= (same_stock & first_origin) & ((turn_z > 1.5) & (r > 0.03))
        return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        sell = panel.column("exit_event")
        return SignalBatch(
            buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
        )
