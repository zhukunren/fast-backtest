"""Moderate-breadth growth acceptance with six concurrent portfolio slots."""

from __future__ import annotations

import numpy as _local_codex_2026_family_core_np
import pandas as _local_codex_2026_family_core_pd

from strategies.api import BaseStrategy, build_shared_panel_feature_graph, compute_feature_batch, compute_signal_batch

# Strategy-owned formulas; no cross-strategy imports or feature state.
_local_codex_2026_family_core_FEATURE_COLUMNS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "ret_60",
    "prev_ret_5",
    "ma_5",
    "ma_10",
    "ma_20",
    "ma_60",
    "prev_ma_5",
    "high_10_prev",
    "high_20_prev",
    "low_20_prev",
    "volatility_10",
    "volatility_60",
    "volume_ratio",
    "amount_ratio",
    "amount_ma_20",
    "close_position",
    "body_fraction",
    "lower_shadow",
    "upper_shadow",
    "opening_gap",
    "intraday_return",
    "range_5",
    "burst_recent",
    "family_score",
    "positive_day",
    "strong_day",
    "limit_like_day",
)


def _local_codex_2026_family_core_compute_family_features(
    frame: _local_codex_2026_family_core_pd.DataFrame, family: str
) -> _local_codex_2026_family_core_pd.DataFrame:
    out = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = out.groupby("stock_code", sort=False)
    for window in (1, 2, 3, 5, 10, 20, 60):
        out[f"ret_{window}"] = grouped["close"].pct_change(window, fill_method=None)
    out["prev_ret_5"] = grouped["ret_5"].shift(1)
    for window in (5, 10, 20, 60):
        out[f"ma_{window}"] = grouped["close"].transform(
            lambda values: values.rolling(window, min_periods=window).mean()
        )
    out["prev_ma_5"] = grouped["ma_5"].shift(1)
    out["high_10_prev"] = grouped["high"].transform(lambda values: values.shift(1).rolling(10, min_periods=10).max())
    out["high_20_prev"] = grouped["high"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).max())
    out["low_20_prev"] = grouped["low"].transform(lambda values: values.shift(1).rolling(20, min_periods=20).min())
    out["volatility_10"] = grouped["ret_1"].transform(lambda values: values.rolling(10, min_periods=10).std())
    out["volatility_60"] = grouped["ret_1"].transform(lambda values: values.rolling(60, min_periods=40).std())
    volume_mean = grouped["volume"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    amount_mean = grouped["amount"].transform(lambda values: values.rolling(20, min_periods=20).mean())
    out["volume_ratio"] = out["volume"] / volume_mean
    out["amount_ratio"] = out["amount"] / amount_mean
    out["amount_ma_20"] = amount_mean
    candle_range = (out["high"] - out["low"]).replace(0.0, _local_codex_2026_family_core_np.nan)
    out["close_position"] = (out["close"] - out["low"]) / candle_range
    out["body_fraction"] = (out["close"] - out["open"]) / candle_range
    out["lower_shadow"] = (out[["open", "close"]].min(axis=1) - out["low"]).clip(lower=0.0) / candle_range
    out["upper_shadow"] = (out["high"] - out[["open", "close"]].max(axis=1)).clip(lower=0.0) / candle_range
    previous_close = grouped["close"].shift(1)
    out["opening_gap"] = out["open"] / previous_close - 1.0
    out["intraday_return"] = out["close"] / out["open"] - 1.0
    high_5 = grouped["high"].transform(lambda values: values.rolling(5, min_periods=5).max())
    low_5 = grouped["low"].transform(lambda values: values.rolling(5, min_periods=5).min())
    out["range_5"] = high_5 / low_5 - 1.0
    burst = (out["ret_1"] >= 0.095) & (out["close_position"] >= 0.65)
    out["burst_recent"] = burst.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.shift(2, fill_value=False).rolling(10, min_periods=1).max().astype(float)
    )
    out["positive_day"] = (out["ret_1"] > 0.0).astype(float)
    out["strong_day"] = (out["ret_1"] > 0.05).astype(float)
    out["limit_like_day"] = (out["ret_1"] > 0.095).astype(float)
    ret1 = out["ret_1"].fillna(0.0)
    ret5 = out["ret_5"].fillna(0.0)
    ret20 = out["ret_20"].fillna(0.0)
    ret60 = out["ret_60"].fillna(0.0)
    close_pos = out["close_position"].fillna(0.0)
    vol_ratio = (
        out["volume_ratio"]
        .replace(
            [_local_codex_2026_family_core_np.inf, -_local_codex_2026_family_core_np.inf],
            _local_codex_2026_family_core_np.nan,
        )
        .fillna(1.0)
    )
    amount_ratio = (
        out["amount_ratio"]
        .replace(
            [_local_codex_2026_family_core_np.inf, -_local_codex_2026_family_core_np.inf],
            _local_codex_2026_family_core_np.nan,
        )
        .fillna(1.0)
    )
    volatility = (
        out["volatility_10"]
        .replace(
            [_local_codex_2026_family_core_np.inf, -_local_codex_2026_family_core_np.inf],
            _local_codex_2026_family_core_np.nan,
        )
        .fillna(0.0)
    )
    family_scores = {
        "breakout_momentum": 2.0 * ret5
        + ret20
        + 0.3 * close_pos
        + 0.12 * _local_codex_2026_family_core_np.log1p(vol_ratio.clip(0.0, 8.0)),
        "trend_pullback": ret20 + 0.35 * ret60 - 0.35 * ret1.abs() + 0.2 * close_pos,
        "volatility_squeeze": ret5 + 0.5 * ret20 - 4.0 * volatility + 0.25 * close_pos,
        "oversold_reclaim": 0.5 * ret5 + 0.8 * ret1 + 0.5 * out["lower_shadow"].fillna(0.0) + close_pos,
        "post_burst_flag": ret20 + ret5 + 0.25 * close_pos - 0.08 * out["range_5"].fillna(1.0),
        "gap_repair": out["intraday_return"].fillna(0.0) - 0.7 * out["opening_gap"].fillna(0.0) + 0.3 * close_pos,
        "dual_horizon_acceleration": 1.4 * ret5 + 1.0 * ret20 + 0.3 * ret60 + 0.2 * close_pos,
        "amount_absorption": ret20
        + 0.4 * ret5
        + 0.15 * _local_codex_2026_family_core_np.log1p(amount_ratio.clip(0.0, 8.0))
        + 0.2 * close_pos,
        "low_volatility_trend": ret20 + 0.4 * ret60 - 5.0 * volatility + 0.2 * close_pos,
        "breadth_acceptance": ret5
        + 0.65 * ret20
        + 0.2 * close_pos
        + 0.1 * _local_codex_2026_family_core_np.log1p(vol_ratio.clip(0.0, 8.0)),
    }
    if family not in family_scores:
        raise ValueError(f"unsupported daily strategy family: {family}")
    out["family_score"] = family_scores[family]
    return out.loc[:, [*frame.columns, *_local_codex_2026_family_core_FEATURE_COLUMNS]].reindex(frame.index)


def _local_codex_2026_family_core_compute_family_signals(
    frame: _local_codex_2026_family_core_pd.DataFrame, family: str
) -> tuple[
    _local_codex_2026_family_core_pd.Series,
    _local_codex_2026_family_core_pd.Series,
    _local_codex_2026_family_core_pd.DataFrame,
]:
    out = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    close = out["close"]
    rank = _local_codex_2026_family_core_pd.to_numeric(
        out.get(
            "family_rank",
            _local_codex_2026_family_core_pd.Series(_local_codex_2026_family_core_np.inf, index=out.index),
        ),
        errors="coerce",
    )
    ready = out["family_score"].notna() & _local_codex_2026_family_core_np.isfinite(out["family_score"])
    breadth_exit = _local_codex_2026_family_core_pd.Series(False, index=out.index, dtype=bool)
    market_positive = _local_codex_2026_family_core_pd.to_numeric(
        out.get(
            "market_positive_fraction",
            _local_codex_2026_family_core_pd.Series(_local_codex_2026_family_core_np.nan, index=out.index),
        ),
        errors="coerce",
    )
    if family == "breakout_momentum":
        entry = (
            (close > out["high_20_prev"])
            & (out["ret_5"] >= 0.08)
            & (out["ret_20"] >= 0.12)
            & (out["ma_20"] > out["ma_60"])
            & out["volume_ratio"].between(1.1, 5.0)
            & (out["close_position"] >= 0.65)
            & (market_positive >= 0.85)
            & (rank <= 100)
        )
        holding, stop, rank_cap = (6, -0.08, 100)
    elif family == "trend_pullback":
        entry = (
            (out["ma_20"] > out["ma_60"])
            & (out["ret_20"] >= 0.1)
            & out["ret_3"].between(-0.12, -0.01)
            & (close > out["ma_5"])
            & (out["close"].groupby(out["stock_code"], sort=False).shift(1) <= out["prev_ma_5"])
            & (out["ret_1"] > 0.015)
            & (out["close_position"] >= 0.6)
            & (market_positive >= 0.45)
            & (rank <= 140)
        )
        holding, stop, rank_cap = (6, -0.05, 140)
    elif family == "volatility_squeeze":
        entry = (
            (out["volatility_10"] < out["volatility_60"] * 0.72)
            & (close > out["high_20_prev"])
            & (out["ret_1"] > 0.015)
            & (out["ret_20"] > 0.0)
            & out["volume_ratio"].between(1.15, 5.0)
            & (out["close_position"] >= 0.65)
            & (rank <= 100)
        )
        holding, stop, rank_cap = (12, -0.1, 100)
    elif family == "oversold_reclaim":
        entry = (
            (out["ret_5"] <= -0.11)
            & (close > out["open"])
            & (out["intraday_return"] >= 0.025)
            & (out["close_position"] >= 0.68)
            & (out["lower_shadow"] >= 0.22)
            & out["volume_ratio"].between(0.65, 3.5)
            & (rank <= 200)
        )
        holding, stop, rank_cap = (4, -0.06, 200)
    elif family == "post_burst_flag":
        entry = (
            (out["burst_recent"] > 0.0)
            & (out["range_5"] <= 0.16)
            & (close > out["high_10_prev"])
            & (close > out["ma_10"])
            & (out["close_position"] >= 0.63)
            & out["volume_ratio"].between(0.8, 4.5)
            & (rank <= 120)
        )
        holding, stop, rank_cap = (12, -0.12, 120)
    elif family == "gap_repair":
        entry = (
            out["opening_gap"].between(-0.12, -0.01)
            & (out["intraday_return"] >= 0.03)
            & out["ret_1"].between(-0.055, 0.025)
            & (out["close_position"] >= 0.62)
            & (out["lower_shadow"] >= 0.08)
            & out["volume_ratio"].between(0.35, 4.5)
            & (out["amount_ma_20"] >= 2500.0)
            & (rank <= 220)
        )
        holding, stop, rank_cap = (7, -0.1, 220)
    elif family == "dual_horizon_acceleration":
        entry = (
            (out["ret_5"] >= 0.14)
            & (out["ret_20"] >= 0.28)
            & (out["ret_60"] >= 0.2)
            & (out["ret_5"] > out["prev_ret_5"])
            & (close > out["ma_20"])
            & (out["close_position"] >= 0.6)
            & out["volume_ratio"].between(1.0, 4.5)
            & (rank <= 100)
        )
        holding, stop, rank_cap = (14, -0.12, 100)
    elif family == "amount_absorption":
        entry = (
            (out["ma_20"] > out["ma_60"])
            & out["ret_5"].between(-0.02, 0.1)
            & (out["amount_ratio"] >= 1.35)
            & (out["volume_ratio"] >= 1.1)
            & (close > out["high_10_prev"])
            & (out["close_position"] >= 0.7)
            & (out["upper_shadow"] <= 0.25)
            & (rank <= 120)
        )
        holding, stop, rank_cap = (12, -0.1, 120)
    elif family == "low_volatility_trend":
        entry = (
            (out["ret_60"] >= 0.2)
            & (out["ret_20"] >= 0.08)
            & (out["volatility_10"] < out["volatility_60"] * 0.9)
            & (close > out["ma_20"])
            & (out["ma_20"] > out["ma_60"])
            & (close > out["high_10_prev"])
            & out["volume_ratio"].between(0.7, 3.2)
            & (rank <= 100)
        )
        holding, stop, rank_cap = (15, -0.1, 100)
    elif family == "breadth_acceptance":
        market_ok = (
            (out["market_positive_fraction"] >= 0.52)
            & out["market_strong_fraction"].between(0.015, 0.28)
            & (out["market_limit_fraction"] <= 0.18)
            & (out["market_median_return_20"] >= -0.06)
        )
        entry = (
            market_ok
            & out["ret_1"].between(0.01, 0.075)
            & out["ret_5"].between(0.03, 0.25)
            & (out["ret_20"] >= 0.06)
            & (close > out["high_10_prev"])
            & (close > out["ma_20"])
            & (out["ma_20"] > out["ma_60"])
            & (out["close_position"] >= 0.62)
            & (out["upper_shadow"] <= 0.3)
            & out["volume_ratio"].between(1.0, 3.5)
            & (rank <= 75)
        )
        breadth_exit = ~market_ok.fillna(False)
        holding, stop, rank_cap = (12, -0.1, 75)
    else:
        raise ValueError(f"unsupported daily strategy family: {family}")
    raw_buy = (entry & ready).fillna(False)
    recent_entry = raw_buy.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.shift(1, fill_value=False).rolling(holding - 1, min_periods=1).sum()
    )
    buy = raw_buy & (recent_entry == 0.0)
    time_exit = buy.groupby(out["stock_code"], sort=False).shift(holding, fill_value=False)
    recent_buy = buy.groupby(out["stock_code"], sort=False).transform(
        lambda values: values.shift(1, fill_value=False).rolling(holding, min_periods=1).max()
    )
    filled_signal = buy.groupby(out["stock_code"], sort=False).shift(1, fill_value=False)
    entry_open = out["open"].where(filled_signal).groupby(out["stock_code"], sort=False).ffill()
    return_since_entry = close / entry_open - 1.0
    hard_loss_exit = (return_since_entry <= stop) | (close < out["low_20_prev"])
    profit_target = {"trend_pullback": 0.06, "oversold_reclaim": 0.1}.get(family, 0.2)
    profit_exit = return_since_entry >= profit_target
    if family == "oversold_reclaim":
        hard_loss_exit = (return_since_entry <= -0.08) | (close < out["ma_10"] * 0.92)
        profit_exit = return_since_entry >= 0.02
    elif family == "breakout_momentum":
        hard_loss_exit = (return_since_entry <= stop) | (close < out["ma_10"] * 0.98)
        profit_exit = return_since_entry >= 0.12
    sell = (recent_buy.astype(bool) & (time_exit | hard_loss_exit | profit_exit | breadth_exit)).fillna(False)
    if family == "oversold_reclaim":
        priority = (
            -0.7 * out["ret_5"]
            + 1.2 * out["ret_1"]
            + 0.5 * out["lower_shadow"].fillna(0.0)
            + out["close_position"].fillna(0.0)
        )
    else:
        priority = _local_codex_2026_family_core_pd.to_numeric(out["family_score"], errors="coerce")
    out["candidate_priority"] = (
        (priority + (rank_cap - rank.clip(upper=rank_cap)).clip(lower=0.0) / 1000.0)
        .replace(
            [_local_codex_2026_family_core_np.inf, -_local_codex_2026_family_core_np.inf],
            _local_codex_2026_family_core_np.nan,
        )
        .fillna(-1000000000.0)
    )
    return (buy.reindex(frame.index), sell.reindex(frame.index), out.reindex(frame.index))


FEATURE_COLUMNS = _local_codex_2026_family_core_FEATURE_COLUMNS
compute_family_features = _local_codex_2026_family_core_compute_family_features
compute_family_signals = _local_codex_2026_family_core_compute_family_signals

FAMILY = "breadth_acceptance"
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "codex_2026_breadth_acceptance_6slots",
    "hypothesis": "Growth-board impulse leaders have better short-term follow-through when broad participation is constructive but not indiscriminately overheated.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "independence": {"signal_family": "market_breadth_confirmed_range_acceptance", "research_basis": "raw_market_data"},
    "universe_assumption": {
        "source": "config.backtest",
        "locked": False,
        "notes": "Uses the configured growth-board universe without symbol-specific exclusions.",
    },
    "expected_market_regimes": ["constructive growth breadth", "selective early recovery"],
    "cross_section_specs": [
        {
            "source_col": "family_score",
            "output_col": "family_rank",
            "pct_col": "family_percentile",
            "count_col": "family_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "positive_day",
            "output_col": "market_positive_fraction",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "strong_day",
            "output_col": "market_strong_fraction",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "limit_like_day",
            "output_col": "market_limit_fraction",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "ret_20",
            "output_col": "market_median_return_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}
STRATEGY_SEMANTICS = {
    "style": FAMILY,
    "holding_period": "up to 12 trading days",
    "market": "configured growth-board universe",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "Buys fresh short-range expansions only when same-day breadth is constructive and not overheated; stock-level confirmation requires an orderly positive close rather than a single-session surge. The market hypothesis requires the complete daily cross-section but no external index feed.",
    "exit": "Exits after twelve signal bars, broad-market breadth deterioration, a ten percent loss from the next-open reference, a twenty percent gain, or a close below the prior twenty-day low.",
    "ranking": "Ranks range acceptance by medium-term momentum, recent close strength, and the stock's same-date cross-sectional score.",
    "data": "Uses daily OHLCV and amount; portfolio state, execution, costs, and NAV remain engine-owned.",
}
STRATEGY_LIMITS = {"max_rolling_window": 60, "max_conditions": 80}


def _compute_panel_features(frame):
    return compute_family_features(frame, FAMILY)


def _compute_panel_signals(frame):
    return compute_family_signals(frame, FAMILY)


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel):
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel):
        return compute_signal_batch(panel, _compute_panel_signals)


Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id=STRATEGY_META["name"],
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=FEATURE_COLUMNS,
)
