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
from data.timing_readers import read_index_for_timing
from strategies.api import (
    BaseStrategy,
    compute_feature_batch,
    compute_signal_batch,
    resolve_backtest_window,
    validate_sort_spec_columns,
)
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


_local_profiles_SHOCK_OUTPUTS = (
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


def _local_profiles_make_shock_feature_graph(*, kernel_id: str) -> _local_profiles_FeatureGraph:
    return _local_profiles_make_standard_ohlcv_feature_graph(
        kernel_id=kernel_id,
        output_names=_local_profiles_SHOCK_OUTPUTS,
        source_profile="shock",
        lookback=120,
        range_denominator="close",
    )


make_shock_feature_graph = _local_profiles_make_shock_feature_graph

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "use_index_timing": True,
    "use_board_timing": False,
    "board_index_codes": [],
    "require_board_member": False,
    "portfolio_num_j": 1,
    "portfolio_num_i": 3,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "nv_warn": 0.9,
        "nv_danger": 0.8,
        "nv_clear": 0.5,
        "warn_dd": -0.065,
        "danger_dd": -0.12,
        "lock_dd": -0.18,
        "nv_ratio_normal": 1.0,
        "nv_ratio_warning": 0.8,
        "nv_ratio_danger": 0.5,
        "nv_ratio_clear": 0.3,
        "dd_ratio_normal": 1.0,
        "dd_ratio_warning": 0.72,
        "dd_ratio_danger": 0.48,
        "dd_ratio_lock": 0.22,
    },
}

FEATURE_GRAPH = make_shock_feature_graph(kernel_id="codex_2024_shock_reclaim_native_features")


def build_time_ok(stock_code: str) -> pd.DataFrame:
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
    index_df["ma13"] = index_df["close"].rolling(13, min_periods=13).mean()
    index_df["ma55"] = index_df["close"].rolling(55, min_periods=55).mean()
    index_df["ret3"] = index_df["close"].pct_change(3)
    index_df["ret8"] = index_df["close"].pct_change(8)
    index_df["ma55_slope"] = index_df["ma55"] - index_df["ma55"].shift(5)
    idx_signal = ((index_df["close"] > index_df["ma55"]) & (index_df["ma13"] > index_df["ma55"] * 0.995)) | (
        (index_df["ret3"] > 0.035) & (index_df["ret8"] > 0.0)
    )
    index_df["time_ok"] = idx_signal.fillna(False).astype(bool)
    return index_df


def _compute_panel_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    df = df.copy()
    df = normalize_columns(df)
    df = parse_trade_date(df)
    df["stock_code"] = df["stock_code"].astype(str).str.strip().str.upper()
    df = df.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    if bool(df.duplicated(["stock_code", "trade_date"], keep=False).any()):
        raise ValueError("duplicate stock_code/trade_date rows")
    validate_required_columns(df)
    grouped = df.groupby("stock_code", sort=False)

    df["prev_close"] = grouped["close"].shift(1)
    df["ma10"] = grouped["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    df["ma20"] = grouped["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["ma60"] = grouped["close"].rolling(60, min_periods=60).mean().reset_index(level=0, drop=True)
    df["ma120"] = grouped["close"].rolling(120, min_periods=120).mean().reset_index(level=0, drop=True)
    df["ret_1"] = grouped["close"].pct_change(1)
    df["ret_2"] = grouped["close"].pct_change(2)
    df["ret_3"] = grouped["close"].pct_change(3)
    df["ret_5"] = grouped["close"].pct_change(5)
    df["ret_20"] = grouped["close"].pct_change(20)
    df["ret_60"] = grouped["close"].pct_change(60)
    df["gap_pct"] = df["open"] / df["prev_close"] - 1.0
    df["intraday_ret"] = df["close"] / df["open"] - 1.0
    df["dev20"] = df["close"] / df["ma20"] - 1.0
    df["low_dev20"] = df["low"] / df["ma20"] - 1.0
    df["vol_ma20"] = grouped["volume"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)
    df["vol_ratio"] = (df["volume"] / df["vol_ma20"]).replace([np.inf, -np.inf], np.nan)
    df["range_pct"] = (df["high"] - df["low"]) / df["close"]

    candle_range = (df["high"] - df["low"]).replace(0, np.nan)
    df["close_pos"] = (df["close"] - df["low"]) / candle_range
    df["upper_shadow_pct"] = (df["high"] - df[["open", "close"]].max(axis=1)).clip(lower=0) / candle_range
    df["body_pct"] = (df["close"] - df["open"]).abs() / candle_range

    df["shock_ret"] = df["ret_1"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_range"] = df["range_pct"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_vol"] = df["vol_ratio"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_low_dev"] = df["low_dev20"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_close_pos"] = df["close_pos"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_high"] = df["high"].groupby(df["stock_code"], sort=False).shift(1)
    df["shock_low"] = df["low"].groupby(df["stock_code"], sort=False).shift(1)

    reclaim_strength = (df["close"] / df["shock_high"] - 1.0).clip(lower=-0.08, upper=0.10)
    shock_depth = (-df["shock_ret"]).clip(lower=0.0, upper=0.08)
    trend_score = (df["ma20"] / df["ma60"] - 1.0).clip(lower=-0.08, upper=0.25)
    rebound_body = df["intraday_ret"].clip(lower=-0.04, upper=0.12)
    close_quality = df["close_pos"].clip(lower=0.0, upper=1.0)
    vol_score = (df["vol_ratio"] - 1.0).clip(lower=-0.5, upper=3.0)
    anti_extension = -df["ret_5"].clip(lower=0.0, upper=0.22)
    raw_score = (
        1.0 * reclaim_strength
        + 0.9 * shock_depth
        + 0.9 * trend_score
        + 0.8 * rebound_body
        + 0.7 * close_quality
        + 0.35 * vol_score
        + 0.35 * anti_extension
    )
    df["score"] = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)

    trend_ok = (df["ma20"] > df["ma60"] * 0.995) & (df["ma60"] > df["ma120"] * 0.94) & (df["ret_60"] > -0.02)
    prior_shock = (
        (df["shock_ret"] <= -0.026)
        & (df["shock_ret"] >= -0.075)
        & (df["shock_range"] >= 0.052)
        & (df["shock_vol"] >= 1.25)
        & (df["shock_low_dev"] >= -0.13)
    )
    reclaim_ok = (df["close"] >= df["shock_high"] * 0.985) | (
        (df["close"] > df["prev_close"] * 1.012) & (df["close_pos"] >= 0.72)
    )
    candle_ok = (
        (df["close"] > df["open"])
        & (df["intraday_ret"] >= 0.008)
        & (df["close_pos"] >= 0.62)
        & (df["upper_shadow_pct"] <= 0.42)
    )
    volume_ok = (df["vol_ratio"] >= 0.85) & (df["vol_ratio"] <= 3.5)
    extension_ok = (df["ret_5"] <= 0.18) & (df["ret_20"] <= 0.60)
    # 入场: 前一日放量冲击下跌后，次日收阳并接近或收复冲击日高点，同时保持中期趋势、成交量和涨幅扩张约束
    buy_cond = trend_ok & prior_shock & reclaim_ok & candle_ok & volume_ok & extension_ok

    time_exit = buy_cond.groupby(df["stock_code"], sort=False).shift(4)
    take_profit = (df["ret_1"] >= 0.018) | (df["ret_3"] >= 0.044)
    stop_loss = (df["ret_1"] <= -0.044) | ((df["close"] < df["ma20"] * 0.965) & (df["ret_2"] < -0.030))
    fail_reclaim = (df["close"] < df["shock_low"] * 0.995) & (df["ret_3"] < -0.02)
    # 出场: 持有满 4 天，或短线止盈、单日/均线止损、修复失败跌破冲击低点
    sell_cond = time_exit | take_profit | stop_loss | fail_reclaim

    buy_cond = buy_cond.fillna(False)
    sell_cond = sell_cond.fillna(False)
    validate_sort_spec_columns(df, STRATEGY_META["sort_spec"])
    return df, buy_cond, sell_cond


def _compute_panel_features(panel: pd.DataFrame) -> pd.DataFrame:
    frame, _buy_raw, _sell_raw = _compute_panel_frame(panel)
    return frame


def _compute_panel_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "ma20",
        "ma60",
        "ma120",
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_20",
        "ret_60",
        "prev_close",
        "intraday_ret",
        "close_pos",
        "upper_shadow_pct",
        "vol_ratio",
        "shock_ret",
        "shock_range",
        "shock_vol",
        "shock_low_dev",
        "shock_high",
        "shock_low",
        "score",
    }
    missing = sorted(required - set(panel.columns), key=str.casefold)
    if missing:
        raise ValueError(f"shock signal stage is missing columns: {missing}")

    frame = panel.copy(deep=False)
    trend_ok = (
        (frame["ma20"] > frame["ma60"] * 0.995) & (frame["ma60"] > frame["ma120"] * 0.94) & (frame["ret_60"] > -0.02)
    )
    prior_shock = (
        (frame["shock_ret"] <= -0.026)
        & (frame["shock_ret"] >= -0.075)
        & (frame["shock_range"] >= 0.052)
        & (frame["shock_vol"] >= 1.25)
        & (frame["shock_low_dev"] >= -0.13)
    )
    reclaim_ok = (frame["close"] >= frame["shock_high"] * 0.985) | (
        (frame["close"] > frame["prev_close"] * 1.012) & (frame["close_pos"] >= 0.72)
    )
    candle_ok = (
        (frame["close"] > frame["open"])
        & (frame["intraday_ret"] >= 0.008)
        & (frame["close_pos"] >= 0.62)
        & (frame["upper_shadow_pct"] <= 0.42)
    )
    volume_ok = (frame["vol_ratio"] >= 0.85) & (frame["vol_ratio"] <= 3.5)
    extension_ok = (frame["ret_5"] <= 0.18) & (frame["ret_20"] <= 0.60)
    buy_raw = (trend_ok & prior_shock & reclaim_ok & candle_ok & volume_ok & extension_ok).fillna(False)

    time_exit = buy_raw.groupby(frame["stock_code"], sort=False).shift(4)
    take_profit = (frame["ret_1"] >= 0.018) | (frame["ret_3"] >= 0.044)
    stop_loss = (frame["ret_1"] <= -0.044) | ((frame["close"] < frame["ma20"] * 0.965) & (frame["ret_2"] < -0.030))
    fail_reclaim = (frame["close"] < frame["shock_low"] * 0.995) & (frame["ret_3"] < -0.02)
    sell_raw = (time_exit | take_profit | stop_loss | fail_reclaim).fillna(False)
    validate_sort_spec_columns(frame, STRATEGY_META["sort_spec"], candidate_mask=buy_raw)
    return buy_raw.astype(bool), sell_raw.astype(bool), frame


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
