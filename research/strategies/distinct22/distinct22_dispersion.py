"""横截面分化与残差回归。"""

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, safe_divide, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "distinct22_dispersion",
    "hypothesis": "观察当日股票收益分散程度及其收缩，用相对市场的累计残差筛选错价与修复机会。",
    "universe_assumption": {"source": "runtime", "prefixes": ["300", "301", "688"]},
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "pre_close",
        "stock_name",
    ],
    "price_columns": ["amount", "pre_close", "stock_name"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "sort_spec": ["-priority"],
}
STRATEGY_DESCRIPTION = {
    "title": "横截面分化与残差回归",
    "hypothesis": "观察当日股票收益分散程度及其收缩，用相对市场的累计残差筛选错价与修复机会。",
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}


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


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        # Panel rows are in stock_code/trade_date order. Date IDs are chronological.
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
        m_disp = np.sqrt(np.maximum(_date_average(dates, sample, r * r) - m_return * m_return, 0))
        high = panel.column("high")
        low = panel.column("low")
        loc = safe_divide(close - low, high - low)
        residual = r - m_return[dates]
        resid_sigma = stock_rolling(residual, ids, 20, mode="std")
        resid5 = stock_rolling(residual, ids, 5)
        resid_z = safe_divide(resid5, resid_sigma + 0.008)
        amount = panel.column("amount")
        amt20 = stock_rolling(amount, ids, 20)
        normal_name = (
            pd.Series(panel.column("stock_name"), dtype="string")
            .str.match(r"^(?!.*(?:ST|退))\S+", case=False, na=False)
            .to_numpy(dtype=bool)
        )
        liquid = normal_name & (amount > 6000) & (amt20 > 14000) & (close > 3) & (volume > 0)
        market_trigger = (m_disp > 0.026) & (m_return > 0.01)
        stock_setup = (residual > 0.012) & (r < 0.16) & (loc > 0.6)
        priority = safe_divide(residual, resid_sigma + 0.012) - 0.25 * resid_z
        qualified = sample & liquid & stock_setup & np.isfinite(priority)
        counts = np.bincount(dates[qualified], minlength=len(market_trigger))
        entry_days = _space_events(market_trigger & (counts >= 4), 19)
        entry = qualified & entry_days[dates]
        rows = np.arange(panel.row_count)
        origin = np.maximum.accumulate(np.where(entry, rows, -1))
        same_stock = (origin >= 0) & (ids[np.maximum(origin, 0)] == ids)
        exit_signal = same_stock & (rows - origin >= 12)
        return FeatureBatch(columns={"entry_event": entry, "exit_event": exit_signal, "rank_value": priority})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = panel.column("entry_event")
        sell = panel.column("exit_event").copy()
        # Following-open references are observed on or before the current close.
        ids = panel.stock_id_by_row
        rows = np.arange(panel.row_count)
        open_reference = stock_shift(entry, ids, 1) > 0
        anchor = np.maximum.accumulate(np.where(open_reference, rows, -1))
        index = np.maximum(anchor, 0)
        has_reference = (anchor >= 0) & (ids[index] == ids) & (rows > anchor)
        relative = safe_divide(panel.column("close"), panel.column("open")[index]) - 1
        sell |= has_reference & ((relative >= 0.07) | (relative <= -0.12))
        return SignalBatch(
            buy_raw=entry.copy(), sell_raw=sell & ~entry, columns={"priority": panel.column("rank_value").copy()}
        )
