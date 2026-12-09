"""较弱成交层的上涨扩散至个股后主动换手重新扩张。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_pd_small_name_diffusion__turnover",
    "hypothesis": "先观察较弱成交层的上涨扩散至个股，随后等待同一股票主动换手重新扩张。信号使用当日及已发生数据。",
    "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
    "required_fields": [
        "adj_factor",
        "amount",
        "close",
        "float_share",
        "high",
        "low",
        "open",
        "pre_close",
        "stock_code",
        "stock_name",
        "total_share",
        "trade_date",
        "volume",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name", "total_share"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "较弱成交层的上涨扩散至个股后主动换手重新扩张",
    "hypothesis": "先观察较弱成交层的上涨扩散至个股，随后等待同一股票主动换手重新扩张。信号使用当日及已发生数据。",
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
        vol = panel.column("volume")
        assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
        advancing_share = mean_day((daily > 0.012).astype(float), assessed)
        value = panel.column("amount")
        dollar_mean = roll(value, 20)
        wide_vs_narrow = mean_day(daily, assessed & (dollar_mean > 65000)) - mean_day(
            daily, assessed & (dollar_mean < 35000)
        )
        hierarchy_move = at(wide_vs_narrow) - at(date_lag(wide_vs_narrow, 2))
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        factor = panel.column("adj_factor")
        adj = cl * factor
        ret6 = div(adj, lag(adj, 6)) - 1
        op = panel.column("open")
        body = div(cl, op) - 1
        hi = panel.column("high")
        lo = panel.column("low")
        location = div(cl - lo, hi - lo)
        ratio = div(vol, lag(roll(vol, 20), 1))
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        relative_turn = div(turn, lag(roll(turn, 18), 1))
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        board_spread = star_ret - cyb_ret
        m_return = mean_day(daily, assessed)
        m5 = date_roll(m_return, 5)
        m_body = mean_day(body, assessed)
        m_sq = mean_day(daily * daily, assessed)
        m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
        dollar_ratio = div(value, lag(roll(value, 20), 1))
        liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
        # Use an already observed event for the same stock.
        event = (
            (hierarchy_move < -0.009)
            & (dollar_mean < 60000)
            & (at(advancing_share) > 0.31)
            & (residual > 0.016)
            & (ret6 < 0.075)
        )
        origin = last_stock_event(event, stock_ids)
        age = np.arange(panel.row_count) - origin

        score = (np.minimum(relative_turn, 4) * 0.28 + 5 * body - 2.5 * ret6 + 0.4 * location) + (
            -2.0 * micro_size - 6 * ret6 - 4 * turn
        )
        eligible = (
            (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(score)
            & (origin >= 0)
        )
        eligible &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            eligible &= np.asarray(panel.universe_eligible, dtype=bool)
        plays = np.stack(
            (
                (
                    ((m5 < -0.008) & (m_body > 0.004))
                    | ((np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018))
                ),
                ((liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021)),
            )
        )
        horizons = np.array((30, 11))
        phase = cohort_entries(eligible, dates, plays, np.array((4, 9)), np.array((15, 3)))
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
