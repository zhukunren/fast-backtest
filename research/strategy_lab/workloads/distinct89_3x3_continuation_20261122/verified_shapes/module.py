"""Strategy Lab native catalog for continued 3x3 account research."""

from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "distinct89_3x3_verified_shapes",
    "description": "Causal stock events with independent 3x3 slot accounts and maturity exits.",
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "extra_price_columns"],
    "choices": {
        "setup": [
            "2fc17d32cdd07c",
            "8a2f1d116bd36e",
            "8ff775e701016a",
            "4208538fbf4916",
            "4d43a8ca5e30e8",
            "0cff5f9b3c7865",
            "da50c1a4f20b23",
            "3f0861e9b2dda2",
            "b96add4e6a6b82",
            "fd36eeed70a92e",
            "3a2001652db270",
            "d4c3fcece2fdf9",
            "faf62076e9db23",
            "10c67e5ef7d543",
            "f689669039aa88",
            "7d99af4d650a9b",
            "547fd55d0b8c4d",
            "1042e1b24d7231",
            "7ece24f6db934f",
            "c0c41f9c3a33e5",
            "02cd3cab160471",
            "6d27a1e4382020",
            "1b3e6ee71ad291",
            "46467c15a0a4a7",
            "b9234cb7465ed3",
            "b5dfc4671fefe1",
            "a78e8a3d0057aa",
            "2758c9ccd6921a",
            "bd3547ff723963",
        ]
    },
    "parameter_grid": {},
}


DEFAULT_SELECTION = {"setup": "2fc17d32cdd07c"}


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_1b5169ea99",
    "hypothesis": "放量长阴后缩量后盘中承接与异常买量推升后滞后资金与收盘方向一致与涨停盘中打开后早盘缺口发生反转与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
        "total_share",
        "trade_date",
        "up_limit",
        "volume",
    ],
    "price_columns": [
        "adj_factor",
        "amount",
        "float_share",
        "net_mf_amount",
        "pre_close",
        "stock_name",
        "total_share",
        "up_limit",
    ],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}


def prefix_mask_d16ff3e159da(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names_d16ff3e159da(values):
    return (
        pd.Series(values, dtype="string").str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event_d16ff3e159da(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean_d16ff3e159da(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def pick_many_d16ff3e159da(masks, dates, plays, minimums, spacing, roles, pressure, unusual):
    """Prioritize the observed pricing regime and choose an admissible stock event."""
    n_days = plays.shape[1]
    counts = np.stack([np.bincount(dates[m], minlength=n_days) for m in masks])
    triggered = plays & (counts >= minimums[:, None])
    selected = np.full(n_days, -1, dtype=np.int8)
    release = 0
    for day in np.flatnonzero(triggered.any(axis=0)):
        if day < release:
            continue
        preferred = 2 if unusual[day] else 0 if pressure[day] else 1
        active = np.flatnonzero(triggered[:, day])
        matching = active[roles[active] == preferred]
        k = matching[0] if matching.size else active[0]
        selected[day] = k
        release = day + spacing[k]
    return selected


def form_exit_d16ff3e159da(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event_d16ff3e159da(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | can_exit & barrier


def stock_episode_guard_d16ff3e159da(entry, phase, ids, horizons):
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


def prefix_mask_9416143545b9(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names_9416143545b9(values):
    return (
        pd.Series(values, dtype="string").str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event_9416143545b9(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean_9416143545b9(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def pick_many_9416143545b9(masks, dates, plays, minimums, spacing, roles, pressure, unusual):
    """Prioritize the observed pricing regime and choose an admissible stock event."""
    n_days = plays.shape[1]
    counts = np.stack([np.bincount(dates[m], minlength=n_days) for m in masks])
    triggered = plays & (counts >= minimums[:, None])
    selected = np.full(n_days, -1, dtype=np.int8)
    release = 0
    for day in np.flatnonzero(triggered.any(axis=0)):
        if day < release:
            continue
        preferred = 2 if unusual[day] else 0 if pressure[day] else 1
        active = np.flatnonzero(triggered[:, day])
        matching = active[roles[active] == preferred]
        k = matching[0] if matching.size else active[0]
        selected[day] = k
        release = day + spacing[k]
    return selected


def form_exit_9416143545b9(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event_9416143545b9(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | can_exit & barrier


def stock_episode_guard_9416143545b9(entry, phase, ids, horizons):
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


def market_exit_9416143545b9(entry, stock, dates, op, cl, market, floor):
    """Allow risk-sensitive exits after the first possible T+1 sale session."""
    origin = last_stock_event_9416143545b9(entry, stock)
    loc = np.arange(len(stock), dtype=np.int64)
    reference = np.minimum(np.maximum(origin, 0) + 1, loc)
    move = div(cl, op[reference]) - 1
    return (origin >= 0) & (loc - origin >= 2) & market[dates] & (move >= floor)


def prefix_mask_6c2dd83fd11b(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names_6c2dd83fd11b(values):
    return (
        pd.Series(values, dtype="string").str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event_6c2dd83fd11b(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean_6c2dd83fd11b(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def pick_phases_6c2dd83fd11b(masks, dates, plays, minimums, spacing, first_has_priority):
    """Process admissible branch signals in calendar order."""
    n_days = plays.shape[1]
    counts = np.stack([np.bincount(dates[m], minlength=n_days) for m in masks])
    triggered = plays & (counts >= minimums[:, None])
    selected = np.full(n_days, -1, dtype=np.int8)
    release = 0
    for day in np.flatnonzero(triggered.any(axis=0)):
        if day < release:
            continue
        if triggered[0, day] and (first_has_priority[day] or not triggered[1, day]):
            phase = 0
        else:
            phase = 1
        selected[day] = phase
        release = day + spacing[phase]
    return selected


def form_exit_6c2dd83fd11b(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event_6c2dd83fd11b(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | can_exit & barrier


def stock_episode_guard_6c2dd83fd11b(entry, phase, ids, horizons):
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


def market_exit_6c2dd83fd11b(entry, stock, dates, op, cl, market, floor):
    """Allow risk-sensitive exits after the first possible T+1 sale session."""
    origin = last_stock_event_6c2dd83fd11b(entry, stock)
    loc = np.arange(len(stock), dtype=np.int64)
    reference = np.minimum(np.maximum(origin, 0) + 1, loc)
    move = div(cl, op[reference]) - 1
    return (origin >= 0) & (loc - origin >= 2) & market[dates] & (move >= floor)


def prefix_mask_a82bbac73560(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names_a82bbac73560(values):
    return (
        pd.Series(values, dtype="string").str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event_a82bbac73560(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean_a82bbac73560(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def pick_phases_a82bbac73560(masks, dates, plays, minimums, spacing, first_has_priority):
    """Process admissible branch signals in calendar order."""
    n_days = plays.shape[1]
    counts = np.stack([np.bincount(dates[m], minlength=n_days) for m in masks])
    triggered = plays & (counts >= minimums[:, None])
    selected = np.full(n_days, -1, dtype=np.int8)
    release = 0
    for day in np.flatnonzero(triggered.any(axis=0)):
        if day < release:
            continue
        if triggered[0, day] and (first_has_priority[day] or not triggered[1, day]):
            phase = 0
        else:
            phase = 1
        selected[day] = phase
        release = day + spacing[phase]
    return selected


def form_exit_a82bbac73560(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event_a82bbac73560(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | can_exit & barrier


def stock_episode_guard_a82bbac73560(entry, phase, ids, horizons):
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


def prefix_mask_cd099b6916ab(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names_cd099b6916ab(values):
    return (
        pd.Series(values, dtype="string").str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event_cd099b6916ab(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean_cd099b6916ab(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def cohort_entries_cd099b6916ab(mask, dates, plays, minimums, spacing):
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


def form_exit_cd099b6916ab(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event_cd099b6916ab(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | can_exit & barrier


def prefix_mask_80047746e275(values, prefix):
    return np.char.startswith(np.asarray(values, dtype=str), prefix)


def normal_names_80047746e275(values):
    return (
        pd.Series(values, dtype="string").str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False).to_numpy(dtype=bool)
    )


def last_stock_event_80047746e275(event, stock):
    rows = np.arange(len(stock), dtype=np.int64)
    last = np.maximum.accumulate(np.where(event, rows, -1))
    safe = np.maximum(last, 0)
    return np.where((last >= 0) & (stock[safe] == stock), last, -1)


def date_mean_80047746e275(values, mask, dates, n_dates):
    valid = mask & np.isfinite(values)
    sums = np.bincount(dates[valid], weights=np.asarray(values)[valid], minlength=n_dates)
    counts = np.bincount(dates[valid], minlength=n_dates)
    return div(sums, counts)


def pick_three_80047746e275(masks, dates, plays, minimums, spacing, pressure, unusual):
    """React to supply, demand, and revision setups under a single cash budget."""
    n_days = plays.shape[1]
    counts = np.stack([np.bincount(dates[m], minlength=n_days) for m in masks])
    triggered = plays & (counts >= minimums[:, None])
    selected = np.full(n_days, -1, dtype=np.int8)
    release = 0
    for day in np.flatnonzero(triggered.any(axis=0)):
        if day < release:
            continue
        if unusual[day] and triggered[2, day]:
            phase = 2
        elif triggered[0, day] and (pressure[day] or not triggered[1, day]):
            phase = 0
        elif triggered[1, day]:
            phase = 1
        else:
            phase = 2
        selected[day] = phase
        release = day + spacing[phase]
    return selected


def form_exit_80047746e275(entry, phase, stock, op, cl, horizons, profits, losses):
    rows = np.arange(len(stock), dtype=np.int64)
    origin = last_stock_event_80047746e275(entry, stock)
    saved = np.maximum(origin, 0)
    mode = np.maximum(phase[saved], 0)
    length = rows - origin
    same_stock = origin >= 0
    elapsed = same_stock & (length >= horizons[mode])
    entry_reference = np.minimum(saved + 1, rows)
    move_from_fill_open = div(cl, op[entry_reference]) - 1
    can_exit = same_stock & (length >= 2)
    barrier = (move_from_fill_open >= profits[mode]) | (move_from_fill_open <= -losses[mode])
    return elapsed | can_exit & barrier


def stock_episode_guard_80047746e275(entry, phase, ids, horizons):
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


def features_2fc17d32cdd07c(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    low_wick = div(np.minimum(op, cl) - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    flow_average = roll(known_flow_ratio, 7)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    day_range = div(hi - lo, prev)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    m15 = date_roll(m_return, 15)
    adj_high = hi * factor

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * low_wick + 3 * loc_bias + 0.38 * location - 4 * ret6 - 0.22 * ratio + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((ratio < 1.11) & (low_wick > 0.008) & (loc_bias > 0.01) & (location > 0.57) & (daily > -0.029))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            touched_up & ~closed_up & (upper_wick > 0.019) & (day_range > 0.057), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 6 * body - 7 * gap + 2 * low_wick - 2.2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((12, 16, 6, 12))
    roles = np.array((0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 4, 9, 4)),
        np.array((13, 5, 2, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.095, 9.0, 9.0)), np.array((9.0, 0.14, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_2fc17d32cdd07c(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_8a2f1d116bd36e(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_9416143545b9(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    m5 = date_roll(m_return, 5)
    hi = panel.column("high")
    upper_wick = div(hi - np.maximum(op, cl), prev)
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_9416143545b9(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    m15 = date_roll(m_return, 15)
    day_range = div(hi - lo, prev)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    daily_volatility = roll(daily, 20, "std")
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)

    def branch_0():
        origin = last_stock_event_9416143545b9((gap > 0.025) & (body < -0.027) & (upper_wick > 0.016), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 0.26 * np.minimum(dollar_ratio, 4) + 0.55 * location + 2.4 * body - 2.3 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_9416143545b9((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * dist_vwap
            + 3 * low_wick
            - 4 * ret6
            + 0.35 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_9416143545b9(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_9416143545b9(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_9416143545b9(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m5 > 0.002) & (m_return > -0.015)),
            (liquid_tape > 1.03)
            & (m5 < 0.025)
            & (m_selloff < 0.31)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((3, 8, 16, 6, 12))
    roles = np.array((0, 0, 1, 1, 2))
    condition = pick_many_9416143545b9(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 9, 4, 4, 9)),
        np.array((3, 9, 8, 2, 11)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
    )
    entry = stock_episode_guard_9416143545b9(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
    sell = form_exit_9416143545b9(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((0.058, 0.058, 9.0, 9.0, 9.0)),
        np.array((0.115, 0.115, 9.0, 9.0, 9.0)),
    )
    sell |= market_exit_9416143545b9(entry, stock_ids, dates, op, cl, (m5 > 0.014) & (m_return > 0.008), 0.016)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_8a2f1d116bd36e(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_8ff775e701016a(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    gap = div(op, prev) - 1
    hi = panel.column("high")
    upper_wick = div(hi - np.maximum(op, cl), prev)
    cash_flow = panel.column("net_mf_amount")
    value = panel.column("amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    m15 = date_roll(m_return, 15)
    m_up = mean_day((daily > 0).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    ratio = div(vol, lag(roll(vol, 20), 1))
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_body = mean_day(body, assessed)
    m_gap = mean_day(gap, assessed)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_high = hi * factor
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    ret12 = div(adj, lag(adj, 12)) - 1
    adj_low = lo * factor
    factor_change = div(factor, lag(factor, 1)) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da((gap > 0.025) & (body < -0.027) & (upper_wick > 0.016), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((11, 12, 12, 12))
    roles = np.array((0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((7, 9, 9, 4)),
        np.array((3, 7, 5, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0, 0.095, 9.0)), np.array((9.0, 9.0, 0.14, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_8ff775e701016a(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_4208538fbf4916(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    adj_high = hi * factor
    adj_low = lo * factor
    day_range = div(hi - lo, prev)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret2 = div(adj, lag(adj, 2)) - 1
    m15 = date_roll(m_return, 15)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    ret12 = div(adj, lag(adj, 12)) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da((beta_residual < -0.043) & (daily < -0.034) & (ratio > 1.17), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        anchor_mid = np.where(origin >= 0, (0.5 * (adj_high + adj_low))[ix], np.nan)
        priority = (
            div(adj - anchor_mid, anchor_high - anchor_low)
            + 0.65 * location
            - 3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            4 * ret2
            + 0.35 * location
            + 5 * low_wick
            - 3.5 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 > 0.002) & (m_return > -0.015)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            np.isfinite(m_return) & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((16, 12, 12, 12))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 7, 9, 7)),
        np.array((8, 13, 5, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.095, 9.0, 9.0)), np.array((9.0, 0.14, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_4208538fbf4916(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_4d43a8ca5e30e8(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_9416143545b9(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m5 = date_roll(m_return, 5)
    hi = panel.column("high")
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    gap = div(op, prev) - 1
    factor = panel.column("adj_factor")
    adj = cl * factor
    location = div(cl - lo, hi - lo)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret2 = div(adj, lag(adj, 2)) - 1
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_9416143545b9(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    m15 = date_roll(m_return, 15)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    ratio = div(vol, lag(roll(vol, 20), 1))
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    daily_volatility = roll(daily, 20, "std")
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_gap = mean_day(gap, assessed)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    code = panel.column("stock_code")
    board_star = prefix_mask_9416143545b9(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)

    def branch_0():
        origin = last_stock_event_9416143545b9((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            4 * ret2
            + 0.35 * location
            + 5 * low_wick
            - 3.5 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_9416143545b9(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = np.minimum(relative_turn, 4) * 0.28 + 5 * body - 2.5 * ret6 + 0.4 * location + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_9416143545b9(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_9416143545b9(
            touched_up & ~closed_up & (upper_wick > 0.019) & (day_range > 0.057), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 6 * body - 7 * gap + 2 * low_wick - 2.2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_9416143545b9(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_5():
        origin = last_stock_event_9416143545b9(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_up > date_roll(m_limit_up, 12))
            & (m5 < 0.024)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_daily_low < date_lag(m_daily_low, 1))
            & (m5 < -0.004)
            & (m_selloff < 0.3)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((liquid_tape < 1.06) & (m_return < 0.017)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((12, 12, 11, 6, 12, 12))
    roles = np.array((0, 1, 2, 2, 2, 2))
    condition = pick_many_9416143545b9(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((7, 9, 7, 9, 7, 4)),
        np.array((13, 13, 12, 2, 13, 7)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
        | (phase == 5) & mask_5
    )
    entry = stock_episode_guard_9416143545b9(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4, score_5))
    sell = form_exit_9416143545b9(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((0.095, 0.035, 9.0, 9.0, 9.0, 9.0)),
        np.array((0.14, 0.09, 9.0, 9.0, 9.0, 9.0)),
    )
    sell |= market_exit_9416143545b9(entry, stock_ids, dates, op, cl, (m5 > 0.014) & (m_return > 0.008), 0.016)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_4d43a8ca5e30e8(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_0cff5f9b3c7865(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_9416143545b9(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    hi = panel.column("high")
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    gap = div(op, prev) - 1
    body = div(cl, op) - 1
    cash_flow = panel.column("net_mf_amount")
    value = panel.column("amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    location = div(cl - lo, hi - lo)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_9416143545b9(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    m_up = mean_day((daily > 0).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    ratio = div(vol, lag(roll(vol, 20), 1))
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_gap = mean_day(gap, assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    daily_volatility = roll(daily, 20, "std")
    m_body = mean_day(body, assessed)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m15 = date_roll(m_return, 15)

    def branch_0():
        origin = last_stock_event_9416143545b9((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_9416143545b9(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_9416143545b9(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_9416143545b9(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m5 > 0)
            & (m15 < 0.012)
            & (m_up > 0.47)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((8, 16, 11, 11))
    roles = np.array((0, 1, 2, 2))
    condition = pick_many_9416143545b9(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 4, 7, 7)),
        np.array((9, 5, 12, 12)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_9416143545b9(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_9416143545b9(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.095, 9.0, 0.095)), np.array((9.0, 0.14, 9.0, 0.14))
    )
    sell |= market_exit_9416143545b9(entry, stock_ids, dates, op, cl, (m5 > 0.014) & (m_return > 0.008), 0.016)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_0cff5f9b3c7865(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_da50c1a4f20b23(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
    value = panel.column("amount")
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    flow_average = roll(known_flow_ratio, 7)
    ret20 = div(adj, lag(adj, 20)) - 1
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_high = hi * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    adj_low = lo * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_body = mean_day(body, assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m15 = date_roll(m_return, 15)

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((flow_average > 0.052) & (ret6 < 0.018) & (atr20 > 0.033), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = 5 * div(adj - anchor_high, anchor_high) + 0.6 * location - 1.3 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = 9 * low_wick + 0.5 * location + 2 * body - 3 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.6) & (body > 0.002))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((12, 6, 8, 12, 12))
    roles = np.array((0, 1, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 7, 7, 7, 9)),
        np.array((13, 2, 2, 11, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((9.0, 0.035, 0.035, 9.0, 9.0)),
        np.array((9.0, 0.09, 0.09, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_da50c1a4f20b23(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_3f0861e9b2dda2(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_6c2dd83fd11b(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    lo = panel.column("low")
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    hi = panel.column("high")
    location = div(cl - lo, hi - lo)
    ret6 = div(adj, lag(adj, 6)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_6c2dd83fd11b(code, "688")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_6c2dd83fd11b(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m15 = date_roll(m_return, 15)
    m5 = date_roll(m_return, 5)
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_high = hi * factor
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    mid8 = roll(adj, 8)

    def branch_0():
        origin = last_stock_event_6c2dd83fd11b(
            (adj < trough20) & (daily < -0.026) & (ratio > 1.12) & (ret20 < -0.055), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        anchor_mid = np.where(origin >= 0, (0.5 * (adj_high + adj_low))[ix], np.nan)
        priority = (
            div(adj - anchor_mid, anchor_high - anchor_low)
            + 0.65 * location
            - 3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & ~board_star
            & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 6)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_6c2dd83fd11b(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(((m5 > 0) & (m15 < 0.012) & (m_up > 0.47), (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027)))
    preference = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    horizons = np.array((22, 22))
    condition = pick_phases_6c2dd83fd11b(
        (mask_a, mask_b), dates, plays, np.array((9, 7)), np.array((23, 11)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_6c2dd83fd11b(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_6c2dd83fd11b(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.035)), np.array((9.0, 0.09))
    )
    sell |= market_exit_6c2dd83fd11b(entry, stock_ids, dates, op, cl, (liquid_tape < 0.88) & (m_body < -0.006), -0.055)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_3f0861e9b2dda2(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_b96add4e6a6b82(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    cash_flow = panel.column("net_mf_amount")
    value = panel.column("amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    daily_volatility = roll(daily, 20, "std")
    ret48 = div(adj, lag(adj, 48)) - 1
    quality_trend = div(ret48, daily_volatility + 0.012)
    ret20 = div(adj, lag(adj, 20)) - 1
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    adj_high = hi * factor
    adj_low = lo * factor
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    ret12 = div(adj, lag(adj, 12)) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (3 * quality_trend / 10 + 1.5 * ret20 - 4 * ret6)
        )
        chosen = (
            liquid
            & board_star
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((gap > 0.025) & (body < -0.027) & (upper_wick > 0.016), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        anchor_mid = np.where(origin >= 0, (0.5 * (adj_high + adj_low))[ix], np.nan)
        priority = (
            div(adj - anchor_mid, anchor_high - anchor_low)
            + 0.65 * location
            - 3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = (
            -10 * day_range
            - 2 * ret6
            + 0.6 * location
            - 0.1 * ratio
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_spread < date_roll(m_spread, 18))
            & (m_selloff < 0.23)
            & (m5 < 0.028)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 12, 11, 11))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 4, 9, 9)),
        np.array((7, 7, 3, 3)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.095, 9.0, 9.0)), np.array((9.0, 0.14, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_b96add4e6a6b82(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_fd36eeed70a92e(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_9416143545b9(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    m5 = date_roll(m_return, 5)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
    value = panel.column("amount")
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_9416143545b9(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    adj_low = lo * factor
    code = panel.column("stock_code")
    board_star = prefix_mask_9416143545b9(code, "688")
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    factor_change = div(factor, lag(factor, 1)) - 1
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    ret12 = div(adj, lag(adj, 12)) - 1

    def branch_0():
        origin = last_stock_event_9416143545b9(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_9416143545b9(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = 9 * low_wick + 0.5 * location + 2 * body - 3 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & ~board_star
            & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.6) & (body > 0.002))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 6)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_9416143545b9(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_9416143545b9(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close)
            + 0.55 * location
            + np.minimum(ratio, 4) * 0.08
            - 2 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_9416143545b9(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            np.isfinite(m_return),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            np.isfinite(m_return) & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 12, 11, 12, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_9416143545b9(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 4, 7, 9, 7)),
        np.array((13, 13, 3, 13, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
    )
    entry = stock_episode_guard_9416143545b9(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
    sell = form_exit_9416143545b9(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((9.0, 9.0, 9.0, 0.095, 9.0)),
        np.array((9.0, 9.0, 9.0, 0.14, 9.0)),
    )
    sell |= market_exit_9416143545b9(entry, stock_ids, dates, op, cl, (m5 > 0.014) & (m_return > 0.008), 0.016)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_fd36eeed70a92e(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_3a2001652db270(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m5 = date_roll(m_return, 5)
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    ret2 = div(adj, lag(adj, 2)) - 1
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    ret20 = div(adj, lag(adj, 20)) - 1
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    m15 = date_roll(m_return, 15)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    factor_change = div(factor, lag(factor, 1)) - 1
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            4 * ret2
            + 0.35 * location
            + 5 * low_wick
            - 3.5 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (adj < trough20) & (daily < -0.026) & (ratio > 1.12) & (ret20 < -0.055), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * low_wick
            + 3 * loc_bias
            + 0.38 * location
            - 4 * ret6
            - 0.22 * ratio
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & ~board_star
            & ((ratio < 1.11) & (low_wick > 0.008) & (loc_bias > 0.01) & (location > 0.57) & (daily > -0.029))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 6)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_5():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (m_spread < date_roll(m_spread, 18)) & (m_selloff < 0.23) & (m5 < 0.028),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            np.isfinite(m_return) & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_limit_up > date_roll(m_limit_up, 12))
            & (m5 < 0.024)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((16, 6, 12, 6, 12, 12))
    roles = np.array((0, 0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((7, 4, 9, 4, 9, 4)),
        np.array((17, 7, 13, 2, 13, 7)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
        | (phase == 5) & mask_5
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4, score_5))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((9.0, 9.0, 9.0, 9.0, 0.035, 9.0)),
        np.array((9.0, 9.0, 9.0, 9.0, 0.09, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_3a2001652db270(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_d4c3fcece2fdf9(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    gap = div(op, prev) - 1
    hi = panel.column("high")
    upper_wick = div(hi - np.maximum(op, cl), prev)
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    m15 = date_roll(m_return, 15)
    m5 = date_roll(m_return, 5)
    day_range = div(hi - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m_body = mean_day(body, assessed)
    m_gap = mean_day(gap, assessed)
    adj_open = op * factor
    atr20 = roll(day_range, 20)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_high = hi * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    adj_low = lo * factor
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da((gap > 0.025) & (body < -0.027) & (upper_wick > 0.016), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 0.26 * np.minimum(dollar_ratio, 4) + 0.55 * location + 2.4 * body - 2.3 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_open = np.where(origin >= 0, adj_open[ix], np.nan)
        priority = (
            6 * div(adj - anchor_open, anchor_open)
            + 0.5 * location
            - 2 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da((flow_average > 0.052) & (ret6 < 0.018) & (atr20 > 0.033), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = 5 * div(adj - anchor_high, anchor_high) + 0.6 * location - 1.3 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = 9 * low_wick + 0.5 * location + 2 * body - 3 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.6) & (body > 0.002))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_5():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_body > m_gap) & (m_body > 0) & (m5 < 0.025) & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m5 > 0.002) & (m_return > -0.015)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((3, 22, 6, 6, 12, 12))
    roles = np.array((0, 0, 1, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((7, 9, 7, 4, 7, 7)),
        np.array((3, 23, 2, 2, 11, 10)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
        | (phase == 5) & mask_5
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4, score_5))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((0.058, 9.0, 0.035, 9.0, 9.0, 9.0)),
        np.array((0.115, 9.0, 0.09, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_d4c3fcece2fdf9(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_faf62076e9db23(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
    value = panel.column("amount")
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    flow_average = roll(known_flow_ratio, 7)
    ret20 = div(adj, lag(adj, 20)) - 1
    m15 = date_roll(m_return, 15)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    dollar_ratio = div(value, lag(roll(value, 20), 1))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((flow_average > 0.052) & (ret6 < 0.018) & (atr20 > 0.033), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 4, 6, 11))
    roles = np.array((0, 1, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((7, 9, 4, 7)),
        np.array((13, 2, 2, 12)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0, 9.0, 9.0)), np.array((9.0, 9.0, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_faf62076e9db23(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_10c67e5ef7d543(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    upper_wick = div(hi - np.maximum(op, cl), prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ret20 = div(adj, lag(adj, 20)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    adj_high = hi * factor
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)

    def branch_0():
        origin = last_stock_event_d16ff3e159da((gap > 0.025) & (body < -0.027) & (upper_wick > 0.016), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((beta_residual < -0.043) & (daily < -0.034) & (ratio > 1.17), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        anchor_mid = np.where(origin >= 0, (0.5 * (adj_high + adj_low))[ix], np.nan)
        priority = (
            div(adj - anchor_mid, anchor_high - anchor_low)
            + 0.65 * location
            - 3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            np.isfinite(m_return) & ((np.abs(m_gap) < 0.007) & (m_body < 0.02)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((8, 16, 11, 12))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((7, 9, 7, 7)),
        np.array((2, 8, 3, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0, 9.0, 9.0)), np.array((9.0, 9.0, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_10c67e5ef7d543(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_f689669039aa88(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    daily_volatility = roll(daily, 20, "std")
    ret48 = div(adj, lag(adj, 48)) - 1
    quality_trend = div(ret48, daily_volatility + 0.012)
    ret20 = div(adj, lag(adj, 20)) - 1
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m15 = date_roll(m_return, 15)
    factor_change = div(factor, lag(factor, 1)) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (3 * quality_trend / 10 + 1.5 * ret20 - 4 * ret6)
        )
        chosen = (
            liquid
            & board_star
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * residual
            + 4 * recent_resid
            - 2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            touched_up & ~closed_up & (upper_wick > 0.019) & (day_range > 0.057), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 6 * body - 7 * gap + 2 * low_wick - 2.2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_5():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            np.isfinite(m_return) & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (m_body > m_gap)
            & (m_body > 0)
            & (m5 < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((3, 10, 4, 4, 7, 10))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 4, 4, 9, 9, 4)),
        np.array((4, 11, 2, 2, 8, 8)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
        | (phase == 5) & mask_5
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4, score_5))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((0.095, 9.0, 9.0, 9.0, 9.0, 9.0)),
        np.array((0.14, 9.0, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_f689669039aa88(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_7d99af4d650a9b(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_6c2dd83fd11b(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    lo = panel.column("low")
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    body = div(cl, op) - 1
    cash_flow = panel.column("net_mf_amount")
    value = panel.column("amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    hi = panel.column("high")
    location = div(cl - lo, hi - lo)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_6c2dd83fd11b(code, "688")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_6c2dd83fd11b(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    mid20 = roll(adj, 20)
    adj_high = hi * factor
    peak24 = lag(roll(adj_high, 24, "max"), 1)
    range_width = div(roll(adj_high, 6, "max") - roll(adj_low, 6, "min"), adj)
    mid8 = roll(adj, 8)

    def branch_0():
        origin = last_stock_event_6c2dd83fd11b(
            (adj < trough20) & (daily < -0.026) & (ratio > 1.12) & (ret20 < -0.055), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & ~board_star
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 6)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_6c2dd83fd11b(
            (range_width < 0.075) & (adj > mid20) & (adj > peak24 * 0.9) & (atr20 > 0.023), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        (
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027),
        )
    )
    preference = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    horizons = np.array((22, 6))
    condition = pick_phases_6c2dd83fd11b(
        (mask_a, mask_b), dates, plays, np.array((9, 9)), np.array((23, 2)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_6c2dd83fd11b(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_6c2dd83fd11b(
        entry, phase, stock_ids, op, cl, horizons, np.array((0.095, 9.0)), np.array((0.14, 9.0))
    )
    sell |= market_exit_6c2dd83fd11b(
        entry, stock_ids, dates, op, cl, (m_spread > date_roll(m_spread, 15) * 1.15) & (m_gap > 0), 0.011
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_7d99af4d650a9b(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_547fd55d0b8c4d(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_6c2dd83fd11b(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    ratio = div(vol, lag(roll(vol, 20), 1))
    location = div(cl - lo, hi - lo)
    code = panel.column("stock_code")
    board_star = prefix_mask_6c2dd83fd11b(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_6c2dd83fd11b(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ret20 = div(adj, lag(adj, 20)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)

    def branch_0():
        origin = last_stock_event_6c2dd83fd11b((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_6c2dd83fd11b(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        (
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027),
            (np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021),
        )
    )
    preference = (m5 < -0.002) | (m_selloff > 0.125)
    horizons = np.array((6, 16))
    condition = pick_phases_6c2dd83fd11b((mask_a, mask_b), dates, plays, np.array((9, 4)), np.array((2, 8)), preference)
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_6c2dd83fd11b(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_6c2dd83fd11b(
        entry, phase, stock_ids, op, cl, horizons, np.array((0.035, 9.0)), np.array((0.09, 9.0))
    )
    sell |= market_exit_6c2dd83fd11b(entry, stock_ids, dates, op, cl, (m_body > 0.017) & (m5 < 0.025), 0.007)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_547fd55d0b8c4d(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_1042e1b24d7231(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    ratio = div(vol, lag(roll(vol, 20), 1))
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    adj_low = lo * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    board_spread = star_ret - cyb_ret
    m15 = date_roll(m_return, 15)
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_high = hi * factor

    def branch_0():
        origin = last_stock_event_d16ff3e159da((beta_residual < -0.043) & (daily < -0.034) & (ratio > 1.17), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            (m_daily_low < date_lag(m_daily_low, 1))
            & (m5 < -0.004)
            & (m_selloff < 0.3)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 11, 11, 12))
    roles = np.array((0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 7, 7, 4)),
        np.array((3, 3, 12, 13)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((0.095, 9.0, 9.0, 9.0)), np.array((0.14, 9.0, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_1042e1b24d7231(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_7ece24f6db934f(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    factor = panel.column("adj_factor")
    adj = cl * factor
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    lo = panel.column("low")
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    body = div(cl, op) - 1
    hi = panel.column("high")
    location = div(cl - lo, hi - lo)
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_high = hi * factor
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m15 = date_roll(m_return, 15)

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (adj < trough20) & (daily < -0.026) & (ratio > 1.12) & (ret20 < -0.055), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        anchor_mid = np.where(origin >= 0, (0.5 * (adj_high + adj_low))[ix], np.nan)
        priority = (
            div(adj - anchor_mid, anchor_high - anchor_low)
            + 0.65 * location
            - 3 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((flow_average > 0.052) & (ret6 < 0.018) & (atr20 > 0.033), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    plays = np.stack(
        (
            np.isfinite(m_return) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((6, 11, 6, 11))
    roles = np.array((0, 1, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 9, 4, 9)),
        np.array((7, 3, 2, 12)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.095, 9.0, 9.0)), np.array((9.0, 0.14, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_7ece24f6db934f(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_c0c41f9c3a33e5(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
    value = panel.column("amount")
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    ret20 = div(adj, lag(adj, 20)) - 1
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    day_range = div(hi - lo, prev)
    m_body = mean_day(body, assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_open = op * factor
    atr20 = roll(day_range, 20)
    flow_average = roll(known_flow_ratio, 7)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    board_spread = star_ret - cyb_ret
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (adj < trough20) & (daily < -0.026) & (ratio > 1.12) & (ret20 < -0.055), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 4 * ret2 + 0.35 * location + 5 * low_wick - 3.5 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 4) & (age <= 18)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_open = np.where(origin >= 0, adj_open[ix], np.nan)
        priority = (
            6 * div(adj - anchor_open, anchor_open)
            + 0.5 * location
            - 2 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da((flow_average > 0.052) & (ret6 < 0.018) & (atr20 > 0.033), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * low_wick + 3 * loc_bias + 0.38 * location - 4 * ret6 - 0.22 * ratio + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((ratio < 1.11) & (low_wick > 0.008) & (loc_bias > 0.01) & (location > 0.57) & (daily > -0.029))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((16, 22, 12, 12, 12))
    roles = np.array((0, 0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 9, 9, 9, 7)),
        np.array((17, 23, 13, 13, 11)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((9.0, 9.0, 9.0, 9.0, 9.0)),
        np.array((9.0, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_c0c41f9c3a33e5(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_02cd3cab160471(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_a82bbac73560(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    location = div(cl - lo, hi - lo)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    atr20 = roll(day_range, 20)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret6 = div(adj, lag(adj, 6)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_a82bbac73560(code, "688")
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_a82bbac73560(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    adj_low = lo * factor
    body = div(cl, op) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_high = hi * factor

    def branch_0():
        origin = last_stock_event_a82bbac73560(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & ~board_star
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 6)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_a82bbac73560(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
        )
    )
    preference = (m5 < -0.002) | (m_selloff > 0.125)
    horizons = np.array((30, 16))
    condition = pick_phases_a82bbac73560(
        (mask_a, mask_b), dates, plays, np.array((7, 9)), np.array((31, 5)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_a82bbac73560(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_a82bbac73560(
        entry, phase, stock_ids, op, cl, horizons, np.array((0.095, 9.0)), np.array((0.14, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_02cd3cab160471(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_6d27a1e4382020(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    factor = panel.column("adj_factor")
    adj = cl * factor
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret2 = div(adj, lag(adj, 2)) - 1
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    day_range = div(hi - lo, prev)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    atr20 = roll(day_range, 20)
    ratio = div(vol, lag(roll(vol, 20), 1))
    micro_size = np.log1p(np.maximum(value_cap, 0))
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_low = lo * factor
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    board_spread = star_ret - cyb_ret
    m15 = date_roll(m_return, 15)
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    ret12 = div(adj, lag(adj, 12)) - 1
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            4 * ret2
            + 0.35 * location
            + 5 * low_wick
            - 3.5 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m_spread < date_roll(m_spread, 18))
            & (m_selloff < 0.23)
            & (m5 < 0.028)
            & ((m5 > 0.002) & (m_return > -0.015)),
            (m_body > m_gap)
            & (m_body > 0)
            & (m5 < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (liquid_tape < 1.08)
            & (m_spread > 0.018)
            & (m_return > -0.021)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((m5 > 0.002) & (m_return > -0.015)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((6, 22, 8, 11, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((4, 7, 7, 9, 4)),
        np.array((7, 23, 2, 12, 7)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((9.0, 9.0, 0.035, 9.0, 9.0)),
        np.array((9.0, 9.0, 0.09, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_6d27a1e4382020(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_1b3e6ee71ad291(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_6c2dd83fd11b(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    value = panel.column("amount")
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    m_return = mean_day(daily, assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    gap = div(op, prev) - 1
    location = div(cl - lo, hi - lo)
    code = panel.column("stock_code")
    board_star = prefix_mask_6c2dd83fd11b(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_6c2dd83fd11b(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m5 = date_roll(m_return, 5)
    m_gap = mean_day(gap, assessed)
    atr20 = roll(day_range, 20)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))

    def branch_0():
        origin = last_stock_event_6c2dd83fd11b((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_6c2dd83fd11b((flow_average > 0.052) & (ret6 < 0.018) & (atr20 > 0.033), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        ((m_body > m_gap) & (m_body > 0) & (m5 < 0.025), (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024))
    )
    preference = (liquid_tape < 1.02) & (m_body < 0.008)
    horizons = np.array((22, 11))
    condition = pick_phases_6c2dd83fd11b(
        (mask_a, mask_b), dates, plays, np.array((9, 9)), np.array((23, 5)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_6c2dd83fd11b(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_6c2dd83fd11b(entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0)), np.array((9.0, 9.0)))
    sell |= market_exit_6c2dd83fd11b(entry, stock_ids, dates, op, cl, (m_return < -0.012) & (m_selloff > 0.19), -0.06)
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_1b3e6ee71ad291(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_46467c15a0a4a7(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_cd099b6916ab(values, mask, dates, n_dates)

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
    regular = normal_names_cd099b6916ab(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    event = (np.abs(gap) > 0.041) & (day_range > 0.074) & (np.abs(daily) > 0.048)
    origin = last_stock_event_cd099b6916ab(event, stock_ids)
    ix = np.maximum(origin, 0)
    age = np.arange(panel.row_count) - origin
    anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
    score = 9 * low_wick + 0.5 * location + 2 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
    eligible = (
        liquid
        & (ratio < 4)
        & (ret20 > -0.37)
        & (ret20 < 0.41)
        & (daily < 0.135)
        & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.6) & (body > 0.002))
        & np.isfinite(score)
        & (origin >= 0)
    )
    eligible &= (age >= 1) & (age <= 7)
    if panel.universe_eligible is not None:
        eligible &= np.asarray(panel.universe_eligible, dtype=bool)
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024),
        )
    )
    horizons = np.array((22, 8))
    phase = cohort_entries_cd099b6916ab(eligible, dates, plays, np.array((9, 9)), np.array((23, 9)))
    entry = eligible & (phase >= 0)
    close = form_exit_cd099b6916ab(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 0.035)), np.array((9.0, 0.09))
    )
    return FeatureBatch(
        columns={"event_entry": entry, "event_exit": close, "event_priority": np.where(entry, score, 0.0)}
    )


def signals_46467c15a0a4a7(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    close = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=close, columns={"priority": panel.column("event_priority").copy()})


def features_b9234cb7465ed3(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_a82bbac73560(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    code = panel.column("stock_code")
    board_star = prefix_mask_a82bbac73560(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    daily_volatility = roll(daily, 20, "std")
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_a82bbac73560(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    day_range = div(hi - lo, prev)
    factor_change = div(factor, lag(factor, 1)) - 1
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))

    def branch_0():
        origin = last_stock_event_a82bbac73560(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * residual
            + 4 * recent_resid
            - 2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & (market_beta < 0.91)
            & (daily_volatility < 0.064)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_a82bbac73560(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * residual + 4 * recent_resid - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        (
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024),
        )
    )
    preference = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    horizons = np.array((11, 22))
    condition = pick_phases_a82bbac73560(
        (mask_a, mask_b), dates, plays, np.array((9, 4)), np.array((12, 7)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_a82bbac73560(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_a82bbac73560(entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0)), np.array((9.0, 9.0)))
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_b9234cb7465ed3(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_b5dfc4671fefe1(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_d16ff3e159da(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    body = div(cl, op) - 1
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    day_range = div(hi - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_open = op * factor
    ratio = div(vol, lag(roll(vol, 20), 1))
    atr20 = roll(day_range, 20)
    daily_volatility = roll(daily, 20, "std")
    board_spread = star_ret - cyb_ret
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    adj_low = lo * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * residual
            + 4 * recent_resid
            - 2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_open = np.where(origin >= 0, adj_open[ix], np.nan)
        priority = (
            6 * div(adj - anchor_open, anchor_open)
            + 0.5 * location
            - 2 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = (
            -10 * day_range
            - 2 * ret6
            + 0.6 * location
            - 0.1 * ratio
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = (
            9 * low_wick + 0.5 * location + 2 * body - 3 * ret6 + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.6) & (body > 0.002))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            np.isfinite(m_return) & ((liquid_tape < 1.06) & (m_return < 0.017)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m5 > 0.002) & (m_return > -0.015)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((16, 12, 11, 6, 11))
    roles = np.array((0, 0, 1, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((4, 9, 9, 4, 7)),
        np.array((17, 13, 3, 2, 12)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (
        (phase == 0) & mask_0
        | (phase == 1) & mask_1
        | (phase == 2) & mask_2
        | (phase == 3) & mask_3
        | (phase == 4) & mask_4
    )
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
    sell = form_exit_d16ff3e159da(
        entry,
        phase,
        stock_ids,
        op,
        cl,
        horizons,
        np.array((9.0, 9.0, 9.0, 9.0, 9.0)),
        np.array((9.0, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_b5dfc4671fefe1(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_a78e8a3d0057aa(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_a82bbac73560(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    body = div(cl, op) - 1
    factor = panel.column("adj_factor")
    adj = cl * factor
    value = panel.column("amount")
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_a82bbac73560(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    ratio = div(vol, lag(roll(vol, 20), 1))
    daily_volatility = roll(daily, 20, "std")
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m15 = date_roll(m_return, 15)

    def branch_0():
        origin = last_stock_event_a82bbac73560(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            7 * dist_vwap
            + 3 * low_wick
            - 4 * ret6
            + 0.35 * location
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_a82bbac73560((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close)
            + 0.55 * location
            + np.minimum(ratio, 4) * 0.08
            - 2 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        (
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47),
        )
    )
    preference = (m5 < -0.002) | (m_selloff > 0.125)
    horizons = np.array((22, 16))
    condition = pick_phases_a82bbac73560(
        (mask_a, mask_b), dates, plays, np.array((4, 4)), np.array((23, 5)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_a82bbac73560(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_a82bbac73560(entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0)), np.array((9.0, 9.0)))
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_a78e8a3d0057aa(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_2758c9ccd6921a(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_80047746e275(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    body = div(cl, op) - 1
    gap = div(op, prev) - 1
    hi = panel.column("high")
    upper_wick = div(hi - np.maximum(op, cl), prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_80047746e275(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ret20 = div(adj, lag(adj, 20)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_80047746e275(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    daily_volatility = roll(daily, 20, "std")
    low_wick = div(np.minimum(op, cl) - lo, prev)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_gap = mean_day(gap, assessed)

    def branch_0():
        origin = last_stock_event_80047746e275((gap > 0.025) & (body < -0.027) & (upper_wick > 0.016), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = -10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_80047746e275(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6 + (-1.25 * micro_size - 12 * turn)
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_80047746e275(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = (
            -10 * day_range
            - 2 * ret6
            + 0.6 * location
            - 0.1 * ratio
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    mask_c, score_c = branch_2()
    plays = np.stack(
        (
            (np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((8, 6, 39))
    condition = pick_three_80047746e275(
        (mask_a, mask_b, mask_c), dates, plays, np.array((7, 4, 4)), np.array((2, 2, 13)), pressure, unusual
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b | (phase == 2) & mask_c
    entry = stock_episode_guard_80047746e275(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_a, score_b, score_c))
    sell = form_exit_80047746e275(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0, 9.0)), np.array((9.0, 9.0, 9.0))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_2758c9ccd6921a(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_bd3547ff723963(panel: PanelView) -> FeatureBatch:
    stock_ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    n_dates = int(dates.max()) + 1 if len(dates) else 0

    def lag(values, count):
        return stock_shift(values, stock_ids, count)

    def roll(values, count, mode="mean"):
        return stock_rolling(values, stock_ids, count, mode=mode)

    def mean_day(values, mask):
        return date_mean_6c2dd83fd11b(values, mask, dates, n_dates)

    def date_roll(values, count):
        return pd.Series(values).rolling(count).mean().to_numpy()

    def date_lag(values, count):
        return pd.Series(values).shift(count).to_numpy()

    def at(values):
        return values[dates]

    op = panel.column("open")
    cl = panel.column("close")
    prev = panel.column("pre_close")
    daily = div(cl, prev) - 1
    vol = panel.column("volume")
    assessed = (vol > 0) & np.isfinite(daily) & (prev > 0)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    hi = panel.column("high")
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    body = div(cl, op) - 1
    location = div(cl - lo, hi - lo)
    ret6 = div(adj, lag(adj, 6)) - 1
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_6c2dd83fd11b(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m_body = mean_day(body, assessed)
    adj_open = op * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    atr20 = roll(day_range, 20)
    ratio = div(vol, lag(roll(vol, 20), 1))
    daily_volatility = roll(daily, 20, "std")
    adj_low = lo * factor

    def branch_0():
        origin = last_stock_event_6c2dd83fd11b((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_open = np.where(origin >= 0, adj_open[ix], np.nan)
        priority = (
            6 * div(adj - anchor_open, anchor_open)
            + 0.5 * location
            - 2 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 4)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_6c2dd83fd11b(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = (
            -10 * day_range
            - 2 * ret6
            + 0.6 * location
            - 0.1 * ratio
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    mask_a, score_a = branch_0()
    mask_b, score_b = branch_1()
    plays = np.stack(
        (
            (m_body > m_gap) & (m_body > 0) & (m5 < 0.025),
            (m_spread < date_roll(m_spread, 18)) & (m_selloff < 0.23) & (m5 < 0.028),
        )
    )
    preference = (m5 < -0.002) | (m_selloff > 0.125)
    horizons = np.array((22, 39))
    condition = pick_phases_6c2dd83fd11b(
        (mask_a, mask_b), dates, plays, np.array((9, 7)), np.array((23, 19)), preference
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_a | (phase == 1) & mask_b
    entry = stock_episode_guard_6c2dd83fd11b(entry, phase, stock_ids, horizons)
    score = np.where(phase == 0, score_a, score_b)
    sell = form_exit_6c2dd83fd11b(entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0)), np.array((9.0, 9.0)))
    sell |= market_exit_6c2dd83fd11b(
        entry, stock_ids, dates, op, cl, (m_spread > date_roll(m_spread, 15) * 1.15) & (m_gap > 0), 0.011
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_bd3547ff723963(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


SETUPS = MappingProxyType(
    {
        "2fc17d32cdd07c": (
            features_2fc17d32cdd07c,
            signals_2fc17d32cdd07c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_1b5169ea99",
                "hypothesis": "放量长阴后缩量后盘中承接与异常买量推升后滞后资金与收盘方向一致与涨停盘中打开后早盘缺口发生反转与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_2fc17d32cdd07c", "signals_2fc17d32cdd07c"),
        ),
        "8a2f1d116bd36e": (
            features_8a2f1d116bd36e,
            signals_8a2f1d116bd36e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_d2fde4b111",
                "hypothesis": "高开需求消退后成交额冲量并守高位与低开折价冲击后成交均价回归上方与异常买量推升后滞后资金与收盘方向一致与首次收盘封板后短均线斜率走出回落与流通数量台阶后滞后资金转向承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_8a2f1d116bd36e", "signals_8a2f1d116bd36e"),
        ),
        "8ff775e701016a": (
            features_8ff775e701016a,
            signals_8ff775e701016a,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_3ca20b22cc",
                "hypothesis": "高开需求消退后滞后资金转向承接与异常买量推升后穿越事件最高价与大振幅无方向争夺后价幅与筹码收敛与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_8ff775e701016a", "signals_8ff775e701016a"),
        ),
        "4208538fbf4916": (
            features_4208538fbf4916,
            signals_4208538fbf4916,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_aef74ee606",
                "hypothesis": "超出预期的个股抛压后收回事件中点与低开折价冲击后连续两收上移与异常买量推升后穿越事件最高价与除权价格重置后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_4208538fbf4916", "signals_4208538fbf4916"),
        ),
        "4d43a8ca5e30e8": (
            features_4d43a8ca5e30e8,
            signals_4d43a8ca5e30e8,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_7af202488d",
                "hypothesis": "低开折价冲击后连续两收上移与首次收盘封板后主动换手重新扩张与流通数量台阶后成交额冲量并守高位与涨停盘中打开后早盘缺口发生反转与下影试探被回收后滞后资金转向承接与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_4d43a8ca5e30e8", "signals_4d43a8ca5e30e8"),
        ),
        "0cff5f9b3c7865": (
            features_0cff5f9b3c7865,
            signals_0cff5f9b3c7865,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_379573602e",
                "hypothesis": "低开折价冲击后滞后资金转向承接与异常买量推升后滞后资金与收盘方向一致与流通数量台阶后成交额冲量并守高位与下影试探被回收后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_0cff5f9b3c7865", "signals_0cff5f9b3c7865"),
        ),
        "da50c1a4f20b23": (
            features_da50c1a4f20b23,
            signals_da50c1a4f20b23,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_a5c0b6cb29",
                "hypothesis": "放量长阴后成交均价回归上方与资金先流入价格停滞后穿越事件最高价与首次收盘封板后价幅与筹码收敛与流通数量台阶后事件低位失而复得与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_da50c1a4f20b23", "signals_da50c1a4f20b23"),
        ),
        "3f0861e9b2dda2": (
            features_3f0861e9b2dda2,
            signals_3f0861e9b2dda2,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_demand_shock__long_breakdown_b07ade",
                "hypothesis": "破位失衡后收回事件中点与异常买量推升后短均线斜率走出回落。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_3f0861e9b2dda2", "signals_3f0861e9b2dda2"),
        ),
        "b96add4e6a6b82": (
            features_b96add4e6a6b82,
            signals_b96add4e6a6b82,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_803113fa5d",
                "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后收回事件中点与异常买量推升后价幅与筹码收敛与大振幅无方向争夺后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_b96add4e6a6b82", "signals_b96add4e6a6b82"),
        ),
        "fd36eeed70a92e": (
            features_fd36eeed70a92e,
            signals_fd36eeed70a92e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_b2d97ae25a",
                "hypothesis": "放量长阴后成交均价回归上方与跌停附近的卖压扩张后事件低位失而复得与首次收盘封板后价幅与筹码收敛与下影试探被回收后前收重新站稳与除权价格重置后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
                "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
                "required_fields": [
                    "adj_factor",
                    "amount",
                    "close",
                    "down_limit",
                    "float_share",
                    "high",
                    "low",
                    "net_mf_amount",
                    "open",
                    "pre_close",
                    "stock_code",
                    "stock_name",
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "down_limit",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_fd36eeed70a92e", "signals_fd36eeed70a92e"),
        ),
        "3a2001652db270": (
            features_3a2001652db270,
            signals_3a2001652db270,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_e288555a82",
                "hypothesis": "放量长阴后成交均价回归上方与跌停附近的卖压扩张后连续两收上移与破位失衡后缩量后盘中承接与首次收盘封板后短均线斜率走出回落与大振幅无方向争夺后相对板块弱化结束与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
                "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
                "required_fields": [
                    "adj_factor",
                    "amount",
                    "close",
                    "down_limit",
                    "float_share",
                    "high",
                    "low",
                    "net_mf_amount",
                    "open",
                    "pre_close",
                    "stock_code",
                    "stock_name",
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "down_limit",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_3a2001652db270", "signals_3a2001652db270"),
        ),
        "d4c3fcece2fdf9": (
            features_d4c3fcece2fdf9,
            signals_d4c3fcece2fdf9,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_250bfa20ec",
                "hypothesis": "高开需求消退后成交额冲量并守高位与低开折价冲击后收回冲击开盘价与资金先流入价格停滞后穿越事件最高价与首次收盘封板后短均线斜率走出回落与流通数量台阶后事件低位失而复得与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_d4c3fcece2fdf9", "signals_d4c3fcece2fdf9"),
        ),
        "faf62076e9db23": (
            features_faf62076e9db23,
            signals_faf62076e9db23,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_35974b815d",
                "hypothesis": "放量长阴后成交均价回归上方与资金先流入价格停滞后滞后资金与收盘方向一致与首次收盘封板后短均线斜率走出回落与流通数量台阶后成交额冲量并守高位。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_faf62076e9db23", "signals_faf62076e9db23"),
        ),
        "10c67e5ef7d543": (
            features_10c67e5ef7d543,
            signals_10c67e5ef7d543,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_fd7593302b",
                "hypothesis": "高开需求消退后价幅与筹码收敛与超出预期的个股抛压后收回事件中点与首次收盘封板后价幅与筹码收敛与大振幅无方向争夺后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_10c67e5ef7d543", "signals_10c67e5ef7d543"),
        ),
        "f689669039aa88": (
            features_f689669039aa88,
            signals_f689669039aa88,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_3023c93456",
                "hypothesis": "放量长阴后滞后资金转向承接与跌停附近的卖压扩张后相对板块弱化结束与首次收盘封板后短均线斜率走出回落与涨停盘中打开后早盘缺口发生反转与下影试探被回收后主动换手重新扩张与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
                "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
                "required_fields": [
                    "adj_factor",
                    "amount",
                    "close",
                    "down_limit",
                    "float_share",
                    "high",
                    "low",
                    "net_mf_amount",
                    "open",
                    "pre_close",
                    "stock_code",
                    "stock_name",
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "down_limit",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_f689669039aa88", "signals_f689669039aa88"),
        ),
        "7d99af4d650a9b": (
            features_7d99af4d650a9b,
            signals_7d99af4d650a9b,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_long_breakdown__narrow_high_4315e2",
                "hypothesis": "破位失衡后滞后资金转向承接与高位区间收缩后短均线斜率走出回落。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_7d99af4d650a9b", "signals_7d99af4d650a9b"),
        ),
        "547fd55d0b8c4d": (
            features_547fd55d0b8c4d,
            signals_547fd55d0b8c4d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_demand_shock__range_neutral_96d64a",
                "hypothesis": "大振幅无方向争夺后相对板块弱化结束与异常买量推升后滞后资金与收盘方向一致。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_547fd55d0b8c4d", "signals_547fd55d0b8c4d"),
        ),
        "1042e1b24d7231": (
            features_1042e1b24d7231,
            signals_1042e1b24d7231,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_4eef755398",
                "hypothesis": "超出预期的个股抛压后相对板块弱化结束与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_1042e1b24d7231", "signals_1042e1b24d7231"),
        ),
        "7ece24f6db934f": (
            features_7ece24f6db934f,
            signals_7ece24f6db934f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_75e6bce2c2",
                "hypothesis": "破位失衡后收回事件中点与资金先流入价格停滞后成交均价回归上方与首次收盘封板后短均线斜率走出回落与下影试探被回收后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_7ece24f6db934f", "signals_7ece24f6db934f"),
        ),
        "c0c41f9c3a33e5": (
            features_c0c41f9c3a33e5,
            signals_c0c41f9c3a33e5,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_3236e32f4c",
                "hypothesis": "放量长阴后成交均价回归上方与破位失衡后连续两收上移与低开折价冲击后收回冲击开盘价与资金先流入价格停滞后相对板块弱化结束与流通数量台阶后缩量后盘中承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_c0c41f9c3a33e5", "signals_c0c41f9c3a33e5"),
        ),
        "02cd3cab160471": (
            features_02cd3cab160471,
            signals_02cd3cab160471,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_demand_shock__lower_shadow_0c137b",
                "hypothesis": "下影试探被回收后价幅与筹码收敛与异常买量推升后穿越事件最高价。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_02cd3cab160471", "signals_02cd3cab160471"),
        ),
        "6d27a1e4382020": (
            features_6d27a1e4382020,
            signals_6d27a1e4382020,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_86833e5fcd",
                "hypothesis": "跌停附近的卖压扩张后连续两收上移与低开折价冲击后相对板块弱化结束与首次收盘封板后价幅与筹码收敛与下影试探被回收后主动换手重新扩张与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
                "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
                "required_fields": [
                    "adj_factor",
                    "amount",
                    "close",
                    "down_limit",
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
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_6d27a1e4382020", "signals_6d27a1e4382020"),
        ),
        "1b3e6ee71ad291": (
            features_1b3e6ee71ad291,
            signals_1b3e6ee71ad291,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_capital_incubation__weak_gap_59379a",
                "hypothesis": "低开折价冲击后相对板块弱化结束与资金先流入价格停滞后成交额冲量并守高位。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_1b3e6ee71ad291", "signals_1b3e6ee71ad291"),
        ),
        "46467c15a0a4a7": (
            features_46467c15a0a4a7,
            signals_46467c15a0a4a7,
            {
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
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_46467c15a0a4a7", "signals_46467c15a0a4a7"),
        ),
        "b9234cb7465ed3": (
            features_b9234cb7465ed3,
            signals_b9234cb7465ed3,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_capitulation__valuation_rebase_a56471",
                "hypothesis": "放量长阴后相对板块弱化结束与除权价格重置后相对板块弱化结束。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_b9234cb7465ed3", "signals_b9234cb7465ed3"),
        ),
        "b5dfc4671fefe1": (
            features_b5dfc4671fefe1,
            signals_b5dfc4671fefe1,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_efe984e0ea",
                "hypothesis": "跌停附近的卖压扩张后相对板块弱化结束与低开折价冲击后收回冲击开盘价与异常买量推升后价幅与筹码收敛与首次收盘封板后短均线斜率走出回落与下影试探被回收后事件低位失而复得。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
                "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
                "required_fields": [
                    "adj_factor",
                    "amount",
                    "close",
                    "down_limit",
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
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_b5dfc4671fefe1", "signals_b5dfc4671fefe1"),
        ),
        "a78e8a3d0057aa": (
            features_a78e8a3d0057aa,
            signals_a78e8a3d0057aa,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_downside_extension__range_neutral_85ce27",
                "hypothesis": "跌停附近的卖压扩张后成交均价回归上方与大振幅无方向争夺后前收重新站稳。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
                "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
                "required_fields": [
                    "adj_factor",
                    "amount",
                    "close",
                    "down_limit",
                    "float_share",
                    "high",
                    "low",
                    "open",
                    "pre_close",
                    "stock_code",
                    "stock_name",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_a78e8a3d0057aa", "signals_a78e8a3d0057aa"),
        ),
        "2758c9ccd6921a": (
            features_2758c9ccd6921a,
            signals_2758c9ccd6921a,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_three_failed_gap__limit_confirmation__valuation_rebase_632333",
                "hypothesis": "高开需求消退后价幅与筹码收敛与首次收盘封板后短均线斜率走出回落与除权价格重置后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                    "total_share",
                    "trade_date",
                    "up_limit",
                    "volume",
                ],
                "price_columns": [
                    "adj_factor",
                    "amount",
                    "float_share",
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                    "total_share",
                    "up_limit",
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_2758c9ccd6921a", "signals_2758c9ccd6921a"),
        ),
        "bd3547ff723963": (
            features_bd3547ff723963,
            signals_bd3547ff723963,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_dual_valuation_rebase__weak_gap_4d5a80",
                "hypothesis": "低开折价冲击后收回冲击开盘价与除权价格重置后价幅与筹码收敛。两条独立的入场序列竞争同一个组合。市场状态仅在信号同日出现时决定优先顺序。",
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
            },
            ("features_bd3547ff723963", "signals_bd3547ff723963"),
        ),
    }
)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def __init__(self, setup=DEFAULT_SELECTION["setup"]):
        self.feature_builder, self.signal_builder, metadata, _ = SETUPS[setup]
        self.STRATEGY_META = {
            **metadata,
            "strategy_parameter_specs": {"module_selection_identity": {"type": "str", "default": setup}},
        }

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return self.feature_builder(panel)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return self.signal_builder(panel)


def accept_selection(selection, parameters):
    return set(selection) == {"setup"} and selection["setup"] in SETUPS and not parameters


def describe_selection(selection, parameters):
    _, _, metadata, function_names = SETUPS[selection["setup"]]
    return {
        "assembly": {"features": {"function": function_names[0]}, "decision": {"function": function_names[1]}},
        "input_fields": metadata["required_fields"],
        "active_parameters": [],
        "capabilities": MODULE_SPEC["capabilities"],
    }


def build_strategy(selection, parameters):
    if not accept_selection(selection, parameters):
        raise ValueError("Invalid setup selection")
    return Strategy(selection["setup"])
