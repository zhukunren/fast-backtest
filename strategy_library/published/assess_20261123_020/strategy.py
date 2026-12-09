"""在共同股票池内测量两类定价事件的先后与优先级。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift
from strategies.api import safe_divide as div

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct89_stages_1acf100f97",
    "hypothesis": "个股开盘相对于所属板块持续折价后换手占比由卖转买与有方向的价格趋势与活跃度降温同时发生后成交额冲量并守高位与个股先于板块触发成交冲量后滞后资金与收盘方向一致与较弱成交层的上涨扩散至个股后个股收盘摆脱大盘拖累与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
    "hypothesis": "个股开盘相对于所属板块持续折价后换手占比由卖转买与有方向的价格趋势与活跃度降温同时发生后成交额冲量并守高位与个股先于板块触发成交冲量后滞后资金与收盘方向一致与较弱成交层的上涨扩散至个股后个股收盘摆脱大盘拖累与除权价格重置后成交均价回归上方。根据卖压、需求和异常定价的不同状态，选择对应的入场事件及退出条件。",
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
        hi = panel.column("high")
        lo = panel.column("low")
        location = div(cl - lo, hi - lo)
        float_shares = panel.column("float_share")
        turn = div(vol, float_shares * 10000)
        turn_negative = roll(np.where(daily < -0.002, turn, 0.0), 12)
        turn_positive = roll(np.where(daily > 0.002, turn, 0.0), 12)
        turn_balance = div(turn_positive - turn_negative, turn_positive + turn_negative + 0.002)
        low_wick = div(np.minimum(op, cl) - lo, prev)
        factor = panel.column("adj_factor")
        adj = cl * factor
        ret6 = div(adj, lag(adj, 6)) - 1
        daily_volatility = roll(daily, 20, "std")
        value = panel.column("amount")
        dollar_mean = roll(value, 20)
        stock_name = panel.column("stock_name")
        regular = normal_names(stock_name)
        liquid = regular & assessed & (cl > 2.5) & (op > 0) & (value > 4500) & (dollar_mean > 13500)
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
        dollar_ratio = div(value, lag(roll(value, 20), 1))
        total_shares = panel.column("total_share")
        value_cap = cl * total_shares
        micro_size = np.log1p(np.maximum(value_cap, 0))
        cyb_ret = mean_day(daily, assessed & ~board_star)
        star_ret = mean_day(daily, assessed & board_star)
        board_spread = star_ret - cyb_ret
        m15 = date_roll(m_return, 15)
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
        relative_lead = lag(
            div(
                roll(lag(daily, 1) * at(m_return), 20) - roll(lag(daily, 1), 20) * roll(at(m_return), 20),
                roll(at(m_return) ** 2, 20) - roll(at(m_return), 20) ** 2,
            ),
            1,
        )
        slow_market_move = lag(at(m_return), 1)
        cash_flow = panel.column("net_mf_amount")
        known_flow_ratio = lag(div(cash_flow * 10, value), 1)
        flow_average = roll(known_flow_ratio, 7)
        advancing_share = mean_day((daily > 0.012).astype(float), assessed)
        wide_vs_narrow = mean_day(daily, assessed & (dollar_mean > 65000)) - mean_day(
            daily, assessed & (dollar_mean < 35000)
        )
        hierarchy_move = at(wide_vs_narrow) - at(date_lag(wide_vs_narrow, 2))
        my_market = np.where(board_star, at(star_ret), at(cyb_ret))
        residual = daily - my_market
        anchor_relative_move = roll(beta_residual, 4) - lag(roll(beta_residual, 5), 4)
        daily_market_down = np.minimum(at(m_return), 0.0)
        down_capture = lag(div(roll(daily * daily_market_down, 24), roll(daily_market_down**2, 24)), 1)
        down_sensitivity = down_capture - np.clip(market_beta, -0.4, 2.1)
        factor_change = div(factor, lag(factor, 1)) - 1
        price_weighted = div(value * 1000, vol) * factor
        dist_vwap = div(adj, price_weighted) - 1

        def branch_0():
            origin = last_stock_event(
                (gap_relative_drift < -0.0075) & (board_gap_beta < -0.012) & (body > 0.009) & (daily < 0.032), stock_ids
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.8 * turn_balance - 3 * ret6 + 2 * low_wick) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((turn_balance > 0.01) & (lag(turn_balance, 1) < 0.015) & (daily > -0.026) & (location > 0.51))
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

        def branch_2():
            origin = last_stock_event(
                (relative_lead > 0.24) & (slow_market_move < 0.005) & (beta_residual > 0.022) & (dollar_ratio > 1.25),
                stock_ids,
            )
            age = np.arange(panel.row_count) - origin

            priority = (1.25 * known_flow_ratio + 2 * flow_average + 3 * body - 2 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((flow_average > 0) & (known_flow_ratio > 0.025) & (daily > 0.005) & (location > 0.51))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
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
            age = np.arange(panel.row_count) - origin

            priority = (3.2 * anchor_relative_move - 1.1 * down_sensitivity - 2.8 * ret6) + (
                -0.95 * np.log1p(dollar_mean) - 4 * ret6 + low_wick
            )
            chosen = (
                (liquid & (roll(turn, 14) < 0.047) & (daily_volatility < 0.069))
                & ((anchor_relative_move > 0.014) & (down_sensitivity < 0.2) & (location > 0.58) & (daily > -0.024))
                & np.isfinite(priority)
                & (origin >= 0)
            )
            chosen &= (age >= 1) & (age <= 10)
            if panel.universe_eligible is not None:
                chosen &= np.asarray(panel.universe_eligible, dtype=bool)
            return chosen, priority

        def branch_4():
            origin = last_stock_event((factor_change > 0.004) & (factor_change < 0.40) & (day_range > 0.019), stock_ids)
            age = np.arange(panel.row_count) - origin

            priority = (7 * dist_vwap + 3 * low_wick - 4 * ret6 + 0.35 * location) + (-1.25 * micro_size - 12 * turn)
            chosen = (
                (liquid & (ret6 < 0.047) & (ret12 > -0.28) & (daily < 0.11))
                & ((dist_vwap > 0.006) & (lag(dist_vwap, 1) < 0.002) & (location > 0.55) & (body > -0.006))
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
                (np.isfinite(m_return)),
                (
                    ((m5 > 0) & (m15 < 0.012) & (m_up > 0.47))
                    & ((board_spread * date_lag(board_spread, 1) < 0) & (np.abs(m_return) < 0.022))
                ),
                (
                    ((m5 > 0) & (m15 < 0.012) & (m_up > 0.47))
                    & ((board_spread * date_lag(board_spread, 1) < 0) & (np.abs(m_return) < 0.022))
                ),
                (
                    ((m_body > m_gap) & (m_body > 0) & (m5 < 0.025))
                    & ((m_spread > date_roll(m_spread, 9)) & (m_return > 0) & (m5 < 0.021))
                ),
                (
                    ((m_body > 0.004) & (m5 < 0.005) & (m_up > 0.38))
                    & ((np.abs(m_gap) > date_roll(np.abs(m_gap), 14)) & (m_return < 0.018))
                ),
            )
        )
        pressure = ~((m_spread < date_roll(m_spread, 16)) & (m_return > -0.013))
        unusual = (np.abs(m_gap) > 0.0065) & (np.abs(m_body) < 0.027)
        horizons = np.array((12, 11, 12, 11, 12))
        roles = np.array((0, 1, 1, 1, 2))
        condition = pick_many(
            (mask_0, mask_1, mask_2, mask_3, mask_4),
            dates,
            plays,
            np.array((9, 7, 9, 9, 7)),
            np.array((5, 5, 5, 5, 13)),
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
