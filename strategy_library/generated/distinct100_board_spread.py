"""科创板与创业板相对强弱轮动。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct100_board_spread",
    "hypothesis": "以两板块各自等权截面的涨跌差识别相对强弱切换，板块身份来自当日股票代码。",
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
        "pre_close",
        "stock_name",
    ],
    "price_columns": ["adj_factor", "amount", "pre_close", "stock_name"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "科创板与创业板相对强弱轮动",
    "hypothesis": "以两板块各自等权截面的涨跌差识别相对强弱切换，板块身份来自当日股票代码。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}


def _date_average(dates, sample, values):
    keep = sample & np.isfinite(values)
    size = int(dates.max()) + 1 if dates.size else 0
    total = np.bincount(dates[keep], weights=values[keep], minlength=size)
    count = np.bincount(dates[keep], minlength=size)
    return safe_divide(total, count)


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
        star = (
            pd.Series(panel.column("stock_code"), dtype="string").str.startswith("688", na=False).to_numpy(dtype=bool)
        )
        growth_r = _date_average(dates, sample, np.where(~star, r, np.nan))
        star_r = _date_average(dates, sample, np.where(star, r, np.nan))
        board_daily = star_r - growth_r
        factor = panel.column("adj_factor")
        price = close * factor
        ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
        growth_strength = _date_average(dates, sample, np.where(~star, ret5, np.nan))
        star_strength = _date_average(dates, sample, np.where(star, ret5, np.nan))
        board_diff = star_strength - growth_strength
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        open_price = panel.column("open")
        body = safe_divide(close, open_price) - 1
        relative_board = r - np.where(star, star_r[dates], growth_r[dates])
        m_ret5 = _date_average(dates, sample, ret5)
        ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
        ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
        vol20 = stock_rolling(r, ids, 20, mode="std")
        market_1 = (np.abs(board_daily) > 0.006) & (board_daily * board_diff < 0)
        condition_1 = (star == (board_daily[dates] > 0)) & (ret5 < 0.18) & (loc > 0.62)
        score_1 = relative_board - 0.35 * ret5 + 0.3 * body
        market_2 = (np.abs(board_daily) > 0.016) & (m_ret5 < 0.015)
        condition_2 = (star == (board_diff[dates] > 0)) & (ret20 > 0) & (r < 0.1)
        score_2 = safe_divide(ret20, vol20 + 0.015) - 5 * ret3
        market_3 = (board_daily * board_diff > 0) & (np.abs(board_daily) > 0.013)
        condition_3 = (star == (board_daily[dates] > 0)) & (ret5 < 0.18) & (loc > 0.62)
        score_3 = relative_board - 0.35 * ret5 + 0.3 * body
        qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
        candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
        events_1 = _space_events(market_1 & (candidates_1 >= 7), 39)
        qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
        candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
        events_2 = _space_events(market_2 & (candidates_2 >= 7), 39)
        qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
        candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
        events_3 = _space_events(market_3 & (candidates_3 >= 7), 4)
        active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 26, 3))[dates]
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
        age_limit = np.asarray((0, 26, 26, 3))[kind_at_entry]
        sell = has_entry & (rows - last_entry >= age_limit)
        sell |= (
            has_entry
            & np.asarray((False, False, False, True))[kind_at_entry]
            & ((relative_board < -0.035) | (ret3 > 0.085))
        )
        # Guard the reference by an already observed stock session and row order.
        observed_open = np.minimum(location + 1, rows)
        valid_reference = has_entry & (rows - last_entry >= 2)
        progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
        profit = np.asarray((np.inf, np.inf, 0.11, np.inf))[kind_at_entry]
        loss = np.asarray((np.inf, np.inf, 0.15, np.inf))[kind_at_entry]
        sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
        return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        return SignalBatch(
            buy_raw=entry.copy(),
            sell_raw=panel.column("exit_event") & ~entry,
            columns={"priority": panel.column("rank_value").copy()},
        )
