"""Reusable native feature profiles for migrated strategy families."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial

import numpy as np

from .native_feature_runtime import (
    finite_clip,
    make_native_stock_feature_graph,
    safe_divide,
    stock_pct_change,
    stock_rolling,
    stock_shift,
)
from .feature_graph import FeatureGraph


_STANDARD_RETURNS = (1, 2, 3, 5, 8, 10, 20, 60, 120)
_STANDARD_MA_WINDOWS = (5, 10, 13, 20, 55, 60, 120)

COMMON_2021_OUTPUTS = (
    "ret_1", "ret_5", "ret_10", "ret_20", "ret_60", "ret_120",
    "ma5", "ma10", "ma20", "amount_base_20", "volume_base_20",
    "volume_ratio", "ma5_10", "gap_pct", "intraday_ret", "close_pos",
    "candidate_priority", "mf_is_up", "mf_gap", "mf_intraday_ret",
    "mf_ret_20", "mf_close_pos",
)
COMMON_2021_OPENING_OUTPUTS = (
    "ret_1", "ret_5", "ret_20", "gap_pct", "intraday_ret", "close_pos",
    "lower_shadow_pct", "volume_base_20", "amount_base_20", "volume_ratio",
    "candidate_priority", "mf_volume_ratio", "mf_ret_20", "mf_ret_1",
    "mf_is_limit_like", "mf_gap", "mf_close_pos", "mf_ret_5",
)
ACCEPTANCE_OUTPUTS = (
    "ret_1", "ret_2", "ret_3", "ret_5", "ret_10", "ret_20",
    "prev_ret_1", "ma5", "ma10", "ma20", "ma60", "vol_ma20", "amount_ma20",
    "vol_ratio", "amount_ratio", "ma20_slope5", "range_pct", "close_pos",
    "body_pct", "upper_shadow_pct", "gap_pct", "intraday_ret",
    "mf_acceptance_score", "mf_growth_is_up", "mf_growth_is_strong",
    "mf_growth_is_limit_like", "mf_growth_ret_5", "mf_growth_ret_20",
)
TREND_OUTPUTS = (
    "ret_1", "ret_3", "ret_5", "ret_20", "ret_60", "prev_ret_1",
    "ma5", "ma10", "ma_fast", "ma_mid", "ma_slow", "ma20", "ma60",
    "high_20_prior", "vol_ma_20", "vol_ma_30", "vol_ratio20", "vol_ratio",
    "range_pct", "close_pos", "body_pct", "body_pct_abs", "lower_shadow_pct",
    "upper_shadow_pct",
)
TREND_MOMENTUM_OUTPUTS = (
    "ma_fast", "ma_mid", "ma_slow", "ret_1", "ret_3", "ret_5", "ret_20", "ret_60",
    "vol_ma_30", "vol_ratio", "ma_fast_slope", "range_pct", "body_pct",
    "lower_shadow_pct", "upper_shadow_pct", "close_pos", "rsi_6",
)

FRESH_OUTPUTS = (
    "ret_1", "ret_2", "ret_3", "ret_5", "ret_10", "ret_20",
    "prev_ret_1", "ma5", "ma10", "ma20", "ma60", "high_20_prior",
    "vol_ma_20", "vol_ratio", "close_pos", "body_pct", "upper_shadow_pct",
)
SHOCK_OUTPUTS = (
    "prev_close", "ma10", "ma20", "ma60", "ma120", "ret_1", "ret_2", "ret_3",
    "ret_5", "ret_20", "ret_60", "gap_pct", "intraday_ret", "dev20", "low_dev20",
    "vol_ma20", "vol_ratio", "range_pct", "close_pos", "upper_shadow_pct", "body_pct",
    "shock_ret", "shock_range", "shock_vol", "shock_low_dev", "shock_close_pos",
    "shock_high", "shock_low", "score",
)
POST_BURST_OUTPUTS = (
    "ret_1", "ret_2", "ret_3", "ret_5", "ret_10", "ret_20", "ret_60", "prev_ret_1",
    "ma5", "ma10", "ma20", "ma60", "ma120", "high20_prev", "high60_prev", "vol_ma20",
    "amount_ma20", "vol_ratio", "amount_ratio", "range_pct", "close_pos", "body_pct",
    "upper_shadow_pct", "lower_shadow_pct", "burst_seed", "seed_lookback", "seed_ret_1",
    "seed_ret_3", "seed_ret_5", "seed_close_pos", "seed_vol_ratio", "mf_growth_is_up",
    "mf_growth_is_strong", "mf_growth_is_limit_like", "mf_growth_ret_5", "mf_growth_ret_20",
    "gap_pct", "dev_ma5", "dev_ma10", "dev_ma20", "ma5_slope3", "ma10_slope5",
    "high_prox20", "high_prox60", "pullback20", "pullback60", "amount_ratio_5_20",
    "range_ma5", "quiet_ratio", "seed_power", "flag_quality", "pbqr_score_xs", "burst_score_xs",
)

_AMOUNT_OUTPUTS = frozenset(
    {
        "amount_base_20",
        "amount_base20",
        "amount_floor",
        "amount_ma20",
        "amount_ratio",
        "amount_ratio_5_20",
        "acc_amount_base",
    }
)


def _native_input_names(output_names: Sequence[str]) -> tuple[str, ...]:
    names = ("stock_code", "open", "high", "low", "close", "volume")
    if _AMOUNT_OUTPUTS.intersection(output_names):
        return (*names, "amount")
    return names


def _standard_ohlcv_features(
    values: Mapping[str, np.ndarray],
    stock_ids: np.ndarray,
    *,
    output_names: Sequence[str],
    source_profile: str,
    range_denominator: str,
) -> Mapping[str, object]:
    """Build the common causal OHLCV feature vocabulary used by Web rules."""
    close = np.asarray(values["close"], dtype=np.float64)
    open_ = np.asarray(values["open"], dtype=np.float64)
    high = np.asarray(values["high"], dtype=np.float64)
    low = np.asarray(values["low"], dtype=np.float64)
    volume = np.asarray(values["volume"], dtype=np.float64)
    amount = np.asarray(values.get("amount", np.full(len(close), np.nan)), dtype=np.float64)
    stock_ids = np.asarray(stock_ids, dtype=np.int64)
    features: dict[str, np.ndarray] = {}

    returns = {
        horizon: stock_pct_change(close, stock_ids, horizon)
        for horizon in _STANDARD_RETURNS
    }
    for horizon, result in returns.items():
        features[f"ret_{horizon}"] = result
    features["ret1"] = returns[1]
    features["mom5"] = returns[5]
    features["prev_close"] = stock_shift(close, stock_ids, 1)
    features["prev_ret_1"] = stock_shift(returns[1], stock_ids, 1)

    moving_averages = {
        window: stock_rolling(close, stock_ids, window)
        for window in _STANDARD_MA_WINDOWS
    }
    for window, result in moving_averages.items():
        features[f"ma{window}"] = result
    features["ma_fast"] = moving_averages[20]
    features["ma_mid"] = moving_averages[60]
    features["ma_slow"] = moving_averages[120]
    features["ma20"] = moving_averages[20]
    features["ma60"] = moving_averages[60]
    features["ma5_10"] = safe_divide(moving_averages[5], moving_averages[10]) - 1.0
    features["ma20_slope5"] = stock_pct_change(moving_averages[20], stock_ids, 5)
    features["ma_fast_slope"] = moving_averages[20] - stock_shift(
        moving_averages[20], stock_ids, 3
    )
    features["ma55_slope"] = moving_averages[55] - stock_shift(
        moving_averages[55], stock_ids, 5
    )

    volume_20 = stock_rolling(volume, stock_ids, 20)
    volume_30 = stock_rolling(volume, stock_ids, 30)
    amount_20 = stock_rolling(amount, stock_ids, 20)
    prior_volume_20 = stock_rolling(stock_shift(volume, stock_ids, 1), stock_ids, 20)
    prior_amount_20 = stock_rolling(stock_shift(amount, stock_ids, 1), stock_ids, 20)
    features.update(
        {
            "vol_ma20": volume_20,
            "vol_ma_20": volume_20,
            "vol_ma30": volume_30,
            "vol_ma_30": volume_30,
            "vol_ratio": safe_divide(volume, volume_30),
            "vol_ratio20": safe_divide(volume, volume_20),
            "volume_base_20": prior_volume_20,
            "amount_ma20": amount_20,
            "amount_base_20": prior_amount_20,
            "amount_base20": prior_amount_20,
            "amount_floor": prior_amount_20,
            "amount_ratio": safe_divide(amount, amount_20),
        }
    )
    features["volume_ratio"] = safe_divide(volume, prior_volume_20)
    features["volume_multiple"] = features["volume_ratio"]
    if source_profile in {"acceptance", "growth", "shock", "post_burst", "fresh"}:
        features["vol_ratio"] = safe_divide(volume, volume_20)

    candle_range = high - low
    candle_range_safe = np.where(candle_range == 0.0, np.nan, candle_range)
    body = close - open_
    lower_shadow = np.maximum(np.minimum(open_, close) - low, 0.0)
    upper_shadow = np.maximum(high - np.maximum(open_, close), 0.0)
    features.update(
        {
            "range_pct": safe_divide(
                high - low,
                features["prev_close"] if range_denominator == "prev_close" else close,
            ),
            "gap_pct": safe_divide(open_, features["prev_close"]) - 1.0,
            "opening_gap": safe_divide(open_, features["prev_close"]) - 1.0,
            "intraday_ret": safe_divide(close, open_) - 1.0,
            "intraday_change": safe_divide(close, open_) - 1.0,
            "close_pos": safe_divide(close - low, candle_range_safe),
            "close_position": safe_divide(close - low, candle_range_safe),
            "close_location": safe_divide(close - low, candle_range_safe),
            "body_pct": safe_divide(body, candle_range_safe),
            "body_pct_abs": safe_divide(np.abs(body), candle_range_safe),
            "lower_shadow_pct": safe_divide(lower_shadow, candle_range_safe),
            "upper_shadow_pct": safe_divide(upper_shadow, candle_range_safe),
        }
    )
    if source_profile == "momentum":
        features["body_pct"] = features["body_pct_abs"]

    for window, column, prefix in (
        (5, low, "low"),
        (20, high, "high"),
        (20, low, "low"),
        (60, high, "high"),
    ):
        prior = stock_rolling(stock_shift(column, stock_ids, 1), stock_ids, window, mode="max" if prefix == "high" else "min")
        if prefix == "high" and window == 20:
            features["high_20_prior"] = prior
            features["high20_prev"] = prior
            features["prior_top"] = prior
        elif prefix == "high" and window == 60:
            features["high60_prev"] = prior
        elif prefix == "low" and window == 5:
            features["prior_low5"] = prior
        else:
            features["prior_bottom"] = prior
    features["range_width20"] = safe_divide(features["high_20_prior"], features["prior_bottom"]) - 1.0
    features["range_envelope"] = features["range_width20"]
    features["envelope"] = safe_divide(features["prior_top"], features["prior_bottom"]) - 1.0
    features["breakout_distance"] = safe_divide(close, features["high_20_prior"]) - 1.0
    prior_ret_1 = stock_shift(returns[1], stock_ids, 1)
    features["realized_vol10"] = stock_rolling(prior_ret_1, stock_ids, 10, mode="std")
    features["quietness"] = features["realized_vol10"]
    delta = close - features["prev_close"]
    gain = np.maximum(delta, 0.0)
    loss = np.maximum(-delta, 0.0)
    average_gain = stock_rolling(gain, stock_ids, 6)
    average_loss = stock_rolling(loss, stock_ids, 6)
    relative_strength = safe_divide(average_gain, average_loss)
    features["rsi_6"] = 100.0 - safe_divide(100.0, 1.0 + relative_strength)
    features["dev20"] = safe_divide(close, moving_averages[20]) - 1.0
    features["low_dev20"] = safe_divide(low, moving_averages[20]) - 1.0

    features["mf_volume_ratio"] = features["volume_ratio"]
    features["mf_ret_1"] = returns[1]
    features["mf_ret_5"] = returns[5]
    features["mf_ret_20"] = returns[20]
    features["mf_gap"] = features["gap_pct"]
    features["mf_close_pos"] = features["close_pos"]
    features["mf_intraday_ret"] = features["intraday_ret"]
    features["mf_is_up"] = (returns[1] > 0.0).astype(np.float64)
    features["mf_is_limit_like"] = (returns[1] > 0.095).astype(np.float64)
    features["mf_growth_is_up"] = features["mf_is_up"]
    features["mf_growth_is_strong"] = (returns[1] > 0.05).astype(np.float64)
    features["mf_growth_is_limit_like"] = features["mf_is_limit_like"]
    features["mf_growth_ret_5"] = features["mf_ret_5"]
    features["mf_growth_ret_20"] = features["mf_ret_20"]

    acceptance_score = (
        2.4 * np.nan_to_num(finite_clip(returns[3], -0.08, 0.50), nan=0.0)
        + 1.8 * np.nan_to_num(finite_clip(returns[5], -0.10, 0.70), nan=0.0)
        + 0.9 * np.nan_to_num(finite_clip(returns[20], -0.15, 1.10), nan=0.0)
        + np.nan_to_num(finite_clip(features["close_pos"], 0.0, 1.0), nan=0.0)
        + 0.45 * np.nan_to_num(finite_clip(features["body_pct"], -0.5, 1.0), nan=0.0)
        + 0.35 * np.log1p(np.nan_to_num(finite_clip(features["vol_ratio"], 0.0, 8.0), nan=0.0))
        - 0.70 * np.nan_to_num(finite_clip(features["upper_shadow_pct"], 0.0, 1.0), nan=0.0)
        - 0.25 * np.nan_to_num(finite_clip(features["gap_pct"], 0.0, 0.12), nan=0.0)
    )
    features["mf_acceptance_score"] = np.where(
        np.isfinite(acceptance_score), acceptance_score, -1.0e9
    )
    if source_profile == "opening":
        candidate_priority = (
            1.50 * np.nan_to_num(finite_clip(features["intraday_ret"], -0.05, 0.20), nan=0.0)
            - 0.80 * np.nan_to_num(finite_clip(features["gap_pct"], -0.12, 0.05), nan=0.0)
            + 0.40 * np.nan_to_num(finite_clip(features["close_pos"], 0.0, 1.0), nan=0.0)
            + 0.20 * np.nan_to_num(finite_clip(returns[20], -0.30, 0.80), nan=0.0)
        )
        features["candidate_priority"] = np.where(
            np.isfinite(candidate_priority), candidate_priority, -1.0e9
        )
    else:
        features["candidate_priority"] = np.where(np.isfinite(returns[1]), returns[1], -1.0e9)

    if source_profile == "shock":
        features["body_pct"] = features["body_pct_abs"]
        features["shock_ret"] = stock_shift(returns[1], stock_ids, 1)
        features["shock_range"] = stock_shift(features["range_pct"], stock_ids, 1)
        features["shock_vol"] = stock_shift(features["vol_ratio"], stock_ids, 1)
        features["shock_low_dev"] = stock_shift(features["low_dev20"], stock_ids, 1)
        features["shock_close_pos"] = stock_shift(features["close_pos"], stock_ids, 1)
        features["shock_high"] = stock_shift(high, stock_ids, 1)
        features["shock_low"] = stock_shift(low, stock_ids, 1)
        reclaim_strength = finite_clip(safe_divide(close, features["shock_high"]) - 1.0, -0.08, 0.10)
        shock_depth = finite_clip(-features["shock_ret"], 0.0, 0.08)
        trend_score = finite_clip(safe_divide(moving_averages[20], moving_averages[60]) - 1.0, -0.08, 0.25)
        rebound_body = finite_clip(features["intraday_ret"], -0.04, 0.12)
        close_quality = finite_clip(features["close_pos"], 0.0, 1.0)
        vol_score = finite_clip(features["vol_ratio"] - 1.0, -0.5, 3.0)
        anti_extension = -finite_clip(returns[5], 0.0, 0.22)
        score = (
            reclaim_strength + 0.9 * shock_depth + 0.9 * trend_score
            + 0.8 * rebound_body + 0.7 * close_quality + 0.35 * vol_score
            + 0.35 * anti_extension
        )
        features["score"] = np.where(np.isfinite(score), score, -1.0e9)

    if source_profile == "post_burst":
        high20 = features["high20_prev"]
        high60 = features["high60_prev"]
        burst_seed = (
            (returns[1] >= 0.085) & (returns[1] <= 0.19)
            & (features["close_pos"] >= 0.70)
            & (features["upper_shadow_pct"] <= 0.28)
            & (features["vol_ratio"] >= 1.00)
            & (features["amount_ma20"] >= 3000.0)
        )
        features["burst_seed"] = burst_seed.astype(np.float64)
        seed_recent = stock_rolling(
            stock_shift(features["burst_seed"], stock_ids, 1),
            stock_ids,
            5,
            min_periods=1,
            mode="max",
        )
        features["seed_lookback"] = (seed_recent > 0.0).astype(np.float64)
        for name, source in (
            ("seed_ret_1", returns[1]),
            ("seed_ret_3", returns[3]),
            ("seed_ret_5", returns[5]),
            ("seed_close_pos", features["close_pos"]),
            ("seed_vol_ratio", features["vol_ratio"]),
        ):
            seeded = np.where(burst_seed > 0.0, source, np.nan)
            features[name] = stock_rolling(
                stock_shift(seeded, stock_ids, 1),
                stock_ids,
                5,
                min_periods=1,
                mode="max",
            )
        features["dev_ma5"] = safe_divide(close, moving_averages[5]) - 1.0
        features["dev_ma10"] = safe_divide(close, moving_averages[10]) - 1.0
        features["dev_ma20"] = safe_divide(close, moving_averages[20]) - 1.0
        features["ma5_slope3"] = stock_pct_change(moving_averages[5], stock_ids, 3)
        features["ma10_slope5"] = stock_pct_change(moving_averages[10], stock_ids, 5)
        features["high_prox20"] = safe_divide(close, high20) - 1.0
        features["high_prox60"] = safe_divide(close, high60) - 1.0
        features["pullback20"] = features["high_prox20"]
        features["pullback60"] = features["high_prox60"]
        amount5 = stock_rolling(amount, stock_ids, 5)
        features["amount_ratio_5_20"] = safe_divide(amount5, amount_20)
        range_ma5 = stock_rolling(features["range_pct"], stock_ids, 5)
        features["range_ma5"] = range_ma5
        features["quiet_ratio"] = safe_divide(features["range_pct"], range_ma5)
        features["seed_power"] = (
            3.0 * finite_clip(features["seed_ret_1"], 0.0, 0.20)
            + 1.5 * finite_clip(features["seed_ret_3"], 0.0, 0.45)
            + 1.0 * finite_clip(features["seed_ret_5"], 0.0, 0.70)
            + 0.6 * finite_clip(features["seed_close_pos"], 0.0, 1.0)
            + 0.3 * np.log1p(finite_clip(features["seed_vol_ratio"], 0.0, 8.0))
        )
        features["flag_quality"] = (
            1.4 * finite_clip(features["close_pos"], 0.0, 1.0)
            - finite_clip(features["upper_shadow_pct"], 0.0, 1.0)
            - 2.5 * finite_clip(features["range_pct"], 0.0, 0.12)
            - 0.25 * finite_clip(features["vol_ratio"], 0.0, 4.0)
            + 0.9 * finite_clip(features["dev_ma10"], -0.08, 0.20)
            + 0.8 * finite_clip(features["ma5_slope3"], -0.08, 0.12)
        )
        features["pbqr_score_xs"] = (
            1.35 * np.nan_to_num(features["seed_power"], nan=0.0)
            + 1.20 * np.nan_to_num(features["flag_quality"], nan=0.0)
            + 0.85 * np.nan_to_num(finite_clip(returns[20], -0.10, 0.90), nan=0.0)
            + 0.45 * np.nan_to_num(finite_clip(returns[60], -0.20, 1.80), nan=0.0)
            - 0.25 * np.nan_to_num(finite_clip(features["amount_ratio"], 0.0, 6.0), nan=0.0)
        )
        features["burst_score_xs"] = (
            5.0 * np.nan_to_num(finite_clip(returns[1], 0.0, 0.20), nan=0.0)
            + 2.5 * np.nan_to_num(finite_clip(returns[3], -0.05, 0.55), nan=0.0)
            + 1.8 * np.nan_to_num(finite_clip(returns[5], -0.05, 0.80), nan=0.0)
            + 0.9 * np.nan_to_num(finite_clip(returns[20], -0.10, 1.20), nan=0.0)
            + 0.9 * np.nan_to_num(finite_clip(features["close_pos"], 0.0, 1.0), nan=0.0)
            + 0.35 * np.log1p(np.nan_to_num(finite_clip(features["vol_ratio"], 0.0, 8.0), nan=0.0))
            - 0.6 * np.nan_to_num(finite_clip(features["upper_shadow_pct"], 0.0, 1.0), nan=0.0)
        )

    if source_profile in {"growth", "acceptance", "post_burst"}:
        codes = np.asarray(values["stock_code"]).astype(str)
        growth = np.logical_or.reduce(
            [np.char.startswith(codes, prefix) for prefix in ("300", "301", "688")]
        )
        for name in ("mf_growth_is_up", "mf_growth_is_strong", "mf_growth_is_limit_like", "mf_growth_ret_5", "mf_growth_ret_20"):
            features[name] = np.where(growth, features[name], np.nan)
    return {name: features[name] for name in output_names}


def make_standard_ohlcv_feature_graph(
    *,
    kernel_id: str,
    output_names: Sequence[str],
    source_profile: str = "none",
    lookback: int = 120,
    range_denominator: str = "close",
) -> FeatureGraph:
    names = tuple(str(name) for name in output_names)
    builder = partial(
        _standard_ohlcv_features,
        output_names=names,
        source_profile=str(source_profile),
        range_denominator=str(range_denominator),
    )
    return make_native_stock_feature_graph(
        kernel_id=kernel_id,
        input_names=_native_input_names(names),
        output_names=names,
        builder=builder,
        lookback=int(lookback),
        warmup=int(lookback),
    )


def make_shock_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return make_standard_ohlcv_feature_graph(
        kernel_id=kernel_id,
        output_names=SHOCK_OUTPUTS,
        source_profile="shock",
        lookback=120,
        range_denominator="close",
    )


def make_post_burst_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return make_standard_ohlcv_feature_graph(
        kernel_id=kernel_id,
        output_names=POST_BURST_OUTPUTS,
        source_profile="post_burst",
        lookback=120,
        range_denominator="prev_close",
    )


from .native_strategy_bulk_profiles import build_bulk_rsi_signals, make_bulk_rsi_feature_graph  # noqa: E402
from .native_strategy_cross_section_profiles import (  # noqa: E402
    ACCELERATION_DATE_OUTPUTS,
    ACCELERATION_STOCK_OUTPUTS,
    BREADTH_ROTATION_DATE_OUTPUTS,
    BREADTH_ROTATION_STOCK_OUTPUTS,
    COMPRESSION_OUTPUTS,
    COMPRESSION_STOCK_OUTPUTS,
    INTRADAY_DATE_OUTPUTS,
    INTRADAY_STOCK_OUTPUTS,
    TREND_REPAIR_DATE_OUTPUTS,
    TREND_REPAIR_STOCK_OUTPUTS,
    configure_standard_feature_builder,
    make_acceleration_feature_graph,
    make_breadth_rotation_feature_graph,
    make_compression_feature_graph,
    make_intraday_feature_graph,
    make_trend_repair_feature_graph,
)

configure_standard_feature_builder(_standard_ohlcv_features)


__all__ = [
    "ACCELERATION_DATE_OUTPUTS",
    "ACCELERATION_STOCK_OUTPUTS",
    "ACCEPTANCE_OUTPUTS",
    "BREADTH_ROTATION_DATE_OUTPUTS",
    "BREADTH_ROTATION_STOCK_OUTPUTS",
    "COMMON_2021_OPENING_OUTPUTS",
    "COMMON_2021_OUTPUTS",
    "COMPRESSION_OUTPUTS",
    "COMPRESSION_STOCK_OUTPUTS",
    "FRESH_OUTPUTS",
    "INTRADAY_DATE_OUTPUTS",
    "INTRADAY_STOCK_OUTPUTS",
    "POST_BURST_OUTPUTS",
    "SHOCK_OUTPUTS",
    "TREND_REPAIR_DATE_OUTPUTS",
    "TREND_REPAIR_STOCK_OUTPUTS",
    "TREND_OUTPUTS",
    "TREND_MOMENTUM_OUTPUTS",
    "make_acceleration_feature_graph",
    "make_breadth_rotation_feature_graph",
    "build_bulk_rsi_signals",
    "make_intraday_feature_graph",
    "make_bulk_rsi_feature_graph",
    "make_compression_feature_graph",
    "make_post_burst_feature_graph",
    "make_shock_feature_graph",
    "make_standard_ohlcv_feature_graph",
    "make_trend_repair_feature_graph",
]
