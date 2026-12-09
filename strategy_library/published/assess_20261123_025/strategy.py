"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_609f2153d3",
    "hypothesis": "放量长阴后成交均价回归上方与低贝塔个股出现异常卖压后主动换手重新扩张与低开折价冲击后连续两收上移与首次收盘封板后短均线斜率走出回落与大振幅无方向争夺后相对板块弱化结束与高成交与低振幅并存后前收重新站稳。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
    "hypothesis": "放量长阴后成交均价回归上方与低贝塔个股出现异常卖压后主动换手重新扩张与低开折价冲击后连续两收上移与首次收盘封板后短均线斜率走出回落与大振幅无方向争夺后相对板块弱化结束与高成交与低振幅并存后前收重新站稳。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
        regular = normal_names(stock_name)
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
        relative_turn = div(turn, lag(roll(turn, 18), 1))
        m_up = mean_day((daily > 0).astype(float), assessed)
        day_range = div(hi - lo, prev)
        ret2 = div(adj, lag(adj, 2)) - 1
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        board_spread = star_ret - cyb_ret
        m_daily_low = mean_day((daily < -0.025).astype(float), assessed)
        ceiling = panel.column("up_limit")
        closed_up = (cl >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        locked_up = closed_up & (hi - lo <= 0.011)
        prev_closed_up = lag(closed_up.astype(float), 1) > 0.5
        mid8 = roll(adj, 8)
        ret12 = div(adj, lag(adj, 12)) - 1
        touched_up = (hi >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        recent_resid = roll(residual, 7)
        ret20 = div(adj, lag(adj, 20)) - 1
        atr20 = roll(day_range, 20)
        traded_shape = div(dollar_ratio, day_range + 0.012)
        m_selloff = mean_day((daily < -0.05).astype(float), assessed)

        def branch_0():
            origin = last_stock_event(
                (daily < -0.065) & (body < -0.033) & (ratio > 1.45) & (location < 0.48), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location) + (-1.25 * micro_size - 12 * turn)
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 4) & (age <= 18)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_1():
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

        def branch_2():
            origin = last_stock_event((gap < -0.029) & (day_range > 0.036) & (daily < 0.015), stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (4 * ret2 + 0.35 * location + 5 * low_wick - 3.5 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((adj > lag(adj, 1)) & (lag(adj, 1) > lag(adj, 2)) & (location > 0.56) & (daily < 0.095))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 4)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_3():
            origin = last_stock_event(closed_up & ~prev_closed_up & ~locked_up, stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (6 * div(mid8 - lag(mid8, 2), lag(mid8, 2)) + 5 * body - 3 * ret6) + (
                -1.25 * micro_size - 12 * turn
            )
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((adj > mid8) & (mid8 > lag(mid8, 2)) & (lag(adj, 2) < lag(mid8, 2)) & (location > 0.52))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 2) & (age <= 14)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_4():
            origin = last_stock_event((day_range > 0.096) & (np.abs(body) < 0.024) & (ratio > 1.25), stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (7 * residual + 4 * recent_resid - 2 * ret6) + (0.0)
            chosen = (
                (liquid & (ratio < 4) & (ret20 > -0.37) & (ret20 < 0.41) & (daily < 0.135))
                & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 7)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_5():
            origin = last_stock_event(
                (traded_shape > 52) & (day_range < atr20 * 0.83) & (daily < 0.041) & (ratio > 1.14), stock_ids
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

        mask_0, score_0 = branch_0()
        mask_1, score_1 = branch_1()
        mask_2, score_2 = branch_2()
        mask_3, score_3 = branch_3()
        mask_4, score_4 = branch_4()
        mask_5, score_5 = branch_5()
        plays = np.stack(
            (
                (
                    ((np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021))
                    & ((np.abs(m_return) < 0.012) & (m_spread > date_roll(m_spread, 20) * 0.9))
                ),
                ((np.isfinite(m_return)) & ((m_body > 0.002) & (m_return < 0.026) & (m_up > 0.31))),
                (
                    (
                        ((m5 < -0.008) & (m_body > 0.004))
                        | ((np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018))
                    )
                    & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23))
                ),
                (((m5 < 0.014) & (m_spread < 0.034) & (m_limit_break > 0.001)) | ((m_up > 0.79) & (m5 < 0.003))),
                (((m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027)) & ((m5 > 0.002) & (m_return > -0.015))),
                (
                    ((liquid_tape > 1.03) & (m5 < 0.025) & (m_selloff < 0.31))
                    & ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.023))
                ),
            )
        )
        pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
        unusual = (liquid_tape > 1.20) & (m_return < 0.014) & (m_body > m_gap)
        horizons = np.array((16, 12, 30, 6, 6, 12))
        roles = np.array((0, 0, 0, 1, 2, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3, mask_4, mask_5),
            dates,
            plays,
            np.array((7, 7, 9, 4, 9, 7)),
            np.array((17, 11, 31, 2, 2, 13)),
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
            | ((phase == 5) & mask_5)
        )
        entry = stock_episode_guard(entry, phase, stock_ids, horizons)
        score = np.choose(np.maximum(phase, 0), (score_0, score_1, score_2, score_3, score_4, score_5))
        sell = form_exit(
            entry,
            phase,
            stock_ids,
            op,
            cl,
            horizons,
            np.array((9.0, 9.0, 0.095, 9.0, 0.035, 0.095)),
            np.array((9.0, 9.0, 0.14, 9.0, 0.09, 0.14)),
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
