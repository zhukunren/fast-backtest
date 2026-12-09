"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_1783b9a18d",
    "hypothesis": "个股开盘相对于所属板块持续折价后事件低位失而复得与有方向的价格趋势与活跃度降温同时发生后连续收盘重新向日内高位集中与板块先涨后个股放量后滞后资金转向承接与换手领先个股涨幅的结构出现并放大后换手占比由卖转买与流通数量台阶后滞后资金转向承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
STRATEGY_DESCRIPTION = {
    "title": "多类定价事件",
    "hypothesis": "个股开盘相对于所属板块持续折价后事件低位失而复得与有方向的价格趋势与活跃度降温同时发生后连续收盘重新向日内高位集中与板块先涨后个股放量后滞后资金转向承接与换手领先个股涨幅的结构出现并放大后换手占比由卖转买与流通数量台阶后滞后资金转向承接。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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


def pick_many(masks, dates, plays, minimums, spacing, roles, pressure, unusual, lone_signal_ok=None):
    """Prioritize the observed pricing regime and choose an admissible stock event."""
    n_days = plays.shape[1]
    counts = np.stack([np.bincount(dates[m], minlength=n_days) for m in masks])
    triggered = plays & (counts >= minimums[:, None])
    if lone_signal_ok is not None:
        triggered &= lone_signal_ok | (triggered.sum(axis=0) >= 2)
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
        m_sq = mean_day(daily * daily, assessed)
        m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
        value = panel.column("amount")
        dollar_ratio = div(value, lag(roll(value, 20), 1))
        liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
        body = div(cl, op) - 1
        m_body = mean_day(body, assessed)
        gap = div(op, prev) - 1
        m_gap = mean_day(gap, assessed)
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        board_gap_beta = gap - np.where(
            board_star, at(mean_day(gap, assessed & board_star)), at(mean_day(gap, assessed & ~board_star))
        )
        gap_relative_drift = roll(board_gap_beta, 6)
        factor = panel.column("adj_factor")
        adj = cl * factor
        lo = panel.column("low")
        adj_low = lo * factor
        hi = panel.column("high")
        location = div(cl - lo, hi - lo)
        low_wick = div(np.minimum(op, cl) - lo, prev)
        ret6 = div(adj, lag(adj, 6)) - 1
        daily_volatility = roll(daily, 20, "std")
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        day_range = div(hi - lo, prev)
        atr20 = roll(day_range, 20)
        ret12 = div(adj, lag(adj, 12)) - 1
        day_trend_efficiency = div(ret12, roll(np.abs(daily), 12) * 12 + 0.014)
        ratio = div(vol, lag(roll(vol, 20), 1))
        relative_turn = div(turn, lag(roll(turn, 18), 1))
        turn_surprise = np.clip(relative_turn - 1, -0.85, 2.3)
        turn_price_link = div(
            roll(turn_surprise * daily, 13) - roll(turn_surprise, 13) * roll(daily, 13),
            roll(turn_surprise, 13, "std") * roll(daily, 13, "std"),
        )
        price_acceptance = roll(location, 5) - lag(roll(location, 9), 4)
        ret20 = div(adj, lag(adj, 20)) - 1
        cash_flow = panel.column("net_mf_amount")
        known_flow_ratio = lag(div(cash_flow * 10, value), 1)
        gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
        m5 = date_roll(m_return, 5)
        m_selloff = mean_day((daily < -0.05).astype(float), assessed)
        wide_vs_narrow = mean_day(daily, assessed & (dollar_mean > 65000)) - mean_day(
            daily, assessed & (dollar_mean < 35000)
        )
        slow_market_move = lag(at(m_return), 1)
        relative_lag = lag(
            div(
                roll(daily * slow_market_move, 20) - roll(daily, 20) * roll(slow_market_move, 20),
                roll(slow_market_move**2, 20) - roll(slow_market_move, 20) ** 2,
            ),
            1,
        )
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        flow_average = roll(known_flow_ratio, 7)
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        m15 = date_roll(m_return, 15)
        m_up = mean_day((daily > 0).astype(float), assessed)
        intraday_push = roll(np.maximum(body, 0), 6) - roll(np.maximum(gap, 0), 6)
        preceding_turn = lag(turn_surprise, 1)
        turn_leads_return = lag(
            div(
                roll(preceding_turn * daily, 18) - roll(preceding_turn, 18) * roll(daily, 18),
                roll(preceding_turn, 18, "std") * roll(daily, 18, "std"),
            ),
            1,
        )
        turn_negative = roll(np.where(daily < -0.002, turn, 0.0), 12)
        turn_positive = roll(np.where(daily > 0.002, turn, 0.0), 12)
        turn_balance = div(turn_positive - turn_negative, turn_positive + turn_negative + 0.002)
        ceiling = panel.column("up_limit")
        closed_up = (cl >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        touched_up = (hi >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
        factor_change = div(factor, lag(factor, 1)) - 1
        float_change = div(float_shares, lag(float_shares, 1)) - 1

        def branch_0():
            origin = last_stock_event(
                (gap_relative_drift < -0.0075) & (board_gap_beta < -0.012) & (body > 0.009) & (daily < 0.032), stock_ids
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_low = np.where(origin >= 0, (adj_low)[ix], np.nan)
            priority = (9 * low_wick + 0.5 * location + 2 * body - 3 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((adj_low < anchor_low * 1.008) & (adj > anchor_low * 1.008) & (location > 0.60) & (body > 0.002))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_1():
            origin = last_stock_event(
                (day_trend_efficiency > 0.33)
                & (turn_price_link < 0.31)
                & (ratio < 0.82)
                & (day_range < atr20 * 0.92)
                & (ret6 < 0.073),
                stock_ids,
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.8 * price_acceptance - 2.5 * ret6 + low_wick) + (0.0)
            chosen = (
                (liquid & (ratio < 4) & (ret20 > -0.37) & (ret20 < 0.41) & (daily < 0.135))
                & ((price_acceptance > 0.09) & (lag(price_acceptance, 1) < 0.085) & (location > 0.61) & (ratio < 2.2))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 7)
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
            age = np.arange(panel.row_count) - origin

            priority = (1.5 * known_flow_ratio + 3 * low_wick - 3 * ret6 + 0.35 * location) + (
                -1.25 * micro_size - 12 * turn
            )
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 2) & (age <= 14)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_3():
            origin = last_stock_event(
                (turn_leads_return > 0.24)
                & (lag(turn_leads_return, 5) < 0.19)
                & (daily > 0.006)
                & (intraday_push > 0.007),
                stock_ids,
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.8 * turn_balance - 3 * ret6 + 2 * low_wick) + (-2.0 * micro_size - 6 * ret6 - 4 * turn)
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((turn_balance > 0.01) & (lag(turn_balance, 1) < 0.015) & (daily > -0.026) & (location > 0.51))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 8)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_4():
            origin = last_stock_event(
                (float_change > 0.04) & (float_change < 3) & (np.abs(factor_change) < 0.001), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.5 * known_flow_ratio + 3 * low_wick - 3 * ret6 + 0.35 * location) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((known_flow_ratio > 0.01) & (known_flow_ratio > flow_average) & (location > 0.48) & (body > -0.005))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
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
                ((np.isfinite(m_return)) & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15))),
                (
                    ((np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021))
                    & ((wide_vs_narrow < -0.003) & (m_selloff < 0.29))
                ),
                (((m5 > 0) & (m15 < 0.012) & (m_up > 0.47)) & ((wide_vs_narrow < -0.003) & (m_selloff < 0.29))),
                (
                    ((m_limit_break > date_roll(m_limit_break, 12)) & (m_return > -0.026))
                    & ((m5 > 0.002) & (m_return > -0.015))
                ),
                (
                    ((liquid_tape > 1.03) & (m5 < 0.025) & (m_selloff < 0.31))
                    & ((wide_vs_narrow < -0.003) & (m_selloff < 0.29))
                ),
            )
        )
        pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
        unusual = (liquid_tape > 1.20) & (m_return < 0.014) & (m_body > m_gap)
        horizons = np.array((12, 12, 6, 12, 12))
        roles = np.array((0, 1, 1, 1, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3, mask_4),
            dates,
            plays,
            np.array((9, 4, 9, 9, 9)),
            np.array((8, 13, 2, 7, 11)),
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
