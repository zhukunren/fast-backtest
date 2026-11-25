"""隔夜跳空放大日波幅后事件低位失而复得。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_pd_open_disruption__low_reclaim",
    "hypothesis": "先观察隔夜跳空放大日波幅，随后等待同一股票事件低位失而复得。信号使用当日及已发生数据。",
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
        "up_limit",
        "volume",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name", "total_share", "up_limit"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "隔夜跳空放大日波幅后事件低位失而复得",
    "hypothesis": "先观察隔夜跳空放大日波幅，随后等待同一股票事件低位失而复得。信号使用当日及已发生数据。",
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
        hi = panel.column("high")
        lo = panel.column("low")
        day_range = div(hi - lo, prev)
        op = panel.column("open")
        gap = div(op, prev) - 1
        factor = panel.column("adj_factor")
        adj = cl * factor
        adj_low = lo * factor
        body = div(cl, op) - 1
        location = div(cl - lo, hi - lo)
        low_wick = div(np.minimum(op, cl) - lo, prev)
        ret6 = div(adj, lag(adj, 6)) - 1
        vol = panel.column("volume")
        assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
        value = panel.column("amount")
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        ratio = div(vol, lag(roll(vol, 20), 1))
        ret20 = div(adj, lag(adj, 20)) - 1
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        ceiling = panel.column("up_limit")
        closed_up = (cl >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        touched_up = (hi >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
        m_return = mean_day(daily, assessed)
        m5 = date_roll(m_return, 5)
        m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
        # Use an already observed event for the same stock.
        event = (np.abs(gap) > 0.041) & (day_range > 0.074) & (np.abs(daily) > 0.048)
        origin = last_stock_event(event, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, (adj_low)[ix], np.nan)
        score = (9 * low_wick + 0.5 * location + 2 * body - 3 * ret6) + (-1.25 * micro_size - 12 * turn)
        eligible = (
            (liquid & (ratio < 4) & (ret20 > -0.37) & (ret20 < 0.41) & (daily < 0.135))
            & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.60) & (body > 0.002))
            & np.isfinite(score)
            & (origin >= 0)
        )
        eligible &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            eligible &= np.asarray(panel.universe_eligible, dtype=bool)
        plays = np.stack(
            (
                ((m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026)),
                ((m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024)),
            )
        )
        horizons = np.array((22, 8))
        phase = cohort_entries(eligible, dates, plays, np.array((9, 9)), np.array((23, 9)))
        entry = eligible & (phase >= 0)
        close = form_exit(entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.035)), np.array((9.0, 0.09)))
        return FeatureBatch(
            columns={"event_entry": entry, "event_exit": close, "event_priority": np.where(entry, score, 0.0)}
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("event_entry").copy()
        close = panel.column("event_exit") & ~entry
        return SignalBatch(buy_raw=entry, sell_raw=close, columns={"priority": panel.column("event_priority").copy()})
