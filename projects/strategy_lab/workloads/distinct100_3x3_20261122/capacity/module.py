"""Self-contained 3×3 daily signal research. Each assembly owns its stock and market rules."""

from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "distinct100_3x3_capacity",
    "description": "Deterministic daily stock/market event rules on 3x3 cash slots.",
    "capabilities": ["panel_features", "panel_signals", "time_series_rules", "extra_price_columns"],
    "choices": {
        "setup": [
            "board_spread_4ded3225c9a4",
            "inside_cluster_6ffee03f0682",
            "normalized_valuation_width_ef77aadfb8cb",
            "price_impact_tail_d410027613dd",
            "dollar_volume_reversal_42899815a687",
            "serial_3ccbf200bdcf",
            "false_low_cross_9f864fb1bc0e",
            "raw_gap_risk_2b1f575061a6",
            "nominal_price_rotation_3652952c13f3",
            "overnight_c1a21027ed96",
            "flow_spread_92744e083d85",
            "turnover_abnormal_f3c3d7d7774b",
            "seq_shortcap_body_leaders_ec8d2f1baa31",
            "negative_beta_residual_b190bd9736c7",
            "positive_beta_residual_238ac64b42db",
            "volterm_6c50f7899015",
            "seq_divided_nominal_body_leaders_3d5ebdb2c92a",
            "dollar_volume_level_c44009334567",
            "liquid_leader_rotation_354d0af01e73",
            "seq_low_hold_body_leaders_e927fec98f2b",
            "traded_range_without_followthrough_d981992f96cc",
            "auction_sign_flip_49f505ce76cb",
            "seq_dispersion_aftershock_red_trim_6b348964a3bc",
            "float_liquidity_divide_98362a2ef3c9",
            "low_risk_vol_release_253e06368267",
            "demand_price_correlation_9550962fb584",
            "vwap_slippage_band_2205dfa8f95a",
            "silent_accumulation_f5d93b562363",
            "seq_divided_nominal_idio_switch_d4d07cd6fbd2",
            "lowest_low_reclaim_f8b9fb38ad14",
            "seq_forced_prices_end_down_752e4217bb6c",
            "gap_body_disagreement_9352c52b1e19",
            "down_limit_supply_0a78f75fbe94",
            "new_listing_d06a0d554ade",
            "double_floor_29ddff398e1f",
            "forced_liquidation_be6740f34638",
            "seq_shortcap_turnover_led_7b36b331f1db",
            "lower_limit_rebound_fa05ac495f24",
            "seq_below_open_low_reclaim_5c444a06e728",
            "seq_panicked_flow_overnight_flip_cc3cdaaafa6e",
            "opening_followthrough_5c59317551d3",
            "outside_cluster_71d15f5523da",
            "seq_range_fear_inside_break_89deb0f1b9ee",
            "seq_below_open_inside_break_42ae15a13a98",
            "seq_below_open_overnight_flip_b9d9571dde62",
            "positive_engulf_19ee9a651487",
            "seq_vwap_overhang_body_leaders_7288ff9c299f",
            "one_sided_body_f6fbc5adff01",
            "seq_intraday_supply_turnover_led_b6501e9ec089",
            "overnight_risk_premium_263ecb6ac1ab",
            "psych_price_500fefb14f38",
            "seq_divided_nominal_flow_turn_1128498781d6",
            "turnover_variance_1cf9f80d1368",
            "seq_imbalance_down_body_leaders_0aa2749f5fa9",
            "seq_range_fear_turnover_led_0011efb0540c",
            "inside_next_day_break_327968f8f66e",
            "negative_volume_4870b47aeac5",
            "absolute_return_tail_b70370850016",
            "seq_liquidity_drain_body_leaders_db6bd0d8f688",
            "fast_slow_flow_f2581636d42b",
            "gap_after_selloff_56a36a6306a9",
            "long_shadow_bd075cb7b997",
            "large_loss_tail_ad69361ea858",
            "seq_range_fear_idio_switch_2990ee7442c5",
            "overhead_supply_8a1af8187577",
            "return_sign_switch_380ea2bc26fa",
            "seq_liquidity_drain_turnover_led_fef0ccecb594",
            "seq_thin_trading_body_leaders_378abf994cf6",
            "deep_drawdown_base_a4860b6eeb20",
            "close_up_tail_6710b2367da8",
            "momentum_unwind_28e2d842bd06",
            "seq_forced_prices_overnight_flip_dfcad441b2c4",
            "flow_conflict_3a9d75de7459",
            "day_range_shift_705557804195",
            "session_covariance_7dbc1645427f",
            "positive_flow_cross_4551a0030d5c",
            "atr_market_tails_b6f6c324bee4",
            "intraday_shrink_ratio_7db02f387fb4",
            "flow_liquidity_transfer_3fa369d343c8",
            "intraday_weighted_imbalance_d8de093b5c6e",
            "seq_down_regime_body_leaders_48da3fa5af56",
            "seq_vwap_overhang_red_trim_f83f35d78bae",
            "weighted_tape_3e92bdaff130",
            "seq_vwap_overhang_post_high_41cfb20ef261",
            "down_limit_distance_f40b605dc30c",
            "seq_low_hold_post_high_cdf085a14b17",
            "inventory_distribution_fae03cda2cdb",
            "opening_weighted_imbalance_042096639513",
            "seq_shortcap_inside_break_ecb3ea0b4995",
            "prior_peak_retest_band_f23a14836fd8",
            "seq_dispersion_aftershock_idio_switch_f47ea615f29c",
            "seq_shortcap_flow_turn_fd741d680e02",
            "body_dominance_c18220447552",
            "seq_range_fear_red_trim_7e6aea72996e",
            "seq_below_open_red_trim_e69e2dabe7bf",
            "overnight_variance_share_a89ff4253b8f",
            "lower_tail_volatility_ca136b3d0aba",
            "laggard_catchup_1bd426f509b4",
            "gap_after_leader_1e29aad3f9e2",
            "vwap_lower_tail_7ca3c75a0669",
        ]
    },
    "parameter_grid": {},
}


DEFAULT_SELECTION = {"setup": "board_spread_4ded3225c9a4"}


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


def _prior_mean(values, days):
    return pd.Series(values).shift(1).rolling(days, min_periods=days).mean().to_numpy()


def _indicator(condition, observed):
    return np.where(np.isfinite(observed), condition, np.nan)


def _date_lag(values, days):
    return pd.Series(values).shift(days).to_numpy()


def _prior_max(values, days):
    return pd.Series(values).shift(1).rolling(days, min_periods=days).max().to_numpy()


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


def features_board_spread_4ded3225c9a4(panel: PanelView) -> FeatureBatch:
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
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.11, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.15, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_board_spread_4ded3225c9a4(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_inside_cluster_6ffee03f0682(panel: PanelView) -> FeatureBatch:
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
    downrisk = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 20))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    gainvol = np.sqrt(stock_rolling(np.maximum(r, 0) ** 2, ids, 15))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    asy_vol = safe_divide(lossvol, gainvol + 0.01)
    loc = safe_divide(close - low, high - low)
    m_ret5 = _date_average(dates, sample, ret5)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    market_1 = (inner_day > _prior_mean(inner_day, 12) * 1.35) & (m_return < -0.014)
    condition_1 = (downrisk < 0.045) & (r > -0.085) & (ret5 < 0.06)
    score_1 = -2 * downrisk - 0.8 * ret5 - turn5
    market_2 = (inner_day > _prior_mean(inner_day, 12) * 1.35) & (m_body > 0.006)
    condition_2 = (asy_vol < 1.4) & (loc > 0.55) & (ret5 < 0.15)
    score_2 = gainvol - 0.6 * lossvol - 0.55 * ret5 - 0.6 * turn5
    market_3 = (inner_day > _prior_mean(inner_day, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_3 = (asy_vol < 1.4) & (loc > 0.55) & (ret5 < 0.15)
    score_3 = gainvol - 0.6 * lossvol - 0.55 * ret5 - 0.6 * turn5
    market_4 = (inner_day > _prior_mean(inner_day, 16) * 1.12) & (m_return > 0.016)
    condition_4 = (asy_vol < 1.4) & (loc > 0.55) & (ret5 < 0.15)
    score_4 = gainvol - 0.6 * lossvol - 0.55 * ret5 - 0.6 * turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 8), 7)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 8), 18)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 8), 12)
    qualified_4 = sample & liquid & condition_4 & np.isfinite(score_4)
    candidates_4 = np.bincount(dates[qualified_4], minlength=len(market_4))
    events_4 = _space_events(market_4 & (candidates_4 >= 8), 12)
    active = _choose_event(np.stack((events_1, events_2, events_3, events_4)), (6, 12, 8, 8))[dates]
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
    selected_4 = qualified_4 & (active == 4)
    entry_type[selected_4] = 4
    priority[selected_4] = score_4[selected_4]
    entry = entry_type > 0
    rows = np.arange(panel.row_count)
    last_entry = np.maximum.accumulate(np.where(entry, rows, -1))
    location = np.maximum(last_entry, 0)
    has_entry = (last_entry >= 0) & (ids[location] == ids)
    kind_at_entry = entry_type[location]
    age_limit = np.asarray((0, 6, 12, 8, 8))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= (
        has_entry & np.asarray((False, False, False, True, False))[kind_at_entry] & ((vol5 > vol20 * 1.25) & (r > 0.02))
    )
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.022, np.inf, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.11, np.inf, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_inside_cluster_6ffee03f0682(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_normalized_valuation_width_ef77aadfb8cb(panel: PanelView) -> FeatureBatch:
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
    market_1 = (
        (valuation_width < _date_lag(valuation_width, 1) * 0.75)
        & (_date_lag(valuation_width, 1) > _prior_mean(valuation_width, 15))
        & (m_ret20 < 0.06)
    )
    condition_1 = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    score_1 = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_2 = (valuation_width > _prior_mean(valuation_width, 12) * 1.35) & (m_body > 0.006)
    condition_2 = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    score_2 = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_3 = (valuation_width > _prior_mean(valuation_width, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_3 = (compress < 1.15) & (ret5 < 0.11) & (loc > 0.55)
    score_3 = 0.6 * body - 0.05 * compress - 0.55 * ret5 - turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 33)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 5)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 11)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (22, 4, 10))[dates]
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
    age_limit = np.asarray((0, 22, 4, 10))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.16, 0.045))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.17, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_normalized_valuation_width_ef77aadfb8cb(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_price_impact_tail_d410027613dd(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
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
    beta_idio = r - beta20 * mbar
    market_stock_residual = _date_average(dates, sample, _indicator((beta_idio > 0) & (part_beta < 0.85), beta_idio))
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    idio10 = stock_rolling(beta_idio, ids, 10)
    idio5 = stock_rolling(beta_idio, ids, 5)
    resid_recent = idio5 - idio10
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    turn5 = stock_rolling(turn, ids, 5)
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    balanced_stock = (part_beta < 1.1) & (idio_var > 0.012) & (idio_var < 0.045)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    turn_base = safe_divide(turn, stock_shift(stock_rolling(turn, ids, 20), ids, 1))
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_ret5 = _date_average(dates, sample, ret5)
    market_1 = (
        (book_impact > _prior_mean(book_impact, 12) * 1.35)
        & (m_body > 0.006)
        & (market_stock_residual > 0.095)
        & (market_beta_shift < 0.58)
    )
    condition_1 = (
        (turn_z > 0.2)
        & (loc > 0.58)
        & (r > -0.055)
        & (ret5 < 0.13)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_1 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (turn_z / 28 + 0.4 * body - 0.6 * ret5)
    market_2 = (
        (book_impact > _prior_mean(book_impact, 16) * 1.12)
        & (m_return > 0.016)
        & (market_stock_residual > 0.095)
        & (market_beta_shift < 0.58)
    )
    condition_2 = (
        (turn_base < 1.55)
        & (loc > 0.47)
        & (r < 0.08)
        & (ret3 < 0.07)
        & (balanced_stock & (ret5 < 0.075) & (loc > 0.53) & (r > -0.09))
    )
    score_2 = (
        -0.9 * ret5 - 0.004 * part_beta + 0.5 * wick - 1.25 * turn5 + (-0.035 * turn_base - 0.7 * ret5 - 0.4 * turn)
    )
    market_3 = (book_impact > _prior_mean(book_impact, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_3 = (
        (turn_z > 0.2)
        & (loc > 0.58)
        & (r > -0.055)
        & (ret5 < 0.13)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_3 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (turn_z / 28 + 0.4 * body - 0.6 * ret5)
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 8), 18)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 8), 12)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 8), 15)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (12, 8, 10))[dates]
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
    age_limit = np.asarray((0, 12, 8, 10))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, True, False, True))[kind_at_entry] & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_price_impact_tail_d410027613dd(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_dollar_volume_reversal_42899815a687(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_1 = (sales_pressure > _prior_mean(sales_pressure, 16) * 1.12) & (m_return > 0.016)
    condition_1 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    score_1 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_2 = (
        (sales_pressure < _date_lag(sales_pressure, 1) * 0.75)
        & (_date_lag(sales_pressure, 1) > _prior_mean(sales_pressure, 15))
        & (m_ret20 < 0.06)
    )
    condition_2 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    score_2 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_3 = (sales_pressure > _prior_mean(sales_pressure, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_3 = (turn_z > 0.2) & (loc > 0.58) & (r > -0.055) & (ret5 < 0.13)
    score_3 = turn_z / 28 + 0.4 * body - 0.6 * ret5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 11)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 46)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 39)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (10, 31, 26))[dates]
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
    age_limit = np.asarray((0, 10, 31, 26))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, True, False, True))[kind_at_entry] & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_dollar_volume_reversal_42899815a687(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_serial_3ccbf200bdcf(panel: PanelView) -> FeatureBatch:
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
    m_streakup = _date_average(
        dates, sample, _indicator((r > 0) & (stock_shift(r, ids, 1) > 0) & (stock_shift(r, ids, 2) > 0), ret3)
    )
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    m_return = _date_average(dates, sample, r)
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    part_beta = np.clip(beta20, -2.0, 4.0)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    corr1 = safe_divide(
        stock_rolling(r * stock_shift(r, ids, 1), ids, 15)
        - stock_rolling(r, ids, 15) * stock_rolling(stock_shift(r, ids, 1), ids, 15),
        stock_rolling(r, ids, 15, mode="std") * stock_rolling(stock_shift(r, ids, 1), ids, 15, mode="std"),
    )
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    m_streak = _date_average(
        dates, sample, _indicator((r < 0) & (stock_shift(r, ids, 1) < 0) & (stock_shift(r, ids, 2) < 0), ret3)
    )
    beta_idio = r - beta20 * mbar
    idio3 = stock_rolling(beta_idio, ids, 3)
    cheap_hedged = idio3 < -0.002
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    idio5 = stock_rolling(beta_idio, ids, 5)
    ma5 = stock_rolling(price, ids, 5)
    market_1 = m_streakup > 0.3
    condition_1 = (
        (r < 0)
        & (ret3 < -0.02)
        & (vol_ratio < 1.7)
        & ((part_beta < 0.94) & (loc > 0.51) & (ret5 < 0.115) & (turn5 < 0.07))
    )
    score_1 = -0.015 * part_beta - 0.65 * ret5 + 0.55 * body - 0.7 * turn5 + (-ret5 - 0.25 * ret20 + 0.08 * corr1)
    market_2 = (m_streak > 0.14) & (m_ret5 < -0.025)
    condition_2 = (
        (r < 0)
        & (ret3 < -0.02)
        & (vol_ratio < 1.7)
        & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
    )
    score_2 = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (-ret5 - 0.25 * ret20 + 0.08 * corr1)
    market_3 = (m_streak > 0.29) & (m_return < -0.015)
    condition_3 = (
        (r < 0)
        & (ret3 < -0.02)
        & (vol_ratio < 1.7)
        & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
    )
    score_3 = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (-ret5 - 0.25 * ret20 + 0.08 * corr1)
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 5), 18)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 5), 6)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 5), 13)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (12, 5, 9))[dates]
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
    age_limit = np.asarray((0, 12, 5, 9))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= (
        has_entry
        & np.asarray((False, False, True, False))[kind_at_entry]
        & ((ret3 > 0.065) | (r > 0.025) & (price > ma5))
    )
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.07, np.inf, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, 0.15, np.inf, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_serial_3ccbf200bdcf(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_false_low_cross_9f864fb1bc0e(panel: PanelView) -> FeatureBatch:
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
    low = panel.column("low")
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    ls_break = (low < stock_shift(low, ids, 1)) & (close > stock_shift(close, ids, 1)) & (wick > 0.009)
    market_false_low = _date_average(dates, sample, _indicator(ls_break, r))
    beta_idio = r - beta20 * mbar
    market_stock_residual = _date_average(dates, sample, _indicator((beta_idio > 0) & (part_beta < 0.85), beta_idio))
    idio3 = stock_rolling(beta_idio, ids, 3)
    cheap_hedged = idio3 < -0.002
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    body = safe_divide(close, open_price) - 1
    high = panel.column("high")
    range_day = safe_divide(high - low, prev)
    noise = safe_divide(np.abs(body), range_day)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    idio5 = stock_rolling(beta_idio, ids, 5)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    skew_range = safe_divide(wick - upper, range_day + 0.001)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    idio10 = stock_rolling(beta_idio, ids, 10)
    resid_recent = idio5 - idio10
    market_1 = (
        (market_false_low > _prior_mean(market_false_low, 16) * 1.12)
        & (m_return > 0.016)
        & (market_stock_residual > 0.095)
        & (market_beta_shift < 0.58)
    )
    condition_1 = (
        (noise < 0.68)
        & (wick > upper)
        & (r < 0.075)
        & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
    )
    score_1 = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (skew_range / 12 - 0.45 * ret3 - turn20)
    market_2 = (market_false_low > _prior_mean(market_false_low, 12) * 1.35) & (m_body > 0.006)
    condition_2 = (
        (noise < 0.68)
        & (wick > upper)
        & (r < 0.075)
        & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
    )
    score_2 = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (skew_range / 12 - 0.45 * ret3 - turn20)
    market_3 = (market_false_low > _prior_mean(market_false_low, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_3 = (
        (noise < 0.68)
        & (wick > upper)
        & (r < 0.075)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_3 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (skew_range / 12 - 0.45 * ret3 - turn20)
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 8), 13)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 8), 12)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 8), 12)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (9, 8, 8))[dates]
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
    age_limit = np.asarray((0, 9, 8, 8))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.022, 0.022))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.11, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_false_low_cross_9f864fb1bc0e(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_raw_gap_risk_2b1f575061a6(panel: PanelView) -> FeatureBatch:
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
    market_stock_residual = _date_average(dates, sample, _indicator((beta_idio > 0) & (part_beta < 0.85), beta_idio))
    idio3 = stock_rolling(beta_idio, ids, 3)
    cheap_hedged = idio3 < -0.002
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    idio5 = stock_rolling(beta_idio, ids, 5)
    turn5 = stock_rolling(turn, ids, 5)
    body = safe_divide(close, open_price) - 1
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    idio10 = stock_rolling(beta_idio, ids, 10)
    resid_recent = idio5 - idio10
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_body = _date_average(dates, sample, body)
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
    market_2 = (
        (market_gap_risk > _prior_mean(market_gap_risk, 16) * 1.12)
        & (m_return > 0.016)
        & (market_stock_residual > 0.095)
        & (market_beta_shift < 0.58)
    )
    condition_2 = (
        (gap < 0.035)
        & (body > 0.013)
        & (loc > 0.61)
        & (ret20 < 0.52)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_2 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (body - 0.7 * gap - 0.3 * ret5)
    market_3 = (market_gap_risk > _prior_mean(market_gap_risk, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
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
    events_2 = _space_events(market_2 & (candidates_2 >= 8), 18)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 8), 8)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (10, 12, 7))[dates]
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
    age_limit = np.asarray((0, 10, 12, 7))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_raw_gap_risk_2b1f575061a6(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_nominal_price_rotation_3652952c13f3(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_cap_diff = _date_average(dates, sample, np.where(close < 11, ret5, np.nan)) - _date_average(
        dates, sample, np.where(close > 35, ret5, np.nan)
    )
    amt_ratio = safe_divide(amount, stock_shift(stock_rolling(amount, ids, 20), ids, 1))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_ret5 = _date_average(dates, sample, ret5)
    market_1 = (return_cap_diff < -0.038) & (m_body > 0)
    condition_1 = (ret3 < 0.08) & (amt_ratio < 1.8) & (r < 0.075)
    score_1 = -0.07 * amt_ratio - 0.85 * ret5 - 1.1 * turn5
    market_2 = (return_cap_diff > _prior_mean(return_cap_diff, 16) * 1.12) & (m_return > 0.016)
    condition_2 = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    score_2 = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    market_3 = (return_cap_diff > _prior_mean(return_cap_diff, 16) * 1.12) & (m_ret5 < -0.013)
    condition_3 = (ret3 < 0.08) & (amt_ratio < 1.8) & (r < 0.075)
    score_3 = -0.07 * amt_ratio - 0.85 * ret5 - 1.1 * turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 39)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 22)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 16)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 15, 15))[dates]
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
    age_limit = np.asarray((0, 26, 15, 15))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, True, False))[kind_at_entry] & ((ret3 > 0.095) | (r < -0.13))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, np.inf, 0.045))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, np.inf, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_nominal_price_rotation_3652952c13f3(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_overnight_c1a21027ed96(panel: PanelView) -> FeatureBatch:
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
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_1 = (np.abs(m_spread) > 0.017) & (m_overnight * _prior_mean(m_body, 5) < 0)
    condition_1 = (accum_overnight < 0.012) & (gap < 0.018) & (vol_ratio < 1.5)
    score_1 = -turn5 - 0.65 * ret5 - accum_overnight
    market_2 = (_prior_mean(m_spread, 4) > 0.002) & (m_body > 0.02)
    condition_2 = (accum_overnight > 0.003) & (r < 0.045) & (ret5 < 0.07)
    score_2 = accum_overnight - 0.3 * ret5 - turn
    market_3 = (_prior_mean(m_body, 5) < -0.004) & (m_overnight > 0.005)
    condition_3 = (accum_overnight < 0.012) & (gap < 0.018) & (vol_ratio < 1.5)
    score_3 = -turn5 - 0.65 * ret5 - accum_overnight
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 7), 39)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 7), 5)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 7), 27)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 4, 18))[dates]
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
    age_limit = np.asarray((0, 26, 4, 18))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.11, np.inf, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, 0.15, np.inf, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_overnight_c1a21027ed96(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_flow_spread_92744e083d85(panel: PanelView) -> FeatureBatch:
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
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_slow = stock_rolling(flow, ids, 20)
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    flow_division = _date_average(dates, sample, np.minimum(flow_jump, 3) ** 2)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    flow_lag = stock_shift(flow, ids, 1)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_return = _date_average(dates, sample, r)
    m_ret5 = _date_average(dates, sample, ret5)
    flow_avg = stock_rolling(flow, ids, 5)
    flow_div = flow_avg - 5 * ret5
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    market_1 = (flow_division > _prior_mean(flow_division, 12) * 1.35) & (m_body > 0.006)
    condition_1 = (flow > 0) & (flow_lag < 0) & (loc > 0.55) & (ret5 < 0.12)
    score_1 = flow - flow_lag + 0.25 * body - 0.3 * ret5
    market_2 = (flow_division > _prior_mean(flow_division, 16) * 1.12) & (m_return > 0.016)
    condition_2 = (flow > 0) & (flow_lag < 0) & (loc > 0.55) & (ret5 < 0.12)
    score_2 = flow - flow_lag + 0.25 * body - 0.3 * ret5
    market_3 = (flow_division > _prior_mean(flow_division, 16) * 1.12) & (m_ret5 < -0.013)
    condition_3 = (flow_div > 0.02) & (flow > -0.025) & (ret20 < 0.2)
    score_3 = flow_div / 4.0 - 1.2 * turn
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 8), 13)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 8), 5)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 8), 13)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (12, 4, 9))[dates]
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
    age_limit = np.asarray((0, 12, 4, 9))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, True, True, False))[kind_at_entry] & ((flow < -0.08) & (r > 0.025))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, np.inf, 0.022))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, np.inf, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_flow_spread_92744e083d85(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_turnover_abnormal_f3c3d7d7774b(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    market_1 = (trading_surge < _prior_mean(trading_surge, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    condition_1 = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    score_1 = turn_eff / 100 - 0.55 * ret5 - turn5
    market_2 = (trading_surge > _prior_mean(trading_surge, 12) * 1.35) & (m_return < -0.014)
    condition_2 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    score_2 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_3 = (trading_surge > _prior_mean(trading_surge, 16) * 1.12) & (m_return > 0.016)
    condition_3 = (turn_z > 0.2) & (loc > 0.58) & (r > -0.055) & (ret5 < 0.13)
    score_3 = turn_z / 28 + 0.4 * body - 0.6 * ret5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 39)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 9)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 6)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 8, 4))[dates]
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
    age_limit = np.asarray((0, 26, 8, 4))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, True, False, False))[kind_at_entry] & ((turn_z > 1.5) & (r > 0.03))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.16, 0.045))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.17, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_turnover_abnormal_f3c3d7d7774b(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_seq_shortcap_body_leaders_ec8d2f1baa31(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (_prior_max(_indicator(m_volterm > 0.24, m_return), 12) > 0) & (market_push_range > 0.14)
    setup_first = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(m_volterm > 0.24, m_return), 24) > 0) & (market_push_range > 0.14) & (m_ret5 < 0.014)
    )
    setup_second = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 23)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 23)
    event_type = _select_event_type(days_first, days_second, 22, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.11)
    loss_limit = np.where(first_origin, np.inf, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_shortcap_body_leaders_ec8d2f1baa31(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_negative_beta_residual_b190bd9736c7(panel: PanelView) -> FeatureBatch:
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
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    beta_idio = r - beta20 * mbar
    hedged_underflow = _date_average(dates, sample, _indicator((beta_idio < -0.018) & (r < 0), beta_idio))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    market_first = (hedged_underflow > _prior_mean(hedged_underflow, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_first = (vol5 < vol20 * 1.2) & (ret3 < 0.075) & (vol_ratio < 1.5)
    rank_first = -vol5 - 0.85 * ret5 - turn5
    market_second = (hedged_underflow > _prior_mean(hedged_underflow, 16) * 1.12) & (m_return > 0.016)
    setup_second = (beta_idio < 0) & (ret5 < 0.07) & (loc > 0.46)
    rank_second = -beta_idio - 0.6 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 11)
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
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_negative_beta_residual_b190bd9736c7(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_positive_beta_residual_238ac64b42db(panel: PanelView) -> FeatureBatch:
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
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    beta_idio = r - beta20 * mbar
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    price_resid_tail = _date_average(
        dates, sample, _indicator((beta_idio > 0.022) & (idio_var < 0.047), beta_idio + idio_var)
    )
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    market_1 = (price_resid_tail > _prior_mean(price_resid_tail, 12) * 1.35) & (m_return < -0.014)
    condition_1 = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    score_1 = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_2 = (price_resid_tail > _prior_mean(price_resid_tail, 16) * 1.12) & (m_ret5 < -0.013)
    condition_2 = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    score_2 = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_3 = (price_resid_tail > _prior_mean(price_resid_tail, 16) * 1.12) & (m_return > 0.016)
    condition_3 = (vol5 < vol20 * 1.2) & (ret3 < 0.075) & (vol_ratio < 1.5)
    score_3 = -vol5 - 0.85 * ret5 - turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 27)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 33)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 23)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 22, 22))[dates]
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
    age_limit = np.asarray((0, 26, 22, 22))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, True, False))[kind_at_entry] & ((vol5 > vol20 * 1.25) & (r > 0.02))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_positive_beta_residual_238ac64b42db(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_volterm_6c50f7899015(panel: PanelView) -> FeatureBatch:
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
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    downrisk = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 20))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_1 = (m_volterm > 0.18) & (m_return < -0.015)
    condition_1 = (compress < 0.82) & (vol_ratio < 1.55) & (ret5 < 0.065)
    score_1 = -compress - 2 * ret5 - 2 * vol20
    market_2 = (m_volterm > 0.11) & (m_ret5 < -0.035)
    condition_2 = (compress < 0.82) & (vol_ratio < 1.55) & (ret5 < 0.065)
    score_2 = -compress - 2 * ret5 - 2 * vol20
    market_3 = m_volterm > 0.28
    condition_3 = (vol5 < vol20 * 1.2) & (ret3 < 0.055) & (vol_ratio < 1.5)
    score_3 = -turn5 - ret5 - 2 * downrisk
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 7), 27)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 7), 12)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 7), 11)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (18, 8, 10))[dates]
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
    age_limit = np.asarray((0, 18, 8, 10))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, False, True))[kind_at_entry] & ((vol5 > vol20 * 1.2) & (r > 0.025))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.07, 0.045, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, 0.12, 0.11, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_volterm_6c50f7899015(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_seq_divided_nominal_body_leaders_3d5ebdb2c92a(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_cap_diff = _date_average(dates, sample, np.where(close < 11, ret5, np.nan)) - _date_average(
        dates, sample, np.where(close > 35, ret5, np.nan)
    )
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_1 = (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 24) > 0) & (market_push_range > 0.14)
    condition_1 = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_1 = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_2 = (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 3) > 0) & (market_push_range > 0.14)
    condition_2 = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_2 = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_3 = (
        (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 12) > 0)
        & (market_push_range > 0.14)
        & (m_ret5 < 0.014)
    )
    condition_3 = (ret5 < 0.15) & (loc > 0.45) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    score_3 = -0.9 * ret5 - turn5 + 0.6 * wick
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 39)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 27)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 12)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 26, 8))[dates]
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
    age_limit = np.asarray((0, 26, 26, 8))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.11, 0.07))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.15, 0.12))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_seq_divided_nominal_body_leaders_3d5ebdb2c92a(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_dollar_volume_level_c44009334567(panel: PanelView) -> FeatureBatch:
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
    volume_illiquid = np.log(np.maximum(amount, 1)) - np.log(np.maximum(stock_rolling(amount, ids, 30), 1))
    market_volume_illiquid = _date_average(dates, sample, np.clip(volume_illiquid, -2, 2))
    m_return = _date_average(dates, sample, r)
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    beta_idio = r - beta20 * mbar
    idio3 = stock_rolling(beta_idio, ids, 3)
    cheap_hedged = idio3 < -0.002
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    part_beta = np.clip(beta20, -2.0, 4.0)
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    turn5 = stock_rolling(turn, ids, 5)
    turn_contraction = safe_divide(turn5, turn20)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    idio5 = stock_rolling(beta_idio, ids, 5)
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    beta_two = safe_divide(
        stock_rolling(r * mbar, ids, 11) - stock_rolling(r, ids, 11) * stock_rolling(mbar, ids, 11),
        stock_rolling(mbar * mbar, ids, 11) - stock_rolling(mbar, ids, 11) ** 2,
    )
    market_beta_shift = _date_average(dates, sample, _indicator(beta_two < part_beta * 0.75, part_beta))
    market_stock_residual = _date_average(dates, sample, _indicator((beta_idio > 0) & (part_beta < 0.85), beta_idio))
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    idio10 = stock_rolling(beta_idio, ids, 10)
    resid_recent = idio5 - idio10
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_first = (market_volume_illiquid > 0.27) & (m_body > 0)
    setup_first = (
        (turn_contraction < 1.25)
        & (ret20 < 0.3)
        & (ret3 < 0.065)
        & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
    )
    rank_first = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (-0.035 * turn_contraction - 0.7 * ret5 - 0.5 * lossvol)
    market_second = (
        (market_volume_illiquid > _prior_mean(market_volume_illiquid, 16) * 1.12)
        & (m_return > 0.016)
        & (market_stock_residual > 0.095)
        & (market_beta_shift < 0.58)
    )
    setup_second = (
        (turn_z > 0.2)
        & (loc > 0.58)
        & (r > -0.055)
        & (ret5 < 0.13)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    rank_second = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (turn_z / 28 + 0.4 * body - 0.6 * ret5)
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 8), 6)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 8), 18)
    event_type = _select_event_type(days_first, days_second, 5, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 5, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_dollar_volume_level_c44009334567(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_liquid_leader_rotation_354d0af01e73(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_1 = (major_price_spread > _prior_mean(major_price_spread, 12) * 1.35) & (m_body > 0.006)
    condition_1 = (turn_base < 1.55) & (loc > 0.47) & (r < 0.08) & (ret3 < 0.07)
    score_1 = -0.035 * turn_base - 0.7 * ret5 - 0.4 * turn
    market_2 = (major_price_spread < -0.009) & (m_ret5 < 0.02)
    condition_2 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    score_2 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_3 = (major_price_spread > _prior_mean(major_price_spread, 16) * 1.12) & (m_return > 0.016)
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
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.16, np.inf, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, 0.17, np.inf, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_liquid_leader_rotation_354d0af01e73(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_seq_low_hold_body_leaders_e927fec98f2b(panel: PanelView) -> FeatureBatch:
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
    low = panel.column("low")
    low10 = stock_shift(stock_rolling(low * factor, ids, 10, mode="min"), ids, 1)
    price = close * factor
    m_lows = _date_average(dates, sample, _indicator(price < low10, low10))
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (_prior_max(_indicator(m_lows > 0.14, m_return), 6) > 0) & (market_push_range > 0.14)
    setup_first = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(m_lows > 0.14, m_return), 3) > 0) & (market_push_range > 0.14)
    setup_second = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 7)
    event_type = _select_event_type(days_first, days_second, 26, 5)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 5)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_low_hold_body_leaders_e927fec98f2b(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_traded_range_without_followthrough_d981992f96cc(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    spread_sharp = (range_score > 1.2) & (np.abs(r) < 0.015) & (vol_ratio > 1.3)
    market_spread_sharp = _date_average(dates, sample, _indicator(spread_sharp, range_score))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    noise = safe_divide(np.abs(body), range_day)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    skew_range = safe_divide(wick - upper, range_day + 0.001)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (market_spread_sharp > _prior_mean(market_spread_sharp, 16) * 1.12) & (m_return > 0.016)
    setup_first = (noise < 0.68) & (wick > upper) & (r < 0.075)
    rank_first = skew_range / 12 - 0.45 * ret3 - turn20
    market_second = (market_spread_sharp > _prior_mean(market_spread_sharp, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (wick > 0.004) & (wick_mean > 0) & (ret5 < 0.1) & (r < 0.07)
    rank_second = wick_mean + wick - 0.5 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 23)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 46)
    event_type = _select_event_type(days_first, days_second, 22, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.16)
    loss_limit = np.where(first_origin, np.inf, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_traded_range_without_followthrough_d981992f96cc(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_auction_sign_flip_49f505ce76cb(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    auction_reversal = (r * stock_shift(r, ids, 1) < 0) & (gap * stock_shift(r, ids, 1) < 0) & (np.abs(gap) > 0.007)
    market_auction_flip = _date_average(dates, sample, _indicator(auction_reversal, gap))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    body = safe_divide(close, open_price) - 1
    path_body = stock_rolling(np.abs(body), ids, 10)
    path_gap = stock_rolling(np.abs(gap), ids, 10)
    overnight_fraction = safe_divide(path_gap, path_gap + path_body)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    market_first = (market_auction_flip > _prior_mean(market_auction_flip, 12) * 1.35) & (m_return < -0.014)
    setup_first = (overnight_fraction < 0.55) & (ret5 < 0.11) & (loc > 0.48)
    rank_first = -0.18 * overnight_fraction - 0.6 * ret5 - 0.45 * turn5
    market_second = (market_auction_flip > _prior_mean(market_auction_flip, 16) * 1.12) & (m_return > 0.016)
    setup_second = (gap < 0.035) & (body > 0.013) & (loc > 0.61) & (ret20 < 0.52)
    rank_second = body - 0.7 * gap - 0.3 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 32)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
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
    exit_event |= same_stock & ~first_origin & ((gap > 0.022) | (body > 0.058))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_auction_sign_flip_49f505ce76cb(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_dispersion_aftershock_red_trim_6b348964a3bc(panel: PanelView) -> FeatureBatch:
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
    m_disp = np.sqrt(np.maximum(_date_average(dates, sample, r * r) - m_return * m_return, 0))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_after_pressure = _indicator((stock_shift(ret5, ids, 1) < -0.06) & (r > 0.025) & (loc > 0.6), ret5)
    market_pressure_release = _date_average(dates, sample, return_after_pressure)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    beta_idio = r - beta20 * mbar
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    market_first = (_prior_max(_indicator(m_disp > 0.038, m_return), 3) > 0) & (market_pressure_release > 0.075)
    setup_first = (r > -0.035) & (r < 0.075) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = -ret5 - 0.8 * turn5 + 0.4 * wick - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(m_disp > 0.038, m_return), 6) > 0) & (market_pressure_release > 0.075) & (m_body > 0.006)
    )
    setup_second = (idio_var > 0.016) & (ret5 < 0.14) & ((r > -0.035) & (r < 0.075))
    rank_second = -ret5 - 0.8 * turn5 + 0.4 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 6)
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
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_dispersion_aftershock_red_trim_6b348964a3bc(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_float_liquidity_divide_98362a2ef3c9(panel: PanelView) -> FeatureBatch:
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
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    traded = (turn20 > 0.065) & np.isfinite(ret20)
    active_move = _date_average(dates, sample, np.where(traded, r, np.nan))
    fragile = (turn20 < 0.025) & np.isfinite(ret20)
    fragile_move = _date_average(dates, sample, np.where(fragile, r, np.nan))
    fragility_spread = fragile_move - active_move
    m_return = _date_average(dates, sample, r)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_first = (fragility_spread > _prior_mean(fragility_spread, 12) * 1.35) & (m_return < -0.014)
    setup_first = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    rank_first = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    market_second = (fragility_spread > _prior_mean(fragility_spread, 12) * 1.35) & (m_body > 0.006)
    setup_second = fragile | traded & (loc > 0.62)
    rank_second = -0.7 * ret5 - turn5 + 0.5 * body
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 12)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 23)
    event_type = _select_event_type(days_first, days_second, 8, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 8, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_float_liquidity_divide_98362a2ef3c9(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_low_risk_vol_release_253e06368267(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    low_volpop = (stock_shift(vol5, ids, 1) < stock_shift(vol20, ids, 1) * 0.65) & (vol5 > vol20)
    market_low_volpop = _date_average(dates, sample, _indicator(low_volpop, vol5 + vol20))
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    loc = safe_divide(close - low, high - low)
    market_first = (market_low_volpop > _prior_mean(market_low_volpop, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_first = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    rank_first = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_second = (market_low_volpop > _prior_mean(market_low_volpop, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = low_volpop & (loc > 0.54) & (ret5 < 0.17)
    rank_second = body - 0.55 * ret5 - 0.7 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 18)
    event_type = _select_event_type(days_first, days_second, 31, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.11)
    loss_limit = np.where(first_origin, np.inf, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_low_risk_vol_release_253e06368267(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_demand_price_correlation_9550962fb584(panel: PanelView) -> FeatureBatch:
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
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    turn_corr = safe_divide(
        stock_rolling(r * turn, ids, 15) - stock_rolling(r, ids, 15) * stock_rolling(turn, ids, 15),
        vol20 * stock_rolling(turn, ids, 15, mode="std") + 5e-05,
    )
    market_turn_corr = _date_average(dates, sample, np.clip(turn_corr, -1, 1))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    m_vol_ratio = _date_average(dates, sample, np.minimum(vol_ratio, 6))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn5 = stock_rolling(turn, ids, 5)
    market_1 = (market_turn_corr > _prior_mean(market_turn_corr, 16) * 1.12) & (m_return > 0.016)
    condition_1 = (turn_z > 0.2) & (loc > 0.58) & (r > -0.055) & (ret5 < 0.13)
    score_1 = turn_z / 28 + 0.4 * body - 0.6 * ret5
    market_2 = (market_turn_corr > 0.14) & (m_body > 0.002)
    condition_2 = (turn_z > 0.2) & (loc > 0.58) & (r > -0.055) & (ret5 < 0.13)
    score_2 = turn_z / 28 + 0.4 * body - 0.6 * ret5
    market_3 = (market_turn_corr < _prior_mean(market_turn_corr, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    condition_3 = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    score_3 = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 6)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 16)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 39)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (5, 15, 26))[dates]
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
    age_limit = np.asarray((0, 5, 15, 26))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, True, True))[kind_at_entry] & ((turn_z > 1.5) & (r > 0.03))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.045, 0.095, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, 0.11, 0.15, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_demand_price_correlation_9550962fb584(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_vwap_slippage_band_2205dfa8f95a(panel: PanelView) -> FeatureBatch:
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
    traded_shares_value = safe_divide(amount * 1000, close * volume) - 1
    market_price_vwap_equivalence = _date_average(dates, sample, np.abs(traded_shares_value))
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    noise = safe_divide(np.abs(body), range_day)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    skew_range = safe_divide(wick - upper, range_day + 0.001)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (market_price_vwap_equivalence > _prior_mean(market_price_vwap_equivalence, 12) * 1.35) & (
        m_body > 0.006
    )
    setup_first = (noise < 0.68) & (wick > upper) & (r < 0.075)
    rank_first = skew_range / 12 - 0.45 * ret3 - turn20
    market_second = (market_price_vwap_equivalence > _prior_mean(market_price_vwap_equivalence, 16) * 1.12) & (
        m_ret5 < -0.013
    )
    setup_second = (noise < 0.68) & (wick > upper) & (r < 0.075)
    rank_second = skew_range / 12 - 0.45 * ret3 - turn20
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 18)
    event_type = _select_event_type(days_first, days_second, 22, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_vwap_slippage_band_2205dfa8f95a(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_silent_accumulation_f5d93b562363(panel: PanelView) -> FeatureBatch:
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
    days_second = _space_events(market_second & (count_second >= 9), 32)
    event_type = _select_event_type(days_first, days_second, 12, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 12, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.07)
    loss_limit = np.where(first_origin, 0.17, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_silent_accumulation_f5d93b562363(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_divided_nominal_idio_switch_d4d07cd6fbd2(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    residual = r - m_return[dates]
    resid5 = stock_rolling(residual, ids, 5)
    relative_strength_renewal = _indicator((residual > 0.025) & (resid5 < 0.025) & (r > -0.045), residual)
    market_resid_break = _date_average(dates, sample, relative_strength_renewal)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_cap_diff = _date_average(dates, sample, np.where(close < 11, ret5, np.nan)) - _date_average(
        dates, sample, np.where(close > 35, ret5, np.nan)
    )
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    market_1 = (
        (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 6) > 0)
        & (market_resid_break > 0.08)
        & (m_body > 0.006)
    )
    condition_1 = (residual > 0) & (loc > 0.5) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_1 = residual - 0.6 * ret5 - 0.6 * turn5 - 0.6 * lossvol - 0.3 * turn5
    market_2 = (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 6) > 0) & (market_resid_break > 0.08)
    condition_2 = (ret5 < 0.15) & (loc > 0.45) & ((residual > 0) & (loc > 0.5))
    score_2 = residual - 0.6 * ret5 - 0.6 * turn5
    market_3 = (
        (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 6) > 0)
        & (market_resid_break > 0.08)
        & (m_ret5 < 0.014)
    )
    condition_3 = (ret5 < 0.15) & (loc > 0.45) & ((residual > 0) & (loc > 0.5))
    score_3 = residual - 0.6 * ret5 - 0.6 * turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 33)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 46)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 9)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (22, 31, 8))[dates]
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
    age_limit = np.asarray((0, 22, 31, 8))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, np.inf, 0.045))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, np.inf, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_seq_divided_nominal_idio_switch_d4d07cd6fbd2(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_lowest_low_reclaim_f8b9fb38ad14(panel: PanelView) -> FeatureBatch:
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
    amt_ratio = safe_divide(amount, stock_shift(stock_rolling(amount, ids, 20), ids, 1))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (low_recovery > _prior_mean(low_recovery, 16) * 1.12) & (m_return > 0.016)
    setup_first = (ret3 < 0.08) & (amt_ratio < 1.8) & (r < 0.075)
    rank_first = -0.07 * amt_ratio - 0.85 * ret5 - 1.1 * turn5
    market_second = (low_recovery > _prior_mean(low_recovery, 12) * 1.35) & (m_body > 0.006)
    setup_second = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_second = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 39)
    event_type = _select_event_type(days_first, days_second, 26, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_lowest_low_reclaim_f8b9fb38ad14(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_forced_prices_end_down_752e4217bb6c(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    floor_limit = panel.column("down_limit")
    low = panel.column("low")
    hit_down = (low <= floor_limit * 1.001) & (floor_limit < prev * 0.93) & (floor_limit > 0)
    m_down = _date_average(dates, sample, _indicator(hit_down, floor_limit))
    near_floor = m_down
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (
        (_prior_max(_indicator(near_floor > 0.008, m_return), 24) > 0) & (near_floor < 0.0055) & (m_body > 0.006)
    )
    setup_first = (r > -0.085) & (ret5 < 0.08) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = -0.9 * ret5 - 0.8 * turn5 + 0.55 * wick - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(near_floor > 0.008, m_return), 12) > 0) & (near_floor < 0.0055)
    setup_second = (r > -0.17) & (ret5 < 0.14) & ((r > -0.085) & (ret5 < 0.08))
    rank_second = -0.9 * ret5 - 0.8 * turn5 + 0.55 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 19)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 4)
    event_type = _select_event_type(days_first, days_second, 18, 3)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 3)
    exit_event = same_stock & (rows - origin >= max_age)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_forced_prices_end_down_752e4217bb6c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_gap_body_disagreement_9352c52b1e19(panel: PanelView) -> FeatureBatch:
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
    m_body = _date_average(dates, sample, body)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    m_ret20 = _date_average(dates, sample, ret20)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (both_sessions > _prior_mean(both_sessions, 12) * 1.35) & (m_body > 0.006)
    setup_first = (accum_overnight < 0.015) & (body > 0) & (ret5 < 0.16)
    rank_first = -accum_overnight + 0.7 * body - 0.4 * ret5
    market_second = (
        (both_sessions < _date_lag(both_sessions, 1) * 0.75)
        & (_date_lag(both_sessions, 1) > _prior_mean(both_sessions, 15))
        & (m_ret20 < 0.06)
    )
    setup_second = (gap < 0.01) & (ret5 < 0.075) & (loc > 0.48)
    rank_second = -gap - 0.75 * ret5 - turn5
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
    profit_limit = np.where(first_origin, 0.07, np.inf)
    loss_limit = np.where(first_origin, 0.12, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_gap_body_disagreement_9352c52b1e19(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_down_limit_supply_0a78f75fbe94(panel: PanelView) -> FeatureBatch:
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
    floor_limit = panel.column("down_limit")
    low = panel.column("low")
    hit_down = (low <= floor_limit * 1.001) & (floor_limit < prev * 0.93) & (floor_limit > 0)
    m_down = _date_average(dates, sample, _indicator(hit_down, floor_limit))
    near_floor = m_down
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_ret5 = _date_average(dates, sample, ret5)
    amt_ratio = safe_divide(amount, stock_shift(stock_rolling(amount, ids, 20), ids, 1))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    market_first = (near_floor > _prior_mean(near_floor, 12) * 1.35) & (m_return < -0.014)
    setup_first = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_first = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    market_second = (near_floor > _prior_mean(near_floor, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (ret3 < 0.08) & (amt_ratio < 1.8) & (r < 0.075)
    rank_second = -0.07 * amt_ratio - 0.85 * ret5 - 1.1 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 12)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 22)
    event_type = _select_event_type(days_first, days_second, 8, 15)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 8, 15)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_down_limit_supply_0a78f75fbe94(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_new_listing_d06a0d554ade(panel: PanelView) -> FeatureBatch:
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
    m_body = _date_average(dates, sample, body)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol5 = stock_rolling(r, ids, 5, mode="std")
    market_1 = (m_ret20 > -0.04) & (m_ret5 < 0.025)
    condition_1 = (recent_debut > 0) & (ret5 < 0.1) & (vol_ratio < 1.25) & (loc > 0.48)
    score_1 = -ret5 - turn
    market_2 = m_return > 0.014
    condition_2 = (recent_debut > 0) & (r > 0.007) & (loc > 0.6) & (ret5 < 0.18)
    score_2 = body - 0.35 * ret5 - 0.5 * turn
    market_3 = m_body > 0.007
    condition_3 = (recent_debut > 0) & (r < 0.08) & (ret3 < 0.09)
    score_3 = -vol5 - 0.5 * ret3 - turn
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 5), 39)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 5), 6)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 5), 23)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 4, 22))[dates]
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
    age_limit = np.asarray((0, 26, 4, 22))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, True, False, True))[kind_at_entry] & ((r > 0.075) | (vol_ratio > 2.0))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_new_listing_d06a0d554ade(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_double_floor_29ddff398e1f(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    low = panel.column("low")
    ma10 = stock_rolling(price, ids, 10)
    twin_hl = (np.abs(safe_divide(low, stock_shift(low, ids, 1)) - 1) < 0.005) & (price > ma10 * 0.95)
    market_twin_low = _date_average(dates, sample, _indicator(twin_hl, r))
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (market_twin_low > _prior_mean(market_twin_low, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_first = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_first = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    market_second = (market_twin_low > _prior_mean(market_twin_low, 16) * 1.12) & (m_return > 0.016)
    setup_second = twin_hl & (loc > 0.55) & (ret5 < 0.1)
    rank_second = loc / 9 + wick - 0.6 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 8), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 8), 10)
    event_type = _select_event_type(days_first, days_second, 10, 9)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 9)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((upper > 0.027) & (r > 0.013))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.037, np.inf)
    loss_limit = np.where(first_origin, 0.14, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_double_floor_29ddff398e1f(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_forced_liquidation_be6740f34638(panel: PanelView) -> FeatureBatch:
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
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    m_vol_ratio = _date_average(dates, sample, np.minimum(vol_ratio, 6))
    turn_return = safe_divide(r, turn + 0.002)
    turn_eff = stock_rolling(turn_return, ids, 5)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (bad_turn < _prior_mean(bad_turn, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    setup_first = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_first = turn_eff / 100 - 0.55 * ret5 - turn5
    market_second = (bad_turn > _prior_mean(bad_turn, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_second = turn_eff / 100 - 0.55 * ret5 - turn5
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
    profit_limit = np.where(first_origin, np.inf, 0.11)
    loss_limit = np.where(first_origin, np.inf, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_forced_liquidation_be6740f34638(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_shortcap_turnover_led_7b36b331f1db(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    m_volterm = _date_average(dates, sample, _indicator(vol5 > vol20 * 1.3, vol20 + vol5))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    signed_turn = np.sign(r) * turn
    tvolume = stock_rolling(signed_turn, ids, 5)
    turn_bal = _date_average(dates, sample, np.clip(tvolume, -0.35, 0.35))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn20 = stock_rolling(turn, ids, 20)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (_prior_max(_indicator(m_volterm > 0.24, m_return), 24) > 0) & (turn_bal > 0.006) & (m_body > 0.006)
    setup_first = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(m_volterm > 0.24, m_return), 6) > 0) & (turn_bal > 0.006) & (m_body > 0.006)
    setup_second = (vol5 < vol20 * 1.65) & (r > -0.14) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_second = -0.9 * ret5 - turn5 + 0.6 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 19)
    event_type = _select_event_type(days_first, days_second, 31, 18)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 18)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_shortcap_turnover_led_7b36b331f1db(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_lower_limit_rebound_fa05ac495f24(panel: PanelView) -> FeatureBatch:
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
    floor_limit = panel.column("down_limit")
    low = panel.column("low")
    hit_down = (low <= floor_limit * 1.001) & (floor_limit < prev * 0.93) & (floor_limit > 0)
    failed_down = _indicator(hit_down & (close > floor_limit * 1.025), floor_limit)
    bounce_limit = _date_average(dates, sample, failed_down)
    m_return = _date_average(dates, sample, r)
    amt_ratio = safe_divide(amount, stock_shift(stock_rolling(amount, ids, 20), ids, 1))
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (bounce_limit > _prior_mean(bounce_limit, 16) * 1.12) & (m_return > 0.016)
    setup_first = (ret3 < 0.08) & (amt_ratio < 1.8) & (r < 0.075)
    rank_first = -0.07 * amt_ratio - 0.85 * ret5 - 1.1 * turn5
    market_second = (bounce_limit > _prior_mean(bounce_limit, 12) * 1.35) & (m_return < -0.014)
    setup_second = (ret3 < 0.08) & (amt_ratio < 1.8) & (r < 0.075)
    rank_second = -0.07 * amt_ratio - 0.85 * ret5 - 1.1 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 27)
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
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_lower_limit_rebound_fa05ac495f24(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_below_open_low_reclaim_5c444a06e728(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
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
    m_body = _date_average(dates, sample, body)
    m_return = _date_average(dates, sample, r)
    gap = safe_divide(open_price, prev) - 1
    overnight_vol = stock_rolling(gap, ids, 15, mode="std")
    market_gap_risk = _date_average(dates, sample, overnight_vol)
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (
        (_prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 24) > 0)
        & (low_recovery > 0.065)
        & (m_body > 0.006)
    )
    stock_setup = (gap < 0.023) & (ret5 < 0.12) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    priority = -0.9 * ret5 - turn5 + 0.6 * wick
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 27)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 18)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_seq_below_open_low_reclaim_5c444a06e728(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_panicked_flow_overnight_flip_cc3cdaaafa6e(panel: PanelView) -> FeatureBatch:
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
    m_gap = _date_average(dates, sample, gap)
    m_return = _date_average(dates, sample, r)
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    flow_avg = stock_rolling(flow, ids, 5)
    outflow_breadth = _date_average(dates, sample, _indicator(flow_avg < -0.045, flow_avg))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (
        (_prior_max(_indicator(outflow_breadth > 0.18, m_return), 12) > 0) & (m_gap > 0.003) & (m_body > 0.006)
    )
    setup_first = (gap < 0.025) & (loc > 0.51) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = -gap - 0.56 * ret5 + 0.42 * body - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(outflow_breadth > 0.18, m_return), 6) > 0) & (m_gap > 0.003) & (m_body > 0.006)
    )
    setup_second = (gap < 0.025) & (loc > 0.51) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = -gap - 0.56 * ret5 + 0.42 * body - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 18)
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
    exit_event |= same_stock & first_origin & ((flow < -0.08) & (r > 0.025))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_panicked_flow_overnight_flip_cc3cdaaafa6e(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_opening_followthrough_5c59317551d3(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    path_body = stock_rolling(np.abs(body), ids, 10)
    path_gap = stock_rolling(np.abs(gap), ids, 10)
    overnight_fraction = safe_divide(path_gap, path_gap + path_body)
    market_first = (confirm_open > _prior_mean(confirm_open, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_first = (stock_rolling(gap, ids, 5) > -0.012) & (r < 0.075) & (turn < 0.075)
    rank_first = stock_rolling(gap, ids, 5) - 0.6 * ret5 - turn5
    market_second = (confirm_open > _prior_mean(confirm_open, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (overnight_fraction < 0.55) & (ret5 < 0.11) & (loc > 0.48)
    rank_second = -0.18 * overnight_fraction - 0.6 * ret5 - 0.45 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 13)
    event_type = _select_event_type(days_first, days_second, 22, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.045)
    loss_limit = np.where(first_origin, 0.17, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_opening_followthrough_5c59317551d3(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_outside_cluster_71d15f5523da(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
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
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (outer_day > _prior_mean(outer_day, 16) * 1.12) & (m_return > 0.016)
    stock_setup = (close > stock_shift(open_price, ids, 1)) & (loc > 0.55) & (gap <= 0.01) & (r < 0.12) & (ret5 < 0.14)
    priority = body - 0.4 * ret5 - turn
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 6)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 5)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_outside_cluster_71d15f5523da(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_range_fear_inside_break_89deb0f1b9ee(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    atr_tails = _date_average(dates, sample, _indicator(range_score > 1.6, range_score))
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    inside = _indicator(
        (high * factor < stock_shift(high * factor, ids, 1)) & (low * factor > stock_shift(low * factor, ids, 1)), ret1
    )
    loc = safe_divide(close - low, high - low)
    retest_inside = (stock_shift(inside, ids, 1) > 0) & (price > stock_shift(high * factor, ids, 1)) & (loc > 0.55)
    market_inside_break = _date_average(dates, sample, _indicator(retest_inside, inside))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (_prior_max(_indicator(atr_tails > 0.14, m_return), 3) > 0) & (market_inside_break > 0.04)
    setup_first = (range_score > 0.65) & (r > -0.115) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_first = -0.9 * ret5 - turn5 + 0.6 * wick
    market_second = (_prior_max(_indicator(atr_tails > 0.14, m_return), 24) > 0) & (market_inside_break > 0.04)
    setup_second = (range_score > 0.65) & (r > -0.115) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_second = -0.9 * ret5 - turn5 + 0.6 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 33)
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
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_range_fear_inside_break_89deb0f1b9ee(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_below_open_inside_break_42ae15a13a98(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    overnight_vol = stock_rolling(gap, ids, 15, mode="std")
    market_gap_risk = _date_average(dates, sample, overnight_vol)
    factor = panel.column("adj_factor")
    high = panel.column("high")
    low = panel.column("low")
    price = close * factor
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    inside = _indicator(
        (high * factor < stock_shift(high * factor, ids, 1)) & (low * factor > stock_shift(low * factor, ids, 1)), ret1
    )
    loc = safe_divide(close - low, high - low)
    retest_inside = (stock_shift(inside, ids, 1) > 0) & (price > stock_shift(high * factor, ids, 1)) & (loc > 0.55)
    market_inside_break = _date_average(dates, sample, _indicator(retest_inside, inside))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    market_first = (
        _prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 6) > 0
    ) & (market_inside_break > 0.04)
    setup_first = (gap < 0.023) & (ret5 < 0.12) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_first = -0.9 * ret5 - turn5 + 0.6 * wick
    market_second = (
        (_prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 12) > 0)
        & (market_inside_break > 0.04)
        & (m_body > 0.006)
    )
    setup_second = (gap < 0.023) & (ret5 < 0.12) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_second = -0.9 * ret5 - turn5 + 0.6 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 18)
    event_type = _select_event_type(days_first, days_second, 22, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_below_open_inside_break_42ae15a13a98(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_below_open_overnight_flip_b9d9571dde62(panel: PanelView) -> FeatureBatch:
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
    gap = safe_divide(open_price, prev) - 1
    m_gap = _date_average(dates, sample, gap)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    m_return = _date_average(dates, sample, r)
    overnight_vol = stock_rolling(gap, ids, 15, mode="std")
    market_gap_risk = _date_average(dates, sample, overnight_vol)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    body = safe_divide(close, open_price) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    market_first = (
        (_prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 6) > 0)
        & (m_gap > 0.003)
        & (m_ret5 < 0.014)
    )
    setup_first = (gap < 0.025) & (loc > 0.51) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = -gap - 0.56 * ret5 + 0.42 * body - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 6) > 0)
        & (m_gap > 0.003)
        & (m_body > 0.006)
    )
    setup_second = (gap < 0.023) & (ret5 < 0.12) & ((gap < 0.025) & (loc > 0.51))
    rank_second = -gap - 0.56 * ret5 + 0.42 * body
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 27)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
    event_type = _select_event_type(days_first, days_second, 18, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_below_open_overnight_flip_b9d9571dde62(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_positive_engulf_19ee9a651487(panel: PanelView) -> FeatureBatch:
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
    noise = safe_divide(np.abs(body), range_day)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    skew_range = safe_divide(wick - upper, range_day + 0.001)
    turn20 = stock_rolling(turn, ids, 20)
    market_1 = (engulf_gain > _prior_mean(engulf_gain, 16) * 1.12) & (m_return > 0.016)
    condition_1 = (engulf > 0) & (ret5 < 0.14)
    score_1 = body - 0.55 * ret5 - 0.5 * turn5
    market_2 = (engulf_gain > _prior_mean(engulf_gain, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_2 = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    score_2 = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    market_3 = (engulf_gain > _prior_mean(engulf_gain, 16) * 1.12) & (m_ret5 < -0.013)
    condition_3 = (noise < 0.68) & (wick > upper) & (r < 0.075)
    score_3 = skew_range / 12 - 0.45 * ret3 - turn20
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 7)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 46)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 46)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (5, 31, 31))[dates]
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
    age_limit = np.asarray((0, 5, 31, 31))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, True, False, False))[kind_at_entry] & ((upper > 0.027) & (r > 0.013))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, np.inf, 0.11))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, np.inf, 0.15))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_positive_engulf_19ee9a651487(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_seq_vwap_overhang_body_leaders_7288ff9c299f(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    vwap = safe_divide(amount * 1000, volume)
    vwap_premium = safe_divide(close, vwap) - 1
    vwap_capped = _indicator((vwap_premium < -0.013) & (vol_ratio > 1.0), vwap_premium)
    market_vwap_cap = _date_average(dates, sample, vwap_capped)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    market_first = (_prior_max(_indicator(market_vwap_cap > 0.1, m_return), 3) > 0) & (market_push_range > 0.14)
    setup_first = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(market_vwap_cap > 0.1, m_return), 24) > 0)
        & (market_push_range > 0.14)
        & (m_ret5 < 0.014)
    )
    setup_second = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 19)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 23)
    event_type = _select_event_type(days_first, days_second, 18, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((vol5 > vol20 * 1.25) & (r > 0.02))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_vwap_overhang_body_leaders_7288ff9c299f(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_one_sided_body_f6fbc5adff01(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    loc = safe_divide(close - low, high - low)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    market_first = (long_body > _prior_mean(long_body, 16) * 1.12) & (m_return > 0.016)
    setup_first = (wick > 0.004) & (wick_mean > 0) & (ret5 < 0.1) & (r < 0.07)
    rank_first = wick_mean + wick - 0.5 * ret5 - turn5
    market_second = (long_body > _prior_mean(long_body, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 13)
    event_type = _select_event_type(days_first, days_second, 10, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_one_sided_body_f6fbc5adff01(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_intraday_supply_turnover_led_b6501e9ec089(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    spread_pressure = _indicator((range_day > 0.05) & (amt_ratio < 0.9) & (r < 0.025), amt_ratio)
    market_spread_pressure = _date_average(dates, sample, spread_pressure)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    signed_turn = np.sign(r) * turn
    tvolume = stock_rolling(signed_turn, ids, 5)
    turn_bal = _date_average(dates, sample, np.clip(tvolume, -0.35, 0.35))
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn20 = stock_rolling(turn, ids, 20)
    m_body = _date_average(dates, sample, body)
    market_1 = (_prior_max(_indicator(market_spread_pressure > 0.075, m_return), 12) > 0) & (turn_bal > 0.006)
    condition_1 = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_1 = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    market_2 = (_prior_max(_indicator(market_spread_pressure > 0.075, m_return), 24) > 0) & (turn_bal > 0.006)
    condition_2 = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_2 = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    market_3 = (
        (_prior_max(_indicator(market_spread_pressure > 0.075, m_return), 6) > 0)
        & (turn_bal > 0.006)
        & (m_body > 0.006)
    )
    condition_3 = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_3 = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 22)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 46)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 11)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (15, 31, 10))[dates]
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
    age_limit = np.asarray((0, 15, 31, 10))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.16, 0.07, 0.16))[kind_at_entry]
    loss = np.asarray((np.inf, 0.17, 0.12, 0.17))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_seq_intraday_supply_turnover_led_b6501e9ec089(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_overnight_risk_premium_263ecb6ac1ab(panel: PanelView) -> FeatureBatch:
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
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    neg_overnight = _date_average(dates, sample, _indicator((accum_overnight < -0.01) & (ret5 > -0.02), ret5))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    market_first = (neg_overnight > _prior_mean(neg_overnight, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (gap < 0.01) & (ret5 < 0.075) & (loc > 0.48)
    rank_first = -gap - 0.75 * ret5 - turn5
    market_second = (neg_overnight > _prior_mean(neg_overnight, 16) * 1.12) & (m_return > 0.016)
    setup_second = (gap < 0.035) & (body > 0.013) & (loc > 0.61) & (ret20 < 0.52)
    rank_second = body - 0.7 * gap - 0.3 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 27)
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


def signals_overnight_risk_premium_263ecb6ac1ab(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_psych_price_500fefb14f38(panel: PanelView) -> FeatureBatch:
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
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    market_1 = (m_round / _prior_mean(m_round, 10) > 1.24) & (m_return > 0.012)
    condition_1 = test_round & (ret3 < 0.025) & (vol_ratio < 1.65)
    score_1 = -turn5 - ret5 - 0.5 * round_dist
    market_2 = (m_round / _prior_mean(m_round, 10) > 1.1) & (m_return > 0.012)
    condition_2 = test_round & (ret3 < 0.025) & (vol_ratio < 1.65)
    score_2 = -turn5 - ret5 - 0.5 * round_dist
    market_3 = (m_round / _prior_mean(m_round, 10) > 0.95) & (m_return > 0.012)
    condition_3 = test_round & (loc > 0.6) & (ret5 < 0.1)
    score_3 = wick - 0.65 * round_dist - 0.35 * ret5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 7), 46)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 7), 39)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 7), 11)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (31, 26, 10))[dates]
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
    age_limit = np.asarray((0, 31, 26, 10))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, True, False))[kind_at_entry] & ((round_dist > 0.07) | (upper > 0.034))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, 0.095, 0.045))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, 0.15, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_psych_price_500fefb14f38(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_seq_divided_nominal_flow_turn_1128498781d6(panel: PanelView) -> FeatureBatch:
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
    flow_avg = stock_rolling(flow, ids, 5)
    flow_slow = stock_rolling(flow, ids, 20)
    flow_imbalance_repair = _indicator((flow > 0) & (flow_avg > flow_slow) & (r < 0.05), flow_slow)
    market_flow_accel = _date_average(dates, sample, flow_imbalance_repair)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_cap_diff = _date_average(dates, sample, np.where(close < 11, ret5, np.nan)) - _date_average(
        dates, sample, np.where(close > 35, ret5, np.nan)
    )
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 6) > 0) & (
        market_flow_accel > 0.15
    )
    setup_first = (flow > -0.04) & (loc > 0.51) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = flow_avg - 0.65 * ret5 - 0.6 * turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(np.abs(return_cap_diff) > 0.034, m_return), 6) > 0)
        & (market_flow_accel > 0.15)
        & (m_ret5 < 0.014)
    )
    setup_second = (ret5 < 0.15) & (loc > 0.45) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_second = -0.9 * ret5 - turn5 + 0.6 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 19)
    event_type = _select_event_type(days_first, days_second, 31, 18)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 18)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.07)
    loss_limit = np.where(first_origin, 0.17, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_divided_nominal_flow_turn_1128498781d6(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_turnover_variance_1cf9f80d1368(panel: PanelView) -> FeatureBatch:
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
    turn_risk = stock_rolling(turn, ids, 10, mode="std")
    market_turn_risk = _date_average(dates, sample, np.minimum(turn_risk, 0.35))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    turn_base = safe_divide(turn, stock_shift(stock_rolling(turn, ids, 20), ids, 1))
    m_return = _date_average(dates, sample, r)
    market_1 = (market_turn_risk < _prior_mean(market_turn_risk, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    condition_1 = (turn_z > 0.2) & (loc > 0.58) & (r > -0.055) & (ret5 < 0.13)
    score_1 = turn_z / 28 + 0.4 * body - 0.6 * ret5
    market_2 = (market_turn_risk > _prior_mean(market_turn_risk, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    condition_2 = (turn_base < 1.55) & (loc > 0.47) & (r < 0.08) & (ret3 < 0.07)
    score_2 = -0.035 * turn_base - 0.7 * ret5 - 0.4 * turn
    market_3 = (market_turn_risk > _prior_mean(market_turn_risk, 16) * 1.12) & (m_return > 0.016)
    condition_3 = (turn_z > 0.2) & (loc > 0.58) & (r > -0.055) & (ret5 < 0.13)
    score_3 = turn_z / 28 + 0.4 * body - 0.6 * ret5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 27)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 7)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 6)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (26, 6, 5))[dates]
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
    age_limit = np.asarray((0, 26, 6, 5))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, False, True))[kind_at_entry] & ((turn_z > 1.5) & (r > 0.03))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, np.inf, np.inf, 0.095))[kind_at_entry]
    loss = np.asarray((np.inf, np.inf, np.inf, 0.15))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_turnover_variance_1cf9f80d1368(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_seq_imbalance_down_body_leaders_0aa2749f5fa9(panel: PanelView) -> FeatureBatch:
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
    gap = safe_divide(open_price, prev) - 1
    m_gap = _date_average(dates, sample, gap)
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    body = safe_divide(close, open_price) - 1
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (_prior_max(_indicator(m_gap < -0.0065, m_return), 12) > 0) & (market_push_range > 0.14)
    setup_first = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(m_gap < -0.0065, m_return), 24) > 0) & (market_push_range > 0.14) & (m_ret5 < 0.014)
    )
    setup_second = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 6)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 39)
    event_type = _select_event_type(days_first, days_second, 5, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 5, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, 0.16)
    loss_limit = np.where(first_origin, 0.11, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_imbalance_down_body_leaders_0aa2749f5fa9(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_range_fear_turnover_led_0011efb0540c(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    atr_tails = _date_average(dates, sample, _indicator(range_score > 1.6, range_score))
    m_return = _date_average(dates, sample, r)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    signed_turn = np.sign(r) * turn
    tvolume = stock_rolling(signed_turn, ids, 5)
    turn_bal = _date_average(dates, sample, np.clip(tvolume, -0.35, 0.35))
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn20 = stock_rolling(turn, ids, 20)
    m_body = _date_average(dates, sample, body)
    market_1 = (_prior_max(_indicator(atr_tails > 0.14, m_return), 12) > 0) & (turn_bal > 0.006)
    condition_1 = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_1 = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    market_2 = (_prior_max(_indicator(atr_tails > 0.14, m_return), 12) > 0) & (turn_bal > 0.006) & (m_body > 0.006)
    condition_2 = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_2 = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    market_3 = (_prior_max(_indicator(atr_tails > 0.14, m_return), 24) > 0) & (turn_bal > 0.006) & (m_body > 0.006)
    condition_3 = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    score_3 = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 9), 18)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 9), 9)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 9), 12)
    active = _choose_event(np.stack((events_1, events_2, events_3)), (12, 8, 8))[dates]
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
    age_limit = np.asarray((0, 12, 8, 8))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.07, 0.07, 0.045))[kind_at_entry]
    loss = np.asarray((np.inf, 0.12, 0.12, 0.11))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_seq_range_fear_turnover_led_0011efb0540c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_inside_next_day_break_327968f8f66e(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    inside = _indicator(
        (high * factor < stock_shift(high * factor, ids, 1)) & (low * factor > stock_shift(low * factor, ids, 1)), ret1
    )
    loc = safe_divide(close - low, high - low)
    retest_inside = (stock_shift(inside, ids, 1) > 0) & (price > stock_shift(high * factor, ids, 1)) & (loc > 0.55)
    market_inside_break = _date_average(dates, sample, _indicator(retest_inside, inside))
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    body = safe_divide(close, open_price) - 1
    market_first = (market_inside_break > _prior_mean(market_inside_break, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (wick > 0.004) & (wick_mean > 0) & (ret5 < 0.1) & (r < 0.07)
    rank_first = wick_mean + wick - 0.5 * ret5 - turn5
    market_second = (market_inside_break > _prior_mean(market_inside_break, 16) * 1.12) & (m_return > 0.016)
    setup_second = (wick > 0.0075) & (loc > 0.58) & (ret5 < 0.12)
    rank_second = wick + 0.5 * body - 0.6 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 8), 6)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 8), 11)
    event_type = _select_event_type(days_first, days_second, 5, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 5, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.022, 0.05)
    loss_limit = np.where(first_origin, 0.11, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_inside_next_day_break_327968f8f66e(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_negative_volume_4870b47aeac5(panel: PanelView) -> FeatureBatch:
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
    negative_vol = stock_rolling(np.where(r < 0, np.minimum(vol_ratio, 5), 0), ids, 5)
    panic_participation = _date_average(dates, sample, np.minimum(negative_vol, 4))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn_return = safe_divide(r, turn + 0.002)
    turn_eff = stock_rolling(turn_return, ids, 5)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_first = (panic_participation > _prior_mean(panic_participation, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (turn < 0.075) & (turn_eff > -8) & (ret5 < 0.05)
    rank_first = turn_eff / 100 - 0.55 * ret5 - turn5
    market_second = (panic_participation > _prior_mean(panic_participation, 16) * 1.12) & (m_return > 0.016)
    setup_second = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    rank_second = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 11)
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
    exit_event |= same_stock & first_origin & ((turn_z > 1.5) & (r > 0.03))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_negative_volume_4870b47aeac5(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_absolute_return_tail_b70370850016(panel: PanelView) -> FeatureBatch:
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
    fat_tails = _date_average(dates, sample, _indicator(np.abs(r) >= 0.085, r))
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    gap = safe_divide(open_price, prev) - 1
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    true_range = np.maximum(range_day, np.abs(gap))
    compress = safe_divide(stock_rolling(true_range, ids, 4), stock_rolling(true_range, ids, 30))
    loc = safe_divide(close - low, high - low)
    market_first = (fat_tails > _prior_mean(fat_tails, 12) * 1.35) & (m_return < -0.014)
    setup_first = (vol5 < vol20 * 1.2) & (ret3 < 0.075) & (vol_ratio < 1.5)
    rank_first = -vol5 - 0.85 * ret5 - turn5
    market_second = (fat_tails > _prior_mean(fat_tails, 12) * 1.35) & (m_body > 0.006)
    setup_second = (compress < 1.15) & (ret5 < 0.11) & (loc > 0.55)
    rank_second = 0.6 * body - 0.05 * compress - 0.55 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 9)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 46)
    event_type = _select_event_type(days_first, days_second, 6, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 6, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_absolute_return_tail_b70370850016(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_liquidity_drain_body_leaders_db6bd0d8f688(panel: PanelView) -> FeatureBatch:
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
    m_cash_ratio = safe_divide(
        _date_average(dates, sample, amount), _prior_mean(_date_average(dates, sample, amount), 15)
    )
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    turn_z = safe_divide(turn - stock_rolling(turn, ids, 12), stock_rolling(turn, ids, 12, mode="std") + 0.003)
    market_first = (
        (_prior_max(_indicator(m_cash_ratio < 0.91, m_return), 24) > 0) & (market_push_range > 0.14) & (m_ret5 < 0.014)
    )
    setup_first = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(m_cash_ratio < 0.91, m_return), 12) > 0) & (market_push_range > 0.14)
    setup_second = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 7)
    event_type = _select_event_type(days_first, days_second, 26, 5)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 26, 5)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((turn_z > 1.5) & (r > 0.03))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_liquidity_drain_body_leaders_db6bd0d8f688(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_fast_slow_flow_f2581636d42b(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_return = _date_average(dates, sample, r)
    market_first = (flow_slope > 0.016) & (m_body > 0.007)
    setup_first = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_first = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    market_second = (flow_slope > _prior_mean(flow_slope, 16) * 1.12) & (m_return > 0.016)
    setup_second = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_second = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 19)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 22)
    event_type = _select_event_type(days_first, days_second, 18, 15)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 15)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_fast_slow_flow_f2581636d42b(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_gap_after_selloff_56a36a6306a9(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    blind_gap = (stock_shift(r, ids, 1) < -0.045) & (gap > 0.012) & (loc > 0.52)
    market_sell_gap = _date_average(dates, sample, _indicator(blind_gap, r))
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    body = safe_divide(close, open_price) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    path_body = stock_rolling(np.abs(body), ids, 10)
    path_gap = stock_rolling(np.abs(gap), ids, 10)
    overnight_fraction = safe_divide(path_gap, path_gap + path_body)
    market_first = (market_sell_gap > _prior_mean(market_sell_gap, 16) * 1.12) & (m_return > 0.016)
    setup_first = blind_gap & (ret20 < 0.35)
    rank_first = body - 0.75 * ret5 - turn5
    market_second = (market_sell_gap > _prior_mean(market_sell_gap, 20)) & (
        _date_lag(market_sell_gap, 3) < _prior_mean(market_sell_gap, 20) * 0.86
    )
    setup_second = (overnight_fraction < 0.55) & (ret5 < 0.11) & (loc > 0.48)
    rank_second = -0.18 * overnight_fraction - 0.6 * ret5 - 0.45 * turn5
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
    exit_event |= same_stock & ~first_origin & ((gap > 0.022) | (body > 0.058))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_gap_after_selloff_56a36a6306a9(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_long_shadow_bd075cb7b997(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    open_price = panel.column("open")
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    hammer = _indicator((wick > upper * 2) & (loc > 0.64) & (range_day > 0.022), loc)
    hammer_day = _date_average(dates, sample, hammer)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    body = safe_divide(close, open_price) - 1
    noise = safe_divide(np.abs(body), range_day)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    skew_range = safe_divide(wick - upper, range_day + 0.001)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    m_return = _date_average(dates, sample, r)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (hammer_day > _prior_mean(hammer_day, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (noise < 0.68) & (wick > upper) & (r < 0.075)
    rank_first = skew_range / 12 - 0.45 * ret3 - turn20
    market_second = (hammer_day > _prior_mean(hammer_day, 20) * 1.8) & (m_return > 0.005)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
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
    profit_limit = np.where(first_origin, 0.11, 0.16)
    loss_limit = np.where(first_origin, 0.15, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_long_shadow_bd075cb7b997(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_large_loss_tail_ad69361ea858(panel: PanelView) -> FeatureBatch:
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
    negative_skew = _date_average(dates, sample, _indicator((r < -0.105) & (vol_ratio > 1.0), r))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_return = _date_average(dates, sample, r)
    market_first = (negative_skew < _prior_mean(negative_skew, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    setup_first = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_first = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    market_second = (negative_skew > _prior_mean(negative_skew, 12) * 1.35) & (m_return < -0.014)
    setup_second = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_second = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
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
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_large_loss_tail_ad69361ea858(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_range_fear_idio_switch_2990ee7442c5(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    atr_tails = _date_average(dates, sample, _indicator(range_score > 1.6, range_score))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    m_return = _date_average(dates, sample, r)
    residual = r - m_return[dates]
    resid5 = stock_rolling(residual, ids, 5)
    relative_strength_renewal = _indicator((residual > 0.025) & (resid5 < 0.025) & (r > -0.045), residual)
    market_resid_break = _date_average(dates, sample, relative_strength_renewal)
    loc = safe_divide(close - low, high - low)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    market_first = (
        (_prior_max(_indicator(atr_tails > 0.14, m_return), 6) > 0) & (market_resid_break > 0.08) & (m_ret5 < 0.014)
    )
    setup_first = (residual > 0) & (loc > 0.5) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = residual - 0.6 * ret5 - 0.6 * turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(atr_tails > 0.14, m_return), 24) > 0) & (market_resid_break > 0.08)
    setup_second = (range_score > 0.65) & (r > -0.115) & ((residual > 0) & (loc > 0.5))
    rank_second = residual - 0.6 * ret5 - 0.6 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 32)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 33)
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
    exit_event |= same_stock & first_origin & ((vol5 > vol20 * 1.25) & (r > 0.02))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_range_fear_idio_switch_2990ee7442c5(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_overhead_supply_8a1af8187577(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
    factor = panel.column("adj_factor")
    high = panel.column("high")
    high_base = stock_shift(stock_rolling(high * factor, ids, 25, mode="max"), ids, 1)
    price = close * factor
    dist_high = safe_divide(price, high_base) - 1
    open_price = panel.column("open")
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    low = panel.column("low")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    high_stall = _date_average(
        dates, sample, _indicator((dist_high > -0.016) & (upper > wick) & (r < 0.025), dist_high)
    )
    m_return = _date_average(dates, sample, r)
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (high_stall > _prior_mean(high_stall, 12) * 1.35) & (m_return < -0.014)
    stock_setup = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    priority = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 27)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 26)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_overhead_supply_8a1af8187577(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_return_sign_switch_380ea2bc26fa(panel: PanelView) -> FeatureBatch:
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
    factor = panel.column("adj_factor")
    price = close * factor
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    sign_flip = _date_average(dates, sample, _indicator((r * stock_shift(r, ids, 1) < 0) & (np.abs(r) > 0.01), ret1))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_return = _date_average(dates, sample, r)
    impact = safe_divide(np.abs(r), np.maximum(amount, 1)) * 1000000
    impact_rel = safe_divide(stock_rolling(impact, ids, 3), stock_shift(stock_rolling(impact, ids, 20), ids, 3))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    shortfall = safe_divide(ret3, vol20 + 0.015)
    market_first = (sign_flip > _prior_mean(sign_flip, 12) * 1.35) & (m_body > 0.006)
    setup_first = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_first = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    market_second = (sign_flip > _prior_mean(sign_flip, 12) * 1.35) & (m_return < -0.014)
    setup_second = (ret5 < 0.05) & (r < 0.045) & (impact_rel < 2.8)
    rank_second = -shortfall / 6 - 0.5 * turn5 - 0.25 * ret20
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 8), 13)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 8), 10)
    event_type = _select_event_type(days_first, days_second, 9, 7)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 9, 7)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.022, np.inf)
    loss_limit = np.where(first_origin, 0.11, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_return_sign_switch_380ea2bc26fa(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_liquidity_drain_turnover_led_fef0ccecb594(panel: PanelView) -> FeatureBatch:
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
    m_cash_ratio = safe_divide(
        _date_average(dates, sample, amount), _prior_mean(_date_average(dates, sample, amount), 15)
    )
    m_return = _date_average(dates, sample, r)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    signed_turn = np.sign(r) * turn
    tvolume = stock_rolling(signed_turn, ids, 5)
    turn_bal = _date_average(dates, sample, np.clip(tvolume, -0.35, 0.35))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn20 = stock_rolling(turn, ids, 20)
    m_body = _date_average(dates, sample, body)
    market_first = (_prior_max(_indicator(m_cash_ratio < 0.91, m_return), 6) > 0) & (turn_bal > 0.006)
    setup_first = (turn5 > 0.005) & (r > 0) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.35 * ret5 - 0.8 * turn20 - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(m_cash_ratio < 0.91, m_return), 24) > 0) & (turn_bal > 0.006) & (m_body > 0.006)
    )
    setup_second = (turn5 < turn20 * 1.3) & ((turn5 > 0.005) & (r > 0))
    rank_second = body - 0.35 * ret5 - 0.8 * turn20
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
    profit_limit = np.where(first_origin, 0.07, 0.045)
    loss_limit = np.where(first_origin, 0.12, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_liquidity_drain_turnover_led_fef0ccecb594(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_thin_trading_body_leaders_378abf994cf6(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    turn5 = stock_rolling(turn, ids, 5)
    market_turn_depressed = _date_average(dates, sample, _indicator(turn5 < turn20 * 0.75, turn20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    body = safe_divide(close, open_price) - 1
    market_first = (
        (_prior_max(_indicator(market_turn_depressed > 0.23, m_return), 6) > 0)
        & (market_push_range > 0.14)
        & (m_ret5 < 0.014)
    )
    setup_first = (turn5 < turn20 * 1.1) & (r > -0.115) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_first = -0.9 * ret5 - turn5 + 0.6 * wick
    market_second = (_prior_max(_indicator(market_turn_depressed > 0.23, m_return), 24) > 0) & (
        market_push_range > 0.14
    )
    setup_second = (turn5 < turn20 * 1.1) & (r > -0.115) & ((body > 0.008) & (loc > 0.59))
    rank_second = body - 0.5 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 5)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 6)
    event_type = _select_event_type(days_first, days_second, 4, 4)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 4, 4)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_thin_trading_body_leaders_378abf994cf6(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_deep_drawdown_base_a4860b6eeb20(panel: PanelView) -> FeatureBatch:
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
    price = close * factor
    r60_drawdown = safe_divide(price, stock_rolling(price, ids, 60, mode="max")) - 1
    market_peak_loss = _date_average(dates, sample, _indicator(r60_drawdown < -0.23, r60_drawdown))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_ret5 = _date_average(dates, sample, ret5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    m_vol_ratio = _date_average(dates, sample, np.minimum(vol_ratio, 6))
    market_first = (market_peak_loss > _prior_mean(market_peak_loss, 16) * 1.12) & (m_return > 0.016)
    setup_first = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_first = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    market_second = (
        (market_peak_loss < _prior_mean(market_peak_loss, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    )
    setup_second = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    rank_second = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 19)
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
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, np.inf)
    loss_limit = np.where(first_origin, 0.17, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_deep_drawdown_base_a4860b6eeb20(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_close_up_tail_6710b2367da8(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    above_intraday = _indicator((r > 0) & (loc > 0.75), loc)
    green_tail = _date_average(dates, sample, above_intraday)
    m_return = _date_average(dates, sample, r)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    open_price = panel.column("open")
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    body = safe_divide(close, open_price) - 1
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    market_first = (green_tail > _prior_mean(green_tail, 16) * 1.12) & (m_return > 0.016)
    setup_first = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_first = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    market_second = (green_tail > _prior_mean(green_tail, 12) * 1.35) & (m_body > 0.006)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 27)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
    event_type = _select_event_type(days_first, days_second, 18, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((upper > 0.027) & (r > 0.013))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_close_up_tail_6710b2367da8(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_momentum_unwind_28e2d842bd06(panel: PanelView) -> FeatureBatch:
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
    big_fade = _date_average(dates, sample, _indicator((ret20 > 0.25) & (r < -0.04), ret20))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    ema_proxy = safe_divide(stock_rolling(price, ids, 6), stock_rolling(price, ids, 16)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (big_fade > _prior_mean(big_fade, 12) * 1.35) & (m_body > 0.006)
    setup_first = (ema_proxy > 0) & (ret20 > 0.025) & (ret5 < 0.2) & (r < 0.14)
    rank_first = ret20 - 0.55 * ret5 - 2 * lossvol
    market_second = (big_fade > _prior_mean(big_fade, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (ret20 > 0.12) & (ret3 < 0.08) & (r > -0.115)
    rank_second = 0.35 * ret20 - 0.65 * ret5 - 1.15 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 22)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 46)
    event_type = _select_event_type(days_first, days_second, 15, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 15, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, 0.07)
    loss_limit = np.where(first_origin, 0.12, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_momentum_unwind_28e2d842bd06(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_forced_prices_overnight_flip_dfcad441b2c4(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    m_gap = _date_average(dates, sample, gap)
    m_return = _date_average(dates, sample, r)
    floor_limit = panel.column("down_limit")
    low = panel.column("low")
    hit_down = (low <= floor_limit * 1.001) & (floor_limit < prev * 0.93) & (floor_limit > 0)
    m_down = _date_average(dates, sample, _indicator(hit_down, floor_limit))
    near_floor = m_down
    high = panel.column("high")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    body = safe_divide(close, open_price) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (_prior_max(_indicator(near_floor > 0.008, m_return), 24) > 0) & (m_gap > 0.003)
    stock_setup = (gap < 0.025) & (loc > 0.51) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    priority = -gap - 0.56 * ret5 + 0.42 * body - 0.6 * lossvol - 0.3 * turn5
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 11)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 10)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_seq_forced_prices_overnight_flip_dfcad441b2c4(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_flow_conflict_3a9d75de7459(panel: PanelView) -> FeatureBatch:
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
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    beta_idio = r - beta20 * mbar
    idio3 = stock_rolling(beta_idio, ids, 3)
    cheap_hedged = idio3 < -0.002
    flow_div = flow_avg - 5 * ret5
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    part_beta = np.clip(beta20, -2.0, 4.0)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    idio5 = stock_rolling(beta_idio, ids, 5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    beta_two = safe_divide(
        stock_rolling(r * mbar, ids, 11) - stock_rolling(r, ids, 11) * stock_rolling(mbar, ids, 11),
        stock_rolling(mbar * mbar, ids, 11) - stock_rolling(mbar, ids, 11) ** 2,
    )
    market_beta_shift = _date_average(dates, sample, _indicator(beta_two < part_beta * 0.75, part_beta))
    market_stock_residual = _date_average(dates, sample, _indicator((beta_idio > 0) & (part_beta < 0.85), beta_idio))
    flow_lag = stock_shift(flow, ids, 1)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    idio10 = stock_rolling(beta_idio, ids, 10)
    resid_recent = idio5 - idio10
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_ret20 = _date_average(dates, sample, ret20)
    market_1 = (flow_conflict > _prior_mean(flow_conflict, 12) * 1.35) & (m_return < -0.014)
    condition_1 = (
        (flow_div > 0.02)
        & (flow > -0.025)
        & (ret20 < 0.2)
        & ((part_beta < 1.3) & cheap_hedged & (idio_var < 0.058) & (vol_ratio < 1.5))
    )
    score_1 = -1.6 * idio5 - 0.7 * ret5 - 0.5 * turn5 + (flow_div / 4.0 - 1.2 * turn)
    market_2 = (
        (flow_conflict > _prior_mean(flow_conflict, 16) * 1.12)
        & (m_return > 0.016)
        & (market_stock_residual > 0.095)
        & (market_beta_shift < 0.58)
    )
    condition_2 = (
        (flow > 0)
        & (flow_lag < 0)
        & (loc > 0.55)
        & (ret5 < 0.12)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_2 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (flow - flow_lag + 0.25 * body - 0.3 * ret5)
    market_3 = (flow_conflict > _prior_mean(flow_conflict, 12) * 1.35) & (m_body > 0.006)
    condition_3 = (
        (flow > 0)
        & (flow_lag < 0)
        & (loc > 0.55)
        & (ret5 < 0.12)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_3 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (flow - flow_lag + 0.25 * body - 0.3 * ret5)
    market_4 = (
        (flow_conflict < _date_lag(flow_conflict, 1) * 0.75)
        & (_date_lag(flow_conflict, 1) > _prior_mean(flow_conflict, 15))
        & (m_ret20 < 0.06)
    )
    condition_4 = (
        (flow > 0)
        & (flow_lag < 0)
        & (loc > 0.55)
        & (ret5 < 0.12)
        & ((part_beta < 1.28) & (resid_recent > 0.002) & (r < 0.1) & (flow > -0.12))
    )
    score_4 = resid_recent + 0.12 * flow - 0.5 * ret5 - turn5 + (flow - flow_lag + 0.25 * body - 0.3 * ret5)
    qualified_1 = sample & liquid & condition_1 & np.isfinite(score_1)
    candidates_1 = np.bincount(dates[qualified_1], minlength=len(market_1))
    events_1 = _space_events(market_1 & (candidates_1 >= 8), 5)
    qualified_2 = sample & liquid & condition_2 & np.isfinite(score_2)
    candidates_2 = np.bincount(dates[qualified_2], minlength=len(market_2))
    events_2 = _space_events(market_2 & (candidates_2 >= 8), 15)
    qualified_3 = sample & liquid & condition_3 & np.isfinite(score_3)
    candidates_3 = np.bincount(dates[qualified_3], minlength=len(market_3))
    events_3 = _space_events(market_3 & (candidates_3 >= 8), 11)
    qualified_4 = sample & liquid & condition_4 & np.isfinite(score_4)
    candidates_4 = np.bincount(dates[qualified_4], minlength=len(market_4))
    events_4 = _space_events(market_4 & (candidates_4 >= 8), 11)
    active = _choose_event(np.stack((events_1, events_2, events_3, events_4)), (4, 10, 10, 10))[dates]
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
    selected_4 = qualified_4 & (active == 4)
    entry_type[selected_4] = 4
    priority[selected_4] = score_4[selected_4]
    entry = entry_type > 0
    rows = np.arange(panel.row_count)
    last_entry = np.maximum.accumulate(np.where(entry, rows, -1))
    location = np.maximum(last_entry, 0)
    has_entry = (last_entry >= 0) & (ids[location] == ids)
    kind_at_entry = entry_type[location]
    age_limit = np.asarray((0, 4, 10, 10, 10))[kind_at_entry]
    sell = has_entry & (rows - last_entry >= age_limit)
    sell |= has_entry & np.asarray((False, False, False, True, True))[kind_at_entry] & ((flow < -0.08) & (r > 0.025))
    observed_open = np.minimum(location + 1, rows)
    valid_reference = has_entry & (rows - last_entry >= 2)
    progress = safe_divide(panel.column("close"), panel.column("open")[observed_open]) - 1.0
    profit = np.asarray((np.inf, 0.022, 0.037, np.inf, np.inf))[kind_at_entry]
    loss = np.asarray((np.inf, 0.11, 0.14, np.inf, np.inf))[kind_at_entry]
    sell |= valid_reference & ((progress >= profit) | (progress <= -loss))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": sell, "rank_value": priority})


def signals_flow_conflict_3a9d75de7459(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    return SignalBatch(
        buy_raw=entry.copy(),
        sell_raw=panel.column("exit_event") & ~entry,
        columns={"priority": panel.column("rank_value").copy()},
    )


def features_day_range_shift_705557804195(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    open_price = panel.column("open")
    open_location = safe_divide(open_price - low, high - low)
    close_shift = loc - open_location
    market_close_shift = _date_average(dates, sample, close_shift)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    body = safe_divide(close, open_price) - 1
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    market_first = (market_close_shift > _prior_mean(market_close_shift, 16) * 1.12) & (m_return > 0.016)
    setup_first = (wick > 0.004) & (wick_mean > 0) & (ret5 < 0.1) & (r < 0.07)
    rank_first = wick_mean + wick - 0.5 * ret5 - turn5
    market_second = (market_close_shift > 0.17) & (m_ret5 < 0.03)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 11)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 15)
    event_type = _select_event_type(days_first, days_second, 10, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 10, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((upper > 0.027) & (r > 0.013))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, 0.095)
    loss_limit = np.where(first_origin, 0.11, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_day_range_shift_705557804195(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_session_covariance_7dbc1645427f(panel: PanelView) -> FeatureBatch:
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
    day_vol = stock_rolling(body, ids, 15, mode="std")
    gap = safe_divide(open_price, prev) - 1
    overnight_vol = stock_rolling(gap, ids, 15, mode="std")
    range_corr = safe_divide(
        stock_rolling(body * gap, ids, 15) - stock_rolling(body, ids, 15) * stock_rolling(gap, ids, 15),
        overnight_vol * day_vol + 5e-05,
    )
    market_range_corr = _date_average(dates, sample, np.clip(range_corr, -1, 1))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    path_body = stock_rolling(np.abs(body), ids, 10)
    path_gap = stock_rolling(np.abs(gap), ids, 10)
    overnight_fraction = safe_divide(path_gap, path_gap + path_body)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    market_first = (market_range_corr > _prior_mean(market_range_corr, 12) * 1.35) & (m_body > 0.006)
    setup_first = (overnight_fraction < 0.55) & (ret5 < 0.11) & (loc > 0.48)
    rank_first = -0.18 * overnight_fraction - 0.6 * ret5 - 0.45 * turn5
    market_second = (market_range_corr > _prior_mean(market_range_corr, 16) * 1.12) & (m_return > 0.016)
    setup_second = (accum_overnight < 0.015) & (body > 0) & (ret5 < 0.16)
    rank_second = -accum_overnight + 0.7 * body - 0.4 * ret5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 16)
    event_type = _select_event_type(days_first, days_second, 31, 15)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 15)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & first_origin & ((gap > 0.022) | (body > 0.058))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_session_covariance_7dbc1645427f(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_positive_flow_cross_4551a0030d5c(panel: PanelView) -> FeatureBatch:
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
    flow_avg = stock_rolling(flow, ids, 5)
    flow_renewal = (stock_shift(flow_avg, ids, 1) < 0) & (flow_avg > 0) & (r > -0.03)
    market_flow_renewal = _date_average(dates, sample, _indicator(flow_renewal, flow_avg))
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_slow = stock_rolling(flow, ids, 20)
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
    market_first = (market_flow_renewal > _prior_mean(market_flow_renewal, 16) * 1.12) & (m_return > 0.016)
    setup_first = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_first = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    market_second = (market_flow_renewal > _prior_mean(market_flow_renewal, 12) * 1.35) & (m_body > 0.006)
    setup_second = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_second = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 9)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 23)
    event_type = _select_event_type(days_first, days_second, 8, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 8, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.11, 0.16)
    loss_limit = np.where(first_origin, 0.15, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_positive_flow_cross_4551a0030d5c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_atr_market_tails_b6f6c324bee4(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    atr_tails = _date_average(dates, sample, _indicator(range_score > 1.6, range_score))
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (atr_tails > _prior_mean(atr_tails, 16) * 1.12) & (m_return > 0.016)
    setup_first = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    rank_first = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    market_second = (atr_tails > _prior_mean(atr_tails, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (range_score > 0.92) & (r > -0.115) & (r < 0.11) & (ret5 < 0.1)
    rank_second = 0.015 * range_score - 0.55 * ret5 - 0.5 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 7)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 18)
    event_type = _select_event_type(days_first, days_second, 5, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 5, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.045)
    loss_limit = np.where(first_origin, np.inf, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_atr_market_tails_b6f6c324bee4(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_intraday_shrink_ratio_7db02f387fb4(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    amplitude_decay = safe_divide(
        stock_rolling(range_day, ids, 5), stock_shift(stock_rolling(range_day, ids, 15), ids, 5)
    )
    market_amplitude_decay = _date_average(dates, sample, np.minimum(amplitude_decay, 4))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_return = _date_average(dates, sample, r)
    downrisk = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 20))
    market_first = (
        (market_amplitude_decay < _prior_mean(market_amplitude_decay, 16) * 0.83)
        & (m_ret5 < 0.012)
        & (m_vol_ratio < 1.12)
    )
    setup_first = (vol5 < vol20 * 1.2) & (ret3 < 0.075) & (vol_ratio < 1.5)
    rank_first = -vol5 - 0.85 * ret5 - turn5
    market_second = (market_amplitude_decay > _prior_mean(market_amplitude_decay, 16) * 1.12) & (m_return > 0.016)
    setup_second = (downrisk < 0.045) & (r > -0.085) & (ret5 < 0.06)
    rank_second = -2 * downrisk - 0.8 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 9)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 11)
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


def signals_intraday_shrink_ratio_7db02f387fb4(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_flow_liquidity_transfer_3fa369d343c8(panel: PanelView) -> FeatureBatch:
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
    illiquid_pressure = _date_average(dates, sample, np.where(amt20 < 25000, np.minimum(flow, 0.5), np.nan))
    lead_pressure = _date_average(dates, sample, np.where(amt20 > 180000, np.minimum(flow, 0.5), np.nan))
    lead_minus_lag = lead_pressure - illiquid_pressure
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_slow = stock_rolling(flow, ids, 20)
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    m_return = _date_average(dates, sample, r)
    flow_avg = stock_rolling(flow, ids, 5)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    flow_div = flow_avg - 5 * ret5
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    market_first = (lead_minus_lag > _prior_mean(lead_minus_lag, 12) * 1.35) & (m_body > 0.006)
    setup_first = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    rank_first = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    market_second = (lead_minus_lag > _prior_mean(lead_minus_lag, 12) * 1.35) & (m_return < -0.014)
    setup_second = (flow_div > 0.02) & (flow > -0.025) & (ret20 < 0.2)
    rank_second = flow_div / 4.0 - 1.2 * turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 27)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 18)
    event_type = _select_event_type(days_first, days_second, 18, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.045, 0.045)
    loss_limit = np.where(first_origin, 0.11, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_flow_liquidity_transfer_3fa369d343c8(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_intraday_weighted_imbalance_d8de093b5c6e(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    day_liq_take = safe_divide(_date_average(dates, sample, body * amount), _date_average(dates, sample, amount))
    m_body = _date_average(dates, sample, body)
    intraday_cap_imbalance = day_liq_take - m_body
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    flow_sigma = stock_rolling(flow, ids, 20, mode="std")
    flow_slow = stock_rolling(flow, ids, 20)
    flow_jump = safe_divide(flow - flow_slow, flow_sigma + 0.03)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (np.abs(intraday_cap_imbalance) > _prior_mean(np.abs(intraday_cap_imbalance), 14) * 1.4) & (
        m_body > 0.008
    )
    stock_setup = (flow_jump > 0.35) & (r < 0.12) & (loc > 0.51)
    priority = flow_jump / 25 + body - 0.55 * ret3 - 0.75 * turn
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 33)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 22)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_intraday_weighted_imbalance_d8de093b5c6e(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    ids = panel.stock_id_by_row
    rows = np.arange(panel.row_count)
    open_reference = stock_shift(entry, ids, 1) > 0
    anchor = np.maximum.accumulate(np.where(open_reference, rows, -1))
    index = np.maximum(anchor, 0)
    has_reference = (anchor >= 0) & (ids[index] == ids) & (rows > anchor)
    relative = safe_divide(panel.column("close"), panel.column("open")[index]) - 1
    sell |= has_reference & ((relative >= 0.16) | (relative <= -0.17))
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_down_regime_body_leaders_48da3fa5af56(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    factor = panel.column("adj_factor")
    price = close * factor
    r60_drawdown = safe_divide(price, stock_rolling(price, ids, 60, mode="max")) - 1
    market_peak_loss = _date_average(dates, sample, _indicator(r60_drawdown < -0.23, r60_drawdown))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    market_push_range = _date_average(
        dates, sample, _indicator((range_score > 1.15) & (loc > 0.72) & (r > 0.02), range_score)
    )
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (
        (_prior_max(_indicator(market_peak_loss > 0.38, m_return), 6) > 0)
        & (market_push_range > 0.14)
        & (m_body > 0.006)
    )
    setup_first = (body > 0.008) & (loc > 0.59) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = body - 0.5 * ret5 - turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(market_peak_loss > 0.38, m_return), 3) > 0) & (market_push_range > 0.14)
    setup_second = (r60_drawdown < -0.085) & (r > -0.13) & ((body > 0.008) & (loc > 0.59))
    rank_second = body - 0.5 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 9)
    event_type = _select_event_type(days_first, days_second, 31, 6)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 6)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.045)
    loss_limit = np.where(first_origin, 0.17, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_down_regime_body_leaders_48da3fa5af56(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_vwap_overhang_red_trim_f83f35d78bae(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_after_pressure = _indicator((stock_shift(ret5, ids, 1) < -0.06) & (r > 0.025) & (loc > 0.6), ret5)
    market_pressure_release = _date_average(dates, sample, return_after_pressure)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    vwap = safe_divide(amount * 1000, volume)
    vwap_premium = safe_divide(close, vwap) - 1
    vwap_capped = _indicator((vwap_premium < -0.013) & (vol_ratio > 1.0), vwap_premium)
    market_vwap_cap = _date_average(dates, sample, vwap_capped)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    market_first = (
        (_prior_max(_indicator(market_vwap_cap > 0.1, m_return), 24) > 0)
        & (market_pressure_release > 0.075)
        & (m_body > 0.006)
    )
    setup_first = (ret5 < 0.13) & (vwap_premium < 0.055) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_first = -0.9 * ret5 - turn5 + 0.6 * wick
    market_second = (_prior_max(_indicator(market_vwap_cap > 0.1, m_return), 3) > 0) & (market_pressure_release > 0.075)
    setup_second = (r > -0.035) & (r < 0.075) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = -ret5 - 0.8 * turn5 + 0.4 * wick - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 27)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 39)
    event_type = _select_event_type(days_first, days_second, 18, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, np.inf)
    loss_limit = np.where(first_origin, 0.12, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_vwap_overhang_red_trim_f83f35d78bae(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_weighted_tape_3e92bdaff130(panel: PanelView) -> FeatureBatch:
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
    dollar_weighted = safe_divide(_date_average(dates, sample, r * amount), _date_average(dates, sample, amount))
    m_return = _date_average(dates, sample, r)
    value_price_imbalance = dollar_weighted - m_return
    factor = panel.column("adj_factor")
    price = close * factor
    ema_proxy = safe_divide(stock_rolling(price, ids, 6), stock_rolling(price, ids, 16)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (np.abs(value_price_imbalance) > _prior_mean(np.abs(value_price_imbalance), 14) * 1.4) & (
        m_body > 0.008
    )
    setup_first = (ema_proxy > 0) & (ret20 > 0.025) & (ret5 < 0.2) & (r < 0.14)
    rank_first = ret20 - 0.55 * ret5 - 2 * lossvol
    market_second = (value_price_imbalance > 0.009) & (m_ret5 < 0.04)
    setup_second = (ema_proxy > 0) & (ret20 > 0.025) & (ret5 < 0.2) & (r < 0.14)
    rank_second = ret20 - 0.55 * ret5 - 2 * lossvol
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 46)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 22)
    event_type = _select_event_type(days_first, days_second, 31, 15)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 15)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.11, 0.045)
    loss_limit = np.where(first_origin, 0.15, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_weighted_tape_3e92bdaff130(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_vwap_overhang_post_high_41cfb20ef261(panel: PanelView) -> FeatureBatch:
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
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    vwap = safe_divide(amount * 1000, volume)
    vwap_premium = safe_divide(close, vwap) - 1
    vwap_capped = _indicator((vwap_premium < -0.013) & (vol_ratio > 1.0), vwap_premium)
    market_vwap_cap = _date_average(dates, sample, vwap_capped)
    factor = panel.column("adj_factor")
    high = panel.column("high")
    high_base = stock_shift(stock_rolling(high * factor, ids, 25, mode="max"), ids, 1)
    price = close * factor
    dist_high = safe_divide(price, high_base) - 1
    newhigh_ratio = _date_average(dates, sample, _indicator(price > high_base, dist_high))
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    ma10 = stock_rolling(price, ids, 10)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    market_first = (_prior_max(_indicator(market_vwap_cap > 0.1, m_return), 3) > 0) & (newhigh_ratio > 0.09)
    setup_first = (ret5 < 0.13) & (vwap_premium < 0.055) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_first = -0.9 * ret5 - turn5 + 0.6 * wick
    market_second = (_prior_max(_indicator(market_vwap_cap > 0.1, m_return), 6) > 0) & (newhigh_ratio > 0.09)
    setup_second = (ret20 > 0) & (price > ma10 * 0.97) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = ret20 - 0.85 * ret5 - 0.9 * turn5 - 0.6 * lossvol - 0.3 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 18)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 23)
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
    exit_event |= same_stock & ~first_origin & ((vol5 > vol20 * 1.25) & (r > 0.02))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_vwap_overhang_post_high_41cfb20ef261(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_down_limit_distance_f40b605dc30c(panel: PanelView) -> FeatureBatch:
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
    floor_limit = panel.column("down_limit")
    limit_distance = _date_average(dates, sample, safe_divide(np.maximum(close - floor_limit, 0), prev))
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_ret5 = _date_average(dates, sample, ret5)
    impact = safe_divide(np.abs(r), np.maximum(amount, 1)) * 1000000
    impact_rel = safe_divide(stock_rolling(impact, ids, 3), stock_shift(stock_rolling(impact, ids, 20), ids, 3))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    vol20 = stock_rolling(r, ids, 20, mode="std")
    shortfall = safe_divide(ret3, vol20 + 0.015)
    market_first = (limit_distance > _prior_mean(limit_distance, 16) * 1.12) & (m_return > 0.016)
    setup_first = (loc > 0.58) & (ret20 < 0.31) & (ret5 < 0.14)
    rank_first = loc / 10 - 0.7 * ret5 - 0.5 * turn5 + wick
    market_second = (limit_distance > _prior_mean(limit_distance, 16) * 1.12) & (m_body > 0.01) & (m_ret5 < 0.035)
    setup_second = (ret5 < 0.05) & (r < 0.045) & (impact_rel < 2.8)
    rank_second = -shortfall / 6 - 0.5 * turn5 - 0.25 * ret20
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 23)
    event_type = _select_event_type(days_first, days_second, 22, 22)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 22)
    exit_event = same_stock & (rows - origin >= max_age)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_down_limit_distance_f40b605dc30c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_low_hold_post_high_cdf085a14b17(panel: PanelView) -> FeatureBatch:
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
    low = panel.column("low")
    low10 = stock_shift(stock_rolling(low * factor, ids, 10, mode="min"), ids, 1)
    price = close * factor
    m_lows = _date_average(dates, sample, _indicator(price < low10, low10))
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    high_base = stock_shift(stock_rolling(high * factor, ids, 25, mode="max"), ids, 1)
    dist_high = safe_divide(price, high_base) - 1
    newhigh_ratio = _date_average(dates, sample, _indicator(price > high_base, dist_high))
    loc = safe_divide(close - low, high - low)
    ma10 = stock_rolling(price, ids, 10)
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    low_base = stock_shift(stock_rolling(low * factor, ids, 20, mode="min"), ids, 1)
    dist_low = safe_divide(price, low_base) - 1
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    market_first = (_prior_max(_indicator(m_lows > 0.14, m_return), 12) > 0) & (newhigh_ratio > 0.09)
    setup_first = (ret20 > 0) & (price > ma10 * 0.97) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = ret20 - 0.85 * ret5 - 0.9 * turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (_prior_max(_indicator(m_lows > 0.14, m_return), 24) > 0) & (newhigh_ratio > 0.09)
    setup_second = (dist_low < 0.2) & (r > -0.15) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_second = -0.9 * ret5 - turn5 + 0.6 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 32)
    event_type = _select_event_type(days_first, days_second, 22, 31)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 31)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, 0.11)
    loss_limit = np.where(first_origin, 0.12, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_low_hold_post_high_cdf085a14b17(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_inventory_distribution_fae03cda2cdb(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
    m_return = _date_average(dates, sample, r)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn_base = safe_divide(turn, stock_shift(stock_rolling(turn, ids, 20), ids, 1))
    supply_reversal = stock_rolling(_indicator((r < 0) & (turn_base > 1.3), turn_base), ids, 4)
    sell_inventory = _date_average(dates, sample, np.minimum(supply_reversal, 1))
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    turn5 = stock_rolling(turn, ids, 5)
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (sell_inventory > _prior_mean(sell_inventory, 16) * 1.12) & (m_return > 0.016)
    stock_setup = (turn < 0.065) & (ret5 < 0.09) & (vol_ratio < 1.4) & (r < 0.085)
    priority = -turn5 - 0.85 * ret5 - 0.4 * lossvol
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 9)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 8)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_inventory_distribution_fae03cda2cdb(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_opening_weighted_imbalance_042096639513(panel: PanelView) -> FeatureBatch:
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
    m_gap = _date_average(dates, sample, gap)
    open_liq_take = safe_divide(_date_average(dates, sample, gap * amount), _date_average(dates, sample, amount))
    opening_cap_imbalance = open_liq_take - m_gap
    accum_overnight = stock_rolling(gap, ids, 8) - stock_rolling(body, ids, 8)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    m_ret5 = _date_average(dates, sample, ret5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (np.abs(opening_cap_imbalance) > _prior_mean(np.abs(opening_cap_imbalance), 14) * 1.4) & (
        m_body > 0.008
    )
    setup_first = (accum_overnight < 0.015) & (body > 0) & (ret5 < 0.16)
    rank_first = -accum_overnight + 0.7 * body - 0.4 * ret5
    market_second = (opening_cap_imbalance > _prior_mean(opening_cap_imbalance, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (stock_rolling(gap, ids, 5) > -0.012) & (r < 0.075) & (turn < 0.075)
    rank_second = stock_rolling(gap, ids, 5) - 0.6 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 19)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 6)
    event_type = _select_event_type(days_first, days_second, 18, 5)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 5)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ((gap > 0.022) | (body > 0.058))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_opening_weighted_imbalance_042096639513(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_shortcap_inside_break_ecb3ea0b4995(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    m_volterm = _date_average(dates, sample, _indicator(vol5 > vol20 * 1.3, vol20 + vol5))
    factor = panel.column("adj_factor")
    high = panel.column("high")
    low = panel.column("low")
    price = close * factor
    ret1 = safe_divide(price, stock_shift(price, ids, 1)) - 1
    inside = _indicator(
        (high * factor < stock_shift(high * factor, ids, 1)) & (low * factor > stock_shift(low * factor, ids, 1)), ret1
    )
    loc = safe_divide(close - low, high - low)
    retest_inside = (stock_shift(inside, ids, 1) > 0) & (price > stock_shift(high * factor, ids, 1)) & (loc > 0.55)
    market_inside_break = _date_average(dates, sample, _indicator(retest_inside, inside))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    prev_inside = stock_shift(stock_rolling(inside, ids, 5, mode="max"), ids, 1)
    market_first = (
        (_prior_max(_indicator(m_volterm > 0.24, m_return), 24) > 0) & (market_inside_break > 0.04) & (m_body > 0.006)
    )
    setup_first = (vol5 < vol20 * 1.65) & (r > -0.14) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_first = -0.9 * ret5 - turn5 + 0.6 * wick
    market_second = (
        (_prior_max(_indicator(m_volterm > 0.24, m_return), 6) > 0) & (market_inside_break > 0.04) & (m_body > 0.006)
    )
    setup_second = (vol5 < vol20 * 1.65) & (r > -0.14) & ((prev_inside > 0) & (loc > 0.53))
    rank_second = body - 0.45 * ret5 - 0.6 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 32)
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
    exit_event |= same_stock & ~first_origin & ((vol5 > vol20 * 1.25) & (r > 0.02))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.11, 0.095)
    loss_limit = np.where(first_origin, 0.15, 0.15)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_shortcap_inside_break_ecb3ea0b4995(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_prior_peak_retest_band_f23a14836fd8(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    r60_drawdown = safe_divide(price, stock_rolling(price, ids, 60, mode="max")) - 1
    natural_fib_demand = _date_average(
        dates, sample, _indicator((r60_drawdown < -0.16) & (r60_drawdown > -0.23) & (loc > 0.62), r60_drawdown)
    )
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    ema_proxy = safe_divide(stock_rolling(price, ids, 6), stock_rolling(price, ids, 16)) - 1
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    market_first = (natural_fib_demand > _prior_mean(natural_fib_demand, 16) * 1.12) & (m_return > 0.016)
    setup_first = (r60_drawdown < -0.14) & (r60_drawdown > -0.26) & (loc > 0.52)
    rank_first = body - 0.6 * ret5 - 0.7 * turn5
    market_second = (natural_fib_demand > _prior_mean(natural_fib_demand, 20)) & (
        _date_lag(natural_fib_demand, 3) < _prior_mean(natural_fib_demand, 20) * 0.86
    )
    setup_second = (ema_proxy > 0) & (ret20 > 0.025) & (ret5 < 0.2) & (r < 0.14)
    rank_second = ret20 - 0.55 * ret5 - 2 * lossvol
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 32)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 6)
    event_type = _select_event_type(days_first, days_second, 31, 5)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 31, 5)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, 0.045)
    loss_limit = np.where(first_origin, 0.12, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_prior_peak_retest_band_f23a14836fd8(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_dispersion_aftershock_idio_switch_f47ea615f29c(panel: PanelView) -> FeatureBatch:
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
    m_disp = np.sqrt(np.maximum(_date_average(dates, sample, r * r) - m_return * m_return, 0))
    residual = r - m_return[dates]
    resid5 = stock_rolling(residual, ids, 5)
    relative_strength_renewal = _indicator((residual > 0.025) & (resid5 < 0.025) & (r > -0.045), residual)
    market_resid_break = _date_average(dates, sample, relative_strength_renewal)
    mbar = m_return[dates]
    mavg20 = stock_rolling(mbar, ids, 20)
    beta20 = safe_divide(
        stock_rolling(r * mbar, ids, 20) - stock_rolling(r, ids, 20) * mavg20,
        stock_rolling(mbar * mbar, ids, 20) - mavg20 * mavg20,
    )
    beta_idio = r - beta20 * mbar
    idio_var = stock_rolling(beta_idio, ids, 20, mode="std")
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    market_first = (_prior_max(_indicator(m_disp > 0.038, m_return), 3) > 0) & (market_resid_break > 0.08)
    setup_first = (idio_var > 0.016) & (ret5 < 0.14) & ((residual > 0) & (loc > 0.5))
    rank_first = residual - 0.6 * ret5 - 0.6 * turn5
    market_second = (
        (_prior_max(_indicator(m_disp > 0.038, m_return), 6) > 0) & (market_resid_break > 0.08) & (m_body > 0.006)
    )
    setup_second = (residual > 0) & (loc > 0.5) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_second = residual - 0.6 * ret5 - 0.6 * turn5 - 0.6 * lossvol - 0.3 * turn5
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
    profit_limit = np.where(first_origin, 0.07, 0.07)
    loss_limit = np.where(first_origin, 0.12, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_dispersion_aftershock_idio_switch_f47ea615f29c(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_shortcap_flow_turn_fd741d680e02(panel: PanelView) -> FeatureBatch:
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
    m_return = _date_average(dates, sample, r)
    vol20 = stock_rolling(r, ids, 20, mode="std")
    vol5 = stock_rolling(r, ids, 5, mode="std")
    m_volterm = _date_average(dates, sample, _indicator(vol5 > vol20 * 1.3, vol20 + vol5))
    flow_cash = panel.column("net_mf_amount")
    flow = safe_divide(10 * flow_cash, amount)
    flow_avg = stock_rolling(flow, ids, 5)
    flow_slow = stock_rolling(flow, ids, 20)
    flow_imbalance_repair = _indicator((flow > 0) & (flow_avg > flow_slow) & (r < 0.05), flow_slow)
    market_flow_accel = _date_average(dates, sample, flow_imbalance_repair)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    market_first = (
        (_prior_max(_indicator(m_volterm > 0.24, m_return), 24) > 0) & (market_flow_accel > 0.15) & (m_body > 0.006)
    )
    setup_first = (flow > -0.04) & (loc > 0.51) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = flow_avg - 0.65 * ret5 - 0.6 * turn5 - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(m_volterm > 0.24, m_return), 12) > 0) & (market_flow_accel > 0.15) & (m_body > 0.006)
    )
    setup_second = (vol5 < vol20 * 1.65) & (r > -0.14) & ((flow > -0.04) & (loc > 0.51))
    rank_second = flow_avg - 0.65 * ret5 - 0.6 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 33)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 16)
    event_type = _select_event_type(days_first, days_second, 22, 15)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 22, 15)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, 0.045)
    loss_limit = np.where(first_origin, 0.17, 0.11)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_shortcap_flow_turn_fd741d680e02(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_body_dominance_c18220447552(panel: PanelView) -> FeatureBatch:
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
    range_power = safe_divide(body, range_day + 0.002)
    candle_body = _date_average(dates, sample, np.abs(range_power))
    m_return = _date_average(dates, sample, r)
    noise = safe_divide(np.abs(body), range_day)
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    factor = panel.column("adj_factor")
    price = close * factor
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    skew_range = safe_divide(wick - upper, range_day + 0.001)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn20 = stock_rolling(turn, ids, 20)
    m_body = _date_average(dates, sample, body)
    gap = safe_divide(open_price, prev) - 1
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    market_first = (candle_body > _prior_mean(candle_body, 12) * 1.35) & (m_return < -0.014)
    setup_first = (noise < 0.68) & (wick > upper) & (r < 0.075)
    rank_first = skew_range / 12 - 0.45 * ret3 - turn20
    market_second = (candle_body > _prior_mean(candle_body, 12) * 1.35) & (m_body > 0.006)
    setup_second = (close > stock_shift(open_price, ids, 1)) & (loc > 0.55) & (gap <= 0.01) & (r < 0.12) & (ret5 < 0.14)
    rank_second = body - 0.4 * ret5 - turn
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 12)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 11)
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
    profit_limit = np.where(first_origin, 0.045, 0.16)
    loss_limit = np.where(first_origin, 0.11, 0.17)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_body_dominance_c18220447552(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_range_fear_red_trim_7e6aea72996e(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    low = panel.column("low")
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    atr_tails = _date_average(dates, sample, _indicator(range_score > 1.6, range_score))
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    m_body = _date_average(dates, sample, body)
    m_return = _date_average(dates, sample, r)
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_after_pressure = _indicator((stock_shift(ret5, ids, 1) < -0.06) & (r > 0.025) & (loc > 0.6), ret5)
    market_pressure_release = _date_average(dates, sample, return_after_pressure)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    m_ret5 = _date_average(dates, sample, ret5)
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    market_first = (
        (_prior_max(_indicator(atr_tails > 0.14, m_return), 6) > 0)
        & (market_pressure_release > 0.075)
        & (m_body > 0.006)
    )
    setup_first = (r > -0.035) & (r < 0.075) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = -ret5 - 0.8 * turn5 + 0.4 * wick - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        (_prior_max(_indicator(atr_tails > 0.14, m_return), 24) > 0)
        & (market_pressure_release > 0.075)
        & (m_ret5 < 0.014)
    )
    setup_second = (range_score > 0.65) & (r > -0.115) & (loc > 0.46) & (ret3 < 0.075) & (r > -0.115)
    rank_second = -0.9 * ret5 - turn5 + 0.6 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 5)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 39)
    event_type = _select_event_type(days_first, days_second, 4, 26)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 4, 26)
    exit_event = same_stock & (rows - origin >= max_age)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_range_fear_red_trim_7e6aea72996e(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_seq_below_open_red_trim_e69e2dabe7bf(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    overnight_vol = stock_rolling(gap, ids, 15, mode="std")
    market_gap_risk = _date_average(dates, sample, overnight_vol)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    return_after_pressure = _indicator((stock_shift(ret5, ids, 1) < -0.06) & (r > 0.025) & (loc > 0.6), ret5)
    market_pressure_release = _date_average(dates, sample, return_after_pressure)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    body = safe_divide(close, open_price) - 1
    market_first = (
        _prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 3) > 0
    ) & (market_pressure_release > 0.075)
    setup_first = (r > -0.035) & (r < 0.075) & (loc > 0.49) & (ret5 < 0.11) & (vol_ratio < 1.55)
    rank_first = -ret5 - 0.8 * turn5 + 0.4 * wick - 0.6 * lossvol - 0.3 * turn5
    market_second = (
        _prior_max(_indicator(market_gap_risk > _prior_mean(market_gap_risk, 18) * 1.1, m_return), 24) > 0
    ) & (market_pressure_release > 0.075)
    setup_second = (gap < 0.023) & (ret5 < 0.12) & ((r > -0.035) & (r < 0.075))
    rank_second = -ret5 - 0.8 * turn5 + 0.4 * wick
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 19)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 13)
    event_type = _select_event_type(days_first, days_second, 18, 12)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 12)
    exit_event = same_stock & (rows - origin >= max_age)
    exit_event |= same_stock & ~first_origin & ((gap > 0.022) | (body > 0.058))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_seq_below_open_red_trim_e69e2dabe7bf(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_overnight_variance_share_a89ff4253b8f(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    body = safe_divide(close, open_price) - 1
    path_body = stock_rolling(np.abs(body), ids, 10)
    gap = safe_divide(open_price, prev) - 1
    path_gap = stock_rolling(np.abs(gap), ids, 10)
    overnight_fraction = safe_divide(path_gap, path_gap + path_body)
    price_gap_persist = _date_average(dates, sample, np.minimum(overnight_fraction, 0.99))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_ret5 = _date_average(dates, sample, ret5)
    market_first = (price_gap_persist > _prior_mean(price_gap_persist, 16) * 1.12) & (m_return > 0.016)
    setup_first = (gap < 0.01) & (ret5 < 0.075) & (loc > 0.48)
    rank_first = -gap - 0.75 * ret5 - turn5
    market_second = (price_gap_persist > _prior_mean(price_gap_persist, 16) * 1.12) & (m_ret5 < -0.013)
    setup_second = (stock_rolling(gap, ids, 5) > -0.012) & (r < 0.075) & (turn < 0.075)
    rank_second = stock_rolling(gap, ids, 5) - 0.6 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 19)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 27)
    event_type = _select_event_type(days_first, days_second, 18, 18)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 18, 18)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.16, np.inf)
    loss_limit = np.where(first_origin, 0.17, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_overnight_variance_share_a89ff4253b8f(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_lower_tail_volatility_ca136b3d0aba(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
    gainvol = np.sqrt(stock_rolling(np.maximum(r, 0) ** 2, ids, 15))
    lossvol = np.sqrt(stock_rolling(np.minimum(r, 0) ** 2, ids, 15))
    asy_vol = safe_divide(lossvol, gainvol + 0.01)
    lossvol_regime = _date_average(dates, sample, np.minimum(asy_vol, 8))
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (lossvol_regime > _prior_mean(lossvol_regime, 16) * 1.12) & (m_return > 0.016)
    stock_setup = (asy_vol < 1.4) & (loc > 0.55) & (ret5 < 0.15)
    priority = gainvol - 0.6 * lossvol - 0.55 * ret5 - 0.6 * turn5
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 46)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 31)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_lower_tail_volatility_ca136b3d0aba(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    ids = panel.stock_id_by_row
    rows = np.arange(panel.row_count)
    open_reference = stock_shift(entry, ids, 1) > 0
    anchor = np.maximum.accumulate(np.where(open_reference, rows, -1))
    index = np.maximum(anchor, 0)
    has_reference = (anchor >= 0) & (ids[index] == ids) & (rows > anchor)
    relative = safe_divide(panel.column("close"), panel.column("open")[index]) - 1
    sell |= has_reference & ((relative >= 0.16) | (relative <= -0.17))
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_laggard_catchup_1bd426f509b4(panel: PanelView) -> FeatureBatch:
    ids = panel.stock_id_by_row
    dates = panel.date_id_by_row
    volume = panel.column("volume")
    prev = panel.column("pre_close")
    close = panel.column("close")
    r = safe_divide(close, prev) - 1
    sample = (volume > 0) & np.isfinite(r) & (prev > 0)
    if panel.universe_eligible is not None:
        sample &= panel.universe_eligible
    factor = panel.column("adj_factor")
    price = close * factor
    ret20 = safe_divide(price, stock_shift(price, ids, 20)) - 1
    big_rebound = _date_average(dates, sample, _indicator((ret20 < -0.14) & (r > 0.04), ret20))
    m_return = _date_average(dates, sample, r)
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    open_price = panel.column("open")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    amount = panel.column("amount")
    amt20 = stock_rolling(amount, ids, 20)
    normal_name = (
        pd.Series(panel.column("stock_name"), dtype="string")
        .str.match("^(?!.*(?:ST|退))\\S+", case=False, na=False)
        .to_numpy(dtype=bool)
    )
    liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
    market_trigger = (big_rebound > _prior_mean(big_rebound, 12) * 1.35) & (m_return < -0.014)
    stock_setup = (r > -0.13) & (ret5 < 0.04) & (loc > 0.43)
    priority = -ret5 - 0.2 * ret20 + 0.5 * wick - 1.2 * turn5
    qualified = sample & liquid & stock_setup & np.isfinite(priority)
    counts = np.bincount(dates[qualified], minlength=len(market_trigger))
    entry_days = _space_events(market_trigger & (counts >= 9), 27)
    entry = qualified & entry_days[dates]
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
    exit_signal = same_stock & (rows - origin >= 26)
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})


def signals_laggard_catchup_1bd426f509b4(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event").copy()
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_gap_after_leader_1e29aad3f9e2(panel: PanelView) -> FeatureBatch:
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
    open_price = panel.column("open")
    gap = safe_divide(open_price, prev) - 1
    meanregap = (stock_shift(r, ids, 1) > 0.055) & (gap < -0.01) & (r < 0.03)
    market_back_gap = _date_average(dates, sample, _indicator(meanregap, r))
    high = panel.column("high")
    low = panel.column("low")
    loc = safe_divide(close - low, high - low)
    body = safe_divide(close, open_price) - 1
    path_body = stock_rolling(np.abs(body), ids, 10)
    path_gap = stock_rolling(np.abs(gap), ids, 10)
    overnight_fraction = safe_divide(path_gap, path_gap + path_body)
    factor = panel.column("adj_factor")
    price = close * factor
    ret5 = safe_divide(price, stock_shift(price, ids, 5)) - 1
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    m_body = _date_average(dates, sample, body)
    market_first = (market_back_gap > _prior_mean(market_back_gap, 16) * 1.12) & (m_return > 0.016)
    setup_first = (overnight_fraction < 0.55) & (ret5 < 0.11) & (loc > 0.48)
    rank_first = -0.18 * overnight_fraction - 0.6 * ret5 - 0.45 * turn5
    market_second = (market_back_gap > _prior_mean(market_back_gap, 12) * 1.35) & (m_body > 0.006)
    setup_second = (stock_rolling(gap, ids, 5) > -0.012) & (r < 0.075) & (turn < 0.075)
    rank_second = stock_rolling(gap, ids, 5) - 0.6 * ret5 - turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 5)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 11)
    event_type = _select_event_type(days_first, days_second, 3, 10)[dates]
    first_entry = eligible_first & (event_type == 1)
    second_entry = eligible_second & (event_type == 2)
    entry = first_entry | second_entry
    priority = np.where(first_entry, rank_first, rank_second)
    rows = np.arange(panel.row_count)
    origin = np.maximum.accumulate(np.where(entry, rows, -1))
    index = np.maximum(origin, 0)
    same_stock = (origin >= 0) & (ids[index] == ids)
    first_origin = first_entry[index]
    max_age = np.where(first_origin, 3, 10)
    exit_event = same_stock & (rows - origin >= max_age)
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, np.inf, 0.07)
    loss_limit = np.where(first_origin, np.inf, 0.12)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_gap_after_leader_1e29aad3f9e2(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


def features_vwap_lower_tail_7ca3c75a0669(panel: PanelView) -> FeatureBatch:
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
    high = panel.column("high")
    open_price = panel.column("open")
    upper = safe_divide(high - np.maximum(close, open_price), prev)
    vwap = safe_divide(amount * 1000, volume)
    vwap_premium = safe_divide(close, vwap) - 1
    low = panel.column("low")
    wick = safe_divide(np.minimum(close, open_price) - low, prev)
    vwap_reject = _indicator((vwap_premium < -0.008) & (wick > upper), vwap_premium)
    wick_repair = _date_average(dates, sample, vwap_reject)
    wick_mean = stock_rolling(wick - upper, ids, 5)
    float_shares = panel.column("float_share")
    turn = safe_divide(volume, float_shares * 10000)
    turn5 = stock_rolling(turn, ids, 5)
    vol_ratio = safe_divide(volume, stock_shift(stock_rolling(volume, ids, 20), ids, 1))
    m_vol_ratio = _date_average(dates, sample, np.minimum(vol_ratio, 6))
    loc = safe_divide(close - low, high - low)
    range_day = safe_divide(high - low, prev)
    range_score = safe_divide(range_day, stock_rolling(range_day, ids, 20))
    ret3 = safe_divide(price, stock_shift(price, ids, 3)) - 1
    body = safe_divide(close, open_price) - 1
    body_atr = safe_divide(body, stock_rolling(range_day, ids, 14))
    market_first = (wick_repair > _prior_mean(wick_repair, 16) * 1.12) & (m_ret5 < -0.013)
    setup_first = (wick > 0.004) & (wick_mean > 0) & (ret5 < 0.1) & (r < 0.07)
    rank_first = wick_mean + wick - 0.5 * ret5 - turn5
    market_second = (wick_repair < _prior_mean(wick_repair, 16) * 0.83) & (m_ret5 < 0.012) & (m_vol_ratio < 1.12)
    setup_second = (ret3 < 0.08) & (upper < 0.045) & (range_score > 0.7) & (loc > 0.51)
    rank_second = 0.25 * body_atr - 0.7 * ret5 - 2 * turn5
    eligible_first = sample & liquid & setup_first & np.isfinite(rank_first)
    count_first = np.bincount(dates[eligible_first], minlength=len(market_first))
    days_first = _space_events(market_first & (count_first >= 9), 39)
    eligible_second = sample & liquid & setup_second & np.isfinite(rank_second)
    count_second = np.bincount(dates[eligible_second], minlength=len(market_second))
    days_second = _space_events(market_second & (count_second >= 9), 33)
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
    exit_event |= same_stock & ~first_origin & ((upper > 0.027) & (r > 0.013))
    reference = np.minimum(index + 1, rows)
    visible = same_stock & (rows - origin >= 2)
    relative = safe_divide(panel.column("close"), panel.column("open")[reference]) - 1
    profit_limit = np.where(first_origin, 0.07, np.inf)
    loss_limit = np.where(first_origin, 0.12, np.inf)
    exit_event |= visible & ((relative >= profit_limit) | (relative <= -loss_limit))
    return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_event, "rank_value": priority})


def signals_vwap_lower_tail_7ca3c75a0669(panel: PanelView) -> SignalBatch:
    entry = panel.column("entry_event")
    sell = panel.column("exit_event")
    return SignalBatch(
        buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
    )


SETUPS = MappingProxyType(
    {
        "board_spread_4ded3225c9a4": (
            features_board_spread_4ded3225c9a4,
            signals_board_spread_4ded3225c9a4,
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
            ("features_board_spread_4ded3225c9a4", "signals_board_spread_4ded3225c9a4"),
        ),
        "inside_cluster_6ffee03f0682": (
            features_inside_cluster_6ffee03f0682,
            signals_inside_cluster_6ffee03f0682,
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
            ("features_inside_cluster_6ffee03f0682", "signals_inside_cluster_6ffee03f0682"),
        ),
        "normalized_valuation_width_ef77aadfb8cb": (
            features_normalized_valuation_width_ef77aadfb8cb,
            signals_normalized_valuation_width_ef77aadfb8cb,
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
            ("features_normalized_valuation_width_ef77aadfb8cb", "signals_normalized_valuation_width_ef77aadfb8cb"),
        ),
        "price_impact_tail_d410027613dd": (
            features_price_impact_tail_d410027613dd,
            signals_price_impact_tail_d410027613dd,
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
                    "net_mf_amount",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "float_share", "net_mf_amount", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_price_impact_tail_d410027613dd", "signals_price_impact_tail_d410027613dd"),
        ),
        "dollar_volume_reversal_42899815a687": (
            features_dollar_volume_reversal_42899815a687,
            signals_dollar_volume_reversal_42899815a687,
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
            ("features_dollar_volume_reversal_42899815a687", "signals_dollar_volume_reversal_42899815a687"),
        ),
        "serial_3ccbf200bdcf": (
            features_serial_3ccbf200bdcf,
            signals_serial_3ccbf200bdcf,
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
            ("features_serial_3ccbf200bdcf", "signals_serial_3ccbf200bdcf"),
        ),
        "false_low_cross_9f864fb1bc0e": (
            features_false_low_cross_9f864fb1bc0e,
            signals_false_low_cross_9f864fb1bc0e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_false_low_cross",
                "hypothesis": "用昨日低点和昨收这两个不同参考价验证当日假跌破。",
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
            ("features_false_low_cross_9f864fb1bc0e", "signals_false_low_cross_9f864fb1bc0e"),
        ),
        "raw_gap_risk_2b1f575061a6": (
            features_raw_gap_risk_2b1f575061a6,
            signals_raw_gap_risk_2b1f575061a6,
            {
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
            },
            ("features_raw_gap_risk_2b1f575061a6", "signals_raw_gap_risk_2b1f575061a6"),
        ),
        "nominal_price_rotation_3652952c13f3": (
            features_nominal_price_rotation_3652952c13f3,
            signals_nominal_price_rotation_3652952c13f3,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_nominal_price_rotation",
                "hypothesis": "按未复权名义股价分组比较五日收益，观察不同报价区间的定价传导。",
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
            ("features_nominal_price_rotation_3652952c13f3", "signals_nominal_price_rotation_3652952c13f3"),
        ),
        "overnight_c1a21027ed96": (
            features_overnight_c1a21027ed96,
            signals_overnight_c1a21027ed96,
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
            ("features_overnight_c1a21027ed96", "signals_overnight_c1a21027ed96"),
        ),
        "flow_spread_92744e083d85": (
            features_flow_spread_92744e083d85,
            signals_flow_spread_92744e083d85,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_flow_spread",
                "hypothesis": "观察资金流相对于自身历史波动的离散程度，追踪资金重新配置时相对活跃的股票。",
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
            ("features_flow_spread_92744e083d85", "signals_flow_spread_92744e083d85"),
        ),
        "turnover_abnormal_f3c3d7d7774b": (
            features_turnover_abnormal_f3c3d7d7774b,
            signals_turnover_abnormal_f3c3d7d7774b,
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
            ("features_turnover_abnormal_f3c3d7d7774b", "signals_turnover_abnormal_f3c3d7d7774b"),
        ),
        "seq_shortcap_body_leaders_ec8d2f1baa31": (
            features_seq_shortcap_body_leaders_ec8d2f1baa31,
            signals_seq_shortcap_body_leaders_ec8d2f1baa31,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_shortcap_body_leaders",
                "hypothesis": "先看到短端收益波动超常，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_shortcap_body_leaders_ec8d2f1baa31", "signals_seq_shortcap_body_leaders_ec8d2f1baa31"),
        ),
        "negative_beta_residual_b190bd9736c7": (
            features_negative_beta_residual_b190bd9736c7,
            signals_negative_beta_residual_b190bd9736c7,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_negative_beta_residual",
                "hypothesis": "观察风险敞口可解释部分之外的负残差聚集，选已显示底部承接但相对价格仍低的股票。",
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
            ("features_negative_beta_residual_b190bd9736c7", "signals_negative_beta_residual_b190bd9736c7"),
        ),
        "positive_beta_residual_238ac64b42db": (
            features_positive_beta_residual_238ac64b42db,
            signals_positive_beta_residual_238ac64b42db,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_positive_beta_residual",
                "hypothesis": "用历史贝塔后的当日残差与个股特质波动识别市场方向之外的强势。",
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
            ("features_positive_beta_residual_238ac64b42db", "signals_positive_beta_residual_238ac64b42db"),
        ),
        "volterm_6c50f7899015": (
            features_volterm_6c50f7899015,
            signals_volterm_6c50f7899015,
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
            ("features_volterm_6c50f7899015", "signals_volterm_6c50f7899015"),
        ),
        "seq_divided_nominal_body_leaders_3d5ebdb2c92a": (
            features_seq_divided_nominal_body_leaders_3d5ebdb2c92a,
            signals_seq_divided_nominal_body_leaders_3d5ebdb2c92a,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_divided_nominal_body_leaders",
                "hypothesis": "先看到名义报价分组背离，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_divided_nominal_body_leaders_3d5ebdb2c92a",
                "signals_seq_divided_nominal_body_leaders_3d5ebdb2c92a",
            ),
        ),
        "dollar_volume_level_c44009334567": (
            features_dollar_volume_level_c44009334567,
            signals_dollar_volume_level_c44009334567,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_dollar_volume_level",
                "hypothesis": "用成交额对数相对三十日基线度量交易资金规模变化。",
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
            ("features_dollar_volume_level_c44009334567", "signals_dollar_volume_level_c44009334567"),
        ),
        "liquid_leader_rotation_354d0af01e73": (
            features_liquid_leader_rotation_354d0af01e73,
            signals_liquid_leader_rotation_354d0af01e73,
            {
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
            },
            ("features_liquid_leader_rotation_354d0af01e73", "signals_liquid_leader_rotation_354d0af01e73"),
        ),
        "seq_low_hold_body_leaders_e927fec98f2b": (
            features_seq_low_hold_body_leaders_e927fec98f2b,
            signals_seq_low_hold_body_leaders_e927fec98f2b,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_low_hold_body_leaders",
                "hypothesis": "先看到近低多数试探，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_low_hold_body_leaders_e927fec98f2b", "signals_seq_low_hold_body_leaders_e927fec98f2b"),
        ),
        "traded_range_without_followthrough_d981992f96cc": (
            features_traded_range_without_followthrough_d981992f96cc,
            signals_traded_range_without_followthrough_d981992f96cc,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_traded_range_without_followthrough",
                "hypothesis": "用高成交高振幅与低收盘涨跌的并存识别吸收型震荡。",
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
            (
                "features_traded_range_without_followthrough_d981992f96cc",
                "signals_traded_range_without_followthrough_d981992f96cc",
            ),
        ),
        "auction_sign_flip_49f505ce76cb": (
            features_auction_sign_flip_49f505ce76cb,
            signals_auction_sign_flip_49f505ce76cb,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_auction_sign_flip",
                "hypothesis": "使用连续两个交易日里开盘与收盘方向和前日方向的关系刻画信息修正。",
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
            ("features_auction_sign_flip_49f505ce76cb", "signals_auction_sign_flip_49f505ce76cb"),
        ),
        "seq_dispersion_aftershock_red_trim_6b348964a3bc": (
            features_seq_dispersion_aftershock_red_trim_6b348964a3bc,
            signals_seq_dispersion_aftershock_red_trim_6b348964a3bc,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_dispersion_aftershock_red_trim",
                "hypothesis": "先看到市场收益分歧加大，之后再观察卖压缩减后反弹。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_dispersion_aftershock_red_trim_6b348964a3bc",
                "signals_seq_dispersion_aftershock_red_trim_6b348964a3bc",
            ),
        ),
        "float_liquidity_divide_98362a2ef3c9": (
            features_float_liquidity_divide_98362a2ef3c9,
            signals_float_liquidity_divide_98362a2ef3c9,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_float_liquidity_divide",
                "hypothesis": "按过去二十日真实换手划分股票组，比较低换手和活跃股票的同期收益。",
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
            ("features_float_liquidity_divide_98362a2ef3c9", "signals_float_liquidity_divide_98362a2ef3c9"),
        ),
        "low_risk_vol_release_253e06368267": (
            features_low_risk_vol_release_253e06368267,
            signals_low_risk_vol_release_253e06368267,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_low_risk_vol_release",
                "hypothesis": "要求明示的先低波后扩张顺序，筛选短期波动由沉寂走向波动的股票。",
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
            ("features_low_risk_vol_release_253e06368267", "signals_low_risk_vol_release_253e06368267"),
        ),
        "demand_price_correlation_9550962fb584": (
            features_demand_price_correlation_9550962fb584,
            signals_demand_price_correlation_9550962fb584,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_demand_price_correlation",
                "hypothesis": "根据过去涨跌和换手率的协方差，区分高换手曾推动价格上涨或下跌。",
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
            ("features_demand_price_correlation_9550962fb584", "signals_demand_price_correlation_9550962fb584"),
        ),
        "vwap_slippage_band_2205dfa8f95a": (
            features_vwap_slippage_band_2205dfa8f95a,
            signals_vwap_slippage_band_2205dfa8f95a,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_vwap_slippage_band",
                "hypothesis": "用成交量加权价格与收盘偏差的绝对值测量每股盘中交易的定价偏离。",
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
            ("features_vwap_slippage_band_2205dfa8f95a", "signals_vwap_slippage_band_2205dfa8f95a"),
        ),
        "silent_accumulation_f5d93b562363": (
            features_silent_accumulation_f5d93b562363,
            signals_silent_accumulation_f5d93b562363,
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
            ("features_silent_accumulation_f5d93b562363", "signals_silent_accumulation_f5d93b562363"),
        ),
        "seq_divided_nominal_idio_switch_d4d07cd6fbd2": (
            features_seq_divided_nominal_idio_switch_d4d07cd6fbd2,
            signals_seq_divided_nominal_idio_switch_d4d07cd6fbd2,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_divided_nominal_idio_switch",
                "hypothesis": "先看到名义报价分组背离，之后再观察个股残差强度转升。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_divided_nominal_idio_switch_d4d07cd6fbd2",
                "signals_seq_divided_nominal_idio_switch_d4d07cd6fbd2",
            ),
        ),
        "lowest_low_reclaim_f8b9fb38ad14": (
            features_lowest_low_reclaim_f8b9fb38ad14,
            signals_lowest_low_reclaim_f8b9fb38ad14,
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
            ("features_lowest_low_reclaim_f8b9fb38ad14", "signals_lowest_low_reclaim_f8b9fb38ad14"),
        ),
        "seq_forced_prices_end_down_752e4217bb6c": (
            features_seq_forced_prices_end_down_752e4217bb6c,
            signals_seq_forced_prices_end_down_752e4217bb6c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_forced_prices_end_down",
                "hypothesis": "先看到强制卖压逼近跌停，之后再观察跌停尾部明显缩窄。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "down_limit", "float_share", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_seq_forced_prices_end_down_752e4217bb6c", "signals_seq_forced_prices_end_down_752e4217bb6c"),
        ),
        "gap_body_disagreement_9352c52b1e19": (
            features_gap_body_disagreement_9352c52b1e19,
            signals_gap_body_disagreement_9352c52b1e19,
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
            ("features_gap_body_disagreement_9352c52b1e19", "signals_gap_body_disagreement_9352c52b1e19"),
        ),
        "down_limit_supply_0a78f75fbe94": (
            features_down_limit_supply_0a78f75fbe94,
            signals_down_limit_supply_0a78f75fbe94,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_down_limit_supply",
                "hypothesis": "观察真实跌停的横截面占比与滞后释放，筛选未触板或重新恢复交易的股票。",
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
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "down_limit", "float_share", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_down_limit_supply_0a78f75fbe94", "signals_down_limit_supply_0a78f75fbe94"),
        ),
        "new_listing_d06a0d554ade": (
            features_new_listing_d06a0d554ade,
            signals_new_listing_d06a0d554ade,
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
            ("features_new_listing_d06a0d554ade", "signals_new_listing_d06a0d554ade"),
        ),
        "double_floor_29ddff398e1f": (
            features_double_floor_29ddff398e1f,
            signals_double_floor_29ddff398e1f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_double_floor",
                "hypothesis": "观察连续两日最低价相互接近并留出跌破容忍度，等待日内确认。",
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
            ("features_double_floor_29ddff398e1f", "signals_double_floor_29ddff398e1f"),
        ),
        "forced_liquidation_be6740f34638": (
            features_forced_liquidation_be6740f34638,
            signals_forced_liquidation_be6740f34638,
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
            ("features_forced_liquidation_be6740f34638", "signals_forced_liquidation_be6740f34638"),
        ),
        "seq_shortcap_turnover_led_7b36b331f1db": (
            features_seq_shortcap_turnover_led_7b36b331f1db,
            signals_seq_shortcap_turnover_led_7b36b331f1db,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_shortcap_turnover_led",
                "hypothesis": "先看到短端收益波动超常，之后再观察高换手方向回正。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_shortcap_turnover_led_7b36b331f1db", "signals_seq_shortcap_turnover_led_7b36b331f1db"),
        ),
        "lower_limit_rebound_fa05ac495f24": (
            features_lower_limit_rebound_fa05ac495f24,
            signals_lower_limit_rebound_fa05ac495f24,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_lower_limit_rebound",
                "hypothesis": "以盘中触及法定跌停后收盘离开跌停价的占比识别恐慌卖压被接走的时机。",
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
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "down_limit", "float_share", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_lower_limit_rebound_fa05ac495f24", "signals_lower_limit_rebound_fa05ac495f24"),
        ),
        "seq_below_open_low_reclaim_5c444a06e728": (
            features_seq_below_open_low_reclaim_5c444a06e728,
            signals_seq_below_open_low_reclaim_5c444a06e728,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_below_open_low_reclaim",
                "hypothesis": "先看到多股开盘弱于近期，之后再观察前低收回。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_below_open_low_reclaim_5c444a06e728", "signals_seq_below_open_low_reclaim_5c444a06e728"),
        ),
        "seq_panicked_flow_overnight_flip_cc3cdaaafa6e": (
            features_seq_panicked_flow_overnight_flip_cc3cdaaafa6e,
            signals_seq_panicked_flow_overnight_flip_cc3cdaaafa6e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_panicked_flow_overnight_flip",
                "hypothesis": "先看到主动资金抛售，之后再观察开盘不再跳跌。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_panicked_flow_overnight_flip_cc3cdaaafa6e",
                "signals_seq_panicked_flow_overnight_flip_cc3cdaaafa6e",
            ),
        ),
        "opening_followthrough_5c59317551d3": (
            features_opening_followthrough_5c59317551d3,
            signals_opening_followthrough_5c59317551d3,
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
            ("features_opening_followthrough_5c59317551d3", "signals_opening_followthrough_5c59317551d3"),
        ),
        "outside_cluster_71d15f5523da": (
            features_outside_cluster_71d15f5523da,
            signals_outside_cluster_71d15f5523da,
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
            ("features_outside_cluster_71d15f5523da", "signals_outside_cluster_71d15f5523da"),
        ),
        "seq_range_fear_inside_break_89deb0f1b9ee": (
            features_seq_range_fear_inside_break_89deb0f1b9ee,
            signals_seq_range_fear_inside_break_89deb0f1b9ee,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_range_fear_inside_break",
                "hypothesis": "先看到盘内风险扩张，之后再观察内包后区间走出。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_range_fear_inside_break_89deb0f1b9ee", "signals_seq_range_fear_inside_break_89deb0f1b9ee"),
        ),
        "seq_below_open_inside_break_42ae15a13a98": (
            features_seq_below_open_inside_break_42ae15a13a98,
            signals_seq_below_open_inside_break_42ae15a13a98,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_below_open_inside_break",
                "hypothesis": "先看到多股开盘弱于近期，之后再观察内包后区间走出。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_below_open_inside_break_42ae15a13a98", "signals_seq_below_open_inside_break_42ae15a13a98"),
        ),
        "seq_below_open_overnight_flip_b9d9571dde62": (
            features_seq_below_open_overnight_flip_b9d9571dde62,
            signals_seq_below_open_overnight_flip_b9d9571dde62,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_below_open_overnight_flip",
                "hypothesis": "先看到多股开盘弱于近期，之后再观察开盘不再跳跌。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_below_open_overnight_flip_b9d9571dde62",
                "signals_seq_below_open_overnight_flip_b9d9571dde62",
            ),
        ),
        "positive_engulf_19ee9a651487": (
            features_positive_engulf_19ee9a651487,
            signals_positive_engulf_19ee9a651487,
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
            ("features_positive_engulf_19ee9a651487", "signals_positive_engulf_19ee9a651487"),
        ),
        "seq_vwap_overhang_body_leaders_7288ff9c299f": (
            features_seq_vwap_overhang_body_leaders_7288ff9c299f,
            signals_seq_vwap_overhang_body_leaders_7288ff9c299f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_vwap_overhang_body_leaders",
                "hypothesis": "先看到收盘跌至成交均价下方，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_vwap_overhang_body_leaders_7288ff9c299f",
                "signals_seq_vwap_overhang_body_leaders_7288ff9c299f",
            ),
        ),
        "one_sided_body_f6fbc5adff01": (
            features_one_sided_body_f6fbc5adff01,
            signals_one_sided_body_f6fbc5adff01,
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
            ("features_one_sided_body_f6fbc5adff01", "signals_one_sided_body_f6fbc5adff01"),
        ),
        "seq_intraday_supply_turnover_led_b6501e9ec089": (
            features_seq_intraday_supply_turnover_led_b6501e9ec089,
            signals_seq_intraday_supply_turnover_led_b6501e9ec089,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_intraday_supply_turnover_led",
                "hypothesis": "先看到盘中扩幅但成交不足，之后再观察高换手方向回正。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_intraday_supply_turnover_led_b6501e9ec089",
                "signals_seq_intraday_supply_turnover_led_b6501e9ec089",
            ),
        ),
        "overnight_risk_premium_263ecb6ac1ab": (
            features_overnight_risk_premium_263ecb6ac1ab,
            signals_overnight_risk_premium_263ecb6ac1ab,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_overnight_risk_premium",
                "hypothesis": "跟踪连续隔夜弱于日内但近期累计并未深跌的证券，研究隔夜折价是否被修复。",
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
            ("features_overnight_risk_premium_263ecb6ac1ab", "signals_overnight_risk_premium_263ecb6ac1ab"),
        ),
        "psych_price_500fefb14f38": (
            features_psych_price_500fefb14f38,
            signals_psych_price_500fefb14f38,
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
            ("features_psych_price_500fefb14f38", "signals_psych_price_500fefb14f38"),
        ),
        "seq_divided_nominal_flow_turn_1128498781d6": (
            features_seq_divided_nominal_flow_turn_1128498781d6,
            signals_seq_divided_nominal_flow_turn_1128498781d6,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_divided_nominal_flow_turn",
                "hypothesis": "先看到名义报价分组背离，之后再观察资金承接恢复。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_divided_nominal_flow_turn_1128498781d6",
                "signals_seq_divided_nominal_flow_turn_1128498781d6",
            ),
        ),
        "turnover_variance_1cf9f80d1368": (
            features_turnover_variance_1cf9f80d1368,
            signals_turnover_variance_1cf9f80d1368,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_turnover_variance",
                "hypothesis": "观测过去十日个股换手率的标准差及其跨市场变化，考虑筹码不稳定程度。",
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
            ("features_turnover_variance_1cf9f80d1368", "signals_turnover_variance_1cf9f80d1368"),
        ),
        "seq_imbalance_down_body_leaders_0aa2749f5fa9": (
            features_seq_imbalance_down_body_leaders_0aa2749f5fa9,
            signals_seq_imbalance_down_body_leaders_0aa2749f5fa9,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_imbalance_down_body_leaders",
                "hypothesis": "先看到开盘集中抛压，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_imbalance_down_body_leaders_0aa2749f5fa9",
                "signals_seq_imbalance_down_body_leaders_0aa2749f5fa9",
            ),
        ),
        "seq_range_fear_turnover_led_0011efb0540c": (
            features_seq_range_fear_turnover_led_0011efb0540c,
            signals_seq_range_fear_turnover_led_0011efb0540c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_range_fear_turnover_led",
                "hypothesis": "先看到盘内风险扩张，之后再观察高换手方向回正。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_range_fear_turnover_led_0011efb0540c", "signals_seq_range_fear_turnover_led_0011efb0540c"),
        ),
        "inside_next_day_break_327968f8f66e": (
            features_inside_next_day_break_327968f8f66e,
            signals_inside_next_day_break_327968f8f66e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_inside_next_day_break",
                "hypothesis": "要求前日已形成区间内包，今日突破前日高点，结构与当日内包群发有先后区别。",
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
            ("features_inside_next_day_break_327968f8f66e", "signals_inside_next_day_break_327968f8f66e"),
        ),
        "negative_volume_4870b47aeac5": (
            features_negative_volume_4870b47aeac5,
            signals_negative_volume_4870b47aeac5,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_negative_volume",
                "hypothesis": "仅累计下跌交易日的相对成交量，观察多日卖量累积与非卖压板块之间的相对变化。",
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
            ("features_negative_volume_4870b47aeac5", "signals_negative_volume_4870b47aeac5"),
        ),
        "absolute_return_tail_b70370850016": (
            features_absolute_return_tail_b70370850016,
            signals_absolute_return_tail_b70370850016,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_absolute_return_tail",
                "hypothesis": "以大幅上涨和下跌合计观察非正态尾部的膨胀，随后筛选合适的低波动个股。",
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
            ("features_absolute_return_tail_b70370850016", "signals_absolute_return_tail_b70370850016"),
        ),
        "seq_liquidity_drain_body_leaders_db6bd0d8f688": (
            features_seq_liquidity_drain_body_leaders_db6bd0d8f688,
            signals_seq_liquidity_drain_body_leaders_db6bd0d8f688,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_liquidity_drain_body_leaders",
                "hypothesis": "先看到成交降温，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_liquidity_drain_body_leaders_db6bd0d8f688",
                "signals_seq_liquidity_drain_body_leaders_db6bd0d8f688",
            ),
        ),
        "fast_slow_flow_f2581636d42b": (
            features_fast_slow_flow_f2581636d42b,
            signals_fast_slow_flow_f2581636d42b,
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
            ("features_fast_slow_flow_f2581636d42b", "signals_fast_slow_flow_f2581636d42b"),
        ),
        "gap_after_selloff_56a36a6306a9": (
            features_gap_after_selloff_56a36a6306a9,
            signals_gap_after_selloff_56a36a6306a9,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_gap_after_selloff",
                "hypothesis": "先确认卖压日，再识别次日高开且维持区间上部的个股。",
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
            ("features_gap_after_selloff_56a36a6306a9", "signals_gap_after_selloff_56a36a6306a9"),
        ),
        "long_shadow_bd075cb7b997": (
            features_long_shadow_bd075cb7b997,
            signals_long_shadow_bd075cb7b997,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_long_shadow",
                "hypothesis": "用蜡烛图的下影／上影之比和收盘范围识别大范围试探后的盘内承接。",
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
            ("features_long_shadow_bd075cb7b997", "signals_long_shadow_bd075cb7b997"),
        ),
        "large_loss_tail_ad69361ea858": (
            features_large_loss_tail_ad69361ea858,
            signals_large_loss_tail_ad69361ea858,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_large_loss_tail",
                "hypothesis": "交易约束下使用实际日收益和量能识别重跌股票的扩张与回落。",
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
            ("features_large_loss_tail_ad69361ea858", "signals_large_loss_tail_ad69361ea858"),
        ),
        "seq_range_fear_idio_switch_2990ee7442c5": (
            features_seq_range_fear_idio_switch_2990ee7442c5,
            signals_seq_range_fear_idio_switch_2990ee7442c5,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_range_fear_idio_switch",
                "hypothesis": "先看到盘内风险扩张，之后再观察个股残差强度转升。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_range_fear_idio_switch_2990ee7442c5", "signals_seq_range_fear_idio_switch_2990ee7442c5"),
        ),
        "overhead_supply_8a1af8187577": (
            features_overhead_supply_8a1af8187577,
            signals_overhead_supply_8a1af8187577,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_overhead_supply",
                "hypothesis": "跟踪接近过去二十五日高点却收出上影线的参与率，寻找卖压减轻后的价格恢复。",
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
            ("features_overhead_supply_8a1af8187577", "signals_overhead_supply_8a1af8187577"),
        ),
        "return_sign_switch_380ea2bc26fa": (
            features_return_sign_switch_380ea2bc26fa,
            signals_return_sign_switch_380ea2bc26fa,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_return_sign_switch",
                "hypothesis": "统计显著涨跌发生方向切换的比例，以盘中确认识别震荡的回归机会。",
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
            ("features_return_sign_switch_380ea2bc26fa", "signals_return_sign_switch_380ea2bc26fa"),
        ),
        "seq_liquidity_drain_turnover_led_fef0ccecb594": (
            features_seq_liquidity_drain_turnover_led_fef0ccecb594,
            signals_seq_liquidity_drain_turnover_led_fef0ccecb594,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_liquidity_drain_turnover_led",
                "hypothesis": "先看到成交降温，之后再观察高换手方向回正。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_liquidity_drain_turnover_led_fef0ccecb594",
                "signals_seq_liquidity_drain_turnover_led_fef0ccecb594",
            ),
        ),
        "seq_thin_trading_body_leaders_378abf994cf6": (
            features_seq_thin_trading_body_leaders_378abf994cf6,
            signals_seq_thin_trading_body_leaders_378abf994cf6,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_thin_trading_body_leaders",
                "hypothesis": "先看到换手低于近期常态，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_thin_trading_body_leaders_378abf994cf6",
                "signals_seq_thin_trading_body_leaders_378abf994cf6",
            ),
        ),
        "deep_drawdown_base_a4860b6eeb20": (
            features_deep_drawdown_base_a4860b6eeb20,
            signals_deep_drawdown_base_a4860b6eeb20,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_deep_drawdown_base",
                "hypothesis": "以距离过去六十日峰值的大幅回撤构成深度压力参与率，筛选低位修复。",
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
            ("features_deep_drawdown_base_a4860b6eeb20", "signals_deep_drawdown_base_a4860b6eeb20"),
        ),
        "close_up_tail_6710b2367da8": (
            features_close_up_tail_6710b2367da8,
            signals_close_up_tail_6710b2367da8,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_close_up_tail",
                "hypothesis": "用上涨且高位收盘的比例衡量市场尾盘趋同，按个股价量确认选股。",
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
            ("features_close_up_tail_6710b2367da8", "signals_close_up_tail_6710b2367da8"),
        ),
        "momentum_unwind_28e2d842bd06": (
            features_momentum_unwind_28e2d842bd06,
            signals_momentum_unwind_28e2d842bd06,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_momentum_unwind",
                "hypothesis": "聚焦二十日领先股出现急跌时的反转风险，避免仅用总体涨跌解释。",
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
            ("features_momentum_unwind_28e2d842bd06", "signals_momentum_unwind_28e2d842bd06"),
        ),
        "seq_forced_prices_overnight_flip_dfcad441b2c4": (
            features_seq_forced_prices_overnight_flip_dfcad441b2c4,
            signals_seq_forced_prices_overnight_flip_dfcad441b2c4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_forced_prices_overnight_flip",
                "hypothesis": "先看到强制卖压逼近跌停，之后再观察开盘不再跳跌。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "down_limit", "float_share", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            (
                "features_seq_forced_prices_overnight_flip_dfcad441b2c4",
                "signals_seq_forced_prices_overnight_flip_dfcad441b2c4",
            ),
        ),
        "flow_conflict_3a9d75de7459": (
            features_flow_conflict_3a9d75de7459,
            signals_flow_conflict_3a9d75de7459,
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
            ("features_flow_conflict_3a9d75de7459", "signals_flow_conflict_3a9d75de7459"),
        ),
        "day_range_shift_705557804195": (
            features_day_range_shift_705557804195,
            signals_day_range_shift_705557804195,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_day_range_shift",
                "hypothesis": "以开盘到收盘在当日全幅内的相对位移度量盘内临门买盘或卖盘。",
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
            ("features_day_range_shift_705557804195", "signals_day_range_shift_705557804195"),
        ),
        "session_covariance_7dbc1645427f": (
            features_session_covariance_7dbc1645427f,
            signals_session_covariance_7dbc1645427f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_session_covariance",
                "hypothesis": "在过去十五日内度量隔夜变化和盘中变化的协同，随后跟踪价格修复。",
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
            ("features_session_covariance_7dbc1645427f", "signals_session_covariance_7dbc1645427f"),
        ),
        "positive_flow_cross_4551a0030d5c": (
            features_positive_flow_cross_4551a0030d5c,
            signals_positive_flow_cross_4551a0030d5c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_positive_flow_cross",
                "hypothesis": "把净流入合成均值过零作为确认事件，筛选资金方向发生变化的股票。",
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
            ("features_positive_flow_cross_4551a0030d5c", "signals_positive_flow_cross_4551a0030d5c"),
        ),
        "atr_market_tails_b6f6c324bee4": (
            features_atr_market_tails_b6f6c324bee4,
            signals_atr_market_tails_b6f6c324bee4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_atr_market_tails",
                "hypothesis": "统计相对自身振幅历史显著扩大的一组股票，区分波幅扩张与常态的收缩。",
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
            ("features_atr_market_tails_b6f6c324bee4", "signals_atr_market_tails_b6f6c324bee4"),
        ),
        "intraday_shrink_ratio_7db02f387fb4": (
            features_intraday_shrink_ratio_7db02f387fb4,
            signals_intraday_shrink_ratio_7db02f387fb4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_intraday_shrink_ratio",
                "hypothesis": "使用近五日和此前十五日高低波幅之比度量盘中活跃度的衰减。",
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
            ("features_intraday_shrink_ratio_7db02f387fb4", "signals_intraday_shrink_ratio_7db02f387fb4"),
        ),
        "flow_liquidity_transfer_3fa369d343c8": (
            features_flow_liquidity_transfer_3fa369d343c8,
            signals_flow_liquidity_transfer_3fa369d343c8,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_flow_liquidity_transfer",
                "hypothesis": "按历史成交额把高、低流动性证券分开，比较资金流转向，选取资金转强但价格反应有限的股票。",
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
            ("features_flow_liquidity_transfer_3fa369d343c8", "signals_flow_liquidity_transfer_3fa369d343c8"),
        ),
        "intraday_weighted_imbalance_d8de093b5c6e": (
            features_intraday_weighted_imbalance_d8de093b5c6e,
            signals_intraday_weighted_imbalance_d8de093b5c6e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_intraday_weighted_imbalance",
                "hypothesis": "把成交额加权的盘中表现与全体股票等权表现对照，估计交易活跃核心的盘内承接。",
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
            ("features_intraday_weighted_imbalance_d8de093b5c6e", "signals_intraday_weighted_imbalance_d8de093b5c6e"),
        ),
        "seq_down_regime_body_leaders_48da3fa5af56": (
            features_seq_down_regime_body_leaders_48da3fa5af56,
            signals_seq_down_regime_body_leaders_48da3fa5af56,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_down_regime_body_leaders",
                "hypothesis": "先看到长期高点回撤，之后再观察收盘出现实体放量。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_down_regime_body_leaders_48da3fa5af56", "signals_seq_down_regime_body_leaders_48da3fa5af56"),
        ),
        "seq_vwap_overhang_red_trim_f83f35d78bae": (
            features_seq_vwap_overhang_red_trim_f83f35d78bae,
            signals_seq_vwap_overhang_red_trim_f83f35d78bae,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_vwap_overhang_red_trim",
                "hypothesis": "先看到收盘跌至成交均价下方，之后再观察卖压缩减后反弹。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_vwap_overhang_red_trim_f83f35d78bae", "signals_seq_vwap_overhang_red_trim_f83f35d78bae"),
        ),
        "weighted_tape_3e92bdaff130": (
            features_weighted_tape_3e92bdaff130,
            signals_weighted_tape_3e92bdaff130,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_weighted_tape",
                "hypothesis": "观察龙头成交额加权收益相对普通股票等权收益的偏离。",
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
            ("features_weighted_tape_3e92bdaff130", "signals_weighted_tape_3e92bdaff130"),
        ),
        "seq_vwap_overhang_post_high_41cfb20ef261": (
            features_seq_vwap_overhang_post_high_41cfb20ef261,
            signals_seq_vwap_overhang_post_high_41cfb20ef261,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_vwap_overhang_post_high",
                "hypothesis": "先看到收盘跌至成交均价下方，之后再观察历史新高比例回升。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_vwap_overhang_post_high_41cfb20ef261", "signals_seq_vwap_overhang_post_high_41cfb20ef261"),
        ),
        "down_limit_distance_f40b605dc30c": (
            features_down_limit_distance_f40b605dc30c,
            signals_down_limit_distance_f40b605dc30c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_down_limit_distance",
                "hypothesis": "按照每股当日跌停价计算剩余价格距离，研究大面积逼近下限后的定价恢复。",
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
                    "down_limit",
                    "float_share",
                    "pre_close",
                    "stock_name",
                ],
                "price_columns": ["adj_factor", "amount", "down_limit", "float_share", "pre_close", "stock_name"],
                "portfolio_num_j": 3,
                "portfolio_num_i": 3,
                "sort_spec": ["-priority"],
            },
            ("features_down_limit_distance_f40b605dc30c", "signals_down_limit_distance_f40b605dc30c"),
        ),
        "seq_low_hold_post_high_cdf085a14b17": (
            features_seq_low_hold_post_high_cdf085a14b17,
            signals_seq_low_hold_post_high_cdf085a14b17,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_low_hold_post_high",
                "hypothesis": "先看到近低多数试探，之后再观察历史新高比例回升。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_low_hold_post_high_cdf085a14b17", "signals_seq_low_hold_post_high_cdf085a14b17"),
        ),
        "inventory_distribution_fae03cda2cdb": (
            features_inventory_distribution_fae03cda2cdb,
            signals_inventory_distribution_fae03cda2cdb,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_inventory_distribution",
                "hypothesis": "观察连续数日收跌且换手高于历史基线的筹码转移痕迹。",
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
            ("features_inventory_distribution_fae03cda2cdb", "signals_inventory_distribution_fae03cda2cdb"),
        ),
        "opening_weighted_imbalance_042096639513": (
            features_opening_weighted_imbalance_042096639513,
            signals_opening_weighted_imbalance_042096639513,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_opening_weighted_imbalance",
                "hypothesis": "把成交额加权的开盘缺口与等权开盘缺口对照，度量有成交量支撑的隔夜定价。",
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
            ("features_opening_weighted_imbalance_042096639513", "signals_opening_weighted_imbalance_042096639513"),
        ),
        "seq_shortcap_inside_break_ecb3ea0b4995": (
            features_seq_shortcap_inside_break_ecb3ea0b4995,
            signals_seq_shortcap_inside_break_ecb3ea0b4995,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_shortcap_inside_break",
                "hypothesis": "先看到短端收益波动超常，之后再观察内包后区间走出。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_shortcap_inside_break_ecb3ea0b4995", "signals_seq_shortcap_inside_break_ecb3ea0b4995"),
        ),
        "prior_peak_retest_band_f23a14836fd8": (
            features_prior_peak_retest_band_f23a14836fd8,
            signals_prior_peak_retest_band_f23a14836fd8,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_prior_peak_retest_band",
                "hypothesis": "观察自六十日峰值回撤约一成半至两成多的证券收盘有没有明显买方支持。",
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
            ("features_prior_peak_retest_band_f23a14836fd8", "signals_prior_peak_retest_band_f23a14836fd8"),
        ),
        "seq_dispersion_aftershock_idio_switch_f47ea615f29c": (
            features_seq_dispersion_aftershock_idio_switch_f47ea615f29c,
            signals_seq_dispersion_aftershock_idio_switch_f47ea615f29c,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_dispersion_aftershock_idio_switch",
                "hypothesis": "先看到市场收益分歧加大，之后再观察个股残差强度转升。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            (
                "features_seq_dispersion_aftershock_idio_switch_f47ea615f29c",
                "signals_seq_dispersion_aftershock_idio_switch_f47ea615f29c",
            ),
        ),
        "seq_shortcap_flow_turn_fd741d680e02": (
            features_seq_shortcap_flow_turn_fd741d680e02,
            signals_seq_shortcap_flow_turn_fd741d680e02,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_shortcap_flow_turn",
                "hypothesis": "先看到短端收益波动超常，之后再观察资金承接恢复。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_shortcap_flow_turn_fd741d680e02", "signals_seq_shortcap_flow_turn_fd741d680e02"),
        ),
        "body_dominance_c18220447552": (
            features_body_dominance_c18220447552,
            signals_body_dominance_c18220447552,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_body_dominance",
                "hypothesis": "对日内实体占整个区间的比例取截面均值，观察价格由实体推动转向盘中拉锯的过程。",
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
            ("features_body_dominance_c18220447552", "signals_body_dominance_c18220447552"),
        ),
        "seq_range_fear_red_trim_7e6aea72996e": (
            features_seq_range_fear_red_trim_7e6aea72996e,
            signals_seq_range_fear_red_trim_7e6aea72996e,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_range_fear_red_trim",
                "hypothesis": "先看到盘内风险扩张，之后再观察卖压缩减后反弹。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_range_fear_red_trim_7e6aea72996e", "signals_seq_range_fear_red_trim_7e6aea72996e"),
        ),
        "seq_below_open_red_trim_e69e2dabe7bf": (
            features_seq_below_open_red_trim_e69e2dabe7bf,
            signals_seq_below_open_red_trim_e69e2dabe7bf,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_seq_below_open_red_trim",
                "hypothesis": "先看到多股开盘弱于近期，之后再观察卖压缩减后反弹。入场对两个事件的时间顺序有明确要求，今日的确认不能同时充当前置事件。",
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
            ("features_seq_below_open_red_trim_e69e2dabe7bf", "signals_seq_below_open_red_trim_e69e2dabe7bf"),
        ),
        "overnight_variance_share_a89ff4253b8f": (
            features_overnight_variance_share_a89ff4253b8f,
            signals_overnight_variance_share_a89ff4253b8f,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_overnight_variance_share",
                "hypothesis": "度量历史价格波动由隔夜缺口贡献的比例，而非用某一天的缺口直接择时。",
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
            ("features_overnight_variance_share_a89ff4253b8f", "signals_overnight_variance_share_a89ff4253b8f"),
        ),
        "lower_tail_volatility_ca136b3d0aba": (
            features_lower_tail_volatility_ca136b3d0aba,
            signals_lower_tail_volatility_ca136b3d0aba,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_lower_tail_volatility",
                "hypothesis": "以负日收益的半方差相对正半方差衡量非对称波动，策略买入压力减弱的个股。",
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
            ("features_lower_tail_volatility_ca136b3d0aba", "signals_lower_tail_volatility_ca136b3d0aba"),
        ),
        "laggard_catchup_1bd426f509b4": (
            features_laggard_catchup_1bd426f509b4,
            signals_laggard_catchup_1bd426f509b4,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_laggard_catchup",
                "hypothesis": "跟踪此前二十日大跌的股票出现急涨时的反弹广度。",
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
            ("features_laggard_catchup_1bd426f509b4", "signals_laggard_catchup_1bd426f509b4"),
        ),
        "gap_after_leader_1e29aad3f9e2": (
            features_gap_after_leader_1e29aad3f9e2,
            signals_gap_after_leader_1e29aad3f9e2,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_gap_after_leader",
                "hypothesis": "用前日的大涨确定顺序，再观察低开及盘内是否阻断强势延续。",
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
            ("features_gap_after_leader_1e29aad3f9e2", "signals_gap_after_leader_1e29aad3f9e2"),
        ),
        "vwap_lower_tail_7ca3c75a0669": (
            features_vwap_lower_tail_7ca3c75a0669,
            signals_vwap_lower_tail_7ca3c75a0669,
            {
                "strategy_contract_version": "2.0",
                "execution_mode": "panel",
                "feature_scope": "cross_section",
                "name": "distinct100_vwap_lower_tail",
                "hypothesis": "同时观察收盘仍低于成交均价和盘中下影线占比，考察卖压过后未修复的个股。",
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
            ("features_vwap_lower_tail_7ca3c75a0669", "signals_vwap_lower_tail_7ca3c75a0669"),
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
