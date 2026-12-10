"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_ffc46fcd4d",
    "hypothesis": "破位失衡后缩量后盘中承接与个股开盘相对于所属板块持续折价后连续收盘重新向日内高位集中与有方向的价格趋势与活跃度降温同时发生后成交额冲量并守高位与较弱成交层的上涨扩散至个股后价幅与筹码收敛与可流通部分的单位换手提高后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
    "price_columns": ["adj_factor", "amount", "float_share", "pre_close", "stock_name", "total_share", "up_limit"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "多类定价事件",
    "hypothesis": "破位失衡后缩量后盘中承接与个股开盘相对于所属板块持续折价后连续收盘重新向日内高位集中与有方向的价格趋势与活跃度降温同时发生后成交额冲量并守高位与较弱成交层的上涨扩散至个股后价幅与筹码收敛与可流通部分的单位换手提高后价幅与筹码收敛。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
        factor = panel.column("adj_factor")
        adj = cl * factor
        ratio = div(vol, lag(roll(vol, 20), 1))
        ret20 = div(adj, lag(adj, 20)) - 1
        lo = panel.column("low")
        adj_low = lo * factor
        trough20 = lag(roll(adj_low, 20, "min"), 1)
        low_wick = div(np.minimum(op, cl) - lo, prev)
        hi = panel.column("high")
        upper_wick = div(hi - np.maximum(op, cl), prev)
        loc_bias = low_wick - upper_wick
        location = div(cl - lo, hi - lo)
        ret6 = div(adj, lag(adj, 6)) - 1
        code = panel.column("stock_code")
        board_star = prefix_mask(code, "688")
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
        daily_volatility = roll(daily, 20, "std")
        ret48 = div(adj, lag(adj, 48)) - 1
        quality_trend = div(ret48, daily_volatility + 0.012)
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        board_spread = star_ret - cyb_ret
        m5 = date_roll(m_return, 5)
        m_selloff = mean_day((daily < -0.05).astype(float), assessed)
        wide_vs_narrow = mean_day(daily, assessed & (dollar_mean > 65000)) - mean_day(
            daily, assessed & (dollar_mean < 35000)
        )
        board_gap_beta = gap - np.where(
            board_star, at(mean_day(gap, assessed & board_star)), at(mean_day(gap, assessed & ~board_star))
        )
        gap_relative_drift = roll(board_gap_beta, 6)
        price_acceptance = roll(location, 5) - lag(roll(location, 9), 4)
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        ceiling = panel.column("up_limit")
        closed_up = (cl >= ceiling - 0.000001) & (ceiling > prev * 1.065)
        m_limit_up = mean_day(closed_up.astype(float), assessed & np.isfinite(ceiling))
        day_range = div(hi - lo, prev)
        atr20 = roll(day_range, 20)
        ret12 = div(adj, lag(adj, 12)) - 1
        day_trend_efficiency = div(ret12, roll(np.abs(daily), 12) * 12 + 0.014)
        relative_turn = div(turn, lag(roll(turn, 18), 1))
        turn_surprise = np.clip(relative_turn - 1, -0.85, 2.3)
        turn_price_link = div(
            roll(turn_surprise * daily, 13) - roll(turn_surprise, 13) * roll(daily, 13),
            roll(turn_surprise, 13, "std") * roll(daily, 13, "std"),
        )
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        m15 = date_roll(m_return, 15)
        m_up = mean_day((daily > 0).astype(float), assessed)
        advancing_share = mean_day((daily > 0.012).astype(float), assessed)
        hierarchy_move = at(wide_vs_narrow) - at(date_lag(wide_vs_narrow, 2))
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        known_share_ratio = div(lag(float_shares, 1), lag(total_shares, 1))
        float_cash_turn = div(lag(turn, 1), known_share_ratio)
        factor_change = div(factor, lag(factor, 1)) - 1
        recent_price_rebase = roll((np.abs(factor_change) > 0.004).astype(float), 8) > 0
        rolling_float_turn = roll(float_cash_turn, 7)
        m_daily_low = mean_day((daily < -0.025).astype(float), assessed)

        def branch_0():
            origin = last_stock_event(
                (adj < trough20) & (daily < -0.026) & (ratio > 1.12) & (ret20 < -0.055), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (7 * low_wick + 3 * loc_bias + 0.38 * location - 4 * ret6 - 0.22 * ratio) + (
                3 * quality_trend / 10 + 1.5 * ret20 - 4 * ret6
            )
            chosen = (
                (liquid & board_star)
                & ((ratio < 1.11) & (low_wick > 0.008) & (loc_bias > 0.01) & (location > 0.57) & (daily > -0.029))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 8)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_1():
            origin = last_stock_event(
                (gap_relative_drift < -0.0075) & (board_gap_beta < -0.012) & (body > 0.009) & (daily < 0.032), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.8 * price_acceptance - 2.5 * ret6 + low_wick) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((price_acceptance > 0.09) & (lag(price_acceptance, 1) < 0.085) & (location > 0.61) & (ratio < 2.2))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_2():
            origin = last_stock_event(
                (day_trend_efficiency > 0.33)
                & (turn_price_link < 0.31)
                & (ratio < 0.82)
                & (day_range < atr20 * 0.92)
                & (ret6 < 0.073),
                stock_ids,
            )
            age = np.arange(panel.row_count) - origin

            priority = (0.26 * np.minimum(dollar_ratio, 4) + 0.55 * location + 2.4 * body - 2.3 * ret6) + (
                -1.25 * micro_size - 12 * turn
            )
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((dollar_ratio > 1.35) & (location > 0.61) & (body > 0.008) & (daily < 0.135))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 2) & (age <= 14)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_3():
            origin = last_stock_event(
                (hierarchy_move < -0.009)
                & (dollar_mean < 60000)
                & (at(advancing_share) > 0.31)
                & (residual > 0.016)
                & (ret6 < 0.075),
                stock_ids,
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_low = np.where(origin >= 0, (adj_low)[ix], np.nan)
            priority = (-10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio) + (-1.25 * micro_size - 12 * turn)
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 2) & (age <= 14)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_4():
            origin = last_stock_event(
                (float_cash_turn > rolling_float_turn * 1.47)
                & (known_share_ratio < 0.65)
                & (ret6 < 0.064)
                & ~recent_price_rebase,
                stock_ids,
            )
            ix = np.maximum(origin, 0)
            age = np.arange(panel.row_count) - origin
            anchor_low = np.where(origin >= 0, (adj_low)[ix], np.nan)
            priority = (-10 * day_range - 2 * ret6 + 0.6 * location - 0.1 * ratio) + (
                -2.0 * micro_size - 6 * ret6 - 4 * turn
            )
            chosen = (
                (liquid & (value_cap > 115000) & (value_cap < 1250000) & (turn < 0.10) & (cl < 62))
                & ((day_range < atr20 * 0.73) & (ratio < 1.04) & (location > 0.56) & (adj >= anchor_low * 1.017))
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
                    (
                        ((m5 < -0.008) & (m_body > 0.004))
                        | ((np.abs(board_spread) > 0.007) & (m_spread > 0.031) & (m_return < 0.018))
                    )
                    & ((wide_vs_narrow < -0.003) & (m_selloff < 0.29))
                ),
                (
                    ((m_limit_up > date_roll(m_limit_up, 12)) & (m5 < 0.024))
                    & ((liquid_tape < 1.06) & (m_return < 0.017))
                ),
                (((m5 > 0) & (m15 < 0.012) & (m_up > 0.47)) & ((wide_vs_narrow < -0.003) & (m_selloff < 0.29))),
                (
                    ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025))
                    & ((board_spread * date_lag(board_spread, 1) < 0) & (np.abs(m_return) < 0.022))
                ),
                (
                    ((np.abs(board_spread) > 0.004) & (np.abs(m_return) < 0.025))
                    & ((m5 < -0.006) | (date_lag(m_daily_low, 1) > 0.23))
                ),
            )
        )
        pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
        unusual = (liquid_tape > 1.20) & (m_return < 0.014) & (m_body > m_gap)
        horizons = np.array((12, 16, 11, 12, 12))
        roles = np.array((0, 0, 1, 1, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3, mask_4),
            dates,
            plays,
            np.array((9, 7, 7, 9, 9)),
            np.array((13, 8, 5, 7, 13)),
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
