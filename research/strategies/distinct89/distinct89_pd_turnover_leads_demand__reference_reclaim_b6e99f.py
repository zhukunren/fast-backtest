"""换手领先个股涨幅的结构出现并放大后穿越事件最高价。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_pd_turnover_leads_demand__reference_reclaim",
    "hypothesis": "先观察换手领先个股涨幅的结构出现并放大，随后等待同一股票穿越事件最高价。信号使用当日及已发生数据。",
    "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
    "required_fields": [
        "adj_factor",
        "amount",
        "close",
        "float_share",
        "high",
        "low",
        "net_mf_amount",
        "open",
        "pre_close",
        "stock_code",
        "stock_name",
        "trade_date",
        "volume",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "net_mf_amount", "pre_close", "stock_name"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "换手领先个股涨幅的结构出现并放大后穿越事件最高价",
    "hypothesis": "先观察换手领先个股涨幅的结构出现并放大，随后等待同一股票穿越事件最高价。信号使用当日及已发生数据。",
}
STRATEGY_SEMANTICS = {"market": "A_share", "timeframe": "daily", "strategy_type": "rule"}


def prefix_mask(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names(values):
    return (
        pd.Series(values, dtype="string").str.match(r"^(?!.*(?:ST|退))\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def cohort_entries(mask, dates, plays, minimums, spacing):
    """Choose the first causal regime and enforce its signal refractory period."""
    selected = np.full(plays.shape[1], -1, dtype=np.int8)
    counts = np.bincount(dates[mask], minlength=plays.shape[1])
    release = 0
    for day in np.flatnonzero(plays.any(axis=0)):
        if day >= release:
            for case in range(len(plays)):
                if plays[case, day] and counts[day] >= minimums[case]:
                    selected[day] = case
                    release = day + spacing[case]
                    break
    return selected[dates]


def form_exit(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | (can_exit & barrier)


def stock_episode_guard(entry, phase, ids, horizons):
    """Use the first raw signal in a stock's holding window as its exit reference."""
    guarded = np.zeros(len(ids), dtype=bool)
    prior = -1
    release = 0
    for row in np.flatnonzero(entry):
        if ids[row] != prior:
            prior = ids[row]
            release = row
        if row >= release:
            guarded[row] = True
            release = row + horizons[phase[row]] + 1
    return guarded


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        stock_ids = panel.stock_id_by_row
        dates = panel.date_id_by_row
        n_dates = int(dates.max()) + 1 if len(dates) else 0

        def lag(values, count):
            return stock_shift(values, stock_ids, count)

        def roll(values, count, mode="mean"):
            return stock_rolling(values, stock_ids, count, mode=mode)

        def mean_day(values, mask):
            return date_mean(values, mask, dates, n_dates)

        def date_roll(values, count):
            return pd.Series(values).rolling(count).mean().to_numpy()

        def date_lag(values, count):
            return pd.Series(values).shift(count).to_numpy()

        def at(values):
            return values[dates]

        cl = panel.column("close")
        prev = panel.column("pre_close")
        daily = div(cl, prev) - 1
        op = panel.column("open")
        body = div(cl, op) - 1
        gap = div(op, prev) - 1
        intraday_push = roll(np.maximum(body, 0), 6) - roll(np.maximum(gap, 0), 6)
        float_shares = panel.column("float_share")
        vol = panel.column("volume")
        turn = div(vol, float_shares * 10000)
        relative_turn = div(turn, lag(roll(turn, 18), 1))
        turn_surprise = np.clip(relative_turn - 1, -0.85, 2.3)
        preceding_turn = lag(turn_surprise, 1)
        turn_leads_return = lag(
            div(
                roll(preceding_turn * daily, 18) - roll(preceding_turn, 18) * roll(daily, 18),
                roll(preceding_turn, 18, "std") * roll(daily, 18, "std"),
            ),
            1,
        )
        factor = panel.column("adj_factor")
        adj = cl * factor
        hi = panel.column("high")
        lo = panel.column("low")
        location = div(cl - lo, hi - lo)
        ret6 = div(adj, lag(adj, 6)) - 1
        assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
        value = panel.column("amount")
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        ratio = div(vol, lag(roll(vol, 20), 1))
        ret20 = div(adj, lag(adj, 20)) - 1
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        board_spread = star_ret - cyb_ret
        m_return = mean_day(daily, assessed)
        m5 = date_roll(m_return, 5)
        m_body = mean_day(body, assessed)
        m_sq = mean_day(daily * daily, assessed)
        m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
        cash_flow = panel.column("net_mf_amount")
        known_flow_ratio = lag(div(cash_flow * 10, value), 1)
        gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
        m_gap = mean_day(gap, assessed)
        adj_high = hi * factor
        # Use an already observed event for the same stock.
        event = (
            (turn_leads_return > 0.24) & (lag(turn_leads_return, 5) < 0.19) & (daily > 0.006) & (intraday_push > 0.007)
        )
        origin = last_stock_event(event, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, (adj_high)[ix], np.nan)
        score = (5 * div(adj - anchor_high, anchor_high) + 0.6 * location - 1.3 * ret6) + (0.0)
        eligible = (
            (liquid & (ratio < 4) & (ret20 > -0.37) & (ret20 < 0.41) & (daily < 0.135))
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(score)
            & (origin >= 0)
        )
        eligible &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            eligible &= np.asarray(panel.universe_eligible, dtype=bool)
        plays = np.stack(
            (
                (
                    ((m5 < -0.008) & (m_body > 0.004))
                    | ((np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018))
                ),
                ((np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021)),
            )
        )
        horizons = np.array((39, 16))
        phase = cohort_entries(eligible, dates, plays, np.array((7, 7)), np.array((13, 5)))
        entry = eligible & (phase >= 0)
        entry = stock_episode_guard(entry, phase, stock_ids, horizons)
        close = form_exit(entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0)), np.array((9.0, 9.0)))
        return FeatureBatch(
            columns={"event_entry": entry, "event_exit": close, "event_priority": np.where(entry, score, 0.0)}
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("event_entry").copy()
        close = panel.column("event_exit") & ~entry
        return SignalBatch(buy_raw=entry, sell_raw=close, columns={"priority": panel.column("event_priority").copy()})
