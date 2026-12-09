"""剥离市场贝塔后的异常折价。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct100_negative_beta_residual",
    "hypothesis": "观察风险敞口可解释部分之外的负残差聚集，选已显示底部承接但相对价格仍低的股票。",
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
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "剥离市场贝塔后的异常折价",
    "hypothesis": "观察风险敞口可解释部分之外的负残差聚集，选已显示底部承接但相对价格仍低的股票。",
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
        m_return = _date_average(dates, sample, r)
        mbar = m_return[dates]
        mavg20 = stock_rolling(mbar, ids, 20)
        beta20 = safe_divide(
            stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
            stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
        )
        beta_idio = r - beta20 * mbar
        hedged_underflow = _date_average(dates, sample, _indicator((beta_idio < -0.018) & (r < 0), beta_idio))
        open_price = panel.column("open")
        body = safe_divide(close, open_price) - 1
        m_body = _date_average(dates, sample, body)
        factor = panel.column("adj_factor")
        price = close * factor
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        m_ret5 = _date_average(dates, sample, ret5)
        ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
        vol20 = stock_rolling(r, ids, 20, mode="std")
        vol5 = stock_rolling(r, ids, 5, mode="std")
        vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
        float_shares = panel.column("float_share")
        turn = safe_divide(volume, float_shares * 10000)
        turn5 = stock_rolling(turn, ids, 5)
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        market_first = (
            (hedged_underflow > _prior_mean(hedged_underflow, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
        )
        setup_first = (vol5 < vol20 * 1.2) & (ret3 < 0.075) & (vol_ratio < 1.5)
        rank_first = -vol5 - 0.85 * ret5 - turn5
        market_second = (hedged_underflow > _prior_mean(hedged_underflow, 16) * 1.12) & (m_return > 0.016)
        setup_second = (beta_idio < 0) & (ret5 < 0.07) & (loc > 0.46)
        rank_second = -beta_idio - 0.6 * ret5 - turn5
        eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
        count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
        days_first = _space_events(market_first & (count_first >= 9), 39)
        eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
        count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
        days_second = _space_events(market_second & (count_second >= 9), 11)
        event_type = _select_event_type(days_first, days_second, 26, 10)[dates]
        first_entry = eligible_first & (event_type == 1)
        second_entry = eligible_second & (event_type == 2)
        entry = first_entry | second_entry
        priority = np.where(first_entry, rank_first, rank_second)
        rows = np.arange(panel.row_count)
        origin = np.maximum.accumulate(np.where(entry, rows, -1))
        index = np.maximum(origin, 0)
        same_stock = (origin >= 0) & (ids[index] == ids)
        first_origin = first_entry[index]
        max_age = np.where(first_origin, 26, 10)
        exit_event = same_stock & (rows - origin >= max_age)
        return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        sell = panel.column("exit_event")
        return SignalBatch(
            buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
        )
