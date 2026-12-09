"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_89747fea91",
    "hypothesis": "低贝塔个股出现异常卖压后前收重新站稳与低开折价冲击后滞后资金转向承接与系统性贝塔收缩后穿越事件最高价与下影试探被回收后事件低位失而复得与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
    "price_columns": ["adj_factor", "amount", "float_share", "net_mf_amount", "pre_close", "stock_name", "total_share"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "多类定价事件",
    "hypothesis": "低贝塔个股出现异常卖压后前收重新站稳与低开折价冲击后滞后资金转向承接与系统性贝塔收缩后穿越事件最高价与下影试探被回收后事件低位失而复得与除权价格重置后穿越事件最高价。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
        daily_volatility = roll(daily, 20, "std")
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        low_wick = div(np.minimum(op, cl) - lo, prev)
        m5 = date_roll(m_return, 5)
        day_range = div(hi - lo, prev)
        cash_flow = panel.column("net_mf_amount")
        known_flow_ratio = lag(div(cash_flow * 10, value), 1)
        flow_average = roll(known_flow_ratio, 7)
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        board_spread = star_ret - cyb_ret
        beta_fast = lag(
            div(
                roll(daily * at(m_return), 12) - roll(daily, 12) * roll(at(m_return), 12),
                roll(at(m_return) ** 2, 12) - roll(at(m_return), 12) ** 2,
            ),
            1,
        )
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        micro_size = np.log1p(np.maximum(value_cap, 0))
        m_sq = mean_day(daily * daily, assessed)
        m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
        adj_high = hi * factor
        adj_low = lo * factor
        m_up = mean_day((daily > 0).astype(float), assessed)
        factor_change = div(factor, lag(factor, 1)) - 1
        m15 = date_roll(m_return, 15)

        def branch_0():
            origin = last_stock_event(
                (market_beta < 0.74) & (beta_residual < -0.051) & (ratio > 1.10) & (ret6 < -0.029), stock_ids
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_close = np.where(origin >= 0, (adj)[ix], np.nan)
            priority = (
                5 * div(adj - anchor_close, anchor_close) + 0.55 * location + np.minimum(ratio, 4) * 0.08 - 2 * ret6
            ) + (-0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick)
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((adj > anchor_close) & (lag(adj, 1) <= anchor_close) & (body > 0.006) & (location > 0.57))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_1():
            origin = last_stock_event((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (1.5 * known_flow_ratio + 3 * low_wick - 3 * ret6 + 0.35 * location) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 4)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_2():
            origin = last_stock_event(
                (market_beta > 0.65) & (beta_fast < market_beta - 0.28) & (residual > 0.011) & (ratio > 1.03), stock_ids
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_high = np.where(origin >= 0, (adj_high)[ix], np.nan)
            priority = (5 * div(adj - anchor_high, anchor_high) + 0.6 * location - 1.3 * ret6) + (
                -2.0 * micro_size - 6 * ret6 - 4 * turn
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 8)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_3():
            origin = last_stock_event(
                (low_wick > 0.025) & (location > 0.7) & (day_range > 0.057) & (daily < 0.065), stock_ids
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_low = np.where(origin >= 0, (adj_low)[ix], np.nan)
            priority = (9 * low_wick + 0.5 * location + 2 * body - 3 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.60) & (body > 0.002))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 4)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_4():
            origin = last_stock_event((factor_change > 0.004) & (factor_change < 0.40) & (day_range > 0.019), stock_ids)
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_high = np.where(origin >= 0, (adj_high)[ix], np.nan)
            priority = (5 * div(adj - anchor_high, anchor_high) + 0.6 * location - 1.3 * ret6) + (
                -2.0 * micro_size - 6 * ret6 - 4 * turn
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((adj > anchor_high) & (lag(adj, 1) <= anchor_high) & (location > 0.57) & (daily < 0.14))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 8)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        mask_0, score_0 = branch_0()
        mask_1, score_1 = branch_1()
        mask_2, score_2 = branch_2()
        mask_3, score_3 = branch_3()
        mask_4, score_4 = branch_4()
        plays = np.stack(
            (
                (
                    ((m_return > 0) & (m5 < 0.002) & (m_body > -0.005))
                    & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022))
                ),
                ((np.isfinite(m_return)) & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023))),
                (
                    ((m_spread > date_roll(m_spread, 18) * 1.09) & (np.abs(m_return) < 0.025))
                    & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024))
                ),
                (
                    ((m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027))
                    & ((liquid_tape > date_lag(liquid_tape, 1)) & (m5 < 0.022))
                ),
                (((m5 > 0) & (m15 < 0.012) & (m_up > 0.47)) & ((m_gap * m_body < 0) & (np.abs(m_return) < 0.024))),
            )
        )
        pressure = (liquid_tape < 1.02) & (m_body < 0.008)
        unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
        horizons = np.array((12, 8, 12, 11, 12))
        roles = np.array((0, 0, 1, 2, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3, mask_4),
            dates,
            plays,
            np.array((9, 9, 9, 7, 4)),
            np.array((8, 9, 10, 12, 13)),
            roles,
            pressure,
            unusual,
        )
        phase = condition[dates]
        entry = (
            ((phase == 0) & mask_0)
            | ((phase == 1) & mask_1)
            | ((phase == 2) & mask_2)
            | ((phase == 3) & mask_3)
            | ((phase == 4) & mask_4)
        )
        entry = stock_episode_guard(entry, phase, stock_ids, horizons)
        score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4))
        sell = form_exit(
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

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("event_entry").copy()
        sell = panel.column("event_exit") & ~entry
        return SignalBatch(buy_raw=entry, sell_raw=sell, columns={"priority": panel.column("event_priority").copy()})
