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
    "name": "distinct89_3x3_additional_trials",
    "description": "Causal stock events with independent 3x3 slot accounts and maturity exits.",
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "extra_price_columns"],
    "choices": {
        "setup": [
            "6eb9285638a7ec",
            "656cc4656f6a70",
            "135357dca55d40",
            "954c8662fcfaf7",
            "d69f23fad71e0d",
            "b7f62a30832e7d",
            "b27a2c9fe8332f",
            "9f80c4ea445691",
            "ca7591afb3c973",
            "3b160f9a944550",
            "70a0db1386b35d",
            "aa8e7771f2bc2e",
            "b41c6d61535b82",
            "ad10bd0c16e53d",
            "ddeaf102341a52",
            "89f23784810464",
            "cb48fb00515b64",
            "7b932d49b618c0",
            "3c44bcba2d63a4",
            "617a38ad8191a4",
            "8d34586a907215",
            "531704b394d04c",
            "e73940e7cc4dd5",
            "ce34d0fd487ba9",
            "4ae85a29fe1f9b",
            "6ad6ec4cbf24e7",
            "e3c4cecb940c97",
            "5249e1f3135533",
            "92b153234df7f3",
            "92ca72bdc7aec4",
            "6a796673da6d2d",
            "3ef256e636cd90",
            "0a3d1eaf19f545",
            "258b988e6145d7",
            "7ffe1e8b6830e0",
            "ada8158640d26f",
            "e1d58180bc1974",
            "14dbf0f1a3418b",
            "750d27196c5e99",
            "8e7e1e55ae7b7e",
        ]
    },
    "parameter_grid": {},
}


DEFAULT_SELECTION = {"setup": "6eb9285638a7ec"}


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_ec075258b4",
    "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后成交额冲量并守高位与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与涨停盘中打开后早盘缺口发生反转与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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


def features_6eb9285638a7ec(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    gap = div(op, prev) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    m15 = date_roll(m_return, 15)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    adj_low = lo * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_gap = mean_day(gap, assessed)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_high = hi * factor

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

    def branch_4():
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

    def branch_5():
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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((4, 3, 11, 11, 6, 12))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 7, 7, 7, 9, 4)),
        np.array((5, 3, 3, 12, 2, 13)),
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
        np.array((0.095, 0.058, 9.0, 9.0, 9.0, 9.0)),
        np.array((0.14, 0.115, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_6eb9285638a7ec(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_656cc4656f6a70(panel: PanelView) -> FeatureBatch:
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
    day_range = div(hi - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    adj_open = op * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    atr20 = roll(day_range, 20)
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    adj_low = lo * factor
    upper_wick = div(hi - np.maximum(op, cl), prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m15 = date_roll(m_return, 15)
    factor_change = div(factor, lag(factor, 1)) - 1
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_high = hi * factor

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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026),
            (liquid_tape < 1.08)
            & (m_spread > 0.018)
            & (m_return > -0.021)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((4, 12, 11, 6, 11, 12))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 9, 7, 9, 9, 4)),
        np.array((5, 13, 3, 2, 12, 13)),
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


def signals_656cc4656f6a70(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_135357dca55d40(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    adj_open = op * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    atr20 = roll(day_range, 20)
    micro_size = np.log1p(np.maximum(value_cap, 0))
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    adj_low = lo * factor
    upper_wick = div(hi - np.maximum(op, cl), prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1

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
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026),
            (liquid_tape < 1.08)
            & (m_spread > 0.018)
            & (m_return > -0.021)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((4, 12, 11, 6, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 9, 7, 9, 7)),
        np.array((5, 13, 3, 2, 10)),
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
        np.array((0.095, 9.0, 9.0, 9.0, 9.0)),
        np.array((0.14, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_135357dca55d40(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_954c8662fcfaf7(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    gap = div(op, prev) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_gap = mean_day(gap, assessed)
    m15 = date_roll(m_return, 15)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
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

    def branch_2():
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

    def branch_3():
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

    def branch_4():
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
            (np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_body > m_gap)
            & (m_body > 0)
            & (m5 < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((4, 8, 12, 4, 11, 16))
    roles = np.array((0, 0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 7, 9, 9, 7, 4)),
        np.array((5, 2, 13, 2, 12, 8)),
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


def signals_954c8662fcfaf7(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_d69f23fad71e0d(panel: PanelView) -> FeatureBatch:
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
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    ret12 = div(adj, lag(adj, 12)) - 1
    adj_low = lo * factor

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
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((6, 16, 11, 12))
    roles = np.array((0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 4, 7, 9)),
        np.array((7, 8, 12, 5)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0, 9.0, 0.095)), np.array((9.0, 9.0, 9.0, 0.14))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_d69f23fad71e0d(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_b7f62a30832e7d(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    gap = div(op, prev) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    m15 = date_roll(m_return, 15)
    day_range = div(hi - lo, prev)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_gap = mean_day(gap, assessed)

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

    def branch_2():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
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
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((4, 3, 8, 6, 11, 12))
    roles = np.array((0, 0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 7, 9, 4, 7, 7)),
        np.array((5, 3, 9, 2, 12, 10)),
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
        np.array((0.095, 0.058, 0.058, 9.0, 9.0, 9.0)),
        np.array((0.14, 0.115, 0.115, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_b7f62a30832e7d(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_b27a2c9fe8332f(panel: PanelView) -> FeatureBatch:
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
    ret6 = div(adj, lag(adj, 6)) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    adr_body_gap = return_intraday - return_overnight
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    low_wick = div(np.minimum(op, cl) - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    pressure_drift = roll(upper_wick - low_wick, 8)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    relative_lead = lag(
        div(
            roll(lag(daily, 1) * at(m_return), 20) - roll(lag(daily, 1), 20) * roll(at(m_return), 20),
            roll(at(m_return) ** 2, 20) - roll(at(m_return), 20) ** 2,
        ),
        1,
    )
    slow_market_move = lag(at(m_return), 1)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    adj_high = hi * factor
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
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
            (relative_lead > 0.24) & (slow_market_move < 0.005) & (beta_residual > 0.022) & (dollar_ratio > 1.25),
            stock_ids,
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

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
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
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            np.isfinite(m_return) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (liquid_tape > 1.03)
            & (m5 < 0.025)
            & (m_selloff < 0.31)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_limit_up > date_roll(m_limit_up, 12))
            & (m5 < 0.024)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 8, 6, 12, 12))
    roles = np.array((0, 0, 1, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 4, 4, 9, 7)),
        np.array((11, 2, 2, 10, 11)),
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
        np.array((9.0, 0.095, 9.0, 9.0, 0.095)),
        np.array((9.0, 0.14, 9.0, 9.0, 0.14)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_b27a2c9fe8332f(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_9f80c4ea445691(panel: PanelView) -> FeatureBatch:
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
    ret6 = div(adj, lag(adj, 6)) - 1
    body = div(cl, op) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_body = mean_day(body, assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    beta_fast = lag(
        div(
            roll(daily * at(m_return), 12) - roll(daily, 12) * roll(at(m_return), 12),
            roll(at(m_return) ** 2, 12) - roll(at(m_return), 12) ** 2,
        ),
        1,
    )
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    adj_high = hi * factor
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    day_range = div(hi - lo, prev)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    m5 = date_roll(m_return, 5)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    atr20 = roll(day_range, 20)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    traded_shape = div(dollar_ratio, day_range + 0.012)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret20 = div(adj, lag(adj, 20)) - 1
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (market_beta > 0.65) & (beta_fast < market_beta - 0.28) & (residual > 0.011) & (ratio > 1.03), stock_ids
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
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 6 * body - 7 * gap + 2 * low_wick - 2.2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (traded_shape > 52) & (day_range < atr20 * 0.83) & (daily < 0.041) & (ratio > 1.14), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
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
            np.isfinite(m_return) & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31)),
            (m_spread > date_roll(m_spread, 18) * 1.09)
            & (np.abs(m_return) < 0.025)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_return > 0)
            & (m5 < 0.002)
            & (m_body > -0.005)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
            (liquid_tape > 1.03)
            & (m5 < 0.025)
            & (m_selloff < 0.31)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((12, 12, 6, 4, 11))
    roles = np.array((0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 9, 7, 4, 7)),
        np.array((11, 10, 2, 2, 3)),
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
        np.array((9.0, 9.0, 0.058, 0.095, 9.0)),
        np.array((9.0, 9.0, 0.115, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_9f80c4ea445691(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_ca7591afb3c973(panel: PanelView) -> FeatureBatch:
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
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    ret20 = div(adj, lag(adj, 20)) - 1
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    ret2 = div(adj, lag(adj, 2)) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    m15 = date_roll(m_return, 15)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    daily_volatility = roll(daily, 20, "std")

    def branch_0():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + 0.0
        chosen = (
            liquid
            & (dollar_mean > 43000)
            & (cl < 150)
            & (ret20 < 0.52)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 9)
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
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 > 0.002) & (m_return > -0.015)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((12, 12, 6, 11))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((4, 7, 4, 7)),
        np.array((13, 13, 2, 12)),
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


def signals_ca7591afb3c973(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_3b160f9a944550(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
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
    ret6 = div(adj, lag(adj, 6)) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_open = op * factor
    m5 = date_roll(m_return, 5)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    adj_high = hi * factor
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    ret12 = div(adj, lag(adj, 12)) - 1
    atr20 = roll(day_range, 20)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    traded_shape = div(dollar_ratio, day_range + 0.012)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret20 = div(adj, lag(adj, 20)) - 1
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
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
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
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

    def branch_5():
        origin = last_stock_event_d16ff3e159da(
            (traded_shape > 52) & (day_range < atr20 * 0.83) & (daily < 0.041) & (ratio > 1.14), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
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
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            np.isfinite(m_return) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            (liquid_tape > 1.03)
            & (m5 < 0.025)
            & (m_selloff < 0.31)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 12, 12, 4, 11, 11))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((7, 9, 9, 9, 9, 7)),
        np.array((11, 13, 7, 2, 3, 3)),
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
        np.array((9.0, 9.0, 9.0, 9.0, 0.095, 9.0)),
        np.array((9.0, 9.0, 9.0, 9.0, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_3b160f9a944550(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_70a0db1386b35d(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1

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
            6 * body
            - 7 * gap
            + 2 * low_wick
            - 2.2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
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

    def branch_3():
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

    def branch_4():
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_body > 0.004)
            & (m5 < 0.005)
            & (m_up > 0.38)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((4, 12, 8, 16, 11))
    roles = np.array((0, 0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 4, 9, 4, 7)),
        np.array((5, 13, 9, 5, 12)),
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
        np.array((0.095, 9.0, 0.058, 0.095, 9.0)),
        np.array((0.14, 9.0, 0.115, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_70a0db1386b35d(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_aa8e7771f2bc2e(panel: PanelView) -> FeatureBatch:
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
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    relative_turn = div(turn, lag(roll(turn, 18), 1))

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
            + (3 * quality_trend / 10 + 1.5 * ret20 - 4 * ret6)
        )
        chosen = (
            liquid
            & board_star
            & ((ratio < 1.11) & (low_wick > 0.008) & (loc_bias > 0.01) & (location > 0.57) & (daily > -0.029))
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

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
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

    def branch_5():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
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
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (
                (m5 < -0.008) & (m_body > 0.004)
                | (np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018)
            )
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 22, 11, 11, 12, 6))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 9, 7, 7, 9, 4)),
        np.array((7, 23, 3, 12, 13, 2)),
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
        np.array((9.0, 9.0, 9.0, 9.0, 0.095, 0.035)),
        np.array((9.0, 9.0, 9.0, 9.0, 0.14, 0.09)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_aa8e7771f2bc2e(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_b41c6d61535b82(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    gap = div(op, prev) - 1
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m_body = mean_day(body, assessed)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    m15 = date_roll(m_return, 15)
    factor_change = div(factor, lag(factor, 1)) - 1
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m_gap = mean_day(gap, assessed)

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
            6 * body
            - 7 * gap
            + 2 * low_wick
            - 2.2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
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

    def branch_3():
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

    def branch_4():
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
    plays = np.stack(
        (
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_body > 0.004) & (m5 < 0.005) & (m_up > 0.38),
            (np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((6, 12, 8, 4, 12))
    roles = np.array((0, 0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 4, 7, 9, 7)),
        np.array((7, 13, 2, 2, 10)),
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


def signals_b41c6d61535b82(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_ad10bd0c16e53d(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)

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
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((4, 12, 11, 11, 11))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 9, 7, 7, 7)),
        np.array((5, 13, 3, 12, 12)),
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
        np.array((0.095, 9.0, 9.0, 9.0, 9.0)),
        np.array((0.14, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_ad10bd0c16e53d(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_ddeaf102341a52(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    upper_wick = div(hi - np.maximum(op, cl), prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)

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

    def branch_3():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close) + 0.55 * location + np.minimum(ratio, 4) * 0.08 - 2 * ret6 + 0.0
        )
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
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

    def branch_5():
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

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_body > m_gap)
            & (m_body > 0)
            & (m5 < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (liquid_tape > 1.03) & (m5 < 0.025) & (m_selloff < 0.31) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((np.abs(m_gap) < 0.007) & (m_body < 0.02)),
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((4, 22, 16, 12, 12, 6))
    roles = np.array((0, 0, 1, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 7, 4, 4, 9, 9)),
        np.array((5, 23, 5, 13, 13, 2)),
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
        np.array((0.095, 9.0, 0.095, 0.095, 9.0, 9.0)),
        np.array((0.14, 9.0, 0.14, 0.14, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_ddeaf102341a52(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_89f23784810464(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    gap = div(op, prev) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    m15 = date_roll(m_return, 15)
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_gap = mean_day(gap, assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_body = mean_day(body, assessed)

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

    def branch_2():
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

    def branch_3():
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

    def branch_4():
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 > 0.002) & (m_return > -0.015)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (liquid_tape < 1.08)
            & (m_spread > 0.018)
            & (m_return > -0.021)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((4, 3, 12, 11, 11))
    roles = np.array((0, 0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 7, 9, 7, 7)),
        np.array((5, 3, 13, 3, 12)),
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
        np.array((0.095, 0.058, 9.0, 9.0, 9.0)),
        np.array((0.14, 0.115, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_89f23784810464(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_cb48fb00515b64(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    ret2 = div(adj, lag(adj, 2)) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    atr20 = roll(day_range, 20)
    adj_high = hi * factor
    adj_low = lo * factor
    m_up = mean_day((daily > 0).astype(float), assessed)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    factor_change = div(factor, lag(factor, 1)) - 1
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))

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

    def branch_4():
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
            (
                (m5 < -0.008) & (m_body > 0.004)
                | (np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018)
            )
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((liquid_tape < 1.06) & (m_return < 0.017)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((4, 12, 6, 11, 12, 12))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 9, 7, 7, 9, 4)),
        np.array((5, 13, 2, 12, 5, 7)),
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
        np.array((0.095, 0.095, 0.035, 9.0, 0.095, 9.0)),
        np.array((0.14, 0.14, 0.09, 9.0, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_cb48fb00515b64(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_7b932d49b618c0(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    ret6 = div(adj, lag(adj, 6)) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    return_intraday = roll(body, 12)
    gap = div(op, prev) - 1
    return_overnight = roll(gap, 12)
    adr_body_gap = return_intraday - return_overnight
    low_wick = div(np.minimum(op, cl) - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    pressure_drift = roll(upper_wick - low_wick, 8)
    daily_volatility = roll(daily, 20, "std")
    adj_high = hi * factor
    adj_low = lo * factor
    slow_market_move = lag(at(m_return), 1)
    relative_lag = lag(
        div(
            roll(daily * slow_market_move, 20) - roll(daily, 20) * roll(slow_market_move, 20),
            roll(slow_market_move**2, 20) - roll(slow_market_move, 20) ** 2,
        ),
        1,
    )
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    ret2 = div(adj, lag(adj, 2)) - 1
    m15 = date_roll(m_return, 15)
    m5 = date_roll(m_return, 5)
    m_gap = mean_day(gap, assessed)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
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
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (relative_lag > 0.19) & (slow_market_move > 0.012) & (residual > 0.008) & (ratio > 1.22) & (ret6 < 0.095),
            stock_ids,
        )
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
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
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
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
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
            np.isfinite(m_return) & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31)),
            np.isfinite(m_return),
            (m5 > 0)
            & (m15 < 0.012)
            & (m_up > 0.47)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (m_limit_up > date_roll(m_limit_up, 12))
            & (m5 < 0.024)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((12, 6, 6, 12))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((7, 4, 9, 7)),
        np.array((11, 2, 3, 11)),
        roles,
        pressure,
        unusual,
    )
    phase = condition[dates]
    entry = (phase == 0) & mask_0 | (phase == 1) & mask_1 | (phase == 2) & mask_2 | (phase == 3) & mask_3
    entry = stock_episode_guard_d16ff3e159da(entry, phase, stock_ids, horizons)
    score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
    sell = form_exit_d16ff3e159da(
        entry, phase, stock_ids, op, cl, horizons, np.array((9.0, 9.0, 9.0, 0.095)), np.array((9.0, 9.0, 9.0, 0.14))
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_7b932d49b618c0(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_3c44bcba2d63a4(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    ret20 = div(adj, lag(adj, 20)) - 1
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    ret48 = div(adj, lag(adj, 48)) - 1
    quality_trend = div(ret48, daily_volatility + 0.012)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    relative_turn = div(turn, lag(roll(turn, 18), 1))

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
        priority = (
            7 * low_wick
            + 3 * loc_bias
            + 0.38 * location
            - 4 * ret6
            - 0.22 * ratio
            + (3 * quality_trend / 10 + 1.5 * ret20 - 4 * ret6)
        )
        chosen = (
            liquid
            & board_star
            & ((ratio < 1.11) & (low_wick > 0.008) & (loc_bias > 0.01) & (location > 0.57) & (daily > -0.029))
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

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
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

    def branch_5():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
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
            (
                (m5 < -0.008) & (m_body > 0.004)
                | (np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018)
            )
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (liquid_tape < 1.08)
            & (m_spread > 0.018)
            & (m_return > -0.021)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((np.abs(m_gap) < 0.007) & (m_body < 0.02)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((12, 22, 11, 12, 12, 6))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((7, 9, 7, 9, 9, 4)),
        np.array((13, 23, 3, 13, 13, 2)),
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
        np.array((9.0, 9.0, 9.0, 9.0, 0.095, 0.035)),
        np.array((9.0, 9.0, 9.0, 9.0, 0.14, 0.09)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_3c44bcba2d63a4(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_617a38ad8191a4(panel: PanelView) -> FeatureBatch:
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
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    factor = panel.column("adj_factor")
    adj = cl * factor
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
    m5 = date_roll(m_return, 5)
    m_up = mean_day((daily > 0).astype(float), assessed)
    ret20 = div(adj, lag(adj, 20)) - 1
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    daily_volatility = roll(daily, 20, "std")
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027) & ((m5 > 0.002) & (m_return > -0.015)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((6, 12, 11, 12, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 9, 7, 7, 4)),
        np.array((7, 13, 3, 8, 13)),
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


def signals_617a38ad8191a4(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_8d34586a907215(panel: PanelView) -> FeatureBatch:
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
    m_body = mean_day(body, assessed)
    gap = div(op, prev) - 1
    m_gap = mean_day(gap, assessed)
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    low_wick = div(np.minimum(op, cl) - lo, prev)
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
    m5 = date_roll(m_return, 5)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    adr_body_gap = return_intraday - return_overnight
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    upper_wick = div(hi - np.maximum(op, cl), prev)
    pressure_drift = roll(upper_wick - low_wick, 8)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    adj_high = hi * factor
    slow_market_move = lag(at(m_return), 1)
    relative_lag = lag(
        div(
            roll(daily * slow_market_move, 20) - roll(daily, 20) * roll(slow_market_move, 20),
            roll(slow_market_move**2, 20) - roll(slow_market_move, 20) ** 2,
        ),
        1,
    )
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    daily_volatility = roll(daily, 20, "std")
    ret12 = div(adj, lag(adj, 12)) - 1
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    adj_open = op * factor
    day_range = div(hi - lo, prev)
    factor_change = div(factor, lag(factor, 1)) - 1
    relative_turn = div(turn, lag(roll(turn, 18), 1))

    def branch_0():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            6 * body
            - 7 * gap
            + 2 * low_wick
            - 2.2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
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
            (relative_lag > 0.19) & (slow_market_move > 0.012) & (residual > 0.008) & (ratio > 1.22) & (ret6 < 0.095),
            stock_ids,
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_high = np.where(origin >= 0, adj_high[ix], np.nan)
        priority = (
            5 * div(adj - anchor_high, anchor_high)
            + 0.6 * location
            - 1.3 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_4():
        origin = last_stock_event_d16ff3e159da(
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_open = np.where(origin >= 0, adj_open[ix], np.nan)
        priority = (
            6 * div(adj - anchor_open, anchor_open) + 0.5 * location - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 2) & (age <= 14)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_5():
        origin = last_stock_event_d16ff3e159da(
            (factor_change > 0.004) & (factor_change < 0.4) & (day_range > 0.019), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = np.minimum(relative_turn, 4) * 0.28 + 5 * body - 2.5 * ret6 + 0.4 * location + 0.0
        chosen = (
            liquid
            & (dollar_mean > 43000)
            & (cl < 150)
            & (ret20 < 0.52)
            & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 9)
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
            (m_body > 0.004)
            & (m5 < 0.005)
            & (m_up > 0.38)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
            (m_body > m_gap) & (m_body > 0) & (m5 < 0.025) & ((m5 > 0.002) & (m_return > -0.015)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((m5 > 0.002) & (m_return > -0.015)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 11, 12, 12, 3, 12))
    roles = np.array((0, 0, 1, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((4, 7, 9, 9, 7, 9)),
        np.array((13, 5, 5, 13, 2, 13)),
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
        np.array((9.0, 9.0, 9.0, 9.0, 9.0, 9.0)),
        np.array((9.0, 9.0, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_8d34586a907215(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_531704b394d04c(panel: PanelView) -> FeatureBatch:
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
    ret6 = div(adj, lag(adj, 6)) - 1
    lo = panel.column("low")
    adj_low = lo * factor
    hi = panel.column("high")
    location = div(cl - lo, hi - lo)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    daily_volatility = roll(daily, 20, "std")
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m15 = date_roll(m_return, 15)
    m5 = date_roll(m_return, 5)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    adr_body_gap = return_intraday - return_overnight
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    upper_wick = div(hi - np.maximum(op, cl), prev)
    pressure_drift = roll(upper_wick - low_wick, 8)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret20 = div(adj, lag(adj, 20)) - 1
    slow_market_move = lag(at(m_return), 1)
    relative_lag = lag(
        div(
            roll(daily * slow_market_move, 20) - roll(daily, 20) * roll(slow_market_move, 20),
            roll(slow_market_move**2, 20) - roll(slow_market_move, 20) ** 2,
        ),
        1,
    )
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    ret2 = div(adj, lag(adj, 2)) - 1
    m_up = mean_day((daily > 0).astype(float), assessed)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    day_range = div(hi - lo, prev)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    adj_open = op * factor

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_low = np.where(origin >= 0, adj_low[ix], np.nan)
        priority = (
            9 * low_wick + 0.5 * location + 2 * body - 3 * ret6 + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.6) & (body > 0.002))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (relative_lag > 0.19) & (slow_market_move > 0.012) & (residual > 0.008) & (ratio > 1.22) & (ret6 < 0.095),
            stock_ids,
        )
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
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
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
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_open = np.where(origin >= 0, adj_open[ix], np.nan)
        priority = (
            6 * div(adj - anchor_open, anchor_open) + 0.5 * location - 2 * ret6 + (-1.25 * micro_size - 12 * turn)
        )
        chosen = (
            liquid
            & (ret6 < 0.047)
            & (ret12 > -0.28)
            & (daily < 0.11)
            & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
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
            (m15 < 0) & (m_return > -0.019) & (m_spread < 0.052) & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_body > m_gap) & (m_body > 0) & (m5 < 0.025) & ((m5 > 0.002) & (m_return > -0.015)),
            (m5 > 0)
            & (m15 < 0.012)
            & (m_up > 0.47)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 11, 6, 6, 3))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 7, 9, 7, 7)),
        np.array((8, 5, 3, 2, 2)),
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
        np.array((9.0, 9.0, 9.0, 0.058, 9.0)),
        np.array((9.0, 9.0, 9.0, 0.115, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_531704b394d04c(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_e73940e7cc4dd5(panel: PanelView) -> FeatureBatch:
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
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    daily_volatility = roll(daily, 20, "std")
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_high = hi * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1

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
            (np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025),
            (m_daily_low < date_lag(m_daily_low, 1))
            & (m5 < -0.004)
            & (m_selloff < 0.3)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((8, 6, 12, 11))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((7, 9, 9, 7)),
        np.array((2, 3, 7, 12)),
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


def signals_e73940e7cc4dd5(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_ce34d0fd487ba9(panel: PanelView) -> FeatureBatch:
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
    low_wick = div(np.minimum(op, cl) - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick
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
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    ret20 = div(adj, lag(adj, 20)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    flow_average = roll(known_flow_ratio, 7)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret12 = div(adj, lag(adj, 12)) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)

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

    def branch_2():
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

    def branch_3():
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

    def branch_4():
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

    def branch_5():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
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
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 8, 11, 11, 6, 12))
    roles = np.array((0, 0, 1, 1, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 7, 9, 9, 4, 7)),
        np.array((13, 2, 3, 3, 2, 11)),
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
        np.array((9.0, 9.0, 0.095, 9.0, 9.0, 9.0)),
        np.array((9.0, 9.0, 0.14, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_ce34d0fd487ba9(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_4ae85a29fe1f9b(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    gap = div(op, prev) - 1
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    m_gap = mean_day(gap, assessed)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)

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
            6 * body
            - 7 * gap
            + 2 * low_wick
            - 2.2 * ret6
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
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

    def branch_5():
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

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_body > 0.004) & (m5 < 0.005) & (m_up > 0.38),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((4, 12, 8, 6, 11, 6))
    roles = np.array((0, 0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 4, 9, 4, 7, 9)),
        np.array((5, 13, 9, 2, 12, 2)),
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
        np.array((0.095, 9.0, 0.058, 9.0, 9.0, 9.0)),
        np.array((0.14, 9.0, 0.115, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_4ae85a29fe1f9b(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_6ad6ec4cbf24e7(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    adj_low = lo * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m15 = date_roll(m_return, 15)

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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m5 > 0)
            & (m15 < 0.012)
            & (m_up > 0.47)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((4, 11, 6, 11, 11, 12))
    roles = np.array((0, 1, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 9, 4, 7, 7, 9)),
        np.array((5, 3, 2, 12, 12, 5)),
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
        np.array((0.095, 9.0, 9.0, 9.0, 0.095, 0.095)),
        np.array((0.14, 9.0, 9.0, 9.0, 0.14, 0.14)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_6ad6ec4cbf24e7(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_e3c4cecb940c97(panel: PanelView) -> FeatureBatch:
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
    upper_wick = div(hi - np.maximum(op, cl), prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    lo = panel.column("low")
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    location = div(cl - lo, hi - lo)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret6 = div(adj, lag(adj, 6)) - 1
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
    m5 = date_roll(m_return, 5)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    daily_volatility = roll(daily, 20, "std")
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    m15 = date_roll(m_return, 15)
    adj_high = hi * factor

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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((8, 16, 11, 6, 12))
    roles = np.array((0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 4, 7, 9, 4)),
        np.array((2, 8, 12, 2, 13)),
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


def signals_e3c4cecb940c97(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_5249e1f3135533(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    atr20 = roll(day_range, 20)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    adj_high = hi * factor
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m15 = date_roll(m_return, 15)
    factor_change = div(factor, lag(factor, 1)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret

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
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 8, 6, 11, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 9, 7, 9, 4)),
        np.array((7, 9, 2, 12, 13)),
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


def signals_5249e1f3135533(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_92b153234df7f3(panel: PanelView) -> FeatureBatch:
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
    ret6 = div(adj, lag(adj, 6)) - 1
    hi = panel.column("high")
    lo = panel.column("low")
    location = div(cl - lo, hi - lo)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    adr_body_gap = return_intraday - return_overnight
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    low_wick = div(np.minimum(op, cl) - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    pressure_drift = roll(upper_wick - low_wick, 8)
    adj_high = hi * factor
    adj_low = lo * factor
    relative_lead = lag(
        div(
            roll(lag(daily, 1) * at(m_return), 20) - roll(lag(daily, 1), 20) * roll(at(m_return), 20),
            roll(at(m_return) ** 2, 20) - roll(at(m_return), 20) ** 2,
        ),
        1,
    )
    slow_market_move = lag(at(m_return), 1)
    liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
    m5 = date_roll(m_return, 5)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    recent_resid = roll(residual, 7)
    board_spread = star_ret - cyb_ret
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    traded_shape = div(dollar_ratio, day_range + 0.012)
    flow_average = roll(known_flow_ratio, 7)
    daily_volatility = roll(daily, 20, "std")
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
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
            (relative_lead > 0.24) & (slow_market_move < 0.005) & (beta_residual > 0.022) & (dollar_ratio > 1.25),
            stock_ids,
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
            (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
        )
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
            (traded_shape > 52) & (day_range < atr20 * 0.83) & (daily < 0.041) & (ratio > 1.14), stock_ids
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
            np.isfinite(m_return) & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            np.isfinite(m_return),
            (liquid_tape > 1.03)
            & (m5 < 0.025)
            & (m_selloff < 0.31)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 6, 12, 12, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 4, 9, 4, 7)),
        np.array((11, 2, 10, 13, 5)),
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


def signals_92b153234df7f3(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_92ca72bdc7aec4(panel: PanelView) -> FeatureBatch:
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
    m_return = mean_day(daily, assessed)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    gap = div(op, prev) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    loc_bias = low_wick - upper_wick
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m15 = date_roll(m_return, 15)
    adj_high = hi * factor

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

    def branch_4():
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

    def branch_5():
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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((6, 8, 11, 12, 12, 12))
    roles = np.array((0, 0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 7, 9, 7, 9, 4)),
        np.array((7, 2, 3, 8, 5, 13)),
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
        np.array((9.0, 9.0, 9.0, 9.0, 0.095, 9.0)),
        np.array((9.0, 9.0, 9.0, 9.0, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_92ca72bdc7aec4(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_6a796673da6d2d(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_up = mean_day((daily > 0).astype(float), assessed)
    ret20 = div(adj, lag(adj, 20)) - 1
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    daily_volatility = roll(daily, 20, "std")
    micro_size = np.log1p(np.maximum(value_cap, 0))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    idio_flip = roll(beta_residual, 7)
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_high = hi * factor
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    slow_market_move = lag(at(m_return), 1)
    relative_lag = lag(
        div(
            roll(daily * slow_market_move, 20) - roll(daily, 20) * roll(slow_market_move, 20),
            roll(slow_market_move**2, 20) - roll(slow_market_move, 20) ** 2,
        ),
        1,
    )
    my_market = np.where(board_star, at(star_ret), at(cyb_ret))
    residual = daily - my_market
    m15 = date_roll(m_return, 15)
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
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
        origin = last_stock_event_d16ff3e159da(
            (idio_flip < -0.012) & (beta_residual > 0.005) & (ret6 < -0.02) & (location > 0.62), stock_ids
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

    def branch_3():
        origin = last_stock_event_d16ff3e159da(
            (np.abs(at(m_return)) < 0.007) & (market_beta < 0.65) & (beta_residual > 0.032) & (ratio > 1.15), stock_ids
        )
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
            (relative_lag > 0.19) & (slow_market_move > 0.012) & (residual > 0.008) & (ratio > 1.22) & (ret6 < 0.095),
            stock_ids,
        )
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
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_5():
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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027) & ((m5 > 0.002) & (m_return > -0.015)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_body > 0.004)
            & (m5 < 0.005)
            & (m_up > 0.38)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((m5 > 0.002) & (m_return > -0.015)),
            (m5 > 0)
            & (m15 < 0.012)
            & (m_up > 0.47)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 12, 11, 12, 6, 11))
    roles = np.array((0, 0, 0, 1, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((7, 9, 7, 7, 9, 9)),
        np.array((7, 13, 3, 10, 3, 3)),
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
        np.array((9.0, 9.0, 9.0, 0.095, 9.0, 9.0)),
        np.array((9.0, 9.0, 9.0, 0.14, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_6a796673da6d2d(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_3ef256e636cd90(panel: PanelView) -> FeatureBatch:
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
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    adj_low = lo * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    relative_turn = div(turn, lag(roll(turn, 18), 1))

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

    def branch_4():
        origin = last_stock_event_d16ff3e159da((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            np.minimum(relative_turn, 4) * 0.28
            + 5 * body
            - 2.5 * ret6
            + 0.4 * location
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((4, 11, 11, 11, 6, 12))
    roles = np.array((0, 1, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((9, 9, 7, 7, 4, 7)),
        np.array((5, 3, 3, 12, 2, 10)),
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
        np.array((0.095, 0.095, 9.0, 9.0, 0.035, 9.0)),
        np.array((0.14, 0.14, 9.0, 9.0, 0.09, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_3ef256e636cd90(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_0a3d1eaf19f545(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    low_wick = div(np.minimum(op, cl) - lo, prev)
    m_return = mean_day(daily, assessed)
    m5 = date_roll(m_return, 5)
    m_up = mean_day((daily > 0).astype(float), assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    ret20 = div(adj, lag(adj, 20)) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    mid8 = roll(adj, 8)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    known_share_ratio = div(lag(float_shares, 1), lag(total_shares, 1))
    float_delta_fraction = known_share_ratio - lag(known_share_ratio, 5)
    daily_volatility = roll(daily, 20, "std")
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    upper_wick = div(hi - np.maximum(op, cl), prev)
    loc_bias = low_wick - upper_wick

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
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

    def branch_1():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close) + 0.55 * location + np.minimum(ratio, 4) * 0.08 - 2 * ret6 + 0.0
        )
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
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
            (float_delta_fraction > 0.045) & (ret6 < 0.18) & (ratio > 1.09), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = (
            0.26 * np.minimum(dollar_ratio, 4)
            + 0.55 * location
            + 2.4 * body
            - 2.3 * ret6
            + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
        )
        chosen = (
            liquid
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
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
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((np.abs(m_gap) < 0.007) & (m_body < 0.02)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 22, 6, 12, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 9, 4, 4, 7)),
        np.array((7, 7, 2, 5, 11)),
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
        np.array((9.0, 9.0, 9.0, 0.095, 9.0)),
        np.array((9.0, 9.0, 9.0, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_0a3d1eaf19f545(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_258b988e6145d7(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    atr20 = roll(day_range, 20)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    adj_low = lo * factor
    upper_wick = div(hi - np.maximum(op, cl), prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_up = mean_day((daily > 0).astype(float), assessed)
    factor_change = div(factor, lag(factor, 1)) - 1
    m15 = date_roll(m_return, 15)
    adj_high = hi * factor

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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (np.abs(board_spread) > 0.004)
            & (np.abs(m_return) < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((4, 11, 6, 11, 12))
    roles = np.array((0, 1, 2, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 9, 9, 7, 4)),
        np.array((5, 3, 2, 12, 13)),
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
        np.array((0.095, 9.0, 9.0, 9.0, 9.0)),
        np.array((0.14, 9.0, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_258b988e6145d7(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_7ffe1e8b6830e0(panel: PanelView) -> FeatureBatch:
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
    m5 = date_roll(m_return, 5)
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    adj_low = lo * factor
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    atr20 = roll(day_range, 20)
    ret12 = div(adj, lag(adj, 12)) - 1
    micro_size = np.log1p(np.maximum(value_cap, 0))
    factor_change = div(factor, lag(factor, 1)) - 1
    cyb_ret = mean_day(daily, assessed & ~board_star)
    star_ret = mean_day(daily, assessed & board_star)
    board_spread = star_ret - cyb_ret
    m15 = date_roll(m_return, 15)
    m_up = mean_day((daily > 0).astype(float), assessed)
    adj_high = hi * factor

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
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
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

    def branch_2():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close) + 0.55 * location + np.minimum(ratio, 4) * 0.08 - 2 * ret6 + 0.0
        )
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_body > m_gap)
            & (m_body > 0)
            & (m5 < 0.025)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (liquid_tape > 1.03) & (m5 < 0.025) & (m_selloff < 0.31) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((4, 11, 12, 12, 12))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((9, 9, 4, 9, 4)),
        np.array((5, 12, 13, 5, 13)),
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
        np.array((0.095, 9.0, 0.095, 0.095, 9.0)),
        np.array((0.14, 9.0, 0.14, 0.14, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_7ffe1e8b6830e0(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_ada8158640d26f(panel: PanelView) -> FeatureBatch:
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
    ret6 = div(adj, lag(adj, 6)) - 1
    body = div(cl, op) - 1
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
    daily_volatility = roll(daily, 20, "std")
    value = panel.column("amount")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    return_intraday = roll(body, 12)
    gap = div(op, prev) - 1
    return_overnight = roll(gap, 12)
    adr_body_gap = return_intraday - return_overnight
    dollar_ratio = div(value, lag(roll(value, 20), 1))
    upper_wick = div(hi - np.maximum(op, cl), prev)
    pressure_drift = roll(upper_wick - low_wick, 8)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    ret20 = div(adj, lag(adj, 20)) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    slow_market_move = lag(at(m_return), 1)
    relative_lag = lag(
        div(
            roll(daily * slow_market_move, 20) - roll(daily, 20) * roll(slow_market_move, 20),
            roll(slow_market_move**2, 20) - roll(slow_market_move, 20) ** 2,
        ),
        1,
    )
    ret2 = div(adj, lag(adj, 2)) - 1
    m15 = date_roll(m_return, 15)
    m5 = date_roll(m_return, 5)
    m_gap = mean_day(gap, assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)
    day_range = div(hi - lo, prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    m_body = mean_day(body, assessed)
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    board_spread = star_ret - cyb_ret

    def branch_0():
        origin = last_stock_event_d16ff3e159da(
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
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
        origin = last_stock_event_d16ff3e159da(
            (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 1.5 * known_flow_ratio + 3 * low_wick - 3 * ret6 + 0.35 * location + 0.0
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (relative_lag > 0.19) & (slow_market_move > 0.012) & (residual > 0.008) & (ratio > 1.22) & (ret6 < 0.095),
            stock_ids,
        )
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
            & (roll(turn, 14) < 0.047)
            & (daily_volatility < 0.069)
            & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 10)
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

    mask_0, score_0 = branch_0()
    mask_1, score_1 = branch_1()
    mask_2, score_2 = branch_2()
    mask_3, score_3 = branch_3()
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            np.isfinite(m_return),
            (m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026),
            (m5 > 0)
            & (m15 < 0.012)
            & (m_up > 0.47)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m5 > 0) & (m15 < 0.012) & (m_up > 0.47) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
    horizons = np.array((8, 8, 6, 6, 11))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 4, 9, 7, 9)),
        np.array((2, 4, 3, 2, 12)),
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
        np.array((9.0, 9.0, 9.0, 0.058, 9.0)),
        np.array((9.0, 9.0, 9.0, 0.115, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_ada8158640d26f(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_e1d58180bc1974(panel: PanelView) -> FeatureBatch:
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
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    ret20 = div(adj, lag(adj, 20)) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    day_range = div(hi - lo, prev)
    upper_wick = div(hi - np.maximum(op, cl), prev)
    ret12 = div(adj, lag(adj, 12)) - 1
    return_intraday = roll(body, 12)
    return_overnight = roll(gap, 12)
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    m_selloff = mean_day((daily < -0.05).astype(float), assessed)
    m_up = mean_day((daily > 0).astype(float), assessed)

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
            (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.1) & (ret6 < -0.029), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close) + 0.55 * location + np.minimum(ratio, 4) * 0.08 - 2 * ret6 + 0.0
        )
        chosen = (
            liquid
            & (ratio < 4)
            & (ret20 > -0.37)
            & (ret20 < 0.41)
            & (daily < 0.135)
            & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
            & np.isfinite(priority)
            & (origin >= 0)
        )
        chosen &= (age >= 1) & (age <= 7)
        if panel.universe_eligible is not None:
            chosen &= np.asarray(panel.universe_eligible, dtype=bool)
        return (chosen, priority)

    def branch_2():
        origin = last_stock_event_d16ff3e159da(
            (np.abs(at(m_return)) < 0.007) & (market_beta < 0.65) & (beta_residual > 0.032) & (ratio > 1.15), stock_ids
        )
        ix = np.maximum(origin, 0)
        age = np.arange(panel.row_count) - origin
        anchor_close = np.where(origin >= 0, adj[ix], np.nan)
        priority = (
            5 * div(adj - anchor_close, anchor_close)
            + 0.55 * location
            + np.minimum(ratio, 4) * 0.08
            - 2 * ret6
            + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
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
        chosen &= (age >= 1) & (age <= 8)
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
            (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085), stock_ids
        )
        age = np.arange(panel.row_count) - origin
        priority = 6 * body - 7 * gap + 2 * low_wick - 2.2 * ret6 + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
        chosen = (
            liquid
            & (value_cap > 115000)
            & (value_cap < 1250000)
            & (turn < 0.1)
            & (cl < 62)
            & ((gap < -0.004) & (body > 0.014) & (daily > 0.002) & (location > 0.59))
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
    mask_4, score_4 = branch_4()
    plays = np.stack(
        (
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((m_daily_low < date_lag(m_daily_low, 1)) & (m_selloff < 0.28)),
        )
    )
    pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
    unusual = (liquid_tape > 1.2) & (m_return < 0.014) & (m_body > m_gap)
    horizons = np.array((16, 22, 12, 6, 4))
    roles = np.array((0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4),
        dates,
        plays,
        np.array((7, 9, 9, 7, 4)),
        np.array((17, 7, 13, 2, 2)),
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
        np.array((9.0, 9.0, 9.0, 0.058, 0.095)),
        np.array((9.0, 9.0, 9.0, 0.115, 0.14)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_e1d58180bc1974(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_14dbf0f1a3418b(panel: PanelView) -> FeatureBatch:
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
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    flow_average = roll(known_flow_ratio, 7)
    low_wick = div(np.minimum(op, cl) - lo, prev)
    factor = panel.column("adj_factor")
    adj = cl * factor
    ret6 = div(adj, lag(adj, 6)) - 1
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    m_return = mean_day(daily, assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    m5 = date_roll(m_return, 5)
    m_up = mean_day((daily > 0).astype(float), assessed)
    ratio = div(vol, lag(roll(vol, 20), 1))
    ret20 = div(adj, lag(adj, 20)) - 1
    adj_low = lo * factor
    trough20 = lag(roll(adj_low, 20, "min"), 1)
    ret2 = div(adj, lag(adj, 2)) - 1
    daily_volatility = roll(daily, 20, "std")
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
    day_range = div(hi - lo, prev)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    atr20 = roll(day_range, 20)
    ret12 = div(adj, lag(adj, 12)) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
        age = np.arange(panel.row_count) - origin
        priority = (
            1.5 * known_flow_ratio
            + 3 * low_wick
            - 3 * ret6
            + 0.35 * location
            + (4 * beta_residual - 2.3 * np.clip(market_beta, -0.3, 2.5) - 3 * ret6)
        )
        chosen = (
            liquid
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

    def branch_3():
        origin = last_stock_event_d16ff3e159da(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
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

    def branch_4():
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

    def branch_5():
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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            (m_body > 0.004) & (m5 < 0.005) & (m_up > 0.38) & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024) & ((m5 > 0.002) & (m_return > -0.015)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            (m_return > 0) & (m5 < 0.002) & (m_body > -0.005),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((22, 12, 8, 12, 11, 12))
    roles = np.array((0, 0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((4, 9, 9, 9, 7, 9)),
        np.array((23, 13, 9, 13, 12, 5)),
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
        np.array((9.0, 9.0, 0.058, 0.035, 9.0, 0.095)),
        np.array((9.0, 9.0, 0.115, 0.09, 9.0, 0.14)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_14dbf0f1a3418b(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_750d27196c5e99(panel: PanelView) -> FeatureBatch:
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
    day_range = div(hi - lo, prev)
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
    adj_open = op * factor
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    atr20 = roll(day_range, 20)
    micro_size = np.log1p(np.maximum(value_cap, 0))
    adj_low = lo * factor
    factor_change = div(factor, lag(factor, 1)) - 1
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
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
    plays = np.stack(
        (
            ((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001) | (m_up > 0.79) & (m5 < 0.003))
            & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022)),
            (m_limit_up > date_roll(m_limit_up, 12))
            & (m5 < 0.024)
            & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_up > 0.53)
            & (m_return > -0.005)
            & (m5 < 0.027)
            & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018)),
        )
    )
    pressure = (m5 < -0.002) | (m_selloff > 0.125)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((6, 12, 11, 12))
    roles = np.array((0, 0, 1, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3),
        dates,
        plays,
        np.array((9, 9, 7, 7)),
        np.array((7, 13, 3, 10)),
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


def signals_750d27196c5e99(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


def features_8e7e1e55ae7b7e(panel: PanelView) -> FeatureBatch:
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
    floor = panel.column("down_limit")
    touched_down = (lo <= floor + 1e-06) & (floor < prev * 0.935)
    factor = panel.column("adj_factor")
    adj = cl * factor
    adj_low = lo * factor
    low_wick = div(np.minimum(op, cl) - lo, prev)
    ret6 = div(adj, lag(adj, 6)) - 1
    code = panel.column("stock_code")
    board_star = prefix_mask_d16ff3e159da(code, "688")
    dollar_mean = roll(value, 20)
    stock_name = panel.column("stock_name")
    regular = normal_names_d16ff3e159da(stock_name)
    liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
    total_shares = panel.column("total_share")
    value_cap = cl * total_shares
    micro_size = np.log1p(np.maximum(value_cap, 0))
    float_shares = panel.column("float_share")
    turn = div(vol, float_shares * 10000)
    m_return = mean_day(daily, assessed)
    market_beta = lag(
        div(
            roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
            roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
        ),
        1,
    )
    beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
    ratio = div(vol, lag(roll(vol, 20), 1))
    cash_flow = panel.column("net_mf_amount")
    known_flow_ratio = lag(div(cash_flow * 10, value), 1)
    gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
    m5 = date_roll(m_return, 5)
    m_sq = mean_day(daily * daily, assessed)
    m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
    adj_high = hi * factor
    day_range = div(hi - lo, prev)
    price_weighted = div(value * 1000, vol) * factor
    dist_vwap = div(adj, price_weighted) - 1
    ceiling = panel.column("up_limit")
    closed_up = (cl >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    touched_up = (hi >= ceiling - 1e-06) & (ceiling > prev * 1.065)
    m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
    m_up = mean_day((daily > 0).astype(float), assessed)
    locked_up = closed_up & (hi - lo <= 0.011)
    prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
    atr20 = roll(day_range, 20)
    factor_change = div(factor, lag(factor, 1)) - 1
    float_change = div(float_shares, lag(float_shares, 1)) - 1
    daily_volatility = roll(daily, 20, "std")
    relative_turn = div(turn, lag(roll(turn, 18), 1))
    ret12 = div(adj, lag(adj, 12)) - 1

    def branch_0():
        origin = last_stock_event_d16ff3e159da(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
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
        origin = last_stock_event_d16ff3e159da((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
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

    def branch_3():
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

    def branch_4():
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

    def branch_5():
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
    mask_4, score_4 = branch_4()
    mask_5, score_5 = branch_5()
    plays = np.stack(
        (
            np.isfinite(m_return),
            (np.abs(gap_flow_ratio) < 0.019)
            & (np.abs(m_gap) < 0.013)
            & (m5 < 0.021)
            & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15)),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_up > 0.3) & (m_up < 0.75) & (m_return > -0.018)),
            (liquid_tape < 1.08) & (m_spread > 0.018) & (m_return > -0.021),
            (m_limit_break > date_roll(m_limit_break, 12))
            & (m_return > -0.026)
            & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024)),
            np.isfinite(m_return) & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9)),
        )
    )
    pressure = (liquid_tape < 1.02) & (m_body < 0.008)
    unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
    horizons = np.array((12, 16, 8, 11, 11, 12))
    roles = np.array((0, 0, 0, 1, 2, 2))
    condition = pick_many_d16ff3e159da(
        (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
        dates,
        plays,
        np.array((4, 9, 9, 7, 7, 7)),
        np.array((13, 8, 9, 3, 12, 13)),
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
        np.array((9.0, 9.0, 0.058, 9.0, 9.0, 9.0)),
        np.array((9.0, 9.0, 0.115, 9.0, 9.0, 9.0)),
    )
    return FeatureBatch(
        columns={
            "event_entry": entry,
            "event_exit": sell,
            "event_priority": np.where(entry, score, 0.0),
            "event_phase": phase,
        }
    )


def signals_8e7e1e55ae7b7e(panel: PanelView) -> SignalBatch:
    entry = panel.column("event_entry").copy()
    sell = panel.column("event_exit") & ~entry
    return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})


SETUPS = MappingProxyType(
    {
        "6eb9285638a7ec": (
            features_6eb9285638a7ec,
            signals_6eb9285638a7ec,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_ec075258b4",
                "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后成交额冲量并守高位与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与涨停盘中打开后早盘缺口发生反转与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_6eb9285638a7ec", "signals_6eb9285638a7ec"),
        ),
        "656cc4656f6a70": (
            features_656cc4656f6a70,
            signals_656cc4656f6a70,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_f0495c78f8",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后收回冲击开盘价与首次收盘封板后价幅与筹码收敛与涨停盘中打开后早盘缺口发生反转与下影试探被回收后主动换手重新扩张与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_656cc4656f6a70", "signals_656cc4656f6a70"),
        ),
        "135357dca55d40": (
            features_135357dca55d40,
            signals_135357dca55d40,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_63989fe908",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后收回冲击开盘价与首次收盘封板后价幅与筹码收敛与涨停盘中打开后早盘缺口发生反转与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_135357dca55d40", "signals_135357dca55d40"),
        ),
        "954c8662fcfaf7": (
            features_954c8662fcfaf7,
            signals_954c8662fcfaf7,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_6712372b48",
                "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后价幅与筹码收敛与破位失衡后连续两收上移与资金先流入价格停滞后滞后资金与收盘方向一致与流通数量台阶后成交额冲量并守高位与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_954c8662fcfaf7", "signals_954c8662fcfaf7"),
        ),
        "d69f23fad71e0d": (
            features_d69f23fad71e0d,
            signals_d69f23fad71e0d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_91a7235de0",
                "hypothesis": "放量长阴后滞后资金转向承接与异常买量推升后滞后资金与收盘方向一致与流通数量台阶后成交额冲量并守高位与大振幅无方向争夺后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_d69f23fad71e0d", "signals_d69f23fad71e0d"),
        ),
        "b7f62a30832e7d": (
            features_b7f62a30832e7d,
            signals_b7f62a30832e7d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_63a4204552",
                "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后成交额冲量并守高位与低开折价冲击后成交均价回归上方与首次收盘封板后短均线斜率走出回落与流通数量台阶后成交额冲量并守高位与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_b7f62a30832e7d", "signals_b7f62a30832e7d"),
        ),
        "b27a2c9fe8332f": (
            features_b27a2c9fe8332f,
            signals_b27a2c9fe8332f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_d957fd9997",
                "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与隔夜需求与日内派发背离后成交均价回归上方与首次收盘封板后短均线斜率走出回落与个股先于板块触发成交冲量后穿越事件最高价与隔夜折价累积而日内收回后滞后资金转向承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_b27a2c9fe8332f", "signals_b27a2c9fe8332f"),
        ),
        "9f80c4ea445691": (
            features_9f80c4ea445691,
            signals_9f80c4ea445691,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_4dbdeb65b8",
                "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与系统性贝塔收缩后穿越事件最高价与涨停盘中打开后早盘缺口发生反转与隔夜折价累积而日内收回后早盘缺口发生反转与高成交与低振幅并存后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_9f80c4ea445691", "signals_9f80c4ea445691"),
        ),
        "ca7591afb3c973": (
            features_ca7591afb3c973,
            signals_ca7591afb3c973,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_f426a26252",
                "hypothesis": "跌停附近的卖压扩张后成交均价回归上方与低开折价冲击后连续两收上移与首次收盘封板后短均线斜率走出回落与流通数量台阶后成交额冲量并守高位。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_ca7591afb3c973", "signals_ca7591afb3c973"),
        ),
        "3b160f9a944550": (
            features_3b160f9a944550,
            signals_3b160f9a944550,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_27f2588355",
                "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与低开折价冲击后收回冲击开盘价与异常买量推升后穿越事件最高价与隔夜折价累积而日内收回后早盘缺口发生反转与大振幅无方向争夺后价幅与筹码收敛与高成交与低振幅并存后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_3b160f9a944550", "signals_3b160f9a944550"),
        ),
        "70a0db1386b35d": (
            features_70a0db1386b35d,
            signals_70a0db1386b35d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_4216da92c1",
                "hypothesis": "放量长阴后滞后资金转向承接与跌停附近的卖压扩张后早盘缺口发生反转与低开折价冲击后成交均价回归上方与异常买量推升后滞后资金与收盘方向一致与流通数量台阶后成交额冲量并守高位。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_70a0db1386b35d", "signals_70a0db1386b35d"),
        ),
        "aa8e7771f2bc2e": (
            features_aa8e7771f2bc2e,
            signals_aa8e7771f2bc2e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_62a3d115b2",
                "hypothesis": "放量长阴后滞后资金转向承接与破位失衡后缩量后盘中承接与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与下影试探被回收后前收重新站稳与大振幅无方向争夺后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_aa8e7771f2bc2e", "signals_aa8e7771f2bc2e"),
        ),
        "b41c6d61535b82": (
            features_b41c6d61535b82,
            signals_b41c6d61535b82,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_6760d26c45",
                "hypothesis": "放量长阴后滞后资金转向承接与跌停附近的卖压扩张后早盘缺口发生反转与高开需求消退后价幅与筹码收敛与资金先流入价格停滞后滞后资金与收盘方向一致与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_b41c6d61535b82", "signals_b41c6d61535b82"),
        ),
        "ad10bd0c16e53d": (
            features_ad10bd0c16e53d,
            signals_ad10bd0c16e53d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_c8b5266d9b",
                "hypothesis": "放量长阴后滞后资金转向承接与破位失衡后连续两收上移与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与下影试探被回收后事件低位失而复得。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_ad10bd0c16e53d", "signals_ad10bd0c16e53d"),
        ),
        "ddeaf102341a52": (
            features_ddeaf102341a52,
            signals_ddeaf102341a52,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_13cbd2d8b9",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后相对板块弱化结束与异常买量推升后滞后资金与收盘方向一致与首次收盘封板后前收重新站稳与流通数量台阶后成交额冲量并守高位与涨停盘中打开后早盘缺口发生反转。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_ddeaf102341a52", "signals_ddeaf102341a52"),
        ),
        "89f23784810464": (
            features_89f23784810464,
            signals_89f23784810464,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_9818cc584d",
                "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后成交额冲量并守高位与破位失衡后连续两收上移与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_89f23784810464", "signals_89f23784810464"),
        ),
        "cb48fb00515b64": (
            features_cb48fb00515b64,
            signals_cb48fb00515b64,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_36d112d298",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后连续两收上移与资金先流入价格停滞后穿越事件最高价与下影试探被回收后事件低位失而复得与大振幅无方向争夺后价幅与筹码收敛与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_cb48fb00515b64", "signals_cb48fb00515b64"),
        ),
        "7b932d49b618c0": (
            features_7b932d49b618c0,
            signals_7b932d49b618c0,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_8b44425831",
                "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与隔夜需求与日内派发背离后收回事件中点与板块先涨后个股放量后连续两收上移与隔夜折价累积而日内收回后滞后资金转向承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_7b932d49b618c0", "signals_7b932d49b618c0"),
        ),
        "3c44bcba2d63a4": (
            features_3c44bcba2d63a4,
            signals_3c44bcba2d63a4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_f24c8e7719",
                "hypothesis": "放量长阴后成交均价回归上方与破位失衡后缩量后盘中承接与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与下影试探被回收后前收重新站稳与大振幅无方向争夺后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_3c44bcba2d63a4", "signals_3c44bcba2d63a4"),
        ),
        "617a38ad8191a4": (
            features_617a38ad8191a4,
            signals_617a38ad8191a4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_fcaf5271d0",
                "hypothesis": "放量长阴后前收重新站稳与破位失衡后连续两收上移与首次收盘封板后价幅与筹码收敛与流通数量台阶后缩量后盘中承接与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_617a38ad8191a4", "signals_617a38ad8191a4"),
        ),
        "8d34586a907215": (
            features_8d34586a907215,
            signals_8d34586a907215,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_85e22e7e7e",
                "hypothesis": "跌停附近的卖压扩张后早盘缺口发生反转与隔夜需求与日内派发背离后成交均价回归上方与异常买量推升后穿越事件最高价与板块先涨后个股放量后穿越事件最高价与隔夜折价累积而日内收回后收回冲击开盘价与除权价格重置后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_8d34586a907215", "signals_8d34586a907215"),
        ),
        "531704b394d04c": (
            features_531704b394d04c,
            signals_531704b394d04c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_f3e7197a5a",
                "hypothesis": "低贝塔个股出现异常卖压后事件低位失而复得与隔夜需求与日内派发背离后成交均价回归上方与板块先涨后个股放量后连续两收上移与涨停盘中打开后早盘缺口发生反转与隔夜折价累积而日内收回后收回冲击开盘价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_531704b394d04c", "signals_531704b394d04c"),
        ),
        "e73940e7cc4dd5": (
            features_e73940e7cc4dd5,
            signals_e73940e7cc4dd5,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_492d2ab561",
                "hypothesis": "高开需求消退后价幅与筹码收敛与超出预期的个股抛压后相对板块弱化结束与异常买量推升后穿越事件最高价与流通数量台阶后成交额冲量并守高位。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_e73940e7cc4dd5", "signals_e73940e7cc4dd5"),
        ),
        "ce34d0fd487ba9": (
            features_ce34d0fd487ba9,
            signals_ce34d0fd487ba9,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_8f690d530e",
                "hypothesis": "放量长阴后缩量后盘中承接与高开需求消退后价幅与筹码收敛与资金先流入价格停滞后成交均价回归上方与异常买量推升后价幅与筹码收敛与首次收盘封板后短均线斜率走出回落与大振幅无方向争夺后成交额冲量并守高位。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_ce34d0fd487ba9", "signals_ce34d0fd487ba9"),
        ),
        "4ae85a29fe1f9b": (
            features_4ae85a29fe1f9b,
            signals_4ae85a29fe1f9b,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_6dc3286b86",
                "hypothesis": "放量长阴后滞后资金转向承接与跌停附近的卖压扩张后早盘缺口发生反转与低开折价冲击后成交均价回归上方与首次收盘封板后短均线斜率走出回落与流通数量台阶后成交额冲量并守高位与涨停盘中打开后早盘缺口发生反转。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_4ae85a29fe1f9b", "signals_4ae85a29fe1f9b"),
        ),
        "6ad6ec4cbf24e7": (
            features_6ad6ec4cbf24e7,
            signals_6ad6ec4cbf24e7,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_02b82c3ad7",
                "hypothesis": "放量长阴后滞后资金转向承接与异常买量推升后价幅与筹码收敛与首次收盘封板后短均线斜率走出回落与流通数量台阶后成交额冲量并守高位与下影试探被回收后主动换手重新扩张与大振幅无方向争夺后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_6ad6ec4cbf24e7", "signals_6ad6ec4cbf24e7"),
        ),
        "e3c4cecb940c97": (
            features_e3c4cecb940c97,
            signals_e3c4cecb940c97,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_1e74094af8",
                "hypothesis": "高开需求消退后价幅与筹码收敛与异常买量推升后滞后资金与收盘方向一致与流通数量台阶后成交额冲量并守高位与涨停盘中打开后早盘缺口发生反转与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_e3c4cecb940c97", "signals_e3c4cecb940c97"),
        ),
        "5249e1f3135533": (
            features_5249e1f3135533,
            signals_5249e1f3135533,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_68bfa8d91d",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后滞后资金转向承接与资金先流入价格停滞后穿越事件最高价与下影试探被回收后主动换手重新扩张与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_5249e1f3135533", "signals_5249e1f3135533"),
        ),
        "92b153234df7f3": (
            features_92b153234df7f3,
            signals_92b153234df7f3,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_3e891a935a",
                "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与隔夜需求与日内派发背离后收回事件中点与个股先于板块触发成交冲量后穿越事件最高价与流通数量台阶后相对板块弱化结束与高成交与低振幅并存后滞后资金转向承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
                ],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_92b153234df7f3", "signals_92b153234df7f3"),
        ),
        "92ca72bdc7aec4": (
            features_92ca72bdc7aec4,
            signals_92ca72bdc7aec4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_d0e4ae6d0e",
                "hypothesis": "放量长阴后滞后资金转向承接与高开需求消退后价幅与筹码收敛与异常买量推升后价幅与筹码收敛与流通数量台阶后缩量后盘中承接与大振幅无方向争夺后价幅与筹码收敛与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_92ca72bdc7aec4", "signals_92ca72bdc7aec4"),
        ),
        "6a796673da6d2d": (
            features_6a796673da6d2d,
            signals_6a796673da6d2d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_ce167c1f6b",
                "hypothesis": "放量长阴后前收重新站稳与破位失衡后连续两收上移与负向残差累积后收盘止跌后收回事件中点与大盘中性时的逆向个股冲量后短均线斜率走出回落与板块先涨后个股放量后连续两收上移与大振幅无方向争夺后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_6a796673da6d2d", "signals_6a796673da6d2d"),
        ),
        "3ef256e636cd90": (
            features_3ef256e636cd90,
            signals_3ef256e636cd90,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_4204d99039",
                "hypothesis": "放量长阴后滞后资金转向承接与资金先流入价格停滞后成交均价回归上方与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与大振幅无方向争夺后主动换手重新扩张与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_3ef256e636cd90", "signals_3ef256e636cd90"),
        ),
        "0a3d1eaf19f545": (
            features_0a3d1eaf19f545,
            signals_0a3d1eaf19f545,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_db1da65bc1",
                "hypothesis": "放量长阴后前收重新站稳与低贝塔个股出现异常卖压后前收重新站稳与首次收盘封板后短均线斜率走出回落与可流通比例发生跳变后成交额冲量并守高位与流通数量台阶后缩量后盘中承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_0a3d1eaf19f545", "signals_0a3d1eaf19f545"),
        ),
        "258b988e6145d7": (
            features_258b988e6145d7,
            signals_258b988e6145d7,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_fffca77b53",
                "hypothesis": "放量长阴后滞后资金转向承接与异常买量推升后价幅与筹码收敛与涨停盘中打开后早盘缺口发生反转与下影试探被回收后事件低位失而复得与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_258b988e6145d7", "signals_258b988e6145d7"),
        ),
        "7ffe1e8b6830e0": (
            features_7ffe1e8b6830e0,
            signals_7ffe1e8b6830e0,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_be17865567",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后事件低位失而复得与首次收盘封板后前收重新站稳与大振幅无方向争夺后价幅与筹码收敛与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_7ffe1e8b6830e0", "signals_7ffe1e8b6830e0"),
        ),
        "ada8158640d26f": (
            features_ada8158640d26f,
            signals_ada8158640d26f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_5988b35ca7",
                "hypothesis": "低贝塔个股出现异常卖压后相对板块弱化结束与隔夜需求与日内派发背离后滞后资金转向承接与板块先涨后个股放量后连续两收上移与涨停盘中打开后早盘缺口发生反转与下影试探被回收后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_ada8158640d26f", "signals_ada8158640d26f"),
        ),
        "e1d58180bc1974": (
            features_e1d58180bc1974,
            signals_e1d58180bc1974,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_46574dfa47",
                "hypothesis": "放量长阴后成交均价回归上方与低贝塔个股出现异常卖压后前收重新站稳与大盘中性时的逆向个股冲量后前收重新站稳与涨停盘中打开后早盘缺口发生反转与隔夜折价累积而日内收回后早盘缺口发生反转。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_e1d58180bc1974", "signals_e1d58180bc1974"),
        ),
        "14dbf0f1a3418b": (
            features_14dbf0f1a3418b,
            signals_14dbf0f1a3418b,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_b9bccc37b9",
                "hypothesis": "跌停附近的卖压扩张后滞后资金转向承接与破位失衡后连续两收上移与低开折价冲击后成交均价回归上方与首次收盘封板后主动换手重新扩张与流通数量台阶后成交额冲量并守高位与大振幅无方向争夺后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_14dbf0f1a3418b", "signals_14dbf0f1a3418b"),
        ),
        "750d27196c5e99": (
            features_750d27196c5e99,
            signals_750d27196c5e99,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_50179bd4c4",
                "hypothesis": "放量长阴后滞后资金转向承接与低开折价冲击后收回冲击开盘价与首次收盘封板后价幅与筹码收敛与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_750d27196c5e99", "signals_750d27196c5e99"),
        ),
        "8e7e1e55ae7b7e": (
            features_8e7e1e55ae7b7e,
            signals_8e7e1e55ae7b7e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct89_stages_47346659a4",
                "hypothesis": "跌停附近的卖压扩张后事件低位失而复得与超出预期的个股抛压后收回事件中点与低开折价冲击后成交均价回归上方与首次收盘封板后价幅与筹码收敛与流通数量台阶后成交额冲量并守高位与除权价格重置后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
            ("features_8e7e1e55ae7b7e", "signals_8e7e1e55ae7b7e"),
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
