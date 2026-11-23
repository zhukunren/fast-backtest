"""Self-contained 3×3 daily signal research. Each assembly owns its stock and market rules."""

from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "distinct100_3x3_pilot",
    "description": "Deterministic daily stock/market event rules on 3x3 cash slots.",
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "extra_price_columns"],
    "choices": {
        "setup": [
            "board_spread_c651f806a178",
            "board_spread_4f21cd7777f2",
            "board_spread_6f149f6c194a",
            "overnight_c6cd1608a922",
            "overnight_5342177de893",
            "overnight_544f5738372c",
            "volterm_6abb69710da4",
            "volterm_bc03816f1dc5",
            "volterm_6e68814ec15c",
            "new_listing_afd198b50832",
            "new_listing_7ffec4b12fd0",
            "new_listing_0070c5241b31",
            "serial_b059c565a3d8",
            "serial_581d7682c0d1",
            "range_skew_b7deb99adb80",
            "range_skew_e24828ea4f38",
            "range_skew_6108a0264f62",
            "psych_price_1ae267085450",
            "psych_price_98ec353fd5d1",
            "psych_price_f6d8902e0e32",
        ]
    },
    "parameter_grid": {},
}


DEFAULT_SELECTION = {"setup": "board_spread_c651f806a178"}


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
        "float_share",
        "pre_close",
        "stock_name",
    ],
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}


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


def _prior_mean(values, days):
    return pd.Series(values).shift(1).rolling(days, min_periods=days).mean().to_numpy()


def _indicator(condition, observed):
    return np.where(np.isfinite(observed), condition, np.nan)


def _date_lag(values, days):
    return pd.Series(values).shift(days).to_numpy()


def features_board_spread_c651f806a178(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    star = pd.Series(panel.column("stock_code"), dtype="string").str.startswith("688", na=False).to_numpy(dtype=bool)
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
    m_body = _date_average(dates, sample, body)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    market_first = (np.abs(board_daily) > 0.006) & (board_daily * board_diff < 0)
    setup_first = (star == (board_daily[dates] > 0)) & (ret5 < 0.18) & (loc > 0.62)
    rank_first = relative_board - 0.35 * ret5 + 0.3 * body
    market_second = (np.abs(board_daily) > 0.01) & (m_body > 0.005)
    setup_second = (star == (board_diff[dates] < 0)) & (ret5 < 0.09) & (vol_ratio < 1.6)
    rank_second = -turn - 1.5 * ret5 - vol20
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 19)
    event_type = _select_event_type(days_first, days_second, 26, 18)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 18)
    exit_event = same_stock & (rows - origin >= max_age)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_board_spread_c651f806a178(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_board_spread_4f21cd7777f2(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    star = pd.Series(panel.column("stock_code"), dtype="string").str.startswith("688", na=False).to_numpy(dtype=bool)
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
    market_first = (np.abs(board_daily) > 0.006) & (board_daily * board_diff < 0)
    setup_first = (star == (board_daily[dates] > 0)) & (ret5 < 0.18) & (loc > 0.62)
    rank_first = relative_board - 0.35 * ret5 + 0.3 * body
    market_second = (np.abs(board_daily) > 0.016) & (m_ret5 < 0.015)
    setup_second = (star == (board_diff[dates] > 0)) & (ret20 > 0) & (r < 0.1)
    rank_second = safe_divide(ret20, vol20 + 0.015) - 5 * ret3
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 32)
    event_type = _select_event_type(days_first, days_second, 26, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.11)
    loss_limit = np.where(first_origin, np.inf, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_board_spread_4f21cd7777f2(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_board_spread_6f149f6c194a(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    star = pd.Series(panel.column("stock_code"), dtype="string").str.startswith("688", na=False).to_numpy(dtype=bool)
    growth_r = _date_average(dates, sample, np.where(~star, r, np.nan))
    star_r = _date_average(dates, sample, np.where(star, r, np.nan))
    board_daily = star_r - growth_r
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    growth_strength = _date_average(dates, sample, np.where(~star, ret5, np.nan))
    star_strength = _date_average(dates, sample, np.where(star, ret5, np.nan))
    board_diff = star_strength - growth_strength
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    relative_board = r - np.where(star, star_r[dates], growth_r[dates])
    market_first = (np.abs(board_daily) > 0.016) & (m_ret5 < 0.015)
    setup_first = (star == (board_diff[dates] > 0)) & (ret20 > 0) & (r < 0.1)
    rank_first = safe_divide(ret20, vol20 + 0.015) - 5 * ret3
    market_second = (np.abs(board_daily) > 0.006) & (board_daily * board_diff < 0)
    setup_second = (star == (board_daily[dates] > 0)) & (ret5 < 0.18) & (loc > 0.62)
    rank_second = relative_board - 0.35 * ret5 + 0.3 * body
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 32)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 39)
    event_type = _select_event_type(days_first, days_second, 31, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.11, np.inf)
    loss_limit = np.where(first_origin, 0.15, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_board_spread_6f149f6c194a(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_overnight_c6cd1608a922(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    gap = safe_divide(open_price, prev) - 1
    m_spread = _date_average(dates, sample, gap - body)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (np.abs(m_spread) > 0.017) & (m_ret5 < 0.01)
    setup_first = (accum_overnight < 0.012) & (gap < 0.018) & (vol_ratio < 1.5)
    rank_first = -turn5 - 0.65 * ret5 - accum_overnight
    market_second = (np.abs(m_spread) > 0.017) & (m_spread * _prior_mean(m_spread, 4) < 0)
    setup_second = (accum_overnight > 0.003) & (r < 0.045) & (ret5 < 0.07)
    rank_second = accum_overnight - 0.3 * ret5 - turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 11)
    event_type = _select_event_type(days_first, days_second, 31, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((gap > 0.02) | (body > 0.045))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.11, np.inf)
    loss_limit = np.where(first_origin, 0.15, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_overnight_c6cd1608a922(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_overnight_5342177de893(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    gap = safe_divide(open_price, prev) - 1
    m_overnight = _date_average(dates, sample, gap)
    m_spread = _date_average(dates, sample, gap - body)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    market_first = (np.abs(m_spread) > 0.017) & (m_overnight * _prior_mean(m_body, 5) < 0)
    setup_first = (accum_overnight > 0.003) & (r < 0.045) & (ret5 < 0.07)
    rank_first = accum_overnight - 0.3 * ret5 - turn
    market_second = (_prior_mean(m_body, 5) < -0.004) & (m_overnight > 0.005)
    setup_second = (gap < 0) & (body > 0) & (loc > 0.55)
    rank_second = -gap - 0.5 * ret3 - 2 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 39)
    event_type = _select_event_type(days_first, days_second, 22, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((gap > 0.02) | (body > 0.045))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.095, np.inf)
    loss_limit = np.where(first_origin, 0.15, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_overnight_5342177de893(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_overnight_544f5738372c(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    gap = safe_divide(open_price, prev) - 1
    m_spread = _date_average(dates, sample, gap - body)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_body = _date_average(dates, sample, body)
    m_overnight = _date_average(dates, sample, gap)
    market_first = (np.abs(m_spread) > 0.017) & (m_spread * _prior_mean(m_spread, 4) < 0)
    setup_first = (accum_overnight > 0.003) & (r < 0.045) & (ret5 < 0.07)
    rank_first = accum_overnight - 0.3 * ret5 - turn
    market_second = (np.abs(m_spread) > 0.017) & (m_overnight * _prior_mean(m_body, 5) < 0)
    setup_second = (stock_rolling(gap, ids, 5) < 0) & (body > 0) & (ret5 < 0.18)
    rank_second = stock_rolling(body, ids, 5) - stock_rolling(gap, ids, 5) + 0.3 * body
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 32)
    event_type = _select_event_type(days_first, days_second, 10, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((gap > 0.02) | (body > 0.045))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_overnight_544f5738372c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_volterm_6abb69710da4(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    m_return = _date_average(dates, sample, r)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    m_volterm = _date_average(dates, sample, _indicator(vol5 > vol20 * 1.3, vol20 + vol5))
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    true_range = np.maximum(range_day, np.abs(gap))
    compress = safe_divide(stock_rolling(true_range, ids, 4), stock_rolling(true_range, ids, 30))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    downrisk = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 20))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (m_volterm > 0.11) & (m_return < -0.015)
    setup_first = (compress < 0.82) & (vol_ratio < 1.55) & (ret5 < 0.065)
    rank_first = -compress - 2 * ret5 - 2 * vol20
    market_second = m_volterm > 0.28
    setup_second = (vol5 < vol20 * 1.2) & (ret3 < 0.055) & (vol_ratio < 1.5)
    rank_second = -turn5 - ret5 - 2 * downrisk
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 12)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 27)
    event_type = _select_event_type(days_first, days_second, 8, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 8, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_volterm_6abb69710da4(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_volterm_bc03816f1dc5(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    m_volterm = _date_average(dates, sample, _indicator(vol5 > vol20 * 1.3, vol20 + vol5))
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    downrisk = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 20))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    true_range = np.maximum(range_day, np.abs(gap))
    compress = safe_divide(stock_rolling(true_range, ids, 4), stock_rolling(true_range, ids, 30))
    market_first = m_volterm > 0.28
    setup_first = (vol5 < vol20 * 1.2) & (ret3 < 0.055) & (vol_ratio < 1.5)
    rank_first = -turn5 - ret5 - 2 * downrisk
    market_second = (m_volterm > 0.11) & (m_return < -0.015)
    setup_second = (compress < 0.82) & (vol_ratio < 1.55) & (ret5 < 0.065)
    rank_second = -compress - 2 * ret5 - 2 * vol20
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 27)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 12)
    event_type = _select_event_type(days_first, days_second, 26, 8)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 8)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_volterm_bc03816f1dc5(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_volterm_6e68814ec15c(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    m_volterm = _date_average(dates, sample, _indicator(vol5 > vol20 * 1.3, vol20 + vol5))
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    true_range = np.maximum(range_day, np.abs(gap))
    compress = safe_divide(stock_rolling(true_range, ids, 4), stock_rolling(true_range, ids, 30))
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    downrisk = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 20))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (m_volterm > 0.11) & (m_ret5 < -0.035)
    setup_first = (compress < 0.82) & (vol_ratio < 1.55) & (ret5 < 0.065)
    rank_first = -compress - 2 * ret5 - 2 * vol20
    market_second = m_volterm > 0.28
    setup_second = (vol5 < vol20 * 1.2) & (ret3 < 0.055) & (vol_ratio < 1.5)
    rank_second = -turn5 - ret5 - 2 * downrisk
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 12)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 7)
    event_type = _select_event_type(days_first, days_second, 8, 6)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 8, 6)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_volterm_6e68814ec15c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_new_listing_afd198b50832(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret20 = _date_average(dates, sample, ret20)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    debut = _indicator((r > 0.28) & ~np.isfinite(stock_shift(close, ids, 5)), r)
    recent_debut = stock_rolling(debut, ids, 45, mode="max", min_periods=5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_return = _date_average(dates, sample, r)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    market_first = (m_ret20 > -0.04) & (m_ret5 < 0.025)
    setup_first = (recent_debut > 0) & (ret5 < 0.1) & (vol_ratio < 1.25) & (loc > 0.48)
    rank_first = -ret5 - turn
    market_second = m_return > 0.014
    setup_second = (recent_debut > 0) & (r > 0.007) & (loc > 0.6) & (ret5 < 0.18)
    rank_second = body - 0.35 * ret5 - 0.5 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 5), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 5), 6)
    event_type = _select_event_type(days_first, days_second, 26, 4)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 4)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((r > 0.075) | (vol_ratio > 2.0))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_new_listing_afd198b50832(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_new_listing_7ffec4b12fd0(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret20 = _date_average(dates, sample, ret20)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    debut = _indicator((r > 0.28) & ~np.isfinite(stock_shift(close, ids, 5)), r)
    recent_debut = stock_rolling(debut, ids, 45, mode="max", min_periods=5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_return = _date_average(dates, sample, r)
    ipo_spread = _date_average(dates, sample, np.where(recent_debut > 0, r, np.nan)) - m_return
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    market_first = (m_ret20 > -0.04) & (m_ret5 < 0.025)
    setup_first = (recent_debut > 0) & (ret5 < 0.1) & (vol_ratio < 1.25) & (loc > 0.48)
    rank_first = -ret5 - turn
    market_second = ipo_spread < -0.015
    setup_second = (recent_debut > 0) & (r > 0.007) & (loc > 0.6) & (ret5 < 0.18)
    rank_second = body - 0.35 * ret5 - 0.5 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 5), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 5), 13)
    event_type = _select_event_type(days_first, days_second, 26, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((r > 0.075) | (vol_ratio > 2.0))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_new_listing_7ffec4b12fd0(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_new_listing_0070c5241b31(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    m_return = _date_average(dates, sample, r)
    debut = _indicator((r > 0.28) & ~np.isfinite(stock_shift(close, ids, 5)), r)
    recent_debut = stock_rolling(debut, ids, 45, mode="max", min_periods=5)
    ipo_spread = _date_average(dates, sample, np.where(recent_debut > 0, r, np.nan)) - m_return
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret20 = _date_average(dates, sample, ret20)
    m_ret5 = _date_average(dates, sample, ret5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    market_first = ipo_spread < -0.015
    setup_first = (recent_debut > 0) & (r > 0.007) & (loc > 0.6) & (ret5 < 0.18)
    rank_first = body - 0.35 * ret5 - 0.5 * turn
    market_second = (m_ret20 > -0.04) & (m_ret5 < 0.025)
    setup_second = (recent_debut > 0) & (ret5 < 0.1) & (vol_ratio < 1.25) & (loc > 0.48)
    rank_second = -ret5 - turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 5), 13)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 5), 39)
    event_type = _select_event_type(days_first, days_second, 12, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 12, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((r > 0.075) | (vol_ratio > 2.0))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_new_listing_0070c5241b31(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_serial_b059c565a3d8(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    m_streak = _date_average(
        dates, sample, _indicator((r < 0) & (stock_shift(r, ids, 1) < 0) & (stock_shift(r, ids, 2) < 0), ret3)
    )
    corr1 = safe_divide(
        stock_rolling(r * stock_shift(r, ids, 1), ids, 15)
        - stock_rolling(r, ids, 15) * stock_rolling(stock_shift(r, ids, 1), ids, 15),
        stock_rolling(r, ids, 15, mode="std") * stock_rolling(stock_shift(r, ids, 1), ids, 15, mode="std"),
    )
    vol20 = stock_rolling(r, ids, 20, mode="std")
    shortfall = safe_divide(ret3, vol20 + 0.015)
    m_return = _date_average(dates, sample, r)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    ma5 = stock_rolling(price, ids, 5)
    market_first = (m_streak > 0.14) & (m_ret5 < -0.025)
    setup_first = (ret3 < 0.02) & (corr1 < 0.05)
    rank_first = -shortfall - corr1
    market_second = (m_streak > 0.21) & (m_return < -0.015)
    setup_second = (ret3 < 0.02) & (turn < 0.08) & (corr1 < 0.15)
    rank_second = -turn20 * 2 - ret5 - 0.1 * corr1
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 22)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 15)
    event_type = _select_event_type(days_first, days_second, 15, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 15, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((ret3 > 0.065) | (r > 0.025) & (price > ma5))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_serial_b059c565a3d8(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_serial_581d7682c0d1(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    m_streak = _date_average(
        dates, sample, _indicator((r < 0) & (stock_shift(r, ids, 1) < 0) & (stock_shift(r, ids, 2) < 0), ret3)
    )
    corr1 = safe_divide(
        stock_rolling(r * stock_shift(r, ids, 1), ids, 15)
        - stock_rolling(r, ids, 15) * stock_rolling(stock_shift(r, ids, 1), ids, 15),
        stock_rolling(r, ids, 15, mode="std") * stock_rolling(stock_shift(r, ids, 1), ids, 15, mode="std"),
    )
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn20 = stock_rolling(turn, ids, 20)
    m_ret5 = _date_average(dates, sample, ret5)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    shortfall = safe_divide(ret3, vol20 + 0.015)
    ma5 = stock_rolling(price, ids, 5)
    market_first = (_date_lag(m_streak, 1) > 0.23) & (m_streak < _date_lag(m_streak, 1) * 0.48)
    setup_first = (ret3 < 0.02) & (turn < 0.08) & (corr1 < 0.15)
    rank_first = -turn20 * 2 - ret5 - 0.1 * corr1
    market_second = (m_streak > 0.14) & (m_ret5 < -0.025)
    setup_second = (ret3 < 0.02) & (corr1 < 0.05)
    rank_second = -shortfall - corr1
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 13)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 22)
    event_type = _select_event_type(days_first, days_second, 12, 15)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 12, 15)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((ret3 > 0.065) | (r > 0.025) & (price > ma5))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_serial_581d7682c0d1(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_range_skew_b7deb99adb80(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    low = panel.column("low")
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    floor_reject = _date_average(dates, sample, _indicator(wick > 0.025, wick))
    m_return = _date_average(dates, sample, r)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    high = panel.column("high")
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    market_first = (floor_reject > 0.085) & (m_return < -0.01)
    setup_first = (wick_mean > 0) & (r < 0.065) & (vol_ratio < 1.8)
    rank_first = wick_mean - 0.25 * ret3 - 0.75 * turn
    market_second = (floor_reject > 0.085) & (m_return > 0.006)
    setup_second = (wick > 0.007) & (ret3 < 0.025) & (loc > 0.48)
    rank_second = -ret5 + 0.8 * wick - 0.25 * vol20
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 39)
    event_type = _select_event_type(days_first, days_second, 10, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.11)
    loss_limit = np.where(first_origin, np.inf, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_range_skew_b7deb99adb80(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_range_skew_e24828ea4f38(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    low = panel.column("low")
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    floor_reject = _date_average(dates, sample, _indicator(wick > 0.025, wick))
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    market_first = (floor_reject > 0.085) & (m_return > 0.006)
    setup_first = (wick > 0.007) & (ret3 < 0.025) & (loc > 0.48)
    rank_first = -ret5 + 0.8 * wick - 0.25 * vol20
    market_second = (floor_reject > 0.085) & (m_return < -0.01)
    setup_second = (wick_mean > 0) & (r < 0.065) & (vol_ratio < 1.8)
    rank_second = wick_mean - 0.25 * ret3 - 0.75 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 11)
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
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.11, np.inf)
    loss_limit = np.where(first_origin, 0.15, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_range_skew_e24828ea4f38(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_range_skew_6108a0264f62(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    low = panel.column("low")
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    floor_reject = _date_average(dates, sample, _indicator(wick > 0.025, wick))
    m_return = _date_average(dates, sample, r)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    high = panel.column("high")
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (floor_reject > 0.085) & (m_return < -0.01)
    setup_first = (wick_mean > 0) & (r < 0.065) & (vol_ratio < 1.8)
    rank_first = wick_mean - 0.25 * ret3 - 0.75 * turn
    market_second = (floor_reject > 0.14) & (m_return > 0.006)
    setup_second = (wick > 0.005) & (loc > 0.54) & (vol_ratio < 1.6)
    rank_second = -turn5 - 0.5 * ret5 + wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 46)
    event_type = _select_event_type(days_first, days_second, 10, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_range_skew_6108a0264f62(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_psych_price_1ae267085450(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    m_return = _date_average(dates, sample, r)
    price_step = np.power(10.0, np.floor(np.log10(np.maximum(prev, 0.01)))) * 0.1
    round_floor = np.floor(safe_divide(prev, price_step)) * price_step
    round_dist = safe_divide(close, round_floor) - 1.0
    low = panel.column("low")
    test_round = (low < round_floor) & (close > round_floor) & (safe_divide(prev, round_floor) < 1.04)
    m_round = _date_average(dates, sample, _indicator(test_round, round_dist))
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (m_round / _prior_mean(m_round, 10) > 1.24) & (m_return > 0.012)
    setup_first = test_round & (ret3 < 0.025) & (vol_ratio < 1.65)
    rank_first = -turn5 - ret5 - 0.5 * round_dist
    market_second = (m_round / _prior_mean(m_round, 10) > 1.1) & (m_return > 0.012)
    setup_second = test_round & (ret3 < 0.025) & (vol_ratio < 1.65)
    rank_second = -turn5 - ret5 - 0.5 * round_dist
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 23)
    event_type = _select_event_type(days_first, days_second, 31, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_psych_price_1ae267085450(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_psych_price_98ec353fd5d1(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    m_return = _date_average(dates, sample, r)
    price_step = np.power(10.0, np.floor(np.log10(np.maximum(prev, 0.01)))) * 0.1
    round_floor = np.floor(safe_divide(prev, price_step)) * price_step
    round_dist = safe_divide(close, round_floor) - 1.0
    low = panel.column("low")
    test_round = (low < round_floor) & (close > round_floor) & (safe_divide(prev, round_floor) < 1.04)
    m_round = _date_average(dates, sample, _indicator(test_round, round_dist))
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    market_first = (m_round / _prior_mean(m_round, 10) > 0.95) & (m_return > 0.012)
    setup_first = test_round & (loc > 0.6) & (ret5 < 0.1)
    rank_first = wick - 0.65 * round_dist - 0.35 * ret5
    market_second = (m_round / _prior_mean(m_round, 10) > 1.24) & (m_body > 0.006)
    setup_second = test_round & (r > 0) & (loc > 0.63) & (round_dist < 0.06)
    rank_second = body + 0.25 * ret20 - 0.45 * upper
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 15)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 32)
    event_type = _select_event_type(days_first, days_second, 10, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, 0.045)
    loss_limit = np.where(first_origin, 0.12, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_psych_price_98ec353fd5d1(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_psych_price_f6d8902e0e32(panel: PanelView) -> FeatureBatch:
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
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    price_step = np.power(10.0, np.floor(np.log10(np.maximum(prev, 0.01)))) * 0.1
    round_floor = np.floor(safe_divide(prev, price_step)) * price_step
    round_dist = safe_divide(close, round_floor) - 1.0
    low = panel.column("low")
    test_round = (low < round_floor) & (close > round_floor) & (safe_divide(prev, round_floor) < 1.04)
    m_round = _date_average(dates, sample, _indicator(test_round, round_dist))
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_return = _date_average(dates, sample, r)
    market_first = (m_round / _prior_mean(m_round, 10) > 0.95) & (m_body > 0.006)
    setup_first = test_round & (loc > 0.6) & (ret5 < 0.1)
    rank_first = wick - 0.65 * round_dist - 0.35 * ret5
    market_second = (m_round / _prior_mean(m_round, 10) > 1.1) & (m_return > 0.012)
    setup_second = test_round & (loc > 0.6) & (ret5 < 0.1)
    rank_second = wick - 0.65 * round_dist - 0.35 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 15)
    event_type = _select_event_type(days_first, days_second, 31, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, 0.045)
    loss_limit = np.where(first_origin, 0.11, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_psych_price_f6d8902e0e32(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


SETUPS = MappingProxyType(
    {
        "board_spread_c651f806a178": (
            features_board_spread_c651f806a178,
            signals_board_spread_c651f806a178,
            {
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
                    "float_share",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_board_spread_c651f806a178", "signals_board_spread_c651f806a178"),
        ),
        "board_spread_4f21cd7777f2": (
            features_board_spread_4f21cd7777f2,
            signals_board_spread_4f21cd7777f2,
            {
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
            },
            ("features_board_spread_4f21cd7777f2", "signals_board_spread_4f21cd7777f2"),
        ),
        "board_spread_6f149f6c194a": (
            features_board_spread_6f149f6c194a,
            signals_board_spread_6f149f6c194a,
            {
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
            },
            ("features_board_spread_6f149f6c194a", "signals_board_spread_6f149f6c194a"),
        ),
        "overnight_c6cd1608a922": (
            features_overnight_c6cd1608a922,
            signals_overnight_c6cd1608a922,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_overnight",
                "hypothesis": "把平均隔夜跳空与日内收益的持续性分开计量，寻找两者背离的修复或延续。",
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
            },
            ("features_overnight_c6cd1608a922", "signals_overnight_c6cd1608a922"),
        ),
        "overnight_5342177de893": (
            features_overnight_5342177de893,
            signals_overnight_5342177de893,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_overnight",
                "hypothesis": "把平均隔夜跳空与日内收益的持续性分开计量，寻找两者背离的修复或延续。",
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
            },
            ("features_overnight_5342177de893", "signals_overnight_5342177de893"),
        ),
        "overnight_544f5738372c": (
            features_overnight_544f5738372c,
            signals_overnight_544f5738372c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_overnight",
                "hypothesis": "把平均隔夜跳空与日内收益的持续性分开计量，寻找两者背离的修复或延续。",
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
            },
            ("features_overnight_544f5738372c", "signals_overnight_544f5738372c"),
        ),
        "volterm_6abb69710da4": (
            features_volterm_6abb69710da4,
            signals_volterm_6abb69710da4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_volterm",
                "hypothesis": "比较短期与中期波动、日内真实振幅的收缩和放大。入场依据来自波动期限结构与股票价格风险。",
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
            },
            ("features_volterm_6abb69710da4", "signals_volterm_6abb69710da4"),
        ),
        "volterm_bc03816f1dc5": (
            features_volterm_bc03816f1dc5,
            signals_volterm_bc03816f1dc5,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_volterm",
                "hypothesis": "比较短期与中期波动、日内真实振幅的收缩和放大。入场依据来自波动期限结构与股票价格风险。",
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
            },
            ("features_volterm_bc03816f1dc5", "signals_volterm_bc03816f1dc5"),
        ),
        "volterm_6e68814ec15c": (
            features_volterm_6e68814ec15c,
            signals_volterm_6e68814ec15c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_volterm",
                "hypothesis": "比较短期与中期波动、日内真实振幅的收缩和放大。入场依据来自波动期限结构与股票价格风险。",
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
            },
            ("features_volterm_6e68814ec15c", "signals_volterm_6e68814ec15c"),
        ),
        "new_listing_afd198b50832": (
            features_new_listing_afd198b50832,
            signals_new_listing_afd198b50832,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_new_listing",
                "hypothesis": "用已经观察到的上市初期大幅重新定价及有限历史标识新股，考察首轮换手后波动趋稳的股票。",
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
            },
            ("features_new_listing_afd198b50832", "signals_new_listing_afd198b50832"),
        ),
        "new_listing_7ffec4b12fd0": (
            features_new_listing_7ffec4b12fd0,
            signals_new_listing_7ffec4b12fd0,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_new_listing",
                "hypothesis": "用已经观察到的上市初期大幅重新定价及有限历史标识新股，考察首轮换手后波动趋稳的股票。",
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
            },
            ("features_new_listing_7ffec4b12fd0", "signals_new_listing_7ffec4b12fd0"),
        ),
        "new_listing_0070c5241b31": (
            features_new_listing_0070c5241b31,
            signals_new_listing_0070c5241b31,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_new_listing",
                "hypothesis": "用已经观察到的上市初期大幅重新定价及有限历史标识新股，考察首轮换手后波动趋稳的股票。",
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
            },
            ("features_new_listing_0070c5241b31", "signals_new_listing_0070c5241b31"),
        ),
        "serial_b059c565a3d8": (
            features_serial_b059c565a3d8,
            signals_serial_b059c565a3d8,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_serial",
                "hypothesis": "用个股历史一阶收益自相关和市场连续涨跌的持续性识别惯性耗尽与反转，按近期下跌的持续程度或相对强度排序。",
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
            },
            ("features_serial_b059c565a3d8", "signals_serial_b059c565a3d8"),
        ),
        "serial_581d7682c0d1": (
            features_serial_581d7682c0d1,
            signals_serial_581d7682c0d1,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_serial",
                "hypothesis": "用个股历史一阶收益自相关和市场连续涨跌的持续性识别惯性耗尽与反转，按近期下跌的持续程度或相对强度排序。",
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
            },
            ("features_serial_581d7682c0d1", "signals_serial_581d7682c0d1"),
        ),
        "range_skew_b7deb99adb80": (
            features_range_skew_b7deb99adb80,
            signals_range_skew_b7deb99adb80,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_range_skew",
                "hypothesis": "统计主要股票的下影线或上影线出现频率，依据盘中探底被收回的幅度以及前期回落选股。",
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
            },
            ("features_range_skew_b7deb99adb80", "signals_range_skew_b7deb99adb80"),
        ),
        "range_skew_e24828ea4f38": (
            features_range_skew_e24828ea4f38,
            signals_range_skew_e24828ea4f38,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_range_skew",
                "hypothesis": "统计主要股票的下影线或上影线出现频率，依据盘中探底被收回的幅度以及前期回落选股。",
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
            },
            ("features_range_skew_e24828ea4f38", "signals_range_skew_e24828ea4f38"),
        ),
        "range_skew_6108a0264f62": (
            features_range_skew_6108a0264f62,
            signals_range_skew_6108a0264f62,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_range_skew",
                "hypothesis": "统计主要股票的下影线或上影线出现频率，依据盘中探底被收回的幅度以及前期回落选股。",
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
            },
            ("features_range_skew_6108a0264f62", "signals_range_skew_6108a0264f62"),
        ),
        "psych_price_1ae267085450": (
            features_psych_price_1ae267085450,
            signals_psych_price_1ae267085450,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_psych_price",
                "hypothesis": "使用当日可见的未复权报价，按价格数量级确定整数或整角支撑，筛选盘中下穿并在收盘收回价位的股票。",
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
            },
            ("features_psych_price_1ae267085450", "signals_psych_price_1ae267085450"),
        ),
        "psych_price_98ec353fd5d1": (
            features_psych_price_98ec353fd5d1,
            signals_psych_price_98ec353fd5d1,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_psych_price",
                "hypothesis": "使用当日可见的未复权报价，按价格数量级确定整数或整角支撑，筛选盘中下穿并在收盘收回价位的股票。",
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
            },
            ("features_psych_price_98ec353fd5d1", "signals_psych_price_98ec353fd5d1"),
        ),
        "psych_price_f6d8902e0e32": (
            features_psych_price_f6d8902e0e32,
            signals_psych_price_f6d8902e0e32,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_psych_price",
                "hypothesis": "使用当日可见的未复权报价，按价格数量级确定整数或整角支撑，筛选盘中下穿并在收盘收回价位的股票。",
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
            },
            ("features_psych_price_f6d8902e0e32", "signals_psych_price_f6d8902e0e32"),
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
        raise ValueError("Invalid research assembly")
    return Strategy(selection["setup"])
