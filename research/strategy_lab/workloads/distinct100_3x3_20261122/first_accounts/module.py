"""Self-contained 3×3 daily signal research. Each assembly owns its stock and market rules."""

from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "distinct100_3x3_first_accounts",
    "description": "Deterministic daily stock/market event rules on 3x3 cash slots.",
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "extra_price_columns"],
    "choices": {
        "setup": [
            "dollar_volume_reversal_e7e5bcbdbfee",
            "inside_cluster_fa331a7d356e",
            "normalized_valuation_width_3e032655b69d",
            "turnover_abnormal_7d89fe9fb051",
            "one_sided_body_ab62092389e1",
            "outside_cluster_ccb198aa8b26",
            "opening_followthrough_5dcc853a0642",
            "price_impact_tail_af0de80a10e0",
            "gap_body_disagreement_52fd71593e81",
            "lowest_low_reclaim_1d83eebb4a87",
            "silent_accumulation_3b00cce4daa3",
            "forced_liquidation_a92b175bc7e1",
            "flow_conflict_669cba794113",
            "positive_engulf_821183034877",
            "fast_slow_flow_d5c74c87201c",
            "overnight_837a9f18e708",
            "new_listing_79d94fc7db79",
            "serial_119750240a2f",
            "psych_price_a0099512aef6",
        ]
    },
    "parameter_grid": {},
}


DEFAULT_SELECTION = {"setup": "dollar_volume_reversal_e7e5bcbdbfee"}


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct100_dollar_volume_reversal",
    "hypothesis": "用成交金额增长与收跌的连续组合估计价格冲击，在卖量减弱时寻找修复。",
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


def _date_lag(values, days):
    return pd.Series(values).shift(days).to_numpy()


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


def features_dollar_volume_reversal_e7e5bcbdbfee(panel: PanelView) -> FeatureBatch:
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
    amt_ratio = safe_divide(amount, stock_shift(stock_rolling(amount, ids, 20), ids, 1))
    dollar_reversal = stock_rolling(_indicator((r < 0) & (amt_ratio > 1.1), amt_ratio), ids, 3)
    sales_pressure = _date_average(dates, sample, np.minimum(dollar_reversal, 1))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn5 = stock_rolling(turn, ids, 5)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret20 = _date_average(dates, sample, ret20)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_first = (sales_pressure > _prior_mean(sales_pressure, 16) * 1.12) & (m_return > 0.016)
    setup_first = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    rank_first = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_second = (
        (sales_pressure < _date_lag(sales_pressure, 1) * 0.75)
        & (_date_lag(sales_pressure, 1) > _prior_mean(sales_pressure, 15))
        & (m_ret20 < 0.06)
    )
    setup_second = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    rank_second = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 46)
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
    exit_event |= same_stock & first_origin & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_dollar_volume_reversal_e7e5bcbdbfee(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_inside_cluster_fa331a7d356e(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    price = close * factor
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    inside = _indicator(
        (high * factor < stock_shift(high * factor, ids, 1)) & (low * factor > stock_shift(low * factor, ids, 1)), ret1
    )
    inner_day = _date_average(dates, sample, inside)
    m_return = _date_average(dates, sample, r)
    gainvol = np.sqrt(stock_rolling(np.maximum(r, 0) ** 2, ids, 15))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    asy_vol = safe_divide(lossvol, gainvol + 0.01)
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (inner_day > _prior_mean(inner_day, 16) * 1.12) & (m_return > 0.016)
    setup_first = (asy_vol < 1.4) & (loc > 0.55) & (ret5 < 0.15)
    rank_first = gainvol - 0.6 * lossvol - 0.55 * ret5 - 0.6 * turn5
    market_second = (inner_day > _prior_mean(inner_day, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_second = (asy_vol < 1.4) & (loc > 0.55) & (ret5 < 0.15)
    rank_second = gainvol - 0.6 * lossvol - 0.55 * ret5 - 0.6 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 12)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
    event_type = _select_event_type(days_first, days_second, 8, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 8, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_inside_cluster_fa331a7d356e(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_normalized_valuation_width_3e032655b69d(panel: PanelView) -> FeatureBatch:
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
    ma20 = stock_rolling(price, ids, 20)
    z_close = safe_divide(price - ma20, stock_rolling(price, ids, 20, mode="std"))
    valuation_width = _date_average(dates, sample, np.clip(z_close, -4, 4) ** 2)
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    gap = safe_divide(open_price, prev) - 1
    true_range = np.maximum(range_day, np.abs(gap))
    compress = safe_divide(stock_rolling(true_range, ids, 4), stock_rolling(true_range, ids, 30))
    loc = safe_divide(close - low, high - low)
    market_first = (
        (valuation_width < _date_lag(valuation_width, 1) * 0.75)
        & (_date_lag(valuation_width, 1) > _prior_mean(valuation_width, 15))
        & (m_ret20 < 0.06)
    )
    setup_first = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    rank_first = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_second = (valuation_width > _prior_mean(valuation_width, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_second = (compress < 1.15) & (ret5 < 0.11) & (loc > 0.55)
    rank_second = 0.6 * body - 0.05 * compress - 0.55 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 11)
    event_type = _select_event_type(days_first, days_second, 22, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_normalized_valuation_width_3e032655b69d(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_turnover_abnormal_7d89fe9fb051(panel: PanelView) -> FeatureBatch:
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
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    m_vol_ratio = _date_average(dates, sample, np.minimum(vol_ratio, 6))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    trading_surge = _date_average(dates, sample, _indicator(turn_z > 1.6, turn_z))
    turn_return = safe_divide(r, turn + 0.002)
    turn_eff = stock_rolling(turn_return, ids, 5)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    market_first = (trading_surge < _prior_mean(trading_surge, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    setup_first = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_first = turn_eff / 100 - 0.55 * ret5 - turn5
    market_second = (trading_surge > _prior_mean(trading_surge, 12) * 1.35) & (m_return < -0.014)
    setup_second = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    rank_second = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 12)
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
    exit_event |= same_stock & first_origin & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_turnover_abnormal_7d89fe9fb051(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_one_sided_body_ab62092389e1(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    noise = safe_divide(np.abs(body), range_day)
    maru = _indicator((noise > 0.72) & (r > 0), noise)
    long_body = _date_average(dates, sample, maru)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    loc = safe_divide(close - low, high - low)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    gap = safe_divide(open_price, prev) - 1
    market_first = (long_body > _prior_mean(long_body, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_first = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    market_second = (long_body > _prior_mean(long_body, 16) * 1.12) & (m_return > 0.016)
    setup_second = (close > stock_shift(open_price, ids, 1)) & (loc > 0.55) & (gap <= 0.01) & (r < 0.12) & (ret5 < 0.14)
    rank_second = body - 0.4 * ret5 - turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 13)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 9)
    event_type = _select_event_type(days_first, days_second, 12, 8)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 12, 8)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_one_sided_body_ab62092389e1(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_outside_cluster_ccb198aa8b26(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    high = panel.column("high")
    low = panel.column("low")
    price = close * factor
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    outside = _indicator(
        (high * factor > stock_shift(high * factor, ids, 1)) & (low * factor < stock_shift(low * factor, ids, 1)), ret1
    )
    outer_day = _date_average(dates, sample, outside)
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    body = safe_divide(close, open_price) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_body = _date_average(dates, sample, body)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (outer_day > _prior_mean(outer_day, 16) * 1.12) & (m_return > 0.016)
    setup_first = (close > stock_shift(open_price, ids, 1)) & (loc > 0.55) & (gap <= 0.01) & (r < 0.12) & (ret5 < 0.14)
    rank_first = body - 0.4 * ret5 - turn
    market_second = (outer_day > _prior_mean(outer_day, 12) * 1.35) & (m_body > 0.006)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 6)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 27)
    event_type = _select_event_type(days_first, days_second, 5, 18)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 5, 18)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.16)
    loss_limit = np.where(first_origin, np.inf, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_outside_cluster_ccb198aa8b26(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_opening_followthrough_5dcc853a0642(panel: PanelView) -> FeatureBatch:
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
    open_drive = _indicator((gap > 0.006) & (body > 0.008), gap + body)
    confirm_open = _date_average(dates, sample, open_drive)
    m_body = _date_average(dates, sample, body)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    market_first = (confirm_open > _prior_mean(confirm_open, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_first = (stock_rolling(gap, ids, 5) > -0.012) & (r < 0.075) & (turn < 0.075)
    rank_first = stock_rolling(gap, ids, 5) - 0.6 * ret5 - turn5
    market_second = (confirm_open > _prior_mean(confirm_open, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (accum_overnight < 0.015) & (body > 0) & (ret5 < 0.16)
    rank_second = -accum_overnight + 0.7 * body - 0.4 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
    event_type = _select_event_type(days_first, days_second, 22, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.045)
    loss_limit = np.where(first_origin, 0.17, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_opening_followthrough_5dcc853a0642(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_price_impact_tail_af0de80a10e0(panel: PanelView) -> FeatureBatch:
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
    impact = safe_divide(np.abs(r), np.maximum(amount, 1)) * 1000000
    impact_rel = safe_divide(stock_rolling(impact, ids, 3), stock_shift(stock_rolling(impact, ids, 20), ids, 3))
    amihud_tail = _indicator(impact_rel > 2, impact_rel)
    book_impact = _date_average(dates, sample, amihud_tail)
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn5 = stock_rolling(turn, ids, 5)
    turn_return = safe_divide(r, turn + 0.002)
    turn_eff = stock_rolling(turn_return, ids, 5)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_first = (book_impact > _prior_mean(book_impact, 16) * 1.12) & (m_return > 0.016)
    setup_first = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    rank_first = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_second = (book_impact > _prior_mean(book_impact, 12) * 1.35) & (m_return < -0.014)
    setup_second = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_second = turn_eff / 100 - 0.55 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 27)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 12)
    event_type = _select_event_type(days_first, days_second, 18, 8)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 8)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((turn_z > 1.5) & (r > 0.03))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_price_impact_tail_af0de80a10e0(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_gap_body_disagreement_52fd71593e81(panel: PanelView) -> FeatureBatch:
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
    agree = _indicator(gap * body > 0, gap + body)
    both_sessions = _date_average(dates, sample, agree)
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret20 = _date_average(dates, sample, ret20)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    market_first = (
        (both_sessions < _date_lag(both_sessions, 1) * 0.75)
        & (_date_lag(both_sessions, 1) > _prior_mean(both_sessions, 15))
        & (m_ret20 < 0.06)
    )
    setup_first = (gap < 0.01) & (ret5 < 0.075) & (loc > 0.48)
    rank_first = -gap - 0.75 * ret5 - turn5
    market_second = (both_sessions > _prior_mean(both_sessions, 12) * 1.35) & (m_body > 0.006)
    setup_second = (accum_overnight < 0.015) & (body > 0) & (ret5 < 0.16)
    rank_second = -accum_overnight + 0.7 * body - 0.4 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 46)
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
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_gap_body_disagreement_52fd71593e81(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_lowest_low_reclaim_1d83eebb4a87(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    low = panel.column("low")
    low_base = stock_shift(stock_rolling(low * factor, ids, 20, mode="min"), ids, 1)
    low_present = safe_divide(low * factor, low_base) - 1
    price = close * factor
    low_recovery = _date_average(
        dates, sample, _indicator((price > low_base) & (low_present < 0) & (body > 0), low_present)
    )
    m_return = _date_average(dates, sample, r)
    impact = safe_divide(np.abs(r), np.maximum(amount, 1)) * 1000000
    impact_rel = safe_divide(stock_rolling(impact, ids, 3), stock_shift(stock_rolling(impact, ids, 20), ids, 3))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    shortfall = safe_divide(ret3, vol20 + 0.015)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (low_recovery > _prior_mean(low_recovery, 16) * 1.12) & (m_return > 0.016)
    setup_first = (ret5 < 0.05) & (r < 0.045) & (impact_rel < 2.8)
    rank_first = -shortfall / 6 - 0.5 * turn5 - 0.25 * ret20
    market_second = (low_recovery > _prior_mean(low_recovery, 12) * 1.35) & (m_body > 0.006)
    setup_second = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_second = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 39)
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
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_lowest_low_reclaim_1d83eebb4a87(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_silent_accumulation_3b00cce4daa3(panel: PanelView) -> FeatureBatch:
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
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    nonresponse = _date_average(dates, sample, _indicator((flow > 0.08) & (range_day < 0.031), flow))
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_slow = stock_rolling(flow, ids, 20)
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_body = _date_average(dates, sample, body)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    flow_lag = stock_shift(flow, ids, 1)
    market_first = (nonresponse > _prior_mean(nonresponse, 16) * 1.12) & (m_return > 0.016)
    setup_first = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_first = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    market_second = (nonresponse > _prior_mean(nonresponse, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_second = (flow > 0) & (flow_lag < 0) & (loc > 0.55) & (ret5 < 0.12)
    rank_second = flow - flow_lag + 0.25 * body - 0.3 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 18)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 33)
    event_type = _select_event_type(days_first, days_second, 12, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 12, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.16)
    loss_limit = np.where(first_origin, 0.17, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_silent_accumulation_3b00cce4daa3(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_forced_liquidation_a92b175bc7e1(panel: PanelView) -> FeatureBatch:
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
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    bad_turn = _date_average(dates, sample, _indicator((r < -0.025) & (turn_z > 1), turn_z))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    turn_return = safe_divide(r, turn + 0.002)
    turn_eff = stock_rolling(turn_return, ids, 5)
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    m_vol_ratio = _date_average(dates, sample, np.minimum(vol_ratio, 6))
    market_first = (bad_turn > _prior_mean(bad_turn, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_first = turn_eff / 100 - 0.55 * ret5 - turn5
    market_second = (bad_turn < _prior_mean(bad_turn, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    setup_second = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_second = turn_eff / 100 - 0.55 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 39)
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


def signals_forced_liquidation_a92b175bc7e1(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_flow_conflict_669cba794113(panel: PanelView) -> FeatureBatch:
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
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    flow_avg = stock_rolling(flow, ids, 5)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    flow_conflict = _date_average(dates, sample, _indicator((flow_avg > 0.035) & (ret5 < 0), flow_avg + ret5))
    m_return = _date_average(dates, sample, r)
    flow_lag = stock_shift(flow, ids, 1)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_slow = stock_rolling(flow, ids, 20)
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    market_first = (flow_conflict > _prior_mean(flow_conflict, 16) * 1.12) & (m_return > 0.016)
    setup_first = (flow > 0) & (flow_lag < 0) & (loc > 0.55) & (ret5 < 0.12)
    rank_first = flow - flow_lag + 0.25 * body - 0.3 * ret5
    market_second = (flow_conflict > _prior_mean(flow_conflict, 12) * 1.35) & (m_body > 0.006)
    setup_second = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_second = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 12)
    event_type = _select_event_type(days_first, days_second, 22, 8)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 8)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, np.inf)
    loss_limit = np.where(first_origin, 0.12, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_flow_conflict_669cba794113(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_positive_engulf_821183034877(panel: PanelView) -> FeatureBatch:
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
    engulf = _indicator(
        (close > stock_shift(open_price, ids, 1))
        & (open_price < stock_shift(close, ids, 1))
        & (body > 0)
        & (stock_shift(body, ids, 1) < 0),
        body,
    )
    engulf_gain = _date_average(dates, sample, engulf)
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    market_first = (engulf_gain > _prior_mean(engulf_gain, 16) * 1.12) & (m_return > 0.016)
    setup_first = (engulf > 0) & (ret5 < 0.14)
    rank_first = body - 0.55 * ret5 - 0.5 * turn5
    market_second = (engulf_gain > _prior_mean(engulf_gain, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 46)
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
    profit_limit = np.where(first_origin, 0.045, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_positive_engulf_821183034877(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_fast_slow_flow_d5c74c87201c(panel: PanelView) -> FeatureBatch:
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
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    flow_avg = stock_rolling(flow, ids, 5)
    flow_slow = stock_rolling(flow, ids, 20)
    flow_slope = _date_average(dates, sample, flow_avg - flow_slow)
    m_return = _date_average(dates, sample, r)
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_body = _date_average(dates, sample, body)
    market_first = (flow_slope > _prior_mean(flow_slope, 16) * 1.12) & (m_return > 0.016)
    setup_first = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_first = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    market_second = (flow_slope > 0.016) & (m_body > 0.007)
    setup_second = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_second = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 22)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 19)
    event_type = _select_event_type(days_first, days_second, 15, 18)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 15, 18)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_fast_slow_flow_d5c74c87201c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_overnight_837a9f18e708(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_spread = _date_average(dates, sample, gap - body)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    market_first = (_prior_mean(m_body, 5) < -0.004) & (m_overnight > 0.005)
    setup_first = (gap < 0) & (body > 0) & (loc > 0.55)
    rank_first = -gap - 0.5 * ret3 - 2 * turn
    market_second = (np.abs(m_spread) > 0.017) & (m_overnight * _prior_mean(m_body, 5) < 0)
    setup_second = (accum_overnight > 0.003) & (r < 0.045) & (ret5 < 0.07)
    rank_second = accum_overnight - 0.3 * ret5 - turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 33)
    event_type = _select_event_type(days_first, days_second, 26, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((gap > 0.02) | (body > 0.045))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.095)
    loss_limit = np.where(first_origin, np.inf, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_overnight_837a9f18e708(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_new_listing_79d94fc7db79(panel: PanelView) -> FeatureBatch:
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
    days_second = _space_events(market_second & (count_second >= 5), 15)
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
    exit_event |= same_stock & first_origin & ((r > 0.075) | (vol_ratio > 2.0))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_new_listing_79d94fc7db79(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_serial_119750240a2f(panel: PanelView) -> FeatureBatch:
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
    market_second = (m_streak > 0.29) & (m_return < -0.015)
    setup_second = (ret3 < 0.02) & (turn < 0.08) & (corr1 < 0.15)
    rank_second = -turn20 * 2 - ret5 - 0.1 * corr1
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 7), 22)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 7), 11)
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


def signals_serial_119750240a2f(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_psych_price_a0099512aef6(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (m_round / _prior_mean(m_round, 10) > 1.24) & (m_return > 0.012)
    setup_first = test_round & (ret3 < 0.025) & (vol_ratio < 1.65)
    rank_first = -turn5 - ret5 - 0.5 * round_dist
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
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_psych_price_a0099512aef6(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


SETUPS = MappingProxyType(
    {
        "dollar_volume_reversal_e7e5bcbdbfee": (
            features_dollar_volume_reversal_e7e5bcbdbfee,
            signals_dollar_volume_reversal_e7e5bcbdbfee,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_dollar_volume_reversal",
                "hypothesis": "用成交金额增长与收跌的连续组合估计价格冲击，在卖量减弱时寻找修复。",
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
            ("features_dollar_volume_reversal_e7e5bcbdbfee", "signals_dollar_volume_reversal_e7e5bcbdbfee"),
        ),
        "inside_cluster_fa331a7d356e": (
            features_inside_cluster_fa331a7d356e,
            signals_inside_cluster_fa331a7d356e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_inside_cluster",
                "hypothesis": "识别多股的日内区间收缩至前一交易日区间内，筛选个股内包形态的后续确认。",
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
            ("features_inside_cluster_fa331a7d356e", "signals_inside_cluster_fa331a7d356e"),
        ),
        "normalized_valuation_width_3e032655b69d": (
            features_normalized_valuation_width_3e032655b69d,
            signals_normalized_valuation_width_3e032655b69d,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_normalized_valuation_width",
                "hypothesis": "用股价距均线的标准差归一偏离构成横截面风险宽度。",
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
            ("features_normalized_valuation_width_3e032655b69d", "signals_normalized_valuation_width_3e032655b69d"),
        ),
        "turnover_abnormal_7d89fe9fb051": (
            features_turnover_abnormal_7d89fe9fb051,
            signals_turnover_abnormal_7d89fe9fb051,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_turnover_abnormal",
                "hypothesis": "以个股脱离历史基线的标准化换手估计异常参与率，按参与度和价格反应选股。",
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
            ("features_turnover_abnormal_7d89fe9fb051", "signals_turnover_abnormal_7d89fe9fb051"),
        ),
        "one_sided_body_ab62092389e1": (
            features_one_sided_body_ab62092389e1,
            signals_one_sided_body_ab62092389e1,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_one_sided_body",
                "hypothesis": "找上涨长实体占比相对常态突升的交易日，观察强势股票后续回补。",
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
            ("features_one_sided_body_ab62092389e1", "signals_one_sided_body_ab62092389e1"),
        ),
        "outside_cluster_ccb198aa8b26": (
            features_outside_cluster_ccb198aa8b26,
            signals_outside_cluster_ccb198aa8b26,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_outside_cluster",
                "hypothesis": "区分当日区间扩张超过前一日高低点的情况，用盘中接受强度和折价排队。",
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
            ("features_outside_cluster_ccb198aa8b26", "signals_outside_cluster_ccb198aa8b26"),
        ),
        "opening_followthrough_5dcc853a0642": (
            features_opening_followthrough_5dcc853a0642,
            signals_opening_followthrough_5dcc853a0642,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_opening_followthrough",
                "hypothesis": "筛选高开且盘中继续收强的市场参与率，比较隔夜信息是否持续。",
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
            ("features_opening_followthrough_5dcc853a0642", "signals_opening_followthrough_5dcc853a0642"),
        ),
        "price_impact_tail_af0de80a10e0": (
            features_price_impact_tail_af0de80a10e0,
            signals_price_impact_tail_af0de80a10e0,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_price_impact_tail",
                "hypothesis": "观察非流动性冲击高于个股历史两倍的尾部股票，而后根据成交变化筛选个股。",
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
            ("features_price_impact_tail_af0de80a10e0", "signals_price_impact_tail_af0de80a10e0"),
        ),
        "gap_body_disagreement_52fd71593e81": (
            features_gap_body_disagreement_52fd71593e81,
            signals_gap_body_disagreement_52fd71593e81,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_gap_body_disagreement",
                "hypothesis": "按开盘缺口与盘中涨跌同向的频率判断盘中是否延续隔夜定价。",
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
            ("features_gap_body_disagreement_52fd71593e81", "signals_gap_body_disagreement_52fd71593e81"),
        ),
        "lowest_low_reclaim_1d83eebb4a87": (
            features_lowest_low_reclaim_1d83eebb4a87,
            signals_lowest_low_reclaim_1d83eebb4a87,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_lowest_low_reclaim",
                "hypothesis": "明确观察到低于过去二十日最低价后收回，而后从仍有价格折价的个股中买入。",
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
            ("features_lowest_low_reclaim_1d83eebb4a87", "signals_lowest_low_reclaim_1d83eebb4a87"),
        ),
        "silent_accumulation_3b00cce4daa3": (
            features_silent_accumulation_3b00cce4daa3,
            signals_silent_accumulation_3b00cce4daa3,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_silent_accumulation",
                "hypothesis": "跟踪净流入而日内窄幅的比例，考察买单被吸收后价格移动。",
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
            },
            ("features_silent_accumulation_3b00cce4daa3", "signals_silent_accumulation_3b00cce4daa3"),
        ),
        "forced_liquidation_a92b175bc7e1": (
            features_forced_liquidation_a92b175bc7e1,
            signals_forced_liquidation_a92b175bc7e1,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_forced_liquidation",
                "hypothesis": "统计下跌且换手异常放大的股票比例，寻找卖压释放后的折价。",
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
            ("features_forced_liquidation_a92b175bc7e1", "signals_forced_liquidation_a92b175bc7e1"),
        ),
        "flow_conflict_669cba794113": (
            features_flow_conflict_669cba794113,
            signals_flow_conflict_669cba794113,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_flow_conflict",
                "hypothesis": "衡量资金流入但五日价格走弱的占比，寻找正资金流尚未体现在价格中的标的。",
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
            },
            ("features_flow_conflict_669cba794113", "signals_flow_conflict_669cba794113"),
        ),
        "positive_engulf_821183034877": (
            features_positive_engulf_821183034877,
            signals_positive_engulf_821183034877,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_positive_engulf",
                "hypothesis": "按阳线实体覆盖前一日阴线实体的比例识别买方恢复。",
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
            ("features_positive_engulf_821183034877", "signals_positive_engulf_821183034877"),
        ),
        "fast_slow_flow_d5c74c87201c": (
            features_fast_slow_flow_d5c74c87201c,
            signals_fast_slow_flow_d5c74c87201c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_fast_slow_flow",
                "hypothesis": "分解短期净流入和长期资金流基线，寻找短长期压力反转。",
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
            },
            ("features_fast_slow_flow_d5c74c87201c", "signals_fast_slow_flow_d5c74c87201c"),
        ),
        "overnight_837a9f18e708": (
            features_overnight_837a9f18e708,
            signals_overnight_837a9f18e708,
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
            ("features_overnight_837a9f18e708", "signals_overnight_837a9f18e708"),
        ),
        "new_listing_79d94fc7db79": (
            features_new_listing_79d94fc7db79,
            signals_new_listing_79d94fc7db79,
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
            ("features_new_listing_79d94fc7db79", "signals_new_listing_79d94fc7db79"),
        ),
        "serial_119750240a2f": (
            features_serial_119750240a2f,
            signals_serial_119750240a2f,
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
            ("features_serial_119750240a2f", "signals_serial_119750240a2f"),
        ),
        "psych_price_a0099512aef6": (
            features_psych_price_a0099512aef6,
            signals_psych_price_a0099512aef6,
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
            ("features_psych_price_a0099512aef6", "signals_psych_price_a0099512aef6"),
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
