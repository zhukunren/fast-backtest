from __future__ import annotations

import os
from collections.abc import Mapping as _local_profiles_Mapping
from collections.abc import Sequence as _local_profiles_Sequence
from functools import partial as _local_profiles_partial

import numpy as _local_profiles_np
import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.array_ops import prefix_mask_by_offsets as _local_profiles_prefix_mask_by_offsets
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from data.timing_readers import read_index_for_timing
from strategies.api import (
    PANEL_SORTED_ATTR,
    BaseStrategy,
    compute_feature_batch,
    compute_signal_batch,
    resolve_backtest_window,
)
from strategies.api import SharedFeatureGraph as _local_profiles_FeatureGraph
from strategies.api import finite_clip as _local_profiles_finite_clip
from strategies.api import make_native_stock_feature_graph as _local_profiles_make_native_stock_feature_graph
from strategies.api import safe_divide as _local_profiles_safe_divide
from strategies.api import stock_pct_change as _local_profiles_stock_pct_change
from strategies.api import stock_rolling as _local_profiles_stock_rolling
from strategies.api import stock_shift as _local_profiles_stock_shift

# Strategy-owned formulas; no cross-strategy imports or feature state.
_local_profiles_TREND_OUTPUTS = (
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


class _LocalFeatureValues(dict):
    """Resolve each requested formula once within a single kernel invocation."""

    def __getitem__(self, name):
        value = super().__getitem__(name)
        if callable(value):
            value = value()
            self[name] = value
        return value

    def alias(self, name, source):
        self[name] = lambda: self[source]


_local_profiles_STANDARD_RETURNS = (1, 2, 3, 5, 8, 10, 20, 60, 120)


_local_profiles_STANDARD_MA_WINDOWS = (5, 10, 13, 20, 55, 60, 120)


def _local_profiles_rsi_from_averages(average_gain: object, average_loss: object) -> _local_profiles_np.ndarray:
    """Match the legacy Pandas division semantics used by the RSI feature."""
    with _local_profiles_np.errstate(divide="ignore", invalid="ignore"):
        relative = _local_profiles_np.divide(average_gain, average_loss)
        return 100.0 - _local_profiles_np.divide(100.0, 1.0 + relative)


def _local_profiles_finite_score(values: _local_profiles_np.ndarray) -> _local_profiles_np.ndarray:
    return _local_profiles_np.where(_local_profiles_np.isfinite(values), values, -1000000000.0)


def _local_profiles_standard_ohlcv_features(
    values: _local_profiles_Mapping[str, _local_profiles_np.ndarray],
    stock_ids: _local_profiles_np.ndarray,
    *,
    output_names: _local_profiles_Sequence[str],
    source_profile: str,
    range_denominator: str,
) -> _local_profiles_Mapping[str, object]:
    """Materialize only requested outputs and their shared dependencies."""
    close = _local_profiles_np.asarray(values["close"], dtype=_local_profiles_np.float64)
    open_ = _local_profiles_np.asarray(values["open"], dtype=_local_profiles_np.float64)
    high = _local_profiles_np.asarray(values["high"], dtype=_local_profiles_np.float64)
    low = _local_profiles_np.asarray(values["low"], dtype=_local_profiles_np.float64)
    volume = _local_profiles_np.asarray(values["volume"], dtype=_local_profiles_np.float64)
    stock_ids = _local_profiles_np.asarray(stock_ids, dtype=_local_profiles_np.int64)
    f = _LocalFeatureValues()
    for horizon in _local_profiles_STANDARD_RETURNS:
        f[f"ret_{horizon}"] = lambda horizon=horizon: _local_profiles_stock_pct_change(close, stock_ids, horizon)
    for window in _local_profiles_STANDARD_MA_WINDOWS:
        f[f"ma{window}"] = lambda window=window: _local_profiles_stock_rolling(close, stock_ids, window)
    f.update(
        {
            "_amount": lambda: _local_profiles_np.asarray(
                values.get("amount", _local_profiles_np.full(len(close), _local_profiles_np.nan)),
                dtype=_local_profiles_np.float64,
            ),
            "prev_close": lambda: _local_profiles_stock_shift(close, stock_ids, 1),
            "prev_ret_1": lambda: _local_profiles_stock_shift(f["ret_1"], stock_ids, 1),
            "ma5_10": lambda: _local_profiles_safe_divide(f["ma5"], f["ma10"]) - 1.0,
            "ma20_slope5": lambda: _local_profiles_stock_pct_change(f["ma20"], stock_ids, 5),
            "ma_fast_slope": lambda: f["ma20"] - _local_profiles_stock_shift(f["ma20"], stock_ids, 3),
            "ma55_slope": lambda: f["ma55"] - _local_profiles_stock_shift(f["ma55"], stock_ids, 5),
            "vol_ma20": lambda: _local_profiles_stock_rolling(volume, stock_ids, 20),
            "vol_ma30": lambda: _local_profiles_stock_rolling(volume, stock_ids, 30),
            "amount_ma20": lambda: _local_profiles_stock_rolling(f["_amount"], stock_ids, 20),
            "volume_base_20": lambda: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(volume, stock_ids, 1), stock_ids, 20
            ),
            "amount_base_20": lambda: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(f["_amount"], stock_ids, 1), stock_ids, 20
            ),
            "vol_ratio20": lambda: _local_profiles_safe_divide(volume, f["vol_ma20"]),
            "vol_ratio": lambda: _local_profiles_safe_divide(volume, f["vol_ma30"]),
            "volume_ratio": lambda: _local_profiles_safe_divide(volume, f["volume_base_20"]),
            "amount_ratio": lambda: _local_profiles_safe_divide(f["_amount"], f["amount_ma20"]),
            "_candle_range": lambda: high - low,
            "_candle_range_safe": lambda: _local_profiles_np.where(
                f["_candle_range"] == 0.0, _local_profiles_np.nan, f["_candle_range"]
            ),
            "_body": lambda: close - open_,
            "_lower_shadow": lambda: _local_profiles_np.maximum(_local_profiles_np.minimum(open_, close) - low, 0.0),
            "_upper_shadow": lambda: _local_profiles_np.maximum(high - _local_profiles_np.maximum(open_, close), 0.0),
            "range_pct": lambda: _local_profiles_safe_divide(
                high - low, f["prev_close"] if range_denominator == "prev_close" else close
            ),
            "gap_pct": lambda: _local_profiles_safe_divide(open_, f["prev_close"]) - 1.0,
            "intraday_ret": lambda: _local_profiles_safe_divide(close, open_) - 1.0,
            "close_pos": lambda: _local_profiles_safe_divide(close - low, f["_candle_range_safe"]),
            "_signed_body_pct": lambda: _local_profiles_safe_divide(f["_body"], f["_candle_range_safe"]),
            "body_pct_abs": lambda: _local_profiles_safe_divide(
                _local_profiles_np.abs(f["_body"]), f["_candle_range_safe"]
            ),
            "lower_shadow_pct": lambda: _local_profiles_safe_divide(f["_lower_shadow"], f["_candle_range_safe"]),
            "upper_shadow_pct": lambda: _local_profiles_safe_divide(f["_upper_shadow"], f["_candle_range_safe"]),
            "high_20_prior": lambda: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(high, stock_ids, 1), stock_ids, 20, mode="max"
            ),
            "high60_prev": lambda: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(high, stock_ids, 1), stock_ids, 60, mode="max"
            ),
            "prior_low5": lambda: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(low, stock_ids, 1), stock_ids, 5, mode="min"
            ),
            "prior_bottom": lambda: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(low, stock_ids, 1), stock_ids, 20, mode="min"
            ),
            "range_width20": lambda: _local_profiles_safe_divide(f["high_20_prior"], f["prior_bottom"]) - 1.0,
            "breakout_distance": lambda: _local_profiles_safe_divide(close, f["high_20_prior"]) - 1.0,
            "realized_vol10": lambda: _local_profiles_stock_rolling(f["prev_ret_1"], stock_ids, 10, mode="std"),
            "_delta": lambda: close - f["prev_close"],
            "_average_gain": lambda: _local_profiles_stock_rolling(
                _local_profiles_np.maximum(f["_delta"], 0.0), stock_ids, 6
            ),
            "_average_loss": lambda: _local_profiles_stock_rolling(
                _local_profiles_np.maximum(-f["_delta"], 0.0), stock_ids, 6
            ),
            "rsi_6": lambda: _local_profiles_rsi_from_averages(f["_average_gain"], f["_average_loss"]),
            "dev20": lambda: _local_profiles_safe_divide(close, f["ma20"]) - 1.0,
            "low_dev20": lambda: _local_profiles_safe_divide(low, f["ma20"]) - 1.0,
            "mf_is_up": lambda: (f["ret_1"] > 0.0).astype(_local_profiles_np.float64),
            "mf_is_limit_like": lambda: (f["ret_1"] > 0.095).astype(_local_profiles_np.float64),
            "_is_strong": lambda: (f["ret_1"] > 0.05).astype(_local_profiles_np.float64),
            "mf_acceptance_score": lambda: _local_profiles_finite_score(
                2.4 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_3"], -0.08, 0.5), nan=0.0)
                + 1.8 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_5"], -0.1, 0.7), nan=0.0)
                + 0.9 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_20"], -0.15, 1.1), nan=0.0)
                + _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["close_pos"], 0.0, 1.0), nan=0.0)
                + 0.45
                * _local_profiles_np.nan_to_num(
                    _local_profiles_finite_clip(
                        f["body_pct_abs"] if source_profile == "momentum" else f["_signed_body_pct"], -0.5, 1.0
                    ),
                    nan=0.0,
                )
                + 0.35
                * _local_profiles_np.log1p(
                    _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["vol_ratio"], 0.0, 8.0), nan=0.0)
                )
                - 0.7
                * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["upper_shadow_pct"], 0.0, 1.0), nan=0.0)
                - 0.25 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["gap_pct"], 0.0, 0.12), nan=0.0)
            ),
            "candidate_priority": lambda: _local_profiles_finite_score(f["ret_1"]),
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
        f["candidate_priority"] = lambda: _local_profiles_finite_score(
            1.5 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["intraday_ret"], -0.05, 0.2), nan=0.0)
            - 0.8 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["gap_pct"], -0.12, 0.05), nan=0.0)
            + 0.4 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["close_pos"], 0.0, 1.0), nan=0.0)
            + 0.2 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_20"], -0.3, 0.8), nan=0.0)
        )
    if source_profile == "shock":
        for name, source in {
            "shock_ret": "ret_1",
            "shock_range": "range_pct",
            "shock_vol": "vol_ratio",
            "shock_low_dev": "low_dev20",
            "shock_close_pos": "close_pos",
        }.items():
            f[name] = lambda source=source: _local_profiles_stock_shift(f[source], stock_ids, 1)
        f["shock_high"] = lambda: _local_profiles_stock_shift(high, stock_ids, 1)
        f["shock_low"] = lambda: _local_profiles_stock_shift(low, stock_ids, 1)
        f["score"] = lambda: _local_profiles_finite_score(
            _local_profiles_finite_clip(_local_profiles_safe_divide(close, f["shock_high"]) - 1.0, -0.08, 0.1)
            + 0.9 * _local_profiles_finite_clip(-f["shock_ret"], 0.0, 0.08)
            + 0.9 * _local_profiles_finite_clip(_local_profiles_safe_divide(f["ma20"], f["ma60"]) - 1.0, -0.08, 0.25)
            + 0.8 * _local_profiles_finite_clip(f["intraday_ret"], -0.04, 0.12)
            + 0.7 * _local_profiles_finite_clip(f["close_pos"], 0.0, 1.0)
            + 0.35 * _local_profiles_finite_clip(f["vol_ratio"] - 1.0, -0.5, 3.0)
            + 0.35 * -_local_profiles_finite_clip(f["ret_5"], 0.0, 0.22)
        )
    if source_profile == "post_burst":
        f.update(
            {
                "burst_seed": lambda: (
                    (f["ret_1"] >= 0.085)
                    & (f["ret_1"] <= 0.19)
                    & (f["close_pos"] >= 0.7)
                    & (f["upper_shadow_pct"] <= 0.28)
                    & (f["vol_ratio"] >= 1.0)
                    & (f["amount_ma20"] >= 3000.0)
                ).astype(_local_profiles_np.float64),
                "seed_lookback": lambda: (
                    _local_profiles_stock_rolling(
                        _local_profiles_stock_shift(f["burst_seed"], stock_ids, 1),
                        stock_ids,
                        5,
                        min_periods=1,
                        mode="max",
                    )
                    > 0.0
                ).astype(_local_profiles_np.float64),
                "dev_ma5": lambda: _local_profiles_safe_divide(close, f["ma5"]) - 1.0,
                "dev_ma10": lambda: _local_profiles_safe_divide(close, f["ma10"]) - 1.0,
                "dev_ma20": lambda: _local_profiles_safe_divide(close, f["ma20"]) - 1.0,
                "ma5_slope3": lambda: _local_profiles_stock_pct_change(f["ma5"], stock_ids, 3),
                "ma10_slope5": lambda: _local_profiles_stock_pct_change(f["ma10"], stock_ids, 5),
                "high_prox20": lambda: _local_profiles_safe_divide(close, f["high20_prev"]) - 1.0,
                "high_prox60": lambda: _local_profiles_safe_divide(close, f["high60_prev"]) - 1.0,
                "amount_ratio_5_20": lambda: _local_profiles_safe_divide(
                    _local_profiles_stock_rolling(f["_amount"], stock_ids, 5), f["amount_ma20"]
                ),
                "range_ma5": lambda: _local_profiles_stock_rolling(f["range_pct"], stock_ids, 5),
                "quiet_ratio": lambda: _local_profiles_safe_divide(f["range_pct"], f["range_ma5"]),
                "seed_power": lambda: 3.0 * _local_profiles_finite_clip(f["seed_ret_1"], 0.0, 0.2)
                + 1.5 * _local_profiles_finite_clip(f["seed_ret_3"], 0.0, 0.45)
                + 1.0 * _local_profiles_finite_clip(f["seed_ret_5"], 0.0, 0.7)
                + 0.6 * _local_profiles_finite_clip(f["seed_close_pos"], 0.0, 1.0)
                + 0.3 * _local_profiles_np.log1p(_local_profiles_finite_clip(f["seed_vol_ratio"], 0.0, 8.0)),
                "flag_quality": lambda: 1.4 * _local_profiles_finite_clip(f["close_pos"], 0.0, 1.0)
                - _local_profiles_finite_clip(f["upper_shadow_pct"], 0.0, 1.0)
                - 2.5 * _local_profiles_finite_clip(f["range_pct"], 0.0, 0.12)
                - 0.25 * _local_profiles_finite_clip(f["vol_ratio"], 0.0, 4.0)
                + 0.9 * _local_profiles_finite_clip(f["dev_ma10"], -0.08, 0.2)
                + 0.8 * _local_profiles_finite_clip(f["ma5_slope3"], -0.08, 0.12),
                "pbqr_score_xs": lambda: 1.35 * _local_profiles_np.nan_to_num(f["seed_power"], nan=0.0)
                + 1.2 * _local_profiles_np.nan_to_num(f["flag_quality"], nan=0.0)
                + 0.85 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_20"], -0.1, 0.9), nan=0.0)
                + 0.45 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_60"], -0.2, 1.8), nan=0.0)
                - 0.25
                * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["amount_ratio"], 0.0, 6.0), nan=0.0),
                "burst_score_xs": lambda: 5.0
                * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_1"], 0.0, 0.2), nan=0.0)
                + 2.5 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_3"], -0.05, 0.55), nan=0.0)
                + 1.8 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_5"], -0.05, 0.8), nan=0.0)
                + 0.9 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["ret_20"], -0.1, 1.2), nan=0.0)
                + 0.9 * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["close_pos"], 0.0, 1.0), nan=0.0)
                + 0.35
                * _local_profiles_np.log1p(
                    _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["vol_ratio"], 0.0, 8.0), nan=0.0)
                )
                - 0.6
                * _local_profiles_np.nan_to_num(_local_profiles_finite_clip(f["upper_shadow_pct"], 0.0, 1.0), nan=0.0),
            }
        )
        for name, source in {
            "seed_ret_1": "ret_1",
            "seed_ret_3": "ret_3",
            "seed_ret_5": "ret_5",
            "seed_close_pos": "close_pos",
            "seed_vol_ratio": "vol_ratio",
        }.items():
            f[name] = lambda source=source: _local_profiles_stock_rolling(
                _local_profiles_stock_shift(
                    _local_profiles_np.where(f["burst_seed"] > 0.0, f[source], _local_profiles_np.nan), stock_ids, 1
                ),
                stock_ids,
                5,
                min_periods=1,
                mode="max",
            )
        f.alias("pullback20", "high_prox20")
        f.alias("pullback60", "high_prox60")
    f["_growth"] = lambda: _local_profiles_prefix_mask_by_offsets(
        _local_profiles_np.asarray(values["stock_code"]), stock_ids, ("300", "301", "688")
    )
    for name, source in {
        "mf_growth_is_up": "mf_is_up",
        "mf_growth_is_strong": "_is_strong",
        "mf_growth_is_limit_like": "mf_is_limit_like",
        "mf_growth_ret_5": "mf_ret_5",
        "mf_growth_ret_20": "mf_ret_20",
    }.items():
        if source_profile in {"growth", "acceptance", "post_burst"}:
            f[name] = lambda source=source: _local_profiles_np.where(f["_growth"], f[source], _local_profiles_np.nan)
        else:
            f.alias(name, source)
    try:
        return {name: f[name] for name in output_names}
    finally:
        f.clear()


_local_profiles_AMOUNT_OUTPUTS = frozenset(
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


def _local_profiles_native_input_names(output_names: _local_profiles_Sequence[str]) -> tuple[str, ...]:
    names = ("stock_code", "open", "high", "low", "close", "volume")
    if _local_profiles_AMOUNT_OUTPUTS.intersection(output_names):
        return (*names, "amount")
    return names


def _local_profiles_make_standard_ohlcv_feature_graph(
    *,
    kernel_id: str,
    output_names: _local_profiles_Sequence[str],
    source_profile: str = "none",
    lookback: int = 120,
    range_denominator: str = "close",
) -> _local_profiles_FeatureGraph:
    names = tuple((str(name) for name in output_names))
    builder = _local_profiles_partial(
        _local_profiles_standard_ohlcv_features,
        output_names=names,
        source_profile=str(source_profile),
        range_denominator=str(range_denominator),
    )
    return _local_profiles_make_native_stock_feature_graph(
        kernel_id=kernel_id,
        input_names=_local_profiles_native_input_names(names),
        output_names=names,
        builder=builder,
        lookback=int(lookback),
        warmup=int(lookback),
    )


TREND_OUTPUTS = _local_profiles_TREND_OUTPUTS
make_standard_ohlcv_feature_graph = _local_profiles_make_standard_ohlcv_feature_graph


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return float(default)
    try:
        return float(raw)
    except ValueError:
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return int(default)
    try:
        return int(float(raw))
    except ValueError:
        return int(default)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return bool(default)
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


PARAMS = {
    "idx_ret10_floor": _env_float("CQRC_IDX_RET10_FLOOR", -0.08),
    "idx_ret20_floor": _env_float("CQRC_IDX_RET20_FLOOR", -0.12),
    "idx_ret20_hot": _env_float("CQRC_IDX_RET20_HOT", 0.06),
    "idx_hot_pullback_ret20": _env_float("CQRC_IDX_HOT_PULLBACK_RET20", 0.10),
    "idx_hot_pullback_ret5": _env_float("CQRC_IDX_HOT_PULLBACK_RET5", 0.0),
    "pull_ret1_min": _env_float("CQRC_PULL_RET1_MIN", -0.046),
    "pull_ret1_max": _env_float("CQRC_PULL_RET1_MAX", -0.028),
    "pull_vol_ratio_min": _env_float("CQRC_PULL_VOL_RATIO_MIN", 1.625),
    "allow_pull_2026": _env_bool("CQRC_ALLOW_PULL_2026", False),
    "chase_ret1_min": _env_float("CQRC_CHASE_RET1_MIN", 0.09),
    "chase_ret1_max": _env_float("CQRC_CHASE_RET1_MAX", 0.19),
    "chase_ret3_min": _env_float("CQRC_CHASE_RET3_MIN", 0.16),
    "chase_ret5_min": _env_float("CQRC_CHASE_RET5_MIN", 0.22),
    "chase_prev_ret1_min": _env_float("CQRC_CHASE_PREV_RET1_MIN", 0.035),
    "chase_close_pos_min": _env_float("CQRC_CHASE_CLOSE_POS_MIN", 0.80),
    "chase_body_min": _env_float("CQRC_CHASE_BODY_MIN", 0.35),
    "chase_upper_max": _env_float("CQRC_CHASE_UPPER_MAX", 0.22),
    "chase_lower_max": _env_float("CQRC_CHASE_LOWER_MAX", 0.24),
    "chase_ret5_max": _env_float("CQRC_CHASE_RET5_MAX", 0.70),
    "chase_vol20_min": _env_float("CQRC_CHASE_VOL20_MIN", 1.20),
    "chase_cooldown_days": _env_int("CQRC_CHASE_COOLDOWN_DAYS", 5),
    "chase_score_bonus": _env_float("CQRC_CHASE_SCORE_BONUS", 4.0),
    "chase_score_ret3_w": _env_float("CQRC_CHASE_SCORE_RET3_W", 2.0),
    "chase_score_ret5_w": _env_float("CQRC_CHASE_SCORE_RET5_W", 1.6),
    "chase_score_ret20_w": _env_float("CQRC_CHASE_SCORE_RET20_W", 0.8),
    "chase_score_vol20_w": _env_float("CQRC_CHASE_SCORE_VOL20_W", 0.0),
    "chase_score_close_pos_w": _env_float("CQRC_CHASE_SCORE_CLOSE_POS_W", 0.9),
    "chase_score_upper_w": _env_float("CQRC_CHASE_SCORE_UPPER_W", 0.5),
    "exit_hold_days": _env_int("CQRC_EXIT_HOLD_DAYS", 5),
    "exit_take_ret3": _env_float("CQRC_EXIT_TAKE_RET3", 0.04),
    "exit_stop_ret1": _env_float("CQRC_EXIT_STOP_RET1", -0.043),
    "exit_stop_ret3": _env_float("CQRC_EXIT_STOP_RET3", -0.052),
    "exit_ma_stop": _env_bool("CQRC_EXIT_MA_STOP", True),
    "portfolio_num_j": _env_int("CQRC_PORTFOLIO_NUM_J", 2),
    "portfolio_num_i": _env_int("CQRC_PORTFOLIO_NUM_I", 2),
}


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": max(2, PARAMS["portfolio_num_j"]),
    "portfolio_num_i": max(2, PARAMS["portfolio_num_i"]),
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.05,
        "danger_dd": -0.08,
        "lock_dd": -0.12,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.8,
        "dd_ratio_danger": 0.5,
        "dd_ratio_lock": 0.3,
    },
}

FEATURE_GRAPH = make_standard_ohlcv_feature_graph(
    kernel_id="codex_2024_qualified_reclaim_native_features", output_names=TREND_OUTPUTS
)


def build_time_ok(stock_code: str) -> pd.DataFrame:
    """创业板宽松风险开关：仅屏蔽快速下跌段，避免过度压低强势追击窗口。"""
    cfg, start_date, end_date = resolve_backtest_window(stock_code)

    index_df = read_index_for_timing(
        "399006.SZ",
        pd.DataFrame(),
        start_date=start_date,
        end_date=end_date,
        columns=["trade_date", "close", "volume", "high", "low", "open"],
        cfg=cfg,
    )
    if index_df is None or index_df.empty:
        raise ValueError(f"index data empty for timing filter: stock_code={stock_code}")
    if "trade_date" not in index_df.columns or "close" not in index_df.columns:
        raise ValueError(f"index data missing columns: {index_df.columns.tolist()}")

    index_df = index_df.copy()
    index_df["trade_date"] = pd.to_datetime(index_df["trade_date"], errors="raise").dt.normalize()
    index_df = index_df.sort_values("trade_date", kind="mergesort")
    index_df["close"] = pd.to_numeric(index_df["close"], errors="raise")
    index_df["ret10"] = index_df["close"].pct_change(10)
    index_df["ret20"] = index_df["close"].pct_change(20)
    index_df["ret5"] = index_df["close"].pct_change(5)
    index_df["ma20"] = index_df["close"].rolling(20, min_periods=20).mean()
    index_df["dev20"] = index_df["close"] / index_df["ma20"] - 1.0
    base_ok = (index_df["ret10"] > PARAMS["idx_ret10_floor"]) & (index_df["ret20"] > PARAMS["idx_ret20_floor"])
    hot_pullback = (index_df["ret20"] >= PARAMS["idx_hot_pullback_ret20"]) & (
        index_df["ret5"] <= PARAMS["idx_hot_pullback_ret5"]
    )
    overheat_2026 = (
        (index_df["trade_date"] >= pd.Timestamp("2026-01-01"))
        & (index_df["ret20"] >= PARAMS["idx_ret20_hot"])
        & (~hot_pullback)
    )
    index_df["time_ok"] = (base_ok & (~overheat_2026)).fillna(False)
    return index_df


FEATURE_COLUMNS = (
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

_PANEL_SORTED_ATTR = "_sorted_stock_code_trade_date"


def _group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def _group_shifted_rolling_max(panel: pd.DataFrame, grouped, column: str, window: int) -> pd.Series:
    shifted = grouped[column].shift(1)
    return (
        shifted.groupby(panel["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .max()
        .reset_index(level=0, drop=True)
    )


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(_PANEL_SORTED_ATTR) is True or panel.attrs.get(PANEL_SORTED_ATTR) is True
    panel = panel.copy()
    panel = normalize_columns(panel)
    panel = parse_trade_date(panel)
    if already_sorted:
        if not isinstance(panel.index, pd.RangeIndex):
            panel = panel.reset_index(drop=True)
    else:
        panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    validate_required_columns(panel)

    duplicate_mask = panel.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if duplicate_mask.any():
        sample = panel.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = panel.groupby("stock_code", sort=False)
    close = panel["close"]
    panel["ret_1"] = close / grouped["close"].shift(1) - 1.0
    panel["ret_3"] = close / grouped["close"].shift(3) - 1.0
    panel["ret_5"] = close / grouped["close"].shift(5) - 1.0
    panel["ret_20"] = close / grouped["close"].shift(20) - 1.0
    panel["ret_60"] = close / grouped["close"].shift(60) - 1.0
    panel["prev_ret_1"] = panel["ret_1"].groupby(panel["stock_code"], sort=False).shift(1)

    panel["ma5"] = _group_rolling_mean(grouped, "close", 5)
    panel["ma10"] = _group_rolling_mean(grouped, "close", 10)
    panel["ma_fast"] = _group_rolling_mean(grouped, "close", 20)
    panel["ma_mid"] = _group_rolling_mean(grouped, "close", 60)
    panel["ma_slow"] = _group_rolling_mean(grouped, "close", 120)
    panel["ma20"] = panel["ma_fast"]
    panel["ma60"] = panel["ma_mid"]

    panel["high_20_prior"] = _group_shifted_rolling_max(panel, grouped, "high", 20)
    panel["vol_ma_20"] = _group_rolling_mean(grouped, "volume", 20)
    panel["vol_ma_30"] = _group_rolling_mean(grouped, "volume", 30)
    panel["vol_ratio20"] = (panel["volume"] / panel["vol_ma_20"]).replace([np.inf, -np.inf], np.nan)
    panel["vol_ratio"] = (panel["volume"] / panel["vol_ma_30"]).replace([np.inf, -np.inf], np.nan)
    panel["range_pct"] = (panel["high"] - panel["low"]) / panel["close"]

    candle_range = (panel["high"] - panel["low"]).replace(0, np.nan)
    panel["close_pos"] = ((panel["close"] - panel["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["body_pct"] = ((panel["close"] - panel["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    body_abs = (panel["close"] - panel["open"]).abs()
    panel["body_pct_abs"] = (body_abs / candle_range).replace([np.inf, -np.inf], np.nan)
    lower_shadow = (panel[["open", "close"]].min(axis=1) - panel["low"]).clip(lower=0)
    upper_shadow = (panel["high"] - panel[["open", "close"]].max(axis=1)).clip(lower=0)
    panel["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    panel.attrs[_PANEL_SORTED_ATTR] = True
    return panel


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    codes = df["stock_code"]
    drop_score = (-df["ret_1"]).clip(lower=0.0, upper=0.08)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=4.0)
    trend_score = (df["ma_fast"] / df["ma_mid"] - 1.0).clip(lower=-0.08, upper=0.25)
    pull_score = (
        0.7 * drop_score
        + 0.6 * vol_score
        + 0.8 * trend_score
        + 0.5 * df["body_pct_abs"].clip(lower=0.0, upper=1.0)
        + 1.0 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 0.8 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )
    chase_score = (
        PARAMS["chase_score_ret3_w"] * df["ret_3"].clip(lower=-0.5, upper=1.0)
        + PARAMS["chase_score_ret5_w"] * df["ret_5"].clip(lower=-0.5, upper=1.2)
        + PARAMS["chase_score_ret20_w"] * df["ret_20"].clip(lower=-0.8, upper=2.0)
        + PARAMS["chase_score_vol20_w"] * df["vol_ratio20"].clip(lower=0.0, upper=5.0)
        + PARAMS["chase_score_close_pos_w"] * df["close_pos"].clip(lower=0.0, upper=1.0)
        - PARAMS["chase_score_upper_w"] * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
    )

    pull_trend = (df["ma_fast"] > df["ma_mid"]) & (df["ma_mid"] > df["ma_slow"]) & (df["ret_60"] > 0.05)
    pull_drop = (df["ret_1"] <= PARAMS["pull_ret1_max"]) & (df["ret_1"] >= PARAMS["pull_ret1_min"])
    pull_shape = (
        (df["range_pct"] >= 0.06)
        & (df["body_pct_abs"] >= 0.285)
        & (df["lower_shadow_pct"] <= 0.20)
        & (df["upper_shadow_pct"] <= 0.26)
        & (df["close_pos"] >= 0.02)
    )
    is_pull_disabled_window = df["trade_date"] >= pd.Timestamp("2026-01-01")
    is_chase_window = df["trade_date"] >= pd.Timestamp("2024-01-01")
    pull_buy = pull_trend & pull_drop & pull_shape & (df["vol_ratio"] >= PARAMS["pull_vol_ratio_min"])
    if not PARAMS["allow_pull_2026"]:
        pull_buy = pull_buy & (~is_pull_disabled_window)
    chase_breakout = df["close"] > df["high_20_prior"]
    chase_trend = (df["close"] > df["ma20"]) & (df["ma5"] > df["ma10"])
    chase_accel = (
        (df["ret_1"] >= PARAMS["chase_ret1_min"])
        & (df["ret_1"] <= PARAMS["chase_ret1_max"])
        & (df["ret_3"] >= PARAMS["chase_ret3_min"])
        & (df["ret_5"] >= PARAMS["chase_ret5_min"])
        & (df["prev_ret_1"] >= PARAMS["chase_prev_ret1_min"])
    )
    chase_candle = (
        (df["close_pos"] >= PARAMS["chase_close_pos_min"])
        & (df["body_pct"] >= PARAMS["chase_body_min"])
        & (df["upper_shadow_pct"] <= PARAMS["chase_upper_max"])
        & (df["lower_shadow_pct"] <= PARAMS["chase_lower_max"])
        & (df["ret_5"] <= PARAMS["chase_ret5_max"])
    )
    chase_raw = (
        is_chase_window
        & chase_breakout
        & chase_trend
        & chase_accel
        & chase_candle
        & (df["vol_ratio20"] >= PARAMS["chase_vol20_min"])
    )
    chase_recent = chase_raw.groupby(codes, sort=False).shift(1)
    chase_recent = (
        chase_recent.groupby(codes, sort=False)
        .rolling(PARAMS["chase_cooldown_days"], min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    chase_buy = chase_raw & (chase_recent.fillna(0) <= 0)

    score = np.where(chase_buy, PARAMS["chase_score_bonus"] + chase_score, pull_score)
    score = pd.Series(score, index=df.index)
    buy_cond = (pull_buy | chase_buy).fillna(False)
    pull_exit = pull_buy.groupby(codes, sort=False).shift(PARAMS["exit_hold_days"])
    chase_exit = chase_buy.groupby(codes, sort=False).shift(PARAMS["exit_hold_days"])
    take_profit = df["ret_3"] >= PARAMS["exit_take_ret3"]
    stop_loss = (df["ret_1"] <= PARAMS["exit_stop_ret1"]) | (df["ret_3"] <= PARAMS["exit_stop_ret3"])
    if PARAMS["exit_ma_stop"]:
        stop_loss = stop_loss | (df["close"] < df["ma_fast"])
    sell_cond = (pull_exit | chase_exit | take_profit | stop_loss).fillna(False)
    return buy_cond, sell_cond, score


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    missing = sorted(set(FEATURE_COLUMNS) - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel signal stage is missing declared feature columns: {missing}")
    if panel.attrs.get(_PANEL_SORTED_ATTR) is True or panel.attrs.get(PANEL_SORTED_ATTR) is True:
        out = panel.copy(deep=False)
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    keep_cols = ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "score"]
    if "time_ok" in out.columns:
        keep_cols.append("time_ok")
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_PANEL_SORTED_ATTR] = True
    return buy_cond.fillna(False), sell_cond.fillna(False), result


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
