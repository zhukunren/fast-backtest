"""Reusable native feature profiles for migrated strategy families."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial

import numpy as np

from core.array_ops import prefix_mask_by_offsets
from strategies.api import SharedFeatureGraph as FeatureGraph
from strategies.native_feature_runtime import (
    finite_clip,
    make_native_stock_feature_graph,
    safe_divide,
    stock_pct_change,
    stock_rolling,
    stock_shift,
)

_STANDARD_RETURNS = (1, 2, 3, 5, 8, 10, 20, 60, 120)
_STANDARD_MA_WINDOWS = (5, 10, 13, 20, 55, 60, 120)

COMMON_2021_OUTPUTS = (
    "ret_1",
    "ret_5",
    "ret_10",
    "ret_20",
    "ret_60",
    "ret_120",
    "ma5",
    "ma10",
    "ma20",
    "amount_base_20",
    "volume_base_20",
    "volume_ratio",
    "ma5_10",
    "gap_pct",
    "intraday_ret",
    "close_pos",
    "candidate_priority",
    "mf_is_up",
    "mf_gap",
    "mf_intraday_ret",
    "mf_ret_20",
    "mf_close_pos",
)
COMMON_2021_OPENING_OUTPUTS = (
    "ret_1",
    "ret_5",
    "ret_20",
    "gap_pct",
    "intraday_ret",
    "close_pos",
    "lower_shadow_pct",
    "volume_base_20",
    "amount_base_20",
    "volume_ratio",
    "candidate_priority",
    "mf_volume_ratio",
    "mf_ret_20",
    "mf_ret_1",
    "mf_is_limit_like",
    "mf_gap",
    "mf_close_pos",
    "mf_ret_5",
)
ACCEPTANCE_OUTPUTS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "vol_ma20",
    "amount_ma20",
    "vol_ratio",
    "amount_ratio",
    "ma20_slope5",
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "gap_pct",
    "intraday_ret",
    "mf_acceptance_score",
    "mf_growth_is_up",
    "mf_growth_is_strong",
    "mf_growth_is_limit_like",
    "mf_growth_ret_5",
    "mf_growth_ret_20",
)
TREND_OUTPUTS = (
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma_fast",
    "ma_mid",
    "ma_slow",
    "ma20",
    "ma60",
    "high_20_prior",
    "vol_ma_20",
    "vol_ma_30",
    "vol_ratio20",
    "vol_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "body_pct_abs",
    "lower_shadow_pct",
    "upper_shadow_pct",
)
TREND_MOMENTUM_OUTPUTS = (
    "ma_fast",
    "ma_mid",
    "ma_slow",
    "ret_1",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "vol_ma_30",
    "vol_ratio",
    "ma_fast_slope",
    "range_pct",
    "body_pct",
    "lower_shadow_pct",
    "upper_shadow_pct",
    "close_pos",
    "rsi_6",
)

FRESH_OUTPUTS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "high_20_prior",
    "vol_ma_20",
    "vol_ratio",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
)
SHOCK_OUTPUTS = (
    "prev_close",
    "ma10",
    "ma20",
    "ma60",
    "ma120",
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_20",
    "ret_60",
    "gap_pct",
    "intraday_ret",
    "dev20",
    "low_dev20",
    "vol_ma20",
    "vol_ratio",
    "range_pct",
    "close_pos",
    "upper_shadow_pct",
    "body_pct",
    "shock_ret",
    "shock_range",
    "shock_vol",
    "shock_low_dev",
    "shock_close_pos",
    "shock_high",
    "shock_low",
    "score",
)
POST_BURST_OUTPUTS = (
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "ma5",
    "ma10",
    "ma20",
    "ma60",
    "ma120",
    "high20_prev",
    "high60_prev",
    "vol_ma20",
    "amount_ma20",
    "vol_ratio",
    "amount_ratio",
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "lower_shadow_pct",
    "burst_seed",
    "seed_lookback",
    "seed_ret_1",
    "seed_ret_3",
    "seed_ret_5",
    "seed_close_pos",
    "seed_vol_ratio",
    "mf_growth_is_up",
    "mf_growth_is_strong",
    "mf_growth_is_limit_like",
    "mf_growth_ret_5",
    "mf_growth_ret_20",
    "gap_pct",
    "dev_ma5",
    "dev_ma10",
    "dev_ma20",
    "ma5_slope3",
    "ma10_slope5",
    "high_prox20",
    "high_prox60",
    "pullback20",
    "pullback60",
    "amount_ratio_5_20",
    "range_ma5",
    "quiet_ratio",
    "seed_power",
    "flag_quality",
    "pbqr_score_xs",
    "burst_score_xs",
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


class _FeatureValues(dict):
    """Resolve each requested formula once within a single kernel invocation."""

    def __getitem__(self, name):
        value = super().__getitem__(name)
        if callable(value):
            value = value()
            self[name] = value
        return value

    def alias(self, name, source):
        self[name] = lambda: self[source]


def _finite_score(values: np.ndarray) -> np.ndarray:
    return np.where(np.isfinite(values), values, -1.0e9)


def _rsi_from_averages(average_gain: object, average_loss: object) -> np.ndarray:
    """Match the legacy Pandas division semantics used by the RSI feature."""
    with np.errstate(divide="ignore", invalid="ignore"):
        relative = np.divide(average_gain, average_loss)
        return 100.0 - np.divide(100.0, 1.0 + relative)


def _standard_ohlcv_features(
    values: Mapping[str, np.ndarray],
    stock_ids: np.ndarray,
    *,
    output_names: Sequence[str],
    source_profile: str,
    range_denominator: str,
) -> Mapping[str, object]:
    """Materialize only requested outputs and their shared dependencies."""
    close = np.asarray(values["close"], dtype=np.float64)
    open_ = np.asarray(values["open"], dtype=np.float64)
    high = np.asarray(values["high"], dtype=np.float64)
    low = np.asarray(values["low"], dtype=np.float64)
    volume = np.asarray(values["volume"], dtype=np.float64)
    stock_ids = np.asarray(stock_ids, dtype=np.int64)
    f = _FeatureValues()
    for horizon in _STANDARD_RETURNS:
        f[f"ret_{horizon}"] = lambda horizon=horizon: stock_pct_change(close, stock_ids, horizon)
    for window in _STANDARD_MA_WINDOWS:
        f[f"ma{window}"] = lambda window=window: stock_rolling(close, stock_ids, window)
    f.update(
        {
            "_amount": lambda: np.asarray(values.get("amount", np.full(len(close), np.nan)), dtype=np.float64),
            "prev_close": lambda: stock_shift(close, stock_ids, 1),
            "prev_ret_1": lambda: stock_shift(f["ret_1"], stock_ids, 1),
            "ma5_10": lambda: safe_divide(f["ma5"], f["ma10"]) - 1.0,
            "ma20_slope5": lambda: stock_pct_change(f["ma20"], stock_ids, 5),
            "ma_fast_slope": lambda: f["ma20"] - stock_shift(f["ma20"], stock_ids, 3),
            "ma55_slope": lambda: f["ma55"] - stock_shift(f["ma55"], stock_ids, 5),
            "vol_ma20": lambda: stock_rolling(volume, stock_ids, 20),
            "vol_ma30": lambda: stock_rolling(volume, stock_ids, 30),
            "amount_ma20": lambda: stock_rolling(f["_amount"], stock_ids, 20),
            "volume_base_20": lambda: stock_rolling(stock_shift(volume, stock_ids, 1), stock_ids, 20),
            "amount_base_20": lambda: stock_rolling(stock_shift(f["_amount"], stock_ids, 1), stock_ids, 20),
            "vol_ratio20": lambda: safe_divide(volume, f["vol_ma20"]),
            "vol_ratio": lambda: safe_divide(volume, f["vol_ma30"]),
            "volume_ratio": lambda: safe_divide(volume, f["volume_base_20"]),
            "amount_ratio": lambda: safe_divide(f["_amount"], f["amount_ma20"]),
            "_candle_range": lambda: high - low,
            "_candle_range_safe": lambda: np.where(f["_candle_range"] == 0.0, np.nan, f["_candle_range"]),
            "_body": lambda: close - open_,
            "_lower_shadow": lambda: np.maximum(np.minimum(open_, close) - low, 0.0),
            "_upper_shadow": lambda: np.maximum(high - np.maximum(open_, close), 0.0),
            "range_pct": lambda: safe_divide(
                high - low, f["prev_close"] if range_denominator == "prev_close" else close
            ),
            "gap_pct": lambda: safe_divide(open_, f["prev_close"]) - 1.0,
            "intraday_ret": lambda: safe_divide(close, open_) - 1.0,
            "close_pos": lambda: safe_divide(close - low, f["_candle_range_safe"]),
            "_signed_body_pct": lambda: safe_divide(f["_body"], f["_candle_range_safe"]),
            "body_pct_abs": lambda: safe_divide(np.abs(f["_body"]), f["_candle_range_safe"]),
            "lower_shadow_pct": lambda: safe_divide(f["_lower_shadow"], f["_candle_range_safe"]),
            "upper_shadow_pct": lambda: safe_divide(f["_upper_shadow"], f["_candle_range_safe"]),
            "high_20_prior": lambda: stock_rolling(stock_shift(high, stock_ids, 1), stock_ids, 20, mode="max"),
            "high60_prev": lambda: stock_rolling(stock_shift(high, stock_ids, 1), stock_ids, 60, mode="max"),
            "prior_low5": lambda: stock_rolling(stock_shift(low, stock_ids, 1), stock_ids, 5, mode="min"),
            "prior_bottom": lambda: stock_rolling(stock_shift(low, stock_ids, 1), stock_ids, 20, mode="min"),
            "range_width20": lambda: safe_divide(f["high_20_prior"], f["prior_bottom"]) - 1.0,
            "breakout_distance": lambda: safe_divide(close, f["high_20_prior"]) - 1.0,
            "realized_vol10": lambda: stock_rolling(f["prev_ret_1"], stock_ids, 10, mode="std"),
            "_delta": lambda: close - f["prev_close"],
            "_average_gain": lambda: stock_rolling(np.maximum(f["_delta"], 0.0), stock_ids, 6),
            "_average_loss": lambda: stock_rolling(np.maximum(-f["_delta"], 0.0), stock_ids, 6),
            "rsi_6": lambda: _rsi_from_averages(f["_average_gain"], f["_average_loss"]),
            "dev20": lambda: safe_divide(close, f["ma20"]) - 1.0,
            "low_dev20": lambda: safe_divide(low, f["ma20"]) - 1.0,
            "mf_is_up": lambda: (f["ret_1"] > 0.0).astype(np.float64),
            "mf_is_limit_like": lambda: (f["ret_1"] > 0.095).astype(np.float64),
            "_is_strong": lambda: (f["ret_1"] > 0.05).astype(np.float64),
            "mf_acceptance_score": lambda: _finite_score(
                2.4 * np.nan_to_num(finite_clip(f["ret_3"], -0.08, 0.50), nan=0.0)
                + 1.8 * np.nan_to_num(finite_clip(f["ret_5"], -0.10, 0.70), nan=0.0)
                + 0.9 * np.nan_to_num(finite_clip(f["ret_20"], -0.15, 1.10), nan=0.0)
                + np.nan_to_num(finite_clip(f["close_pos"], 0.0, 1.0), nan=0.0)
                + 0.45
                * np.nan_to_num(
                    finite_clip(
                        f["body_pct_abs"] if source_profile == "momentum" else f["_signed_body_pct"], -0.5, 1.0
                    ),
                    nan=0.0,
                )
                + 0.35 * np.log1p(np.nan_to_num(finite_clip(f["vol_ratio"], 0.0, 8.0), nan=0.0))
                - 0.70 * np.nan_to_num(finite_clip(f["upper_shadow_pct"], 0.0, 1.0), nan=0.0)
                - 0.25 * np.nan_to_num(finite_clip(f["gap_pct"], 0.0, 0.12), nan=0.0)
            ),
            "candidate_priority": lambda: _finite_score(f["ret_1"]),
        }
    )
    for name, source in {
        "ret1": "ret_1",
        "mom5": "ret_5",
        "ma_fast": "ma20",
        "ma_mid": "ma60",
        "ma_slow": "ma120",
        "vol_ma_20": "vol_ma20",
        "vol_ma_30": "vol_ma30",
        "amount_base20": "amount_base_20",
        "amount_floor": "amount_base_20",
        "volume_multiple": "volume_ratio",
        "opening_gap": "gap_pct",
        "intraday_change": "intraday_ret",
        "close_position": "close_pos",
        "close_location": "close_pos",
        "body_pct": "body_pct_abs" if source_profile in {"momentum", "shock"} else "_signed_body_pct",
        "high20_prev": "high_20_prior",
        "prior_top": "high_20_prior",
        "range_envelope": "range_width20",
        "envelope": "range_width20",
        "quietness": "realized_vol10",
        "mf_volume_ratio": "volume_ratio",
        "mf_ret_1": "ret_1",
        "mf_ret_5": "ret_5",
        "mf_ret_20": "ret_20",
        "mf_gap": "gap_pct",
        "mf_close_pos": "close_pos",
        "mf_intraday_ret": "intraday_ret",
    }.items():
        f.alias(name, source)
    if source_profile in {"acceptance", "growth", "shock", "post_burst", "fresh"}:
        f.alias("vol_ratio", "vol_ratio20")
    if source_profile == "opening":
        f["candidate_priority"] = lambda: _finite_score(
            1.50 * np.nan_to_num(finite_clip(f["intraday_ret"], -0.05, 0.20), nan=0.0)
            - 0.80 * np.nan_to_num(finite_clip(f["gap_pct"], -0.12, 0.05), nan=0.0)
            + 0.40 * np.nan_to_num(finite_clip(f["close_pos"], 0.0, 1.0), nan=0.0)
            + 0.20 * np.nan_to_num(finite_clip(f["ret_20"], -0.30, 0.80), nan=0.0)
        )
    if source_profile == "shock":
        for name, source in {
            "shock_ret": "ret_1",
            "shock_range": "range_pct",
            "shock_vol": "vol_ratio",
            "shock_low_dev": "low_dev20",
            "shock_close_pos": "close_pos",
        }.items():
            f[name] = lambda source=source: stock_shift(f[source], stock_ids, 1)
        f["shock_high"] = lambda: stock_shift(high, stock_ids, 1)
        f["shock_low"] = lambda: stock_shift(low, stock_ids, 1)
        f["score"] = lambda: _finite_score(
            finite_clip(safe_divide(close, f["shock_high"]) - 1.0, -0.08, 0.10)
            + 0.9 * finite_clip(-f["shock_ret"], 0.0, 0.08)
            + 0.9 * finite_clip(safe_divide(f["ma20"], f["ma60"]) - 1.0, -0.08, 0.25)
            + 0.8 * finite_clip(f["intraday_ret"], -0.04, 0.12)
            + 0.7 * finite_clip(f["close_pos"], 0.0, 1.0)
            + 0.35 * finite_clip(f["vol_ratio"] - 1.0, -0.5, 3.0)
            + 0.35 * -finite_clip(f["ret_5"], 0.0, 0.22)
        )
    if source_profile == "post_burst":
        f.update(
            {
                "burst_seed": lambda: (
                    (f["ret_1"] >= 0.085)
                    & (f["ret_1"] <= 0.19)
                    & (f["close_pos"] >= 0.70)
                    & (f["upper_shadow_pct"] <= 0.28)
                    & (f["vol_ratio"] >= 1.00)
                    & (f["amount_ma20"] >= 3000.0)
                ).astype(np.float64),
                "seed_lookback": lambda: (
                    stock_rolling(stock_shift(f["burst_seed"], stock_ids, 1), stock_ids, 5, min_periods=1, mode="max")
                    > 0.0
                ).astype(np.float64),
                "dev_ma5": lambda: safe_divide(close, f["ma5"]) - 1.0,
                "dev_ma10": lambda: safe_divide(close, f["ma10"]) - 1.0,
                "dev_ma20": lambda: safe_divide(close, f["ma20"]) - 1.0,
                "ma5_slope3": lambda: stock_pct_change(f["ma5"], stock_ids, 3),
                "ma10_slope5": lambda: stock_pct_change(f["ma10"], stock_ids, 5),
                "high_prox20": lambda: safe_divide(close, f["high20_prev"]) - 1.0,
                "high_prox60": lambda: safe_divide(close, f["high60_prev"]) - 1.0,
                "amount_ratio_5_20": lambda: safe_divide(stock_rolling(f["_amount"], stock_ids, 5), f["amount_ma20"]),
                "range_ma5": lambda: stock_rolling(f["range_pct"], stock_ids, 5),
                "quiet_ratio": lambda: safe_divide(f["range_pct"], f["range_ma5"]),
                "seed_power": lambda: (
                    3.0 * finite_clip(f["seed_ret_1"], 0.0, 0.20)
                    + 1.5 * finite_clip(f["seed_ret_3"], 0.0, 0.45)
                    + 1.0 * finite_clip(f["seed_ret_5"], 0.0, 0.70)
                    + 0.6 * finite_clip(f["seed_close_pos"], 0.0, 1.0)
                    + 0.3 * np.log1p(finite_clip(f["seed_vol_ratio"], 0.0, 8.0))
                ),
                "flag_quality": lambda: (
                    1.4 * finite_clip(f["close_pos"], 0.0, 1.0)
                    - finite_clip(f["upper_shadow_pct"], 0.0, 1.0)
                    - 2.5 * finite_clip(f["range_pct"], 0.0, 0.12)
                    - 0.25 * finite_clip(f["vol_ratio"], 0.0, 4.0)
                    + 0.9 * finite_clip(f["dev_ma10"], -0.08, 0.20)
                    + 0.8 * finite_clip(f["ma5_slope3"], -0.08, 0.12)
                ),
                "pbqr_score_xs": lambda: (
                    1.35 * np.nan_to_num(f["seed_power"], nan=0.0)
                    + 1.20 * np.nan_to_num(f["flag_quality"], nan=0.0)
                    + 0.85 * np.nan_to_num(finite_clip(f["ret_20"], -0.10, 0.90), nan=0.0)
                    + 0.45 * np.nan_to_num(finite_clip(f["ret_60"], -0.20, 1.80), nan=0.0)
                    - 0.25 * np.nan_to_num(finite_clip(f["amount_ratio"], 0.0, 6.0), nan=0.0)
                ),
                "burst_score_xs": lambda: (
                    5.0 * np.nan_to_num(finite_clip(f["ret_1"], 0.0, 0.20), nan=0.0)
                    + 2.5 * np.nan_to_num(finite_clip(f["ret_3"], -0.05, 0.55), nan=0.0)
                    + 1.8 * np.nan_to_num(finite_clip(f["ret_5"], -0.05, 0.80), nan=0.0)
                    + 0.9 * np.nan_to_num(finite_clip(f["ret_20"], -0.10, 1.20), nan=0.0)
                    + 0.9 * np.nan_to_num(finite_clip(f["close_pos"], 0.0, 1.0), nan=0.0)
                    + 0.35 * np.log1p(np.nan_to_num(finite_clip(f["vol_ratio"], 0.0, 8.0), nan=0.0))
                    - 0.6 * np.nan_to_num(finite_clip(f["upper_shadow_pct"], 0.0, 1.0), nan=0.0)
                ),
            }
        )
        for name, source in {
            "seed_ret_1": "ret_1",
            "seed_ret_3": "ret_3",
            "seed_ret_5": "ret_5",
            "seed_close_pos": "close_pos",
            "seed_vol_ratio": "vol_ratio",
        }.items():
            f[name] = lambda source=source: stock_rolling(
                stock_shift(np.where(f["burst_seed"] > 0.0, f[source], np.nan), stock_ids, 1),
                stock_ids,
                5,
                min_periods=1,
                mode="max",
            )
        f.alias("pullback20", "high_prox20")
        f.alias("pullback60", "high_prox60")
    f["_growth"] = lambda: prefix_mask_by_offsets(np.asarray(values["stock_code"]), stock_ids, ("300", "301", "688"))
    for name, source in {
        "mf_growth_is_up": "mf_is_up",
        "mf_growth_is_strong": "_is_strong",
        "mf_growth_is_limit_like": "mf_is_limit_like",
        "mf_growth_ret_5": "mf_ret_5",
        "mf_growth_ret_20": "mf_ret_20",
    }.items():
        if source_profile in {"growth", "acceptance", "post_burst"}:
            f[name] = lambda source=source: np.where(f["_growth"], f[source], np.nan)
        else:
            f.alias(name, source)
    try:
        return {name: f[name] for name in output_names}
    finally:
        # Formula closures refer to this mapping. Break the cycle immediately
        # so unused scratch arrays do not wait for cyclic garbage collection.
        f.clear()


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
        kernel_id=kernel_id, output_names=SHOCK_OUTPUTS, source_profile="shock", lookback=120, range_denominator="close"
    )


def make_post_burst_feature_graph(*, kernel_id: str) -> FeatureGraph:
    return make_standard_ohlcv_feature_graph(
        kernel_id=kernel_id,
        output_names=POST_BURST_OUTPUTS,
        source_profile="post_burst",
        lookback=120,
        range_denominator="prev_close",
    )


from .bulk_profiles import build_bulk_rsi_signals, make_bulk_rsi_feature_graph  # noqa: E402
from .cross_section_profiles import (  # noqa: E402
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
