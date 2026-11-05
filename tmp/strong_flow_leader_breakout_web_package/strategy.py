"""Strong-flow-confirmed leader breakouts using causal daily data."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, compute_signal_batch

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "strong_flow_leader_breakout",
    "hypothesis": "High-relative-strength leaders with lagged flow can continue after a closing-high break, while a constrained circulating share ratio can amplify demand.",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "float_share",
        "total_share",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": ["amount", "net_mf_amount", "float_share", "total_share"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "universe_assumption": {
        "source": "configured V1 universe",
        "prefixes": ["300", "301", "688"],
        "exclude_st": True,
        "exclude_bj": True,
    },
    "expected_market_regimes": ["broad risk-on market with eligible-universe breadth above 50%"],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.18,
        "danger_dd": -0.24,
        "lock_dd": -0.29,
        "dd_ratios": [1.0, 1.0, 1.0, 1.0],
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["trend", "momentum", "breakout", "money_flow"],
}

STRATEGY_DESCRIPTION = {
    "hypothesis": "High-relative-strength leaders with lagged flow can continue after a closing-high break; a lower lagged float-to-total-share ratio contributes a secondary ranking bonus.",
    "entry": "At the close, require close above MA20 above MA60, 60-session return percentile at least 70%, a close above the prior 20-session high, supportive five-session MA60 breadth and ten-session breadth change above -2.6%. In normal volatility require 20/60-session returns above 8%/15% and lagged flow above 4.5%; in volatility stress require 10%/20% and flow above 5%. Cap one-day return at 7.5%, MA20 extension at 9.5%, and require volume at least 70% of its prior 20-session average.",
    "exit": "Use an 8% MA20-relative take profit for ordinary trends, 30% for strong 60-session leaders and 35% for exceptional leaders. Allow leaders above 40% 60-session return to pull back below MA20 while above MA60. Otherwise require two consecutive MA20 closes below trend; exit below MA60 or at a 16% rolling 40-session peak drawdown.",
    "ranking": "Rank by volatility-adjusted 20/60/120-session momentum, positive breakout distance, clipped lagged flow, the eligible cross-sectional rank of lagged float-to-total shares, and volume release; penalize MA20 extension above 6% and 20-session volatility above 3.5%.",
    "alternative": "A five-session close-location gate was tested and rejected; the selected flow, volume, trend and breakout checks provide the demand confirmation."
}

STRATEGY_LIMITS: dict[str, int] = {}


def _compute_panel_features(
    df: pd.DataFrame,
    universe_eligible: np.ndarray | None,
    date_id_by_row: np.ndarray,
) -> pd.DataFrame:
    """Build causal stock-level trend, flow, breakout, and risk features."""
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    close = df["close"].astype(float)
    volume = df["volume"].astype(float)
    amount = df["amount"].astype(float)
    net_mf_amount = df["net_mf_amount"].astype(float)
    by_stock = df.groupby("stock_code", sort=False)

    close_by_stock = by_stock["close"]
    float_share_lag_1 = by_stock["float_share"].shift(1)
    total_share_lag_1 = by_stock["total_share"].shift(1)
    float_share_ratio_lag_1 = float_share_lag_1 / total_share_lag_1.where(total_share_lag_1 > 0.0)
    volume_by_stock = by_stock["volume"]
    ret_1 = close_by_stock.pct_change()

    out["lp_ret_20"] = close_by_stock.pct_change(20)
    out["lp_ret_60"] = close_by_stock.pct_change(60)
    out["lp_ret_120"] = close_by_stock.pct_change(120)

    out["lp_ma_20"] = close_by_stock.transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["lp_previous_close"] = close_by_stock.shift(1)
    out["lp_ma_60"] = close_by_stock.transform(lambda values: values.rolling(60, min_periods=60).mean())
    out["lp_ma_20_lag_1"] = out["lp_ma_20"].groupby(df["stock_code"], sort=False).shift(1)

    out["lp_prior_close_high_20"] = close_by_stock.transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).max()
    )
    out["lp_prior_volume_mean_20"] = volume_by_stock.transform(
        lambda values: values.shift(1).rolling(20, min_periods=20).mean()
    )
    out["lp_prior_volume_mean_60"] = volume_by_stock.transform(
        lambda values: values.shift(1).rolling(60, min_periods=45).mean()
    )
    out["lp_volatility_20"] = ret_1.groupby(df["stock_code"], sort=False).transform(
        lambda values: values.rolling(20, min_periods=15).std()
    )
    out["lp_peak_close_40"] = close_by_stock.transform(
        lambda values: values.rolling(40, min_periods=40).max()
    )
    out["lp_volume_ratio"] = volume / out["lp_prior_volume_mean_20"].replace(0.0, np.nan)
    prior_volume_contraction = out["lp_prior_volume_mean_20"] / out["lp_prior_volume_mean_60"].replace(0.0, np.nan)
    volume_release_multiple = out["lp_volume_ratio"] / prior_volume_contraction.replace(0.0, np.nan)
    out["lp_volume_release_score"] = np.log(volume_release_multiple.where(volume_release_multiple > 0.0))
    out["lp_peak_drawdown_40"] = close / out["lp_peak_close_40"] - 1.0
    out["lp_close_ma20_ratio"] = close / out["lp_ma_20"]

    eligible = (
        np.ones(len(df), dtype=bool)
        if universe_eligible is None
        else np.asarray(universe_eligible, dtype=bool)
    )
    date_ids = np.asarray(date_id_by_row, dtype=np.int64)
    if len(eligible) != len(df) or len(date_ids) != len(df):
        raise ValueError("panel eligibility and date IDs must align with the input rows")
    eligible_ret_60 = pd.Series(out["lp_ret_60"].to_numpy(copy=False), index=df.index).where(eligible)
    out["lp_ret_60_rank"] = eligible_ret_60.groupby(date_ids, sort=False).rank(method="average", pct=True)
    current_date_ids = pd.Series(date_ids, index=df.index)
    date_count = int(date_ids.max(initial=-1)) + 1
    ma60_values = out["lp_ma_60"].to_numpy(dtype=float, copy=False)
    close_values = close.to_numpy(dtype=float, copy=False)
    market_sample = eligible & np.isfinite(ma60_values)
    above_ma60 = market_sample & (close_values > ma60_values)
    sample_count = np.bincount(date_ids[market_sample], minlength=date_count)
    above_count = np.bincount(date_ids[above_ma60], minlength=date_count)
    breadth = np.divide(
        above_count,
        sample_count,
        out=np.full(date_count, np.nan, dtype=float),
        where=sample_count > 0,
    )
    breadth_smoothed = pd.Series(breadth).rolling(5, min_periods=3).mean().to_numpy()
    out["lp_market_breadth_5"] = breadth_smoothed[date_ids]
    breadth_10_sessions_ago = np.full(date_count, np.nan, dtype=float)
    if date_count > 10:
        breadth_10_sessions_ago[10:] = breadth_smoothed[:-10]
    breadth_change_10 = breadth_smoothed - breadth_10_sessions_ago
    out["lp_market_breadth_change_10"] = breadth_change_10[date_ids]

    volatility_values = out["lp_volatility_20"].to_numpy(dtype=float, copy=False)
    market_volatility_sample = eligible & np.isfinite(volatility_values)
    market_volatility_by_date = (
        pd.Series(volatility_values, index=df.index)
        .where(market_volatility_sample)
        .groupby(date_ids, sort=False)
        .median()
        .reindex(range(date_count))
        .to_numpy(dtype=float)
    )
    prior_market_volatility_p90 = (
        pd.Series(market_volatility_by_date)
        .shift(1)
        .rolling(60, min_periods=30)
        .quantile(0.90)
        .to_numpy()
    )
    market_volatility_stress = (
        np.isfinite(market_volatility_by_date)
        & np.isfinite(prior_market_volatility_p90)
        & (market_volatility_by_date > prior_market_volatility_p90)
    )
    out["lp_market_volatility_stress"] = market_volatility_stress[date_ids]

    previous_date_ids = current_date_ids.groupby(df["stock_code"], sort=False).shift(1)
    flow_ratio = (10.0 * net_mf_amount) / amount.where(amount > 0.0)
    contiguous_previous_session = previous_date_ids == (current_date_ids - 1)
    out["lp_ret_1"] = ret_1.where(contiguous_previous_session)
    flow_by_stock = flow_ratio.groupby(df["stock_code"], sort=False)
    previous_flow_ratio = flow_by_stock.shift(1)
    out["lp_flow_ratio_lag_1"] = previous_flow_ratio.where(contiguous_previous_session)
    out["lp_float_share_ratio_lag_1"] = float_share_ratio_lag_1.where(contiguous_previous_session)
    eligible_float_share_ratio = pd.Series(
        out["lp_float_share_ratio_lag_1"].to_numpy(copy=False), index=df.index
    ).where(eligible)
    out["lp_float_share_ratio_rank"] = eligible_float_share_ratio.groupby(date_ids, sort=False).rank(
        method="average", pct=True
    )

    breakout_distance = close / out["lp_prior_close_high_20"] - 1.0
    raw_priority = (
        0.75 * out["lp_ret_20"] + out["lp_ret_60"] + 0.10 * out["lp_ret_120"]
    ) / (out["lp_volatility_20"] + 0.029) + 0.1 * breakout_distance
    raw_priority += 1.0 * out["lp_flow_ratio_lag_1"].clip(lower=0.0, upper=0.20)
    raw_priority += 0.6 * (1.0 - out["lp_float_share_ratio_rank"]).fillna(0.5)
    raw_priority += 0.1 * out["lp_volume_release_score"].clip(lower=0.0, upper=1.0).fillna(0.0)
    extension_penalty = 20.0 * (out["lp_close_ma20_ratio"] - 1.06).clip(lower=0.0)
    raw_priority -= extension_penalty.fillna(0.0)
    volatility_penalty = 30.0 * (out["lp_volatility_20"] - 0.035).clip(lower=0.0)
    raw_priority -= volatility_penalty.fillna(0.0)
    out["lp_candidate_priority"] = raw_priority.replace([np.inf, -np.inf], np.nan).fillna(-1.0e12)
    out["lp_breakout_distance"] = breakout_distance
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Select trend-supported closing highs with unusually strong lagged flow."""
    out = df.copy()
    close = out["close"].astype(float)
    market_volatility_stress = out["lp_market_volatility_stress"].astype(bool)

    trend = (
        (close > out["lp_ma_20"])
        & (out["lp_ma_20"] > out["lp_ma_60"])
        & (out["lp_ret_60_rank"] >= 0.70)
    )
    market_filter = (
        (out["lp_market_breadth_5"] > 0.50)
       & (out["lp_market_breadth_change_10"] > -0.026)
    )
    (
        (out["lp_market_breadth_change_10"] >= 0.03)
        & (out["lp_market_breadth_change_10"] < 0.27)
    )
    normal_ret_20_floor = 0.08
    normal_ret_60_floor = 0.15
    normal_market_signal = (
        (out["lp_ret_20"] > normal_ret_20_floor)
        & (out["lp_ret_60"] > normal_ret_60_floor)
        & (out["lp_flow_ratio_lag_1"] > 0.045)
    )
    high_volatility_signal = (
        (out["lp_ret_20"] > 0.10)
        & (out["lp_ret_60"] > 0.20)
        & (out["lp_flow_ratio_lag_1"] > 0.05)
    )
    state_condition = (market_volatility_stress & high_volatility_signal) | (
        ~market_volatility_stress & normal_market_signal
    )
    confirmed_breakout = out["lp_breakout_distance"] > 0.0
    volume_confirmation = out["lp_volume_ratio"] >= 0.70
    daily_move_filter = out["lp_ret_1"] <= 0.075
    entry_extension = out["lp_close_ma20_ratio"] <= 1.095
    buy_cond = (
        trend
        & market_filter
        & (state_condition & confirmed_breakout)
        & volume_confirmation
        & daily_move_filter
        & entry_extension
    )
    buy_cond = buy_cond.fillna(False).astype(bool)

    below_ma20_today = close < out["lp_ma_20"]
    below_ma20_yesterday = out["lp_previous_close"] < out["lp_ma_20_lag_1"]
    strong_trend_runner = out["lp_ret_60"] > 0.46
    ma20_pullback_runner = out["lp_ret_60"] > 0.40
    below_ma20_today & (out["lp_ret_20"] < 0.08)
    exit_below_trend = (
        below_ma20_today & below_ma20_yesterday & ~ma20_pullback_runner
    )
    exit_broken_long_trend = close < out["lp_ma_60"]
    exceptional_runner = out["lp_ret_60"] > 0.70
    exit_take_profit = (
        exceptional_runner & (out["lp_close_ma20_ratio"] >= 1.35)
    ) | (
        strong_trend_runner
        & ~exceptional_runner
        & (out["lp_close_ma20_ratio"] >= 1.30)
    ) | (
        ~strong_trend_runner & (out["lp_close_ma20_ratio"] >= 1.08)
    )
    peak_loss_limit = -0.16
    exit_peak_loss = out["lp_peak_drawdown_40"] <= peak_loss_limit
    sell_cond = (
        exit_take_profit | exit_below_trend | exit_broken_long_trend | exit_peak_loss
    ).fillna(False).astype(bool)
    buy_cond &= ~sell_cond

    out["candidate_priority"] = out["lp_candidate_priority"].astype(float)
    return buy_cond, sell_cond, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        source = pd.DataFrame(
            {
                name: panel.column(name)
                for name in (
                    "trade_date",
                    "stock_code",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "amount",
                    "net_mf_amount",
                    "float_share",
                    "total_share",
                )
            }
        )
        feature_frame = _compute_panel_features(
            source,
            panel.universe_eligible,
            panel.date_id_by_row,
        )
        feature_columns = {
            name: feature_frame[name].to_numpy(copy=True)
            for name in feature_frame.columns
            if name not in {"trade_date", "stock_code"}
        }
        return FeatureBatch(columns=feature_columns)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
