"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_d1528b230f",
    "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与隔夜需求与日内派发背离后收回事件中点与板块先涨后个股放量后穿越事件最高价与下影试探被回收后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
    "title": "多类定价事件",
    "hypothesis": "低贝塔个股出现异常卖压后主动换手重新扩张与隔夜需求与日内派发背离后收回事件中点与板块先涨后个股放量后穿越事件最高价与下影试探被回收后主动换手重新扩张。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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


def pick_many(masks, dates, plays, minimums, spacing, roles, pressure, unusual):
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
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        m_body = mean_day(body, assessed)
        m_up = mean_day((daily > 0).astype(float), assessed)
        return_intraday = roll(body, 12)
        gap = div(op, prev) - 1
        return_overnight = roll(gap, 12)
        adr_body_gap = return_intraday - return_overnight
        dollar_ratio = div(value, lag(roll(value, 20), 1))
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
        board_star = prefix_mask(code, "688")
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        m_gap = mean_day(gap, assessed)
        day_range = div(hi - lo, prev)
        board_spread = star_ret - cyb_ret
        m15 = date_roll(m_return, 15)

        def branch_0():
            origin = last_stock_event(
                (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.10) & (ret6 < -0.029), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (np.minimum(relative_turn, 4) * 0.28 + 5 * body - 2.5 * ret6 + 0.4 * location) + (
                -2.0 * micro_size - 6 * ret6 - 4 * turn
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 8)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_1():
            origin = last_stock_event(
                (adr_body_gap < -0.012) & (pressure_drift > 0.011) & (dollar_ratio > 1.03), stock_ids
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_high = np.where(origin >= 0, (adj_high)[ix], np.nan)
            anchor_low = np.where(origin >= 0, (adj_low)[ix], np.nan)
            anchor_mid = np.where(origin >= 0, (0.5 * (adj_high + adj_low))[ix], np.nan)
            priority = (div(adj - anchor_mid, anchor_high - anchor_low) + 0.65 * location - 3 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((adj > anchor_mid) & (lag(adj, 1) <= anchor_mid) & (body > 0.007) & (location > 0.53))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_2():
            origin = last_stock_event(
                (relative_lag > 0.19)
                & (slow_market_move > 0.012)
                & (residual > 0.008)
                & (ratio > 1.22)
                & (ret6 < 0.095),
                stock_ids,
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_high = np.where(origin >= 0, (adj_high)[ix], np.nan)
            priority = (5 * div(adj - anchor_high, anchor_high) + 0.6 * location - 1.3 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_3():
            origin = last_stock_event(
                (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (np.minimum(relative_turn, 4) * 0.28 + 5 * body - 2.5 * ret6 + 0.4 * location) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((relative_turn > 1.15) & (ratio > 1.05) & (body > 0.005) & (location > 0.61))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 4)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        mask_0, score_0 = branch_0()
        mask_1, score_1 = branch_1()
        mask_2, score_2 = branch_2()
        mask_3, score_3 = branch_3()
        plays = np.stack(
            (
                ((np.isfinite(m_return)) & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31))),
                (np.isfinite(m_return)),
                (
                    ((m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027))
                    & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018))
                ),
                (
                    ((m5 > 0) & (m15 < 0.012) & (m_up > 0.47))
                    & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023))
                ),
            )
        )
        pressure = (m5 < -0.002) | (m_selloff > 0.125)
        unusual = (m_spread > date_roll(m_spread, 16) * 1.13) & (np.abs(m_return) < 0.027)
        horizons = np.array((12, 6, 12, 11))
        roles = np.array((0, 0, 1, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3),
            dates,
            plays,
            np.array((7, 4, 9, 9)),
            np.array((11, 2, 13, 12)),
            roles,
            pressure,
            unusual,
        )
        phase = condition[dates]
        entry = ((phase == 0) & mask_0) | ((phase == 1) & mask_1) | ((phase == 2) & mask_2) | ((phase == 3) & mask_3)
        entry = stock_episode_guard(entry, phase, stock_ids, horizons)
        score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3))
        sell = form_exit(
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

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("event_entry").copy()
        sell = panel.column("event_exit") & ~entry
        return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})
