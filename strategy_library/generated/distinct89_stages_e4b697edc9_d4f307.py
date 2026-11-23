"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_e4b697edc9",
    "hypothesis": "跌停附近的卖压扩张后成交均价回归上方与大盘中性时的逆向个股冲量后短均线斜率走出回落与异常买量推升后滞后资金与收盘方向一致与隔夜折价累积而日内收回后收回冲击开盘价与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
}
STRATEGY_DESCRIPTION = {
    "title": "多类定价事件",
    "hypothesis": "跌停附近的卖压扩张后成交均价回归上方与大盘中性时的逆向个股冲量后短均线斜率走出回落与异常买量推升后滞后资金与收盘方向一致与隔夜折价累积而日内收回后收回冲击开盘价与除权价格重置后相对板块弱化结束。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
        body = div(cl, op) - 1
        m_body = mean_day(body, assessed)
        gap = div(op, prev) - 1
        m_gap = mean_day(gap, assessed)
        hi = panel.column("high")
        lo = panel.column("low")
        location = div(cl - lo, hi - lo)
        floor = panel.column("down_limit")
        touched_down = (lo <= floor + 0.000001) & (floor < prev * 0.935)
        factor = panel.column("adj_factor")
        adj = cl * factor
        value = panel.column("amount")
        price_weighted = div(value * 1000, vol) * factor
        dist_vwap = div(adj, price_weighted) - 1
        low_wick = div(np.minimum(op, cl) - lo, prev)
        ret6 = div(adj, lag(adj, 6)) - 1
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        ret20 = div(adj, lag(adj, 20)) - 1
        dollar_ratio = div(value, lag(roll(value, 20), 1))
        liquid_tape = mean_day(dollar_ratio, assessed & (dollar_ratio < 5))
        m_sq = mean_day(daily * daily, assessed)
        m_spread = np.sqrt(np.maximum(m_sq - m_return * m_return, 0))
        m_up = mean_day((daily > 0).astype(float), assessed)
        market_beta = lag(
            div(
                roll(daily * at(m_return), 25) - roll(daily, 25) * roll(at(m_return), 25),
                roll(at(m_return) ** 2, 25) - roll(at(m_return), 25) ** 2,
            ),
            1,
        )
        beta_residual = daily - np.clip(market_beta, -0.5, 2.5) * at(m_return)
        ratio = div(vol, lag(roll(vol, 20), 1))
        mid8 = roll(adj, 8)
        ret12 = div(adj, lag(adj, 12)) - 1
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        ceiling = panel.column("up_limit")
        closed_up = (cl >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        touched_up = (hi >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        m_limit_break = mean_day((touched_up & ~closed_up).astype(float), assessed & np.isfinite(ceiling))
        m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
        cash_flow = panel.column("net_mf_amount")
        known_flow_ratio = lag(div(cash_flow * 10, value), 1)
        flow_average = roll(known_flow_ratio, 7)
        gap_flow_ratio = mean_day(known_flow_ratio, assessed & (np.abs(known_flow_ratio) < 1))
        return_intraday = roll(body, 12)
        return_overnight = roll(gap, 12)
        m15 = date_roll(m_return, 15)
        adj_open = op * factor
        day_range = div(hi - lo, prev)
        factor_change = div(factor, lag(factor, 1)) - 1
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        recent_resid = roll(residual, 7)

        def branch_0():
            origin = last_stock_event(touched_down & (daily < -0.062) & (location < 0.63), stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location) + (0.0)
            chosen = (
                (liquid & (dollar_mean > 43000) & (cl < 150) & (ret20 < 0.52))
                & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 9)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_1():
            origin = last_stock_event(
                (np.abs(at(m_return)) < 0.007) & (market_beta < 0.65) & (beta_residual > 0.032) & (ratio > 1.15),
                stock_ids,
            )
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

        def branch_2():
            origin = last_stock_event(
                (ratio > 2.15) & (body > 0.037) & (location > 0.72) & (daily > 0.035) & ~closed_up, stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6) + (
                -2.0 * micro_size - 6 * ret6 - 4 * turn
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 8)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_3():
            origin = last_stock_event(
                (return_overnight < -0.0095) & (return_intraday > 0.005) & (location > 0.61) & (daily < 0.085),
                stock_ids,
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_open = np.where(origin >= 0, (adj_open)[ix], np.nan)
            priority = (6 * div(adj - anchor_open, anchor_open) + 0.50 * location - 2 * ret6) + (
                -1.25 * micro_size - 12 * turn
            )
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((adj > anchor_open) & (lag(adj, 1) <= anchor_open) & (body > 0.006) & (location > 0.55))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 2) & (age <= 14)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_4():
            origin = last_stock_event((factor_change > 0.004) & (factor_change < 0.40) & (day_range > 0.019), stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (7 * residual + 4 * recent_resid - 2 * ret6) + (-1.25 * micro_size - 12 * turn)
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((residual > 0.012) & (recent_resid > 0.001) & (body > 0.005) & (location > 0.53) & (daily < 0.135))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 2) & (age <= 14)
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
                    ((m_up > 0.53) & (m_return > -0.005) & (m5 < 0.027))
                    & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15))
                ),
                (
                    ((m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024))
                    & ((m_limit_break < date_roll(m_limit_break, 14) * 1.25) & (m_selloff < 0.22))
                ),
                (
                    ((np.abs(gap_flow_ratio) < 0.019) & (np.abs(m_gap) < 0.013) & (m5 < 0.021))
                    & ((m_spread > date_roll(m_spread, 18)) & (liquid_tape < 1.15))
                ),
                ((m5 > 0) & (m15 < 0.012) & (m_up > 0.47)),
                (((m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024)) & ((m5 > 0.002) & (m_return > -0.015))),
            )
        )
        pressure = (m5 < -0.002) | (m_selloff > 0.125)
        unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
        horizons = np.array((12, 12, 12, 4, 12))
        roles = np.array((0, 1, 1, 2, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3, mask_4),
            dates,
            plays,
            np.array((4, 7, 4, 7, 4)),
            np.array((13, 10, 5, 3, 7)),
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
            np.array((9.0, 0.095, 0.095, 9.0, 9.0)),
            np.array((9.0, 0.14, 0.14, 9.0, 9.0)),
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
