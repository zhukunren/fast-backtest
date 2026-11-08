"""Independent daily trend persistence from price-path efficiency.

All formulas are owned by this module.  The framework owns execution and accounts.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "fresh_20261029_trend_efficiency",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 5,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {
        "signal_family": "ordered_trend_path_efficiency_persistence_20261029",
        "research_basis": "raw_market_data",
    },
}

STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "hypothesis": (
        "A liquid stock in a stable rising price channel with repeated positive open-to-close "
        "price paths can continue while its position inside that channel improves. These daily "
        "bars do not identify buyers or establish actual fund flows. Entry does not require a compression "
        "breakout or a sharp-drop repair."
    ),
    "features": (
        "Causal OHLCV/amount statistics: 30-session historical log-price slope, explained path "
        "variation and residual channel position, plus displacement, volatility and moving averages. "
        "The closed-form line describes past prices against elapsed sessions only, with no "
        "future-return labels, learned scoring or prediction. Twenty-session intraday log "
        "displacement, signed intraday path efficiency and noise, and ten-session positive "
        "intraday frequency describe the trend's open-to-close versus opening-gap composition. "
        "They do not prove buying identities or net flows. These are daily bar descriptions, not "
        "intraday execution. "
        "and recent price peaks. Same-date trend breadth uses the resolved fixed-universe panel, "
        "further narrowed by universe_eligible when provided, and requires "
        "60-session history, positive volume/amount and finite means; minimum sample 200, equal "
        "stock denominator. amount is CNY thousand, so 50000 means CNY 50 million."
    ),
    "selection": (
        "Require a positive historical channel with R-squared at least 0.50 and a positive "
        "session whose channel residual is improving while below the upper exit region, with "
        "a substantial candle body and a close near the session high. Prioritize "
        "historical channel trend speed relative to residual width, multiplied by channel stability. "
        "Compounded intraday displacement must exceed 6 percent, "
        "efficiency must be at least 0.25 and at least six of ten sessions must close above open. "
        "Broad participation requires breadth20 at least 50 percent, breadth60 at least 35 percent "
        "and no more than two percentage points of breadth deterioration over three sessions."
    ),
    "alternative": (
        "Close-to-close channel stability alone remains an applicable alternative. The intraday "
        "path draft additionally tests repeated positive open-to-close movement as a descriptive "
        "continuation condition. Separate feature or market-timing contribution has not been measured."
    ),
    "exit": (
        "Exit when price reaches at least one residual standard deviation above its historical "
        "channel with a three-session gain above 3 percent, or when the channel loses its "
        "entry-required 8 percent historical 30-session speed, price breaks down "
        "or it suffers a severe loss."
    ),
    "iteration": (
        "Latest valid run: return 0.1878, drawdown 0.3094, win rate 0.4570, 151 segments; "
        "mean/median holding 9.75/10 sessions, cost drag 5.52--6.89 percent and trimmed mean "
        "trade return -0.0197. Removing the short intraday exit improved the package relative "
        "to its prior run but did not establish a target advantage. The seventeenth draft changes "
        "only candidate priority, from extreme open-to-close path strength to historical channel "
        "speed relative to its residual width and stability. The intraday descriptive conditions "
        "remain entry requirements, with every entry/market/exit condition unchanged. This tests "
        "whether those price-body statistics are better used as eligibility rather than a rank. "
        "Tradeoffs are choosing established channel leaders over stronger intraday paths and "
        "a changed actual trade set. No separate predictive or order-flow interpretation is claimed. "
        "TC and one earlier delayed-entry mechanism remain unknown."
    ),
    "wiring_fix": (
        "Second run had zero signals and uncollected return/drawdown, not zero risk. The optional "
        "universe_eligible=None was incorrectly cast to scalar False and broadcast to every row. "
        "The third draft treats None as all rows of the framework-resolved fixed universe, as "
        "the public sample contract does; an explicit supplied mask is still applied exactly. "
        "No economic rule or threshold changes accompany this fix."
    ),
    "measurement": (
        "20240101--20261028; canonical stock_daily.parquet; existing 300/301/688 ex-ST/BJ universe; "
        "legacy engine, next_open entry, signal_close exit, original T+1 and all costs; slots 1x5."
    ),
}
STRATEGY_LIMITS: dict[str, int] = {}


def _rolling(work: pd.DataFrame, column: str, window: int, operation: str) -> pd.Series:
    """Rolling operation on a frame already sorted by stock and trade date."""
    grouped = work.groupby("stock_code", sort=False)[column]
    rolled = grouped.rolling(window, min_periods=window)
    result = getattr(rolled, operation)()
    return result.reset_index(level=0, drop=True).reindex(work.index)


def _compute_panel_features(df: pd.DataFrame, universe_eligible: np.ndarray | None) -> pd.DataFrame:
    columns = ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"]
    work = df.loc[:, columns].sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped_close = work.groupby("stock_code", sort=False)["close"]
    prior_close = grouped_close.shift(1)
    work["te_return_1"] = work["close"] / prior_close - 1.0
    work["te_log_step"] = np.log(work["close"] / prior_close)
    work["te_abs_step"] = work["te_log_step"].abs()
    work["te_advance"] = (work["te_return_1"] > 0.0).astype(float).where(prior_close.notna())
    for window in (3, 5, 12, 20, 60):
        work[f"te_momentum_{window}"] = work["close"] / grouped_close.shift(window) - 1.0
    for window in (5, 8, 20, 60):
        work[f"te_mean_{window}"] = _rolling(work, "close", window, "mean")
    work["te_high_15"] = _rolling(work, "high", 15, "max")
    work["te_high_20"] = _rolling(work, "high", 20, "max")
    work["te_volatility_20"] = _rolling(work, "te_return_1", 20, "std")
    work["te_path_20"] = _rolling(work, "te_abs_step", 20, "sum")
    work["te_efficiency_20"] = np.log1p(work["te_momentum_20"]) / work["te_path_20"].where(work["te_path_20"] > 0.0)
    work["te_advance_15"] = _rolling(work, "te_advance", 15, "mean")
    work["te_efficiency_before_pause"] = work.groupby("stock_code", sort=False)["te_efficiency_20"].shift(3)
    work["te_volume_3"] = _rolling(work, "volume", 3, "mean")
    work["te_volume_20"] = _rolling(work, "volume", 20, "mean")
    work["te_pause_volume_ratio"] = work["te_volume_3"] / work["te_volume_20"].where(work["te_volume_20"] > 0.0)
    work["te_intraday_log_step"] = np.log(work["close"] / work["open"])
    work["te_abs_intraday_log_step"] = work["te_intraday_log_step"].abs()
    work["te_intraday_positive"] = work["te_intraday_log_step"].gt(0.0).astype(float)
    intraday_sum_20 = _rolling(work, "te_intraday_log_step", 20, "sum")
    intraday_path_20 = _rolling(work, "te_abs_intraday_log_step", 20, "sum")
    work["te_intraday_momentum_20"] = np.expm1(intraday_sum_20)
    work["te_intraday_momentum_5"] = np.expm1(_rolling(work, "te_intraday_log_step", 5, "sum"))
    work["te_intraday_efficiency_20"] = intraday_sum_20 / intraday_path_20.where(intraday_path_20 > 0.0)
    work["te_intraday_volatility_20"] = _rolling(work, "te_intraday_log_step", 20, "std")
    work["te_intraday_positive_10"] = _rolling(work, "te_intraday_positive", 10, "mean")
    work["te_worst_10"] = _rolling(work, "te_return_1", 10, "min")
    work["te_amount_20"] = _rolling(work, "amount", 20, "mean")
    candle_range = (work["high"] - work["low"]).where(work["high"] > work["low"])
    work["te_close_location"] = (work["close"] - work["low"]) / candle_range
    work["te_body_efficiency"] = (work["close"] - work["open"]) / candle_range
    work["te_log_close"] = np.log(work["close"])
    work["te_session"] = work.groupby("stock_code", sort=False).cumcount().astype(float)
    work["te_session_log_close"] = work["te_session"] * work["te_log_close"]
    work["te_log_close_squared"] = work["te_log_close"] ** 2
    sum_log = _rolling(work, "te_log_close", 30, "sum")
    sum_session_log = _rolling(work, "te_session_log_close", 30, "sum")
    sum_log_squared = _rolling(work, "te_log_close_squared", 30, "sum")
    # For x = 0..29, sum((x - mean(x))**2) = 30 * (30**2 - 1) / 12.
    centered_session_ss = 2247.5
    centered_log_ss = (sum_log_squared - sum_log**2 / 30.0).clip(lower=0.0)
    slope = (sum_session_log - (work["te_session"] - 14.5) * sum_log) / centered_session_ss
    explained_ss = slope**2 * centered_session_ss
    residual_ss = (centered_log_ss - explained_ss).clip(lower=0.0)
    # The variance floor is numerical stabilization, not an economic parameter.
    residual_scale = np.sqrt((residual_ss / 28.0).clip(lower=1e-10))
    endpoint = sum_log / 30.0 + slope * 14.5
    work["te_channel_gain_30"] = np.expm1(slope * 30.0)
    work["te_channel_r2_30"] = explained_ss / centered_log_ss.where(centered_log_ss > 1e-10)
    work["te_channel_z_30"] = (work["te_log_close"] - endpoint) / residual_scale
    work["te_channel_width_30"] = residual_scale
    work["te_channel_z_prior"] = work.groupby("stock_code", sort=False)["te_channel_z_30"].shift(1)
    eligible_values = (
        np.ones(len(df), dtype=bool) if universe_eligible is None else np.asarray(universe_eligible, dtype=bool)
    )
    if eligible_values.ndim != 1 or len(eligible_values) != len(df):
        raise ValueError("universe eligibility must be a one-dimensional panel-aligned mask")
    eligible = pd.Series(eligible_values, index=df.index).reindex(work.index)
    mature = (
        eligible
        & work["te_momentum_60"].notna()
        & work["te_mean_20"].notna()
        & work["te_mean_60"].notna()
        & work["volume"].gt(0.0)
        & work["amount"].gt(0.0)
    )
    sample = pd.DataFrame(
        {
            "trade_date": work["trade_date"],
            "te_sample": mature.astype(float),
            "te_above_20": (mature & work["close"].gt(work["te_mean_20"])).astype(float),
            "te_above_60": (mature & work["close"].gt(work["te_mean_60"])).astype(float),
        },
        index=work.index,
    )
    daily = sample.groupby("trade_date", sort=True).sum()
    enough = daily["te_sample"].ge(200)
    daily["te_breadth_20"] = (daily["te_above_20"] / daily["te_sample"]).where(enough)
    daily["te_breadth_60"] = (daily["te_above_60"] / daily["te_sample"]).where(enough)
    # daily is explicitly ordered by trade_date before this market-history shift.
    daily = daily.sort_index(kind="mergesort")
    daily["te_breadth_change_3"] = daily["te_breadth_20"] - daily["te_breadth_20"].shift(3)
    for name in ("te_breadth_20", "te_breadth_60", "te_breadth_change_3"):
        work[name] = work["trade_date"].map(daily[name])
    feature_names = [
        "te_return_1",
        "te_momentum_3",
        "te_momentum_5",
        "te_momentum_12",
        "te_momentum_20",
        "te_momentum_60",
        "te_mean_5",
        "te_mean_8",
        "te_mean_20",
        "te_mean_60",
        "te_high_15",
        "te_high_20",
        "te_volatility_20",
        "te_efficiency_20",
        "te_advance_15",
        "te_worst_10",
        "te_amount_20",
        "te_close_location",
        "te_breadth_20",
        "te_breadth_60",
        "te_efficiency_before_pause",
        "te_pause_volume_ratio",
        "te_channel_gain_30",
        "te_channel_r2_30",
        "te_channel_z_30",
        "te_channel_width_30",
        "te_channel_z_prior",
        "te_body_efficiency",
        "te_breadth_change_3",
        "te_intraday_momentum_20",
        "te_intraday_momentum_5",
        "te_intraday_efficiency_20",
        "te_intraday_volatility_20",
        "te_intraday_positive_10",
    ]
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    aligned = work.loc[:, feature_names].reindex(df.index)
    out[feature_names] = aligned.replace([np.inf, -np.inf], np.nan)
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy()
    score = np.log1p(out["te_channel_gain_30"]) / out["te_channel_width_30"] * out["te_channel_r2_30"]
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(0.0).astype(float)
    market_context = (
        out["te_breadth_20"].ge(0.50) & out["te_breadth_60"].ge(0.35) & out["te_breadth_change_3"].ge(-0.02)
    )
    buy_cond = (
        out["te_momentum_60"].between(0.03, 1.50)
        & out["te_channel_gain_30"].between(0.08, 0.80)
        & out["te_channel_r2_30"].ge(0.50)
        & out["te_channel_z_30"].between(-2.0, 0.9)
        & out["te_channel_z_30"].gt(out["te_channel_z_prior"])
        & out["te_channel_width_30"].between(0.01, 0.08)
        & out["te_momentum_3"].between(-0.04, 0.08)
        & out["te_mean_20"].gt(out["te_mean_60"])
        & out["close"].ge(out["te_mean_60"] * 0.97)
        & out["te_return_1"].between(0.002, 0.08)
        & out["close"].gt(out["open"])
        & out["te_close_location"].ge(0.65)
        & out["te_body_efficiency"].ge(0.35)
        & out["te_volatility_20"].between(0.01, 0.06)
        & out["te_intraday_momentum_20"].ge(0.06)
        & out["te_intraday_efficiency_20"].ge(0.25)
        & out["te_intraday_positive_10"].ge(0.60)
        & market_context
        & out["te_amount_20"].ge(50000.0)
        & out["amount"].ge(30000.0)
        & out["volume"].gt(0.0)
    ).fillna(False)
    sell_cond = (
        (out["te_channel_z_30"].ge(1.0) & out["te_momentum_3"].gt(0.03))
        | (out["te_channel_z_30"].lt(-2.8) & out["te_momentum_5"].lt(-0.06))
        | out["te_channel_gain_30"].lt(0.08)
        | out["close"].lt(out["te_mean_60"] * 0.95)
        | out["te_return_1"].lt(-0.10)
    ).fillna(False)
    return buy_cond.astype(bool), sell_cond.astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        eligible = panel.universe_eligible

        def builder(frame: pd.DataFrame) -> pd.DataFrame:
            return _compute_panel_features(frame, eligible)

        return compute_feature_batch(panel, builder, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
