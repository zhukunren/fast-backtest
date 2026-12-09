"""大成交票和低成交票的相对收益。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct100_liquid_leader_rotation",
    "hypothesis": "以过去二十日成交额而不是市值构造流动性两组，观察价格传导方向。",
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
    "title": "大成交票和低成交票的相对收益",
    "hypothesis": "以过去二十日成交额而不是市值构造流动性两组，观察价格传导方向。",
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


def _choose_event(regimes, windows):
    """On the current session, choose the first eligible event once the prior observation window ends."""
    event = np.zeros(regimes.shape[1], dtype=np.int8)
    next_available = 0
    for session in np.flatnonzero(np.any(regimes, axis=0)):
        if session < next_available:
            continue
        regime = np.flatnonzero(regimes[:, session])[0]
        event[session] = regime + 1
        next_available = session + windows[regime] + 1
    return event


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
        small_amt = amt20 < 33000
        lag_move = _date_average(dates, sample, np.where(small_amt, r, np.nan))
        big_amt = amt20 > 160000
        lead_move = _date_average(dates, sample, np.where(big_amt, r, np.nan))
        major_price_spread = lead_move - lag_move
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        factor = panel.column("adj_factor")
        price = close * factor
        ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
        float_shares = panel.column("float_share")
        turn = safe_divide(volume, float_shares * 10000)
        turn_base = safe_divide(turn, stock_shift(stock_rolling(turn, ids, 20), ids, 1))
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        m_ret5 = _date_average(dates, sample, ret5)
        vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
        lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
        turn5 = stock_rolling(turn, ids, 5)
        m_cash_ratio = safe_divide(
            _date_average(dates, sample, amount), _prior_mean(_date_average(dates, sample, amount), 15)
        )
        m_return = _date_average(dates, sample, r)
        turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
        market_1 = (major_price_spread > _prior_mean(major_price_spread, 12) * 1.35) & (m_body > 0.006)
        condition_1 = (turn_base < 1.55) & (loc > 0.47) & (r < 0.08) & (ret3 < 0.07)
        score_1 = -0.035 * turn_base - 0.7 * ret5 - 0.4 * turn
        market_2 = (major_price_spread < -0.009) & (m_ret5 < 0.02)
        condition_2 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
        score_2 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
        market_3 = (
            (major_price_spread > _prior_mean(major_price_spread, 16) * 1.12)
            & (m_return > 0.016)
            & (m_cash_ratio > 0.98)
        )
        condition_3 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
        score_3 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
        qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
        candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
        events_1 = _space_events(market_1 & (candidates_1 >= 9), 46)
        qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
        candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
        events_2 = _space_events(market_2 & (candidates_2 >= 9), 33)
        qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
        candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
        events_3 = _space_events(market_3 & (candidates_3 >= 9), 32)
        active = _choose_event(np.stack((events_1, events_2, events_3)), (31, 22, 31))[dates]
        entry_type = np.zeros(panel.row_count, dtype=np.int8)
        priority = np.zeros(panel.row_count)
        selected_1 = qualified_1 & (active == 1)
        entry_type[selected_1] = 1
        priority[selected_1] = score_1[selected_1]
        selected_2 = qualified_2 & (active == 2)
        entry_type[selected_2] = 2
        priority[selected_2] = score_2[selected_2]
        selected_3 = qualified_3 & (active == 3)
        entry_type[selected_3] = 3
        priority[selected_3] = score_3[selected_3]
        entry = entry_type > 0
        rows = np.arange(panel.row_count)
        last_entry = np.maximum.accumulate(np.where(entry, rows, -1))
        location = np.maximum(last_entry, 0)
        has_entry = (last_entry >= 0) & (ids[location] == ids)
        kind_at_entry = entry_type[location]
        age_limit = np.asarray((0, 31, 22, 31))[kind_at_entry]
        sell = has_entry & (rows - last_entry >= age_limit)
        sell |= has_entry & np.asarray((False, False, True, True))[kind_at_entry] & ((turn_z > 1.5) & (r > 0.03))
        # Guard the reference by an already observed stock session and row order.
        observed_open = np.minimum(location + 1, rows)
        valid_reference = has_entry & (rows - last_entry >= 2)
        progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
        profit = np.asarray((np.inf, 0.16, 0.105, np.inf))[kind_at_entry]
        loss = np.asarray((np.inf, 0.17, 0.17, np.inf))[kind_at_entry]
        sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
        return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        return SignalBatch(
            buy_raw=entry.copy(),
            sell_raw=panel.column("exit_event") & ~entry,
            columns={"priority": panel.column("rank_value").copy()},
        )
