from __future__ import annotations

from collections.abc import Mapping as _local_profiles_Mapping
from collections.abc import Sequence as _local_profiles_Sequence
from functools import partial as _local_profiles_partial

import numpy as _local_profiles_np
import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.array_ops import prefix_mask_by_offsets as _local_profiles_prefix_mask_by_offsets
from core.dataframe_utils import normalize_columns, parse_trade_date, validate_required_columns
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch
from strategies.api import SharedFeatureGraph as _local_profiles_FeatureGraph
from strategies.api import finite_clip as _local_profiles_finite_clip
from strategies.api import make_native_stock_feature_graph as _local_profiles_make_native_stock_feature_graph
from strategies.api import safe_divide as _local_profiles_safe_divide
from strategies.api import stock_pct_change as _local_profiles_stock_pct_change
from strategies.api import stock_rolling as _local_profiles_stock_rolling
from strategies.api import stock_shift as _local_profiles_stock_shift

# Strategy-owned formulas; no cross-strategy imports or feature state.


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


_local_profiles_POST_BURST_OUTPUTS = (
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


def _local_profiles_make_post_burst_feature_graph(*, kernel_id: str) -> _local_profiles_FeatureGraph:
    return _local_profiles_make_standard_ohlcv_feature_graph(
        kernel_id=kernel_id,
        output_names=_local_profiles_POST_BURST_OUTPUTS,
        source_profile="post_burst",
        lookback=120,
        range_denominator="prev_close",
    )


make_post_burst_feature_graph = _local_profiles_make_post_burst_feature_graph

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "sort_spec": ["-score"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "use_index_timing": False,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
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
    "cross_section_specs": [
        {
            "source_col": "pbqr_score_xs",
            "output_col": "pbqr_rank",
            "pct_col": "pbqr_pct_rank",
            "count_col": "pbqr_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "burst_score_xs",
            "output_col": "burst_rank",
            "pct_col": "burst_pct_rank",
            "count_col": "burst_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_up",
            "output_col": "pos_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_strong",
            "output_col": "strong_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_is_limit_like",
            "output_col": "limit_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_ret_5",
            "output_col": "median_ret_5",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_growth_ret_20",
            "output_col": "median_ret_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

FEATURE_GRAPH = make_post_burst_feature_graph(kernel_id="codex_post_burst_quiet_reclaim_native_features")


STRATEGY_SEMANTICS = {
    "style": "post_burst_hybrid_reclaim",
    "holding_period": "1-5 trading days",
    "market": "A-share growth boards",
    "timeframe": "daily",
    "core_signal": "combine post-burst high-flag digestion with same-day burst reclaim under supportive breadth",
}


STRATEGY_DESCRIPTION = {
    "entry": (
        "A recent sponsorship bar can be reclaimed through a tight high flag, while selected fresh "
        "burst days are also allowed. Two close-position dead zones are excluded after production-path tuning."
    ),
    "exit": "Two/three-day profit checks, failed-flag stop, moving-average stop, and short time exit.",
    "ranking": "Hybrid post-burst quality and burst sponsorship score with daily cross-sectional ranks.",
    "data": "Uses only OHLCV and amount from the local panel; no index DB or money-flow fields are required.",
}


STRATEGY_LIMITS = {"max_rolling_window": 120, "max_conditions": 80}


STOCK_FEATURE_COLUMNS = (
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
    "seed_power",
    "flag_quality",
    "pbqr_score_xs",
    "burst_score_xs",
)
MARKET_FEATURE_SOURCE_COLUMNS = (
    "mf_growth_is_up",
    "mf_growth_is_strong",
    "mf_growth_is_limit_like",
    "mf_growth_ret_5",
    "mf_growth_ret_20",
)
MARKET_RANK_SOURCE_COLUMNS = ("pbqr_score_xs", "burst_score_xs")
MARKET_SIGNAL_COLUMNS = (
    "pbqr_rank",
    "burst_rank",
    "pos_ratio",
    "strong_ratio",
    "limit_ratio",
    "median_ret_5",
    "median_ret_20",
)
SIGNAL_INPUT_COLUMNS = (*STOCK_FEATURE_COLUMNS, *MARKET_SIGNAL_COLUMNS)
_PANEL_SORTED_ATTR = "_codex_pbqr_sorted_stock_code_trade_date"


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


def _group_shifted_rolling_max_values(values: pd.Series, stock_codes: pd.Series, window: int) -> pd.Series:
    shifted = values.groupby(stock_codes, sort=False).shift(1)
    return shifted.groupby(stock_codes, sort=False).rolling(window, min_periods=1).max().reset_index(level=0, drop=True)


def _add_candle_features(df: pd.DataFrame, grouped) -> None:
    candle_range = (df["high"] - df["low"]).replace(0.0, np.nan)
    prev_close = grouped["close"].shift(1)
    df["range_pct"] = ((df["high"] - df["low"]) / prev_close).replace([np.inf, -np.inf], np.nan)
    df["close_pos"] = ((df["close"] - df["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    df["body_pct"] = ((df["close"] - df["open"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    upper_shadow = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0.0)
    lower_shadow = (df[["open", "close"]].min(axis=1) - df["low"]).clip(lower=0.0)
    df["upper_shadow_pct"] = (upper_shadow / candle_range).replace([np.inf, -np.inf], np.nan)
    df["lower_shadow_pct"] = (lower_shadow / candle_range).replace([np.inf, -np.inf], np.nan)


def _add_seed_features(df: pd.DataFrame) -> None:
    burst_seed = (
        (df["ret_1"].between(0.085, 0.19))
        & (df["close_pos"] >= 0.70)
        & (df["upper_shadow_pct"] <= 0.28)
        & (df["vol_ratio"] >= 1.00)
        & (df["amount_ma20"] >= 3000.0)
    )
    df["burst_seed"] = burst_seed.fillna(False).astype(bool)
    codes = df["stock_code"]
    seed_recent = _group_shifted_rolling_max_values(df["burst_seed"], codes, 5).fillna(False).astype(bool)
    df["seed_lookback"] = seed_recent
    for col in ("ret_1", "ret_3", "ret_5", "close_pos", "vol_ratio"):
        seed_value = df[col].where(df["burst_seed"])
        df[f"seed_{col}"] = _group_shifted_rolling_max_values(seed_value, codes, 5)


def _stock_group_key(df: pd.DataFrame) -> pd.Series:
    if "stock_code" in df.columns:
        return df["stock_code"]
    return pd.Series("__single__", index=df.index)


def _add_research_features(df: pd.DataFrame) -> None:
    group_key = _stock_group_key(df)
    grouped = df.groupby(group_key, sort=False)
    prev_close = grouped["close"].shift(1)
    df["gap_pct"] = df["open"] / prev_close - 1.0
    df["dev_ma5"] = df["close"] / df["ma5"] - 1.0
    df["dev_ma10"] = df["close"] / df["ma10"] - 1.0
    df["dev_ma20"] = df["close"] / df["ma20"] - 1.0
    df["ma5_slope3"] = df["ma5"] / grouped["ma5"].shift(3) - 1.0
    df["ma10_slope5"] = df["ma10"] / grouped["ma10"].shift(5) - 1.0
    df["high_prox20"] = df["close"] / df["high20_prev"] - 1.0
    df["high_prox60"] = df["close"] / df["high60_prev"] - 1.0
    df["pullback20"] = df["high_prox20"].to_numpy(copy=True)
    df["pullback60"] = df["high_prox60"].to_numpy(copy=True)
    df["amount_ratio_5_20"] = (
        grouped["amount"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True) / df["amount_ma20"]
    ).replace([np.inf, -np.inf], np.nan)
    df["range_ma5"] = (
        df["range_pct"].groupby(group_key, sort=False).rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    )
    df["quiet_ratio"] = (df["range_pct"] / df["range_ma5"]).replace([np.inf, -np.inf], np.nan)
    df["seed_power"] = (
        3.0 * df["seed_ret_1"].clip(lower=0.0, upper=0.20)
        + 1.5 * df["seed_ret_3"].clip(lower=0.0, upper=0.45)
        + 1.0 * df["seed_ret_5"].clip(lower=0.0, upper=0.70)
        + 0.6 * df["seed_close_pos"].clip(lower=0.0, upper=1.0)
        + 0.3 * np.log1p(df["seed_vol_ratio"].clip(lower=0.0, upper=8.0))
    )
    df["flag_quality"] = (
        1.4 * df["close_pos"].clip(lower=0.0, upper=1.0)
        - 1.0 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0)
        - 2.5 * df["range_pct"].clip(lower=0.0, upper=0.12)
        - 0.25 * df["vol_ratio"].clip(lower=0.0, upper=4.0)
        + 0.9 * df["dev_ma10"].clip(lower=-0.08, upper=0.20)
        + 0.8 * df["ma5_slope3"].clip(lower=-0.08, upper=0.12)
    )
    df["pbqr_score_xs"] = (
        1.35 * df["seed_power"].fillna(0.0)
        + 1.20 * df["flag_quality"].fillna(0.0)
        + 0.85 * df["ret_20"].clip(lower=-0.10, upper=0.90).fillna(0.0)
        + 0.45 * df["ret_60"].clip(lower=-0.20, upper=1.80).fillna(0.0)
        - 0.25 * df["amount_ratio"].clip(lower=0.0, upper=6.0).fillna(0.0)
    )
    df["burst_score_xs"] = (
        5.0 * df["ret_1"].clip(lower=0.0, upper=0.20).fillna(0.0)
        + 2.5 * df["ret_3"].clip(lower=-0.05, upper=0.55).fillna(0.0)
        + 1.8 * df["ret_5"].clip(lower=-0.05, upper=0.80).fillna(0.0)
        + 0.9 * df["ret_20"].clip(lower=-0.10, upper=1.20).fillna(0.0)
        + 0.9 * df["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
        + 0.35 * np.log1p(df["vol_ratio"].clip(lower=0.0, upper=8.0)).fillna(0.0)
        - 0.6 * df["upper_shadow_pct"].clip(lower=0.0, upper=1.0).fillna(0.0)
    )


def _add_market_adjusted_scores(df: pd.DataFrame) -> None:
    df["regime_score"] = (
        1.0 * df["pos_ratio"].clip(lower=0.0, upper=1.0)
        + 2.2 * df["strong_ratio"].clip(lower=0.0, upper=0.25)
        + 4.0 * df["limit_ratio"].clip(lower=0.0, upper=0.12)
        + 4.0 * df["median_ret_5"].clip(lower=-0.08, upper=0.12)
        + 2.0 * df["median_ret_20"].clip(lower=-0.15, upper=0.25)
    )
    df["pbqr_score"] = df["pbqr_score_xs"] + 0.40 * df["regime_score"].fillna(0.0)
    df["burst_score"] = df["burst_score_xs"] + 0.55 * df["regime_score"].fillna(0.0)


def _add_market_aggregate_source_features(df: pd.DataFrame) -> None:
    code_text = df["stock_code"].astype(str)
    growth_universe = code_text.str.startswith(("300", "301", "688"))
    ret_1 = pd.to_numeric(df["ret_1"], errors="coerce")
    ret_5 = pd.to_numeric(df["ret_5"], errors="coerce")
    ret_20 = pd.to_numeric(df["ret_20"], errors="coerce")
    df["mf_growth_is_up"] = np.where(growth_universe, (ret_1 > 0.0).astype(float), np.nan)
    df["mf_growth_is_strong"] = np.where(growth_universe, (ret_1 > 0.05).astype(float), np.nan)
    df["mf_growth_is_limit_like"] = np.where(growth_universe, (ret_1 > 0.095).astype(float), np.nan)
    df["mf_growth_ret_5"] = ret_5.where(growth_universe)
    df["mf_growth_ret_20"] = ret_20.where(growth_universe)


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    already_sorted = panel.attrs.get(_PANEL_SORTED_ATTR) is True
    out = panel.copy()
    out = normalize_columns(out)
    out = parse_trade_date(out)
    if already_sorted:
        if not isinstance(out.index, pd.RangeIndex):
            out = out.reset_index(drop=True)
    else:
        out = out.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    validate_required_columns(out)
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    for col in ("open", "high", "low", "close", "volume", "amount"):
        out[col] = pd.to_numeric(out[col], errors="coerce")

    dup = out.duplicated(subset=["stock_code", "trade_date"], keep=False)
    if bool(dup.any()):
        sample = out.loc[dup, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")

    grouped = out.groupby("stock_code", sort=False)
    close = out["close"]
    prev_close = grouped["close"].shift(1)
    out["ret_1"] = close / prev_close - 1.0
    out["ret_2"] = close / grouped["close"].shift(2) - 1.0
    out["ret_3"] = close / grouped["close"].shift(3) - 1.0
    out["ret_5"] = close / grouped["close"].shift(5) - 1.0
    out["ret_10"] = close / grouped["close"].shift(10) - 1.0
    out["ret_20"] = close / grouped["close"].shift(20) - 1.0
    out["ret_60"] = close / grouped["close"].shift(60) - 1.0
    out["prev_ret_1"] = out["ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    out["ma5"] = _group_rolling_mean(grouped, "close", 5)
    out["ma10"] = _group_rolling_mean(grouped, "close", 10)
    out["ma20"] = _group_rolling_mean(grouped, "close", 20)
    out["ma60"] = _group_rolling_mean(grouped, "close", 60)
    out["ma120"] = _group_rolling_mean(grouped, "close", 120)
    out["high20_prev"] = _group_shifted_rolling_max(out, grouped, "high", 20)
    out["high60_prev"] = _group_shifted_rolling_max(out, grouped, "high", 60)
    out["vol_ma20"] = _group_rolling_mean(grouped, "volume", 20)
    out["amount_ma20"] = _group_rolling_mean(grouped, "amount", 20)
    out["vol_ratio"] = (out["volume"] / out["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    out["amount_ratio"] = (out["amount"] / out["amount_ma20"]).replace([np.inf, -np.inf], np.nan)
    _add_candle_features(out, grouped)
    _add_seed_features(out)
    _add_market_aggregate_source_features(out)
    _add_research_features(out)
    out.attrs[_PANEL_SORTED_ATTR] = True
    return out


def _build_raw_signal_conditions(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series]:
    breadth_ok = (
        (df["pos_ratio"] >= 0.42)
        & (df["strong_ratio"] >= 0.018)
        & (df["strong_ratio"] <= 0.22)
        & (df["limit_ratio"] <= 0.18)
        & (df["median_ret_5"] >= -0.06)
        & (df["median_ret_20"] >= -0.12)
    )
    close_pos_band = (
        df["close_pos"].between(0.780, 0.838)
        | df["close_pos"].between(0.864, 0.885)
        | df["close_pos"].between(0.930, 0.960)
    )
    high_flag = (
        breadth_ok
        & df["seed_lookback"].fillna(False).astype(bool)
        & df["ret_1"].between(-0.025, 0.055)
        & (df["range_pct"] <= 0.045)
        & close_pos_band
        & (df["upper_shadow_pct"] <= 0.34)
        & (df["vol_ratio"] <= 1.20)
        & (df["close"] >= df["ma10"] * 0.97)
        & df["ret_20"].between(0.02, 0.90)
        & (df["amount_ma20"] >= 4000.0)
        & (df["pbqr_rank"] <= 8.0)
    )
    burst_reclaim = (
        breadth_ok
        & df["ret_1"].between(0.085, 0.19)
        & (df["ret_3"] >= 0.12)
        & df["ret_5"].between(0.18, 0.72)
        & (df["prev_ret_1"] >= -0.03)
        & (df["close"] > df["high20_prev"] * 0.985)
        & (df["close"] > df["ma10"])
        & (df["ma5"] >= df["ma10"] * 0.995)
        & close_pos_band
        & (df["body_pct"] >= 0.25)
        & (df["upper_shadow_pct"] <= 0.26)
        & (df["vol_ratio"] >= 1.0)
        & (df["amount_ma20"] >= 3500.0)
        & (df["burst_rank"] <= 13.0)
    )
    code_text = df["stock_code"].astype(str)
    growth_board = code_text.str.startswith(("300", "301", "688"))
    buy_cond = (high_flag | burst_reclaim) & growth_board

    recent_buy = buy_cond.groupby(df["stock_code"], sort=False).shift(1, fill_value=False)
    recent_buy = (
        recent_buy.groupby(df["stock_code"], sort=False).rolling(3, min_periods=1).sum().reset_index(level=0, drop=True)
    )
    buy_cond = buy_cond & (recent_buy.fillna(0.0) <= 0.0)

    score = pd.Series(
        np.maximum(
            df["pbqr_score"].to_numpy(dtype="float64", copy=False),
            df["burst_score"].to_numpy(dtype="float64", copy=False) + 1.0,
        ),
        index=df.index,
    )

    buy_bool = pd.Series(buy_cond, index=df.index, copy=False).fillna(False).astype(bool)
    time_exit = buy_bool.groupby(df["stock_code"], sort=False).shift(4, fill_value=False)
    take_profit = (df["ret_2"] >= 0.005) | (df["ret_3"] >= 0.065)
    stop_loss = (df["ret_3"] <= -0.055) | (df["close"] < df["ma10"] * 0.965)
    sell_cond = (time_exit | take_profit | stop_loss).fillna(False)
    return buy_bool, sell_cond, score


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    missing = sorted(set(SIGNAL_INPUT_COLUMNS) - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"panel signal stage is missing declared feature columns: {missing}")
    if panel.attrs.get(_PANEL_SORTED_ATTR) is True:
        out = panel.copy()
    else:
        out = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True).copy()
    _add_market_adjusted_scores(out)
    buy_cond, sell_cond, score = _build_raw_signal_conditions(out)
    out["score"] = pd.to_numeric(score, errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)
    keep_cols = ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount", "score"]
    if "stock_name" in out.columns:
        keep_cols.append("stock_name")
    result = out.loc[:, [col for col in keep_cols if col in out.columns]]
    result.attrs[_PANEL_SORTED_ATTR] = True
    return buy_cond.fillna(False), sell_cond.fillna(False), result


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
