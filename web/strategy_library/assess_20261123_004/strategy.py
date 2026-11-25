"""隔夜跳空波动扩张。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct100_raw_gap_risk",
    "hypothesis": "直接比较过去十五日日间开盘缺口的波动程度，选择隔夜风险的缓和或扩张阶段。",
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
    "title": "隔夜跳空波动扩张",
    "hypothesis": "直接比较过去十五日日间开盘缺口的波动程度，选择隔夜风险的缓和或扩张阶段。",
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
        factor = panel.column("adj_factor")
        price = close * factor
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        m_ret5 = _date_average(dates, sample, ret5)
        m_return = _date_average(dates, sample, r)
        mbar = m_return[dates]
        beta_two = safe_divide(
            stock_rolling(r * mbar, ids, 11) - stock_rolling(r, ids, 11) * stock_rolling(mbar, ids, 11),
            stock_rolling(mbar * mbar, ids, 11) - stock_rolling(mbar, ids, 11) ** 2,
        )
        mavg20 = stock_rolling(mbar, ids, 20)
        beta20 = safe_divide(
            stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
            stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
        )
        part_beta = np.clip(beta20, -2.0, 4.0)
        market_beta_shift = _date_average(dates, sample, _indicator(beta_two < part_beta * 0.75, part_beta))
        open_price = panel.column("open")
        gap = safe_divide(open_price, prev) - 1
        overnight_vol = stock_rolling(gap, ids, 15, mode="std")
        market_gap_risk = _date_average(dates, sample, overnight_vol)
        beta_idio = r - beta20 * mbar
        market_stock_residual = _date_average(
            dates, sample, _indicator((beta_idio > 0) & (part_beta < 0.85), beta_idio)
        )
        idio3 = stock_rolling(beta_idio, ids, 3)
        cheap_hedged = idio3 < -0.002
        idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
        float_shares = panel.column("float_share")
        turn = safe_divide(volume, float_shares * 10000)
        vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
        idio5 = stock_rolling(beta_idio, ids, 5)
        turn5 = stock_rolling(turn, ids, 5)
        body = safe_divide(close, open_price) - 1
        m_body = _date_average(dates, sample, body)
        flow_cash = panel.column("net_mf_amount")
        flow = safe_divide(10 * flow_cash, amount)
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        idio10 = stock_rolling(beta_idio, ids, 10)
        resid_recent = idio5 - idio10
        ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
        market_1 = (
            (market_gap_risk > _prior_mean(market_gap_risk, 16) * 1.12)
            & (m_ret5 < -0.013)
            & (market_stock_residual > 0.095)
            & (market_beta_shift < 0.58)
        )
        condition_1 = (
            (stock_rolling(gap, ids, 5) > -0.012)
            & (r < 0.075)
            & (turn < 0.075)
            & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
        )
        score_1 = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (stock_rolling(gap, ids, 5) - 0.6 * ret5 - turn5)
        market_2 = (market_gap_risk > _prior_mean(market_gap_risk, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
        condition_2 = (
            (gap < 0.035)
            & (body > 0.013)
            & (loc > 0.61)
            & (ret20 < 0.52)
            & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
        )
        score_2 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (body - 0.7 * gap - 0.3 * ret5)
        market_3 = (market_gap_risk > _prior_mean(market_gap_risk, 16) * 1.12) & (m_return > 0.016)
        condition_3 = (
            (gap < 0.035)
            & (body > 0.013)
            & (loc > 0.61)
            & (ret20 < 0.52)
            & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
        )
        score_3 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (body - 0.7 * gap - 0.3 * ret5)
        qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
        candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
        events_1 = _space_events(market_1 & (candidates_1 >= 8), 15)
        qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
        candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
        events_2 = _space_events(market_2 & (candidates_2 >= 8), 8)
        qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
        candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
        events_3 = _space_events(market_3 & (candidates_3 >= 8), 12)
        active = _choose_event(np.stack((events_1, events_2, events_3)), (10, 7, 8))[dates]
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
        age_limit = np.asarray((0, 10, 7, 8))[kind_at_entry]
        sell = has_entry & (rows - last_entry >= age_limit)
        return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        return SignalBatch(
            buy_raw=entry.copy(),
            sell_raw=panel.column("exit_event") & ~entry,
            columns={"priority": panel.column("rank_value").copy()},
        )
