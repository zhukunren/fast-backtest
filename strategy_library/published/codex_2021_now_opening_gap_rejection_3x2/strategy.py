"""Opening-gap rejection strategy for STAR Market and ChiNext."""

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
from strategies.api import (
    PANEL_SORTED_ATTR,
    BaseStrategy,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)
from strategies.api import SharedFeatureGraph as _local_profiles_FeatureGraph
from strategies.api import build_board_time_ok as _build_board_time_ok
from strategies.api import finite_clip as _local_profiles_finite_clip
from strategies.api import make_native_stock_feature_graph as _local_profiles_make_native_stock_feature_graph
from strategies.api import safe_divide as _local_profiles_safe_divide
from strategies.api import stock_pct_change as _local_profiles_stock_pct_change
from strategies.api import stock_rolling as _local_profiles_stock_rolling
from strategies.api import stock_shift as _local_profiles_stock_shift

# Strategy-owned formulas; no cross-strategy imports or feature state.
_local_profiles_COMMON_2021_OPENING_OUTPUTS = (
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


COMMON_2021_OPENING_OUTPUTS = _local_profiles_COMMON_2021_OPENING_OUTPUTS
make_standard_ohlcv_feature_graph = _local_profiles_make_standard_ohlcv_feature_graph

_PANEL_ROW_ORDER = "__codex_panel_row_order__"


def prepare_panel(panel: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """Normalize a complete panel and sort it for causal stock-local transforms."""
    if not isinstance(panel, pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    source_marked_sorted = panel.attrs.get(PANEL_SORTED_ATTR) is True
    out = normalize_columns(panel.copy())
    out = parse_trade_date(out)
    validate_required_columns(out)
    if _PANEL_ROW_ORDER in out.columns:
        raise ValueError(f"panel column is reserved: {_PANEL_ROW_ORDER}")
    if "amount" not in out.columns:
        out["amount"] = out["close"] * out["volume"] / 1000.0
    out["stock_code"] = out["stock_code"].astype(str).str.strip().str.upper()
    out["amount"] = pd.to_numeric(out["amount"], errors="raise")
    duplicate_mask = out.duplicated(["stock_code", "trade_date"], keep=False)
    if bool(duplicate_mask.any()):
        sample = out.loc[duplicate_mask, ["trade_date", "stock_code"]].head(10).to_dict(orient="records")
        raise ValueError(f"panel has duplicate stock_code+trade_date rows: {sample}")
    out[_PANEL_ROW_ORDER] = np.arange(len(out), dtype="int64")
    out = out.sort_values(["stock_code", "trade_date", _PANEL_ROW_ORDER], kind="mergesort").reset_index(drop=True)
    return out, source_marked_sorted


def restore_panel_order(out: pd.DataFrame, *, source_marked_sorted: bool) -> pd.DataFrame:
    """Restore the caller's row order while preserving the sorted marker contract."""
    result = out.sort_values(_PANEL_ROW_ORDER, kind="mergesort").drop(columns=[_PANEL_ROW_ORDER]).reset_index(drop=True)
    if source_marked_sorted:
        result.attrs[PANEL_SORTED_ATTR] = True
    else:
        result.attrs.pop(PANEL_SORTED_ATTR, None)
    return result


def group_rolling_mean(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).mean().reset_index(level=0, drop=True)


def group_rolling_std(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).std().reset_index(level=0, drop=True)


def group_rolling_min(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).min().reset_index(level=0, drop=True)


def group_rolling_max(grouped, column: str, window: int) -> pd.Series:
    return grouped[column].rolling(window, min_periods=window).max().reset_index(level=0, drop=True)


def group_shifted_rolling(values: pd.Series, stock_codes: pd.Series, window: int, *, operation: str) -> pd.Series:
    shifted = values.groupby(stock_codes, sort=False).shift(1)
    grouped = shifted.groupby(stock_codes, sort=False)
    rolling = grouped.rolling(window, min_periods=window)
    result = getattr(rolling, operation)().reset_index(level=0, drop=True)
    return result


def date_level_frame(panel: pd.DataFrame, columns: tuple[str, ...]) -> pd.DataFrame:
    """Return one market row per date, ordered before any date-level rolling."""
    selected = panel.loc[:, ["trade_date", *columns]].drop_duplicates("trade_date", keep="first")
    return selected.sort_values("trade_date", kind="mergesort").reset_index(drop=True)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "name": "codex_2021_now_opening_gap_rejection_3x2",
    "hypothesis": "Liquid growth-board stocks that reject a meaningful opening gap-down while finishing near the session high can mean-revert over several days when market-wide volume expansion or oversold turbulence confirms forced selling.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "universe_assumption": {
        "source": "config.backtest",
        "locked": True,
        "prefixes": ["300", "301", "688"],
        "filters": {"exclude_bj": True, "exclude_st": True},
    },
    "validation": {
        "train_period": ["2021-01-01", "2024-12-31"],
        "test_period": ["2025-01-01", "2026-07-28"],
        "canonical_engine": "legacy",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": [
        "broad volume expansion",
        "forced-selling gap rejection",
        "oversold high-volatility stabilization",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "source_col": "mf_volume_ratio",
            "output_col": "market_median_volume_ratio",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_20",
            "output_col": "market_median_ret_20",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_1",
            "output_col": "market_ret_1_std",
            "method": "std",
            "ddof": 1,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_is_limit_like",
            "output_col": "market_limit_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_gap",
            "output_col": "market_median_gap",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_close_pos",
            "output_col": "market_median_close_pos",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_ret_5",
            "output_col": "market_median_ret_5",
            "method": "median",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

FEATURE_GRAPH = make_standard_ohlcv_feature_graph(
    kernel_id="codex_2021_now_opening_gap_native_features",
    output_names=COMMON_2021_OPENING_OUTPUTS,
    source_profile="opening",
    range_denominator="prev_close",
)

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "opening_gap_rejection_mean_reversion",
    "holding_period": "five trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Selects liquid stocks that gap down 1%-8.5%, recover at least 2.5% "
        "intraday, and close near the session high with a daily return below 2%."
    ),
    "exit": "Exits five trading days after the gap-rejection signal.",
    "ranking": (
        "Prioritizes stronger intraday repair, deeper rejected gaps, high close "
        "location, and constructive medium-horizon context."
    ),
}
STRATEGY_LIMITS: dict[str, int] = {}


def _safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    ratio = numerator / denominator.replace(0.0, np.nan)
    return ratio.replace([np.inf, -np.inf], np.nan)


def _compute_panel_formula_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, source_marked_sorted = prepare_panel(panel)
    grouped = out.groupby("stock_code", sort=False)
    open_ = out["open"]
    high = out["high"]
    low = out["low"]
    close = out["close"]
    volume = out["volume"]
    amount = out["amount"]
    prev_close = grouped["close"].shift(1)

    out["ret_1"] = _safe_ratio(close, prev_close) - 1.0
    out["ret_5"] = close / grouped["close"].shift(5) - 1.0
    out["ret_20"] = close / grouped["close"].shift(20) - 1.0
    out["gap_pct"] = _safe_ratio(open_, prev_close) - 1.0
    out["intraday_ret"] = _safe_ratio(close, open_) - 1.0

    candle_range = (high - low).replace(0.0, np.nan)
    out["close_pos"] = _safe_ratio(close - low, candle_range)
    lower_shadow = pd.concat([open_, close], axis=1).min(axis=1) - low
    out["lower_shadow_pct"] = _safe_ratio(lower_shadow.clip(lower=0.0), candle_range)

    shifted_volume = volume.groupby(out["stock_code"], sort=False).shift(1)
    shifted_amount = amount.groupby(out["stock_code"], sort=False).shift(1)
    out["volume_base_20"] = (
        shifted_volume.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    out["amount_base_20"] = (
        shifted_amount.groupby(out["stock_code"], sort=False)
        .rolling(20, min_periods=20)
        .mean()
        .reset_index(level=0, drop=True)
    )
    out["volume_ratio"] = _safe_ratio(volume, out["volume_base_20"])
    out["candidate_priority"] = (
        (
            1.50 * out["intraday_ret"].clip(lower=-0.05, upper=0.20).fillna(0.0)
            - 0.80 * out["gap_pct"].clip(lower=-0.12, upper=0.05).fillna(0.0)
            + 0.40 * out["close_pos"].clip(lower=0.0, upper=1.0).fillna(0.0)
            + 0.20 * out["ret_20"].clip(lower=-0.30, upper=0.80).fillna(0.0)
        )
        .replace([np.inf, -np.inf], np.nan)
        .fillna(-1.0e9)
    )
    out["mf_volume_ratio"] = out["volume_ratio"].to_numpy(copy=True)
    out["mf_ret_20"] = out["ret_20"].to_numpy(copy=True)
    out["mf_ret_1"] = out["ret_1"].to_numpy(copy=True)
    out["mf_is_limit_like"] = (out["ret_1"] > 0.095).fillna(False).astype(float)
    out["mf_gap"] = out["gap_pct"].to_numpy(copy=True)
    out["mf_close_pos"] = out["close_pos"].to_numpy(copy=True)
    out["mf_ret_5"] = out["ret_5"].to_numpy(copy=True)
    return restore_panel_order(out, source_marked_sorted=source_marked_sorted)


def _market_series(out: pd.DataFrame, name: str) -> pd.Series:
    return pd.to_numeric(out.get(name, pd.Series(np.nan, index=out.index)), errors="coerce")


def build_opening_gap_regime_signal(out: pd.DataFrame) -> pd.Series:
    median_volume = _market_series(out, "market_median_volume_ratio")
    median_ret_20 = _market_series(out, "market_median_ret_20")
    ret_1_std = _market_series(out, "market_ret_1_std")
    limit_ratio = _market_series(out, "market_limit_ratio")
    median_gap = _market_series(out, "market_median_gap")
    median_close_pos = _market_series(out, "market_median_close_pos")
    median_ret_5 = _market_series(out, "market_median_ret_5")

    limit_ma20_prior = limit_ratio.shift(1).rolling(20, min_periods=20).mean()
    ret20_ma20_prior = median_ret_20.shift(1).rolling(20, min_periods=20).mean()
    volatility_ma5_prior = ret_1_std.shift(1).rolling(5, min_periods=5).mean()
    ret20_ma3_prior = median_ret_20.shift(1).rolling(3, min_periods=3).mean()
    close_pos_ma10_prior = median_close_pos.shift(1).rolling(10, min_periods=10).mean()
    gap_ma20_prior = median_gap.shift(1).rolling(20, min_periods=20).mean()

    active_volume = median_volume > 1.374124

    limit_cycle = (median_volume <= 1.374124) & (limit_ma20_prior > 0.037792)

    turbulent_base = (
        (median_volume <= 1.374124)
        & (limit_ma20_prior <= 0.037792)
        & (ret20_ma20_prior <= 0.105324)
        & (volatility_ma5_prior > 0.031407)
    )

    turbulent_reversal = turbulent_base & (
        (ret20_ma3_prior <= -0.117013)
        | (
            (ret20_ma3_prior > -0.117013)
            & (
                ((close_pos_ma10_prior <= 0.520454) & (gap_ma20_prior > 0.000017))
                | ((close_pos_ma10_prior > 0.520454) & (median_ret_5 <= 0.018448))
            )
        )
    )

    return (active_volume | limit_cycle | turbulent_reversal).fillna(False)


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    required = {
        "amount_base_20",
        "candidate_priority",
        "close_pos",
        "gap_pct",
        "intraday_ret",
        "lower_shadow_pct",
        "market_limit_ratio",
        "market_median_close_pos",
        "market_median_gap",
        "market_median_ret_20",
        "market_median_ret_5",
        "market_median_volume_ratio",
        "market_ret_1_std",
        "ret_1",
        "ret_20",
        "volume_ratio",
    }
    missing = sorted(required - set(df.columns), key=str.casefold)
    if missing:
        raise ValueError(f"opening gap signal stage is missing columns: {missing}")
    out, source_marked_sorted = prepare_panel(df)
    gap_rejection = (
        out["gap_pct"].between(-0.085, -0.010)
        & (out["intraday_ret"] >= 0.025)
        & out["ret_1"].between(-0.055, 0.019)
        & (out["close_pos"] >= 0.62)
        & (out["lower_shadow_pct"] >= 0.08)
        & out["ret_20"].between(-0.18, 0.65)
        & out["volume_ratio"].between(0.35, 4.50)
        & (out["amount_base_20"] >= 2500.0)
    )
    buy_cond = (build_opening_gap_regime_signal(out) & gap_rejection).fillna(False)
    sell_cond = buy_cond.groupby(out["stock_code"], sort=False).shift(5, fill_value=False).fillna(False)
    out["__panel_buy_raw__"] = buy_cond.to_numpy(dtype=bool, copy=False)
    out["__panel_sell_raw__"] = sell_cond.to_numpy(dtype=bool, copy=False)
    result = restore_panel_order(out, source_marked_sorted=source_marked_sorted)
    buy_raw = result.pop("__panel_buy_raw__").astype(bool)
    sell_raw = result.pop("__panel_sell_raw__").astype(bool)
    return buy_raw, sell_raw, result


def compute_opening_gap_features(df: pd.DataFrame) -> pd.DataFrame:
    return _compute_panel_formula_features(df)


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
    FEATURE_GRAPH = FEATURE_GRAPH
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, compute_opening_gap_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


__all__ = ["Strategy", "build_opening_gap_regime_signal", "compute_opening_gap_features"]
