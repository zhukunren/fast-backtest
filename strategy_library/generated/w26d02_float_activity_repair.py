"""流通盘换手承接。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, stock_rolling, stock_shift

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "流通盘换手承接",
    "hypothesis": "结合滞后流通股本，把日内修复按常态换手与当前换手的偏离加权。",
    "universe_assumption": {"source": "runtime"},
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
        "float_share",
        "total_share",
    ],
    "price_columns": ["amount", "pre_close", "float_share", "total_share"],
    "sort_spec": ["-priority"],
    "portfolio_num_j": 4,
    "portfolio_num_i": 2,
}

STRATEGY_DESCRIPTION = {"alternative": "也可直接以成交额比例衡量活跃度，省去对股本定义的依赖。"}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        stocks = panel.stock_id_by_row
        dates = panel.date_id_by_row
        close = panel.column("close")
        prior = panel.column("pre_close")
        amount = panel.column("amount")
        daily = np.log(close / prior)
        fresh_lag = dates - stock_shift(dates, stocks) == 1
        prior_price = np.where(fresh_lag, stock_shift(close, stocks), np.nan)
        float_cap = stock_shift(panel.column("float_share"), stocks) * prior_price
        total_cap = stock_shift(panel.column("total_share"), stocks) * prior_price
        average_amount = stock_shift(stock_rolling(amount, stocks, 20), stocks)
        recent = stock_rolling(daily, stocks, 3, mode="sum")
        trend = stock_rolling(daily, stocks, 12, mode="sum")
        eligible = panel.universe_eligible
        sample = np.isfinite(trend) & (amount > 0)
        if eligible is not None:
            sample &= eligible
        size = np.sqrt(np.where((float_cap > 0) & (total_cap > 0), float_cap * total_cap, np.nan))
        size_rank = pd.Series(np.where(sample, size, np.nan)).groupby(dates).rank(pct=True).to_numpy()
        small_sample = sample & (size_rank < 0.20)
        breadth = pd.Series(np.where(small_sample, trend > 0, np.nan)).groupby(dates).transform("mean").to_numpy()
        advances = pd.Series(np.where(small_sample, daily > 0, np.nan)).groupby(dates).transform("mean").to_numpy()
        small_average = pd.Series(np.where(small_sample, daily, np.nan)).groupby(dates, sort=True).mean()
        small_fast = small_average.rolling(5).sum()
        small_slow = small_average.rolling(20).sum()
        regime_return = small_average.rolling(40).sum()
        intraday = np.log(close / panel.column("open"))
        open_gap = daily - intraday
        usual_gap = stock_shift(stock_rolling(np.clip(open_gap, -0.06, 0.06), stocks, 20), stocks)
        usual_intraday = stock_shift(stock_rolling(np.clip(intraday, -0.09, 0.09), stocks, 20), stocks)
        daily_range = np.log(panel.column("high") / panel.column("low"))
        active_float = stock_shift(panel.column("float_share"), stocks) * 10_000
        prior_float_shares = np.where(fresh_lag, active_float, np.nan)
        turnover_rate = panel.column("volume") / np.where(prior_float_shares > 0, prior_float_shares, np.nan)
        historical_rate = stock_shift(stock_rolling(turnover_rate, stocks, 21), stocks)
        participation = np.clip(turnover_rate / np.where(historical_rate > 0, historical_rate, np.nan), 0.4, 2.5)
        component = stock_shift(stock_rolling(participation * np.clip(intraday, -0.06, 0.06), stocks, 12), stocks)
        normal_range = stock_shift(stock_rolling(daily_range, stocks, 16), stocks)
        recent_money = panel.column("amount") / np.where(average_amount > 0, average_amount, np.nan)
        previous_open_mark = daily + stock_shift(intraday, stocks)
        return FeatureBatch(
            columns={
                "normal_range": normal_range,
                "relative_money": recent_money,
                "open_gap": open_gap,
                "usual_gap": usual_gap,
                "usual_intraday": usual_intraday,
                "thirty_day": stock_rolling(daily, stocks, 30, mode="sum"),
                "small_fast": small_fast.reindex(dates).to_numpy(),
                "small_slow": small_slow.reindex(dates).to_numpy(),
                "regime_return": regime_return.reindex(dates).to_numpy(),
                "candidate_component": component,
                "previous_open_mark": previous_open_mark,
                "second_open_mark": daily + stock_shift(previous_open_mark, stocks),
                "size_rank": size_rank,
                "breadth": breadth,
                "advances": advances,
                "recent": recent,
                "daily": daily,
                "average_amount": average_amount,
                "ticket_price": close.copy(),
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        size = panel.column("size_rank")
        breadth = panel.column("breadth")
        advances = panel.column("advances")
        recent = panel.column("recent")
        daily = panel.column("daily")
        ticket = panel.column("ticket_price")
        small_fast = panel.column("small_fast")
        small_slow = panel.column("small_slow")
        normal_range = panel.column("normal_range")
        relative_money = panel.column("relative_money")
        gap = panel.column("open_gap")
        buy = (
            (size < 0.28)
            & (ticket >= 3.2)
            & (normal_range > 0.035)
            & (relative_money > 0.82)
            & (gap > -0.05)
            & (panel.column("usual_gap") < 0.006)
            & (panel.column("average_amount") >= 12_000)
            & (((small_slow > -0.023) & (small_fast > -0.025)) | (advances > 0.69))
            & ((panel.column("regime_return") > -0.055) | ((small_fast > 0.025) & (advances > 0.80)))
            & (recent > -0.092)
            & (recent < 0.09)
            & (daily < 0.075)
        )
        sell = (
            ((panel.column("previous_open_mark") > 0.022 + 0.18 * normal_range) & (daily > 0.0))
            | ((panel.column("second_open_mark") > 0.03 + 0.24 * normal_range) & (daily > 0.003))
            | ((small_fast < -0.047) & (breadth < 0.31) & (advances < 0.32))
            | (size > 0.42)
        )
        priority = (
            -0.75 * np.log(ticket)
            - 1.5 * size
            + 7.0 * np.clip(normal_range, 0.03, 0.09)
            + 20 * np.clip(panel.column("usual_intraday") - panel.column("usual_gap"), -0.014, 0.024)
            + 0.16 * np.log(np.clip(relative_money, 0.7, 2.4))
            + 1.0 * np.clip(panel.column("thirty_day"), -0.20, 0.45)
            + 0.351 * panel.column("candidate_component")
            - 0.60 * recent
            - 0.60 * gap
        )
        buy &= np.isfinite(priority)
        return SignalBatch(buy_raw=buy, sell_raw=sell, columns={"priority": priority})
