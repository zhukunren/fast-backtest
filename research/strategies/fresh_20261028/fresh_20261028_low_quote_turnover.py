"""Owner-local short-horizon oscillator reversion rule; legacy filename retained."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import build_board_time_ok as _build_board_time_ok

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "fresh_20261028_low_quote_turnover",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 5,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "family": "short_horizon_oscillator_reversion",
    "hypothesis": "A severe short-horizon loss imbalance within a still-rising intermediate context may temporarily exhaust immediate selling. The rule buys the following open and requires both an oscillator/short-mean recovery and at least a three-percent advance from the known setup close for its recovery exit. Setup-price gain is a technical reference, not actual position profit or a guaranteed fill return.",
    "information_roles": "A module-local two-observation exponentially smoothed gain/loss oscillator identifies recent loss imbalance. Three-session decline and distance below the five-session mean require a meaningful pullback. Rising sixty-session mean and positive sixty-session return retain intermediate context; eligible same-date participation and median return guard common stress. Three complete strictly previous market-session reported net-flow observations divided by their matching amount rank candidates. The lagged report statistic is a separate historical demand descriptor, not investor identity or observed current flows. All formulas, eligibility, windows, aggregates and event spacing belong here. Recovery, ten-percent setup-price failure and nine-observation expiry define exits without actual fill/holding simulation. Higher prior volatility remains the tested ranking alternative.",
    "report_clock": "net_mf_amount is Tushare moneyflow in CNY ten thousand; multiply by ten to match amount in CNY thousand. The report's documented update is 19:00, after signal-close execution. Every use here lags one full market session and matches that report's amount. Require three finite fresh consecutive report pairs; missing or stale values are not forward filled or replaced by zero. The lag is conservative and is not a sealed historical-publication guarantee.",
    "implementation": "Deterministic rules; no trained model, other strategy import, cross-strategy derived results, future labels or portfolio-state simulation. Framework alone owns prices, next-open fills, T+1, costs and NAV.",
    "iteration": "Requiring a positive open-to-close body produced 10.86% return, 20.28% drawdown, 58.11% wins and only 148 segments. It did not improve win rate and misses the strict trade-count target. Restore the prior entry set and its lagged-report priority as the reference (-3.74% return, 58.70% wins, 414 segments). Change only the recovery branch to require price at least three percent above setup close as well as the existing oscillator/mean recovery. The purpose is to avoid treating an oscillator reset at a lower price as completed price repair; failure, nine-observation expiry and market-risk exits remain fixed. It can prolong unrecovered losses or reduce subsequent opportunities, and the benefit is unproven. The fixed measurement contract remains unchanged.",
    "measurement": "20240101-20261028; unique global data/panel_cache/stock_daily.parquet; user-fixed 300,301,688 universe/exclusions; legacy next-open/signal-close/T+1 with enabled costs; 1x5 slots, product >4.",
    "required_targets": "Strict return >4.0, drawdown <0.30, actual-segment win rate >0.60, actual-segment trade count >150 and slot product >4.",
}
STRATEGY_LIMITS = {}


def _spaced_setups(raw: pd.Series, stock: pd.Series) -> pd.Series:
    flags = np.zeros(len(raw), dtype=bool)
    codes = stock.to_numpy()
    previous_code = None
    previous_event = -10
    for row in np.flatnonzero(raw.to_numpy(dtype=bool)):
        if codes[row] != previous_code or row - previous_event >= 10:
            flags[row] = True
            previous_code = codes[row]
            previous_event = row
    return pd.Series(flags, index=raw.index)


def _compute_panel_features(df: pd.DataFrame, universe_eligible=None) -> pd.DataFrame:
    if universe_eligible is not None:
        mask = np.asarray(universe_eligible, dtype=bool)
        if mask.ndim != 1 or len(mask) != len(df):
            raise ValueError("Eligibility must be a one-dimensional aligned mask")
    eligible = pd.Series(
        True if universe_eligible is None else np.asarray(universe_eligible, dtype=bool), index=df.index
    )
    out = df.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    g = out.groupby("stock_code", sort=False)
    stock = out["stock_code"]
    c = out["close"]
    out["ret1"] = g["close"].pct_change(1, fill_method=None)
    out["ret3"] = g["close"].pct_change(3, fill_method=None)
    out["ma5"] = g["close"].transform(lambda values: values.rolling(5).mean())
    out["ma20"] = g["close"].transform(lambda values: values.rolling(20).mean())
    out["ma60"] = g["close"].transform(lambda values: values.rolling(60).mean())
    out["ma60_previous10"] = out["ma60"].groupby(stock, sort=False).shift(10)
    out["prior_sigma20"] = (
        out["ret1"].groupby(stock, sort=False).transform(lambda values: values.shift(1).rolling(20).std(ddof=0))
    )
    out["return60"] = c / g["close"].shift(60) - 1.0
    delta = g["close"].diff()
    avg_gain = (
        delta.clip(lower=0)
        .groupby(stock, sort=False)
        .transform(lambda values: values.ewm(alpha=0.5, adjust=False, min_periods=2).mean())
    )
    avg_loss = (
        (-delta.clip(upper=0))
        .groupby(stock, sort=False)
        .transform(lambda values: values.ewm(alpha=0.5, adjust=False, min_periods=2).mean())
    )
    out["rsi2"] = (
        (100.0 - 100.0 / (1.0 + avg_gain / avg_loss.replace(0, np.nan)))
        .where(avg_loss.ne(0), 100.0)
        .where(avg_gain.ne(0) | avg_loss.ne(0), 50.0)
    )
    market_dates = pd.Index(out["trade_date"].unique()).sort_values()
    session_numbers = pd.Series(np.arange(len(market_dates), dtype=np.int64), index=market_dates)
    session = out["trade_date"].map(session_numbers)
    prior_session = session.groupby(stock, sort=False).shift(1)
    prior_flow = g["net_mf_amount"].shift(1) * 10.0
    prior_amount = g["amount"].shift(1)
    fresh_pair = (
        session.sub(prior_session).eq(1) & np.isfinite(prior_flow) & np.isfinite(prior_amount) & prior_amount.gt(0)
    )
    flow_sum = (
        prior_flow.where(fresh_pair)
        .groupby(stock, sort=False)
        .transform(lambda values: values.rolling(3, min_periods=3).sum())
    )
    amount_sum = (
        prior_amount.where(fresh_pair)
        .groupby(stock, sort=False)
        .transform(lambda values: values.rolling(3, min_periods=3).sum())
    )
    out["prior_flow_ratio3"] = flow_sum / amount_sum.where(amount_sum.gt(0))
    valid = eligible.reindex(out.index) & out["ma60"].notna() & out["ret1"].notna()
    count = valid.astype(int).groupby(out["trade_date"], sort=True).sum()
    breadth = (
        c.gt(out["ma20"]).astype(float).where(valid).groupby(out["trade_date"], sort=True).mean().where(count.ge(500))
    )
    out["participation20"] = out["trade_date"].map(breadth)
    market_return1 = out["ret1"].where(valid).groupby(out["trade_date"], sort=True).median().where(count.ge(500))
    out["market_return1"] = out["trade_date"].map(market_return1)
    raw = (
        eligible.reindex(out.index)
        & out["rsi2"].le(12.0)
        & out["ret1"].le(-0.010)
        & out["ret3"].le(-0.030)
        & c.le(out["ma5"] * 0.980)
        & out["return60"].between(0.10, 1.50)
        & c.ge(out["ma60"])
        & out["ma60"].ge(out["ma60_previous10"])
        & out["prior_sigma20"].gt(0)
        & np.isfinite(out["prior_flow_ratio3"])
        & out["participation20"].gt(0.40)
        & out["market_return1"].ge(-0.040)
        & out["amount"].gt(100000)
    ).fillna(False)
    setup = _spaced_setups(raw, stock)
    setup_number = setup.astype("int64").groupby(stock, sort=False).cumsum()
    out["style_setup"] = setup
    out["setup_number"] = setup_number
    out["setup_age"] = out.groupby([stock, setup_number], sort=False).cumcount()
    out["setup_close"] = c.where(setup).groupby(stock, sort=False).ffill()
    return out.reindex(df.index)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    c = out["close"]
    recovery = (out["rsi2"].ge(70.0) | c.ge(out["ma5"] * 1.015)) & c.ge(out["setup_close"] * 1.03)
    sell = (
        recovery
        | c.le(out["setup_close"] * 0.90)
        | (out["setup_number"].gt(0) & out["setup_age"].ge(9))
        | out["participation20"].lt(0.20)
    ).fillna(False)
    buy = out["style_setup"] & ~sell
    score = out["prior_flow_ratio3"]
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e12)
    return buy, sell, out


def build_index_timing_signal(index_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=index_df.index, dtype=bool)


def build_board_timing_signal(board_df: pd.DataFrame) -> pd.Series:
    return pd.Series(True, index=board_df.index, dtype=bool)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META, build_index_timing_signal=build_index_timing_signal, stock_code=stock_code
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META, build_board_timing_signal=build_board_timing_signal, board_code=board_code
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        eligible = panel.universe_eligible

        def build(frame):
            return _compute_panel_features(frame, eligible)

        return compute_feature_batch(panel, build, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)
