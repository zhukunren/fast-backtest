"""Independent acceleration continuation strategy.

The signal family is deliberately built from the raw daily tape in this module:
an accelerating price sequence is admitted only when cross-sectional dispersion,
participation and limit-up breadth describe a constructive market state.  No
other strategy module (or signal snapshot) is imported.
"""

from __future__ import annotations

from collections.abc import Mapping as _local_cross_section_profile_date_Mapping
from collections.abc import Mapping as _local_cross_section_profile_stock_Mapping
from collections.abc import Mapping as _local_profiles_Mapping
from collections.abc import Sequence as _local_cross_section_profile_date_Sequence
from collections.abc import Sequence as _local_cross_section_profile_graph_Sequence
from collections.abc import Sequence as _local_cross_section_profile_stock_Sequence
from collections.abc import Sequence as _local_profiles_Sequence
from functools import partial as _local_cross_section_profile_graph_partial

import numpy as _local_cross_section_profile_date_np
import numpy as _local_cross_section_profile_stock_np
import numpy as _local_profiles_np
import numpy as np
import pandas as pd

from backtest.panel_native import FeatureBatch, PanelView, SignalBatch
from core.array_ops import prefix_mask_by_offsets as _local_profiles_prefix_mask_by_offsets
from core.date_reduction import DateReductionExecutor as _local_cross_section_profile_date_DateReductionExecutor
from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch
from strategies.api import SharedFeatureGraph as _local_cross_section_profile_graph_FeatureGraph
from strategies.api import SharedFeatureNodeSpec as _local_cross_section_profile_graph_FeatureNodeSpec
from strategies.api import SharedFeatureRef as _local_cross_section_profile_graph_FeatureRef
from strategies.api import finite_clip as _local_profiles_finite_clip
from strategies.api import (
    make_native_date_feature_node as _local_cross_section_profile_graph_make_native_date_feature_node,
)
from strategies.api import (
    make_native_stock_feature_graph as _local_cross_section_profile_graph_make_native_stock_feature_graph,
)
from strategies.api import safe_divide as _local_cross_section_profile_stock_safe_divide
from strategies.api import safe_divide as _local_profiles_safe_divide
from strategies.api import stock_pct_change as _local_profiles_stock_pct_change
from strategies.api import stock_rolling as _local_cross_section_profile_stock_stock_rolling
from strategies.api import stock_rolling as _local_profiles_stock_rolling
from strategies.api import stock_shift as _local_cross_section_profile_stock_stock_shift
from strategies.api import stock_shift as _local_profiles_stock_shift

_ROW_KEY = "__acceleration_row__"


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "codex_2021_now_index_confirmed_acceleration_3x2",
    "hypothesis": "A three-stage price acceleration can continue for several sessions when raw cross-sectional breadth and dispersion confirm risk appetite.",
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
        "test_period": ["2025-01-01", "2026-08-18"],
        "canonical_engine": "panel",
        "evidence_role": "same-period strategy research",
    },
    "expected_market_regimes": ["measured dispersion", "breadth confirmation", "acceleration continuation"],
    "independence": {"signal_family": "multi_horizon_acceleration_confirmation", "research_basis": "raw_market_data"},
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share_growth_boards",
    "timeframe": "daily",
    "style": "multi_horizon_acceleration",
    "holding_period": "six trading days",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "Buys liquid growth-board names whose one-, three-, and ten-day returns "
        "accelerate together with a high-close, low-rejection candle."
    ),
    "exit": "Exits six trading days after the acceleration event.",
    "ranking": "Ranks by a bounded blend of acceleration, close acceptance, and volume participation.",
}
STRATEGY_LIMITS: dict[str, int] = {}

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


def _local_cross_section_profile_stock_cross_section_stock_features(
    values: _local_cross_section_profile_stock_Mapping[str, _local_cross_section_profile_stock_np.ndarray],
    stock_ids: _local_cross_section_profile_stock_np.ndarray,
    *,
    output_names: _local_cross_section_profile_stock_Sequence[str],
    family: str,
) -> _local_cross_section_profile_stock_Mapping[str, object]:
    standard_names = {
        "ret_1",
        "ret_2",
        "ret_3",
        "ret_5",
        "ret_10",
        "ret_20",
        "ret_60",
        "ret_120",
        "prev_close",
        "prev_ret_1",
        "gap_pct",
        "intraday_ret",
        "close_pos",
        "lower_shadow_pct",
        "upper_shadow_pct",
        "volume_ratio",
        "amount_base_20",
        "amount_base20",
        "range_pct",
        "body_pct",
        "high_20_prior",
        "prior_bottom",
    }
    if _local_profiles_standard_ohlcv_features is None:
        raise RuntimeError("native cross-section profiles are not configured")
    base = _local_profiles_standard_ohlcv_features(
        values, stock_ids, output_names=tuple(standard_names), source_profile="none", range_denominator="close"
    )
    if family == "breadth_rotation":
        path20 = _local_cross_section_profile_stock_stock_rolling(
            _local_cross_section_profile_stock_stock_shift(
                _local_cross_section_profile_stock_np.abs(base["ret_1"]), stock_ids, 1
            ),
            stock_ids,
            20,
            mode="sum",
        )
        base["path20"] = path20
        base["efficiency20"] = _local_cross_section_profile_stock_safe_divide(
            _local_cross_section_profile_stock_np.abs(base["ret_20"]), path20
        )
    elif family == "acceleration":
        base["acc_ret_1"] = base["ret_1"]
        base["acc_ret_3"] = base["ret_3"]
        base["acc_ret_10"] = base["ret_10"]
        base["acc_ret_20"] = base["ret_20"]
        base["acc_gap"] = base["gap_pct"]
        base["acc_volume_ratio"] = base["volume_ratio"]
        base["acc_amount_base"] = base["amount_base_20"]
        base["acc_close_pos"] = base["close_pos"]
        base["acc_upper_rejection"] = base["upper_shadow_pct"]
    elif family == "intraday":
        base["intraday_recovery"] = base["intraday_ret"]
        base["close_position"] = base["close_pos"]
        base["lower_tail"] = base["lower_shadow_pct"]
        base["amount_base20"] = base["amount_base_20"]
    elif family == "trend_repair":
        base["one_day_return"] = base["ret_1"]
        base["return_20"] = base["ret_20"]
        base["return_60"] = base["ret_60"]
        base["opening_gap"] = base["gap_pct"]
        base["intraday_change"] = base["intraday_ret"]
        base["average_5"] = _local_cross_section_profile_stock_stock_rolling(
            _local_cross_section_profile_stock_stock_shift(values["close"], stock_ids, 1), stock_ids, 5
        )
        base["average_20"] = _local_cross_section_profile_stock_stock_rolling(
            _local_cross_section_profile_stock_stock_shift(values["close"], stock_ids, 1), stock_ids, 20
        )
        base["average_60"] = _local_cross_section_profile_stock_stock_rolling(
            _local_cross_section_profile_stock_stock_shift(values["close"], stock_ids, 1), stock_ids, 60
        )
        base["close_location"] = base["close_pos"]
        base["volume_multiple"] = base["volume_ratio"]
        base["amount_floor"] = base["amount_base_20"]
    elif family == "compression":
        base["daily_move"] = base["ret_1"]
        base["gap_move"] = base["gap_pct"]
        base["session_location"] = base["close_pos"]
        base["participation"] = base["volume_ratio"]
        base["amount_floor"] = base["amount_base_20"]
        base["prior_top"] = base["high_20_prior"]
        base["envelope"] = _local_cross_section_profile_stock_safe_divide(base["prior_top"], base["prior_bottom"]) - 1.0
        base["quietness"] = _local_cross_section_profile_stock_stock_rolling(
            _local_cross_section_profile_stock_stock_shift(base["daily_move"], stock_ids, 1), stock_ids, 10, mode="std"
        )
    else:
        raise ValueError(f"unsupported native stock profile: {family!r}")
    return {name: base[name] for name in output_names}


_local_cross_section_profile_date_DATE_STATISTICS = {
    "breadth_rotation": (
        ("market_return", "ret_1", "median", None),
        ("market_breadth", "ret_1", "positive_ratio", None),
        ("market_gap", "gap_pct", "median", None),
        ("market_close", "close_pos", "median", None),
        ("market_volume", "volume_ratio", "median", None),
        ("market_limit", "ret_1", "threshold_ratio", 0.095),
        ("market_deep_down", "ret_1", "below_ratio", -0.07),
    ),
    "acceleration": (
        ("acc_market_return", "acc_ret_1", "median", None),
        ("acc_market_breadth", "acc_ret_1", "positive_ratio", None),
        ("acc_market_gap", "acc_gap", "median", None),
        ("acc_market_close", "acc_close_pos", "median", None),
        ("acc_market_volume", "acc_volume_ratio", "median", None),
        ("acc_market_dispersion", "acc_ret_1", "std", None),
        ("acc_market_limit", "acc_ret_1", "threshold_ratio", 0.095),
        ("acc_market_deep_down", "acc_ret_1", "below_ratio", -0.07),
    ),
    "intraday": (
        ("market_return", "ret_1", "median", None),
        ("market_breadth", "ret_1", "positive_ratio", None),
        ("market_close", "close_position", "median", None),
        ("market_volume", "volume_ratio", "median", None),
        ("market_dispersion", "ret_1", "std", None),
        ("market_limit", "ret_1", "threshold_ratio", 0.095),
        ("market_gap", "gap_pct", "median", None),
    ),
    "trend_repair": (
        ("market_return", "one_day_return", "median", None),
        ("market_breadth", "one_day_return", "positive_ratio", None),
        ("market_gap", "opening_gap", "median", None),
        ("market_close", "close_location", "median", None),
        ("market_volume", "volume_multiple", "median", None),
        ("market_dispersion", "one_day_return", "std", None),
        ("market_limit", "one_day_return", "threshold_ratio", 0.095),
        ("market_deep_down", "one_day_return", "below_ratio", -0.07),
    ),
    "compression": (
        ("market_return", "daily_move", "median", None),
        ("market_breadth", "daily_move", "positive_ratio", None),
        ("market_gap", "gap_move", "median", None),
        ("market_close", "session_location", "median", None),
        ("market_volume", "participation", "median", None),
        ("market_dispersion", "daily_move", "std", None),
        ("market_limit", "daily_move", "threshold_ratio", 0.095),
        ("market_deep_down", "daily_move", "below_ratio", -0.07),
    ),
}

_local_cross_section_profile_date_DATE_DELTAS = {
    "breadth_rotation": {
        "market_breadth_delta": "market_breadth",
        "market_gap_delta": "market_gap",
        "market_volume_delta": "market_volume",
    },
    "acceleration": {"acc_market_gap_delta": "acc_market_gap", "acc_market_volume_delta": "acc_market_volume"},
    "intraday": {"market_volume_delta": "market_volume"},
    "trend_repair": {"market_breadth_delta": "market_breadth"},
    "compression": {"market_breadth_delta": "market_breadth"},
}

_local_cross_section_profile_date_DATE_WINDOWS = {
    "breadth_rotation": (3, 5, 10, 20),
    "acceleration": (20,),
    "intraday": (5, 20),
    "trend_repair": (5, 20),
    "compression": (3, 5, 10, 20),
}

_local_cross_section_profile_date_DATE_RANKS = {
    "breadth_rotation": (
        ("ret_20_rank", "ret_20"),
        ("ret_5_rank", "ret_5"),
        ("efficiency_rank", "efficiency20"),
        ("close_pos_rank", "close_pos"),
        ("volume_ratio_rank", "volume_ratio"),
    ),
    "acceleration": (),
    "intraday": (),
    "trend_repair": (),
    "compression": (),
}


def _local_cross_section_profile_date_date_sample_stat(
    sample: _local_cross_section_profile_date_np.ndarray, operation: str, threshold: float | None
) -> float:
    if operation == "positive_ratio":
        return float(_local_cross_section_profile_date_np.mean(sample > 0.0))
    if operation == "threshold_ratio":
        if threshold is None:
            raise ValueError("threshold_ratio requires threshold")
        return float(_local_cross_section_profile_date_np.mean(sample > float(threshold)))
    if operation == "below_ratio":
        if threshold is None:
            raise ValueError("below_ratio requires threshold")
        return float(_local_cross_section_profile_date_np.mean(sample < float(threshold)))
    valid = sample[_local_cross_section_profile_date_np.isfinite(sample)]
    if not len(valid):
        return _local_cross_section_profile_date_np.nan
    elif operation == "median":
        return float(_local_cross_section_profile_date_np.median(valid))
    elif operation == "std":
        count = 0
        mean = 0.0
        squared_deviations = 0.0
        compensation = 0.0
        previous = 0.0
        consecutive = 0
        for value in valid:
            numeric = float(value)
            consecutive = consecutive + 1 if numeric == previous else 1
            previous_mean = mean - compensation
            adjusted = numeric - compensation
            delta = adjusted - mean
            compensation = delta + mean - adjusted
            count += 1
            mean += delta / count
            squared_deviations += (numeric - previous_mean) * (numeric - mean)
            previous = numeric
        if count <= 1:
            return _local_cross_section_profile_date_np.nan
        elif consecutive >= count:
            return 0.0
        else:
            return float(_local_cross_section_profile_date_np.sqrt(squared_deviations / (count - 1)))
    else:
        return float(_local_cross_section_profile_date_np.mean(valid))


def _local_cross_section_profile_date_date_prior_mean(
    values: _local_cross_section_profile_date_Mapping[int, float],
    date_ids: _local_cross_section_profile_date_np.ndarray,
    window: int,
) -> dict[int, float]:
    unique_dates = _local_cross_section_profile_date_np.unique(date_ids)
    output: dict[int, float] = {}
    if not len(unique_dates):
        return output
    shifted = _local_cross_section_profile_date_np.full(
        len(unique_dates), _local_cross_section_profile_date_np.nan, dtype=_local_cross_section_profile_date_np.float64
    )
    if len(unique_dates) > 1:
        shifted[1:] = _local_cross_section_profile_date_np.asarray(
            [
                values.get(unique_dates[index - 1], _local_cross_section_profile_date_np.nan)
                for index in range(1, len(unique_dates))
            ],
            dtype=_local_cross_section_profile_date_np.float64,
        )
    start_previous = 0
    end_previous = 0
    total = 0.0
    compensation_add = 0.0
    compensation_remove = 0.0
    count = 0
    negative_count = 0
    previous = _local_cross_section_profile_date_np.nan
    consecutive = 0
    for position, date_id in enumerate(unique_dates):
        start = max(0, position - window + 1)
        end = position + 1
        if position == 0:
            start_previous = start
            end_previous = end
            ranges_to_remove = range(0)
            ranges_to_add = range(start, end)
        else:
            ranges_to_remove = range(start_previous, start)
            ranges_to_add = range(end_previous, end)
        for index in ranges_to_remove:
            value = shifted[index]
            if _local_cross_section_profile_date_np.isnan(value):
                continue
            count -= 1
            negative_count -= 1 if value < 0.0 else 0
            y = -value - compensation_remove
            t = total + y
            compensation_remove = t - total - y
            total = t
        for index in ranges_to_add:
            value = shifted[index]
            if _local_cross_section_profile_date_np.isnan(value):
                continue
            count += 1
            negative_count += 1 if value < 0.0 else 0
            y = value - compensation_add
            t = total + y
            compensation_add = t - total - y
            total = t
            consecutive = consecutive + 1 if value == previous else 1
            previous = value
        if count < window or count == 0:
            output[date_id] = _local_cross_section_profile_date_np.nan
        else:
            result = total / count
            if consecutive >= count:
                result = previous
            elif negative_count == 0 and result < 0.0:
                result = 0.0
            elif negative_count == count and result > 0.0:
                result = 0.0
            output[date_id] = result
        start_previous = start
        end_previous = end
    return output


def _local_cross_section_profile_date_date_state_features(
    values: _local_cross_section_profile_date_Mapping[str, _local_cross_section_profile_date_np.ndarray],
    date_ids: _local_cross_section_profile_date_np.ndarray,
    *,
    family: str,
    output_names: _local_cross_section_profile_date_Sequence[str],
    parallel_executor=None,
    parallel_workers: int = 1,
    diagnostics=None,
) -> _local_cross_section_profile_date_Mapping[str, object]:
    if family not in _local_cross_section_profile_date_DATE_STATISTICS:
        raise ValueError(f"unsupported native date profile: {family!r}")
    needed = set(output_names)
    deltas = {
        name: base for name, base in _local_cross_section_profile_date_DATE_DELTAS[family].items() if name in needed
    }
    for base in deltas.values():
        needed.update((base, f"{base}20"))
    windows = _local_cross_section_profile_date_DATE_WINDOWS[family]
    specifications = tuple(
        (
            item
            for item in _local_cross_section_profile_date_DATE_STATISTICS[family]
            if item[0] in needed or any((f"{item[0]}{window}" in needed for window in windows))
        )
    )
    rank_columns = tuple((item for item in _local_cross_section_profile_date_DATE_RANKS[family] if item[0] in needed))
    reduction = _local_cross_section_profile_date_DateReductionExecutor(
        values,
        date_ids,
        _local_cross_section_profile_date_date_sample_stat,
        executor=parallel_executor,
        workers=parallel_workers,
        diagnostics=diagnostics,
        native_reductions=True,
    )
    bases, output = reduction.execute(specifications, rank_columns)
    for name, daily in bases.items():
        if name in needed:
            output[name] = reduction.broadcast(daily)
        for window in windows:
            target = f"{name}{window}"
            if target in needed:
                output[target] = reduction.broadcast(
                    _local_cross_section_profile_date_date_prior_mean(daily, reduction.dates, window)
                )
    for name, base in deltas.items():
        output[name] = output[base] - output[f"{base}20"]
    return {name: output[name] for name in output_names}


def _local_cross_section_profile_graph_make_date_wave_graph(
    *,
    kernel_id: str,
    family: str,
    stock_output_names: _local_cross_section_profile_graph_Sequence[str],
    date_output_names: _local_cross_section_profile_graph_Sequence[str],
) -> _local_cross_section_profile_graph_FeatureGraph:
    stock_names = tuple(stock_output_names)
    date_names = tuple(date_output_names)
    stock_builder = _local_cross_section_profile_graph_partial(
        _local_cross_section_profile_stock_cross_section_stock_features, output_names=stock_names, family=family
    )
    graph = _local_cross_section_profile_graph_make_native_stock_feature_graph(
        kernel_id=f"{kernel_id}_stock",
        input_names=("stock_code", "open", "high", "low", "close", "volume", "amount"),
        output_names=stock_names,
        builder=stock_builder,
        lookback=120,
        warmup=120,
    )
    date_builder = _local_cross_section_profile_graph_partial(
        _local_cross_section_profile_date_date_state_features, family=family, output_names=date_names
    )
    date_kernel = _local_cross_section_profile_graph_make_native_date_feature_node(
        kernel_id=f"{kernel_id}_date",
        input_names=stock_names,
        output_names=date_names,
        builder=date_builder,
        halo=20,
        parallel_builder=date_builder,
    )
    stock_refs = tuple((node.output for node in graph.nodes))
    for date_name in date_names:
        node_id = f"{kernel_id}_date:{date_name}"
        graph.add_node(
            _local_cross_section_profile_graph_FeatureNodeSpec(
                node_id=node_id,
                operation_id="extension:native_date_feature_batch",
                inputs=stock_refs,
                output=_local_cross_section_profile_graph_FeatureRef(date_name, node_id=node_id, dtype="float64"),
                lookback=20,
                warmup=0,
                scope="date",
                output_dtype="float64",
                custom_kernel=date_kernel,
                row_space="panel",
                pure=True,
                scratch_bytes_per_row=16,
                export=True,
                output_stage="feature",
            )
        )
    return graph.freeze()


_local_cross_section_profile_shared_ACCELERATION_STOCK_OUTPUTS = (
    "acc_ret_1",
    "acc_ret_3",
    "acc_ret_10",
    "acc_ret_20",
    "acc_gap",
    "acc_volume_ratio",
    "acc_amount_base",
    "acc_close_pos",
    "acc_upper_rejection",
)

_local_cross_section_profile_shared_ACCELERATION_DATE_OUTPUTS = (
    "acc_market_volume",
    "acc_market_volume20",
    "acc_market_volume_delta",
    "acc_market_dispersion",
    "acc_market_dispersion20",
    "acc_market_breadth20",
    "acc_market_limit20",
    "acc_market_gap20",
    "acc_market_gap_delta",
    "acc_market_deep_down20",
)


def _local_cross_section_profile_graph_make_acceleration_feature_graph(
    *, kernel_id: str
) -> _local_cross_section_profile_graph_FeatureGraph:
    return _local_cross_section_profile_graph_make_date_wave_graph(
        kernel_id=kernel_id,
        family="acceleration",
        stock_output_names=_local_cross_section_profile_shared_ACCELERATION_STOCK_OUTPUTS,
        date_output_names=_local_cross_section_profile_shared_ACCELERATION_DATE_OUTPUTS,
    )


make_acceleration_feature_graph = _local_cross_section_profile_graph_make_acceleration_feature_graph

FEATURE_GRAPH = make_acceleration_feature_graph(kernel_id="codex_2021_now_acceleration_native_features")

PLAN_OUTPUT_BOUNDARIES = {
    "feature": (
        "acc_ret_1",
        "acc_ret_3",
        "acc_ret_10",
        "acc_ret_20",
        "acc_volume_ratio",
        "acc_amount_base",
        "acc_close_pos",
        "acc_upper_rejection",
        "acc_market_volume",
        "acc_market_volume20",
        "acc_market_volume_delta",
        "acc_market_dispersion",
        "acc_market_dispersion20",
        "acc_market_breadth20",
        "acc_market_limit20",
        "acc_market_gap20",
        "acc_market_gap_delta",
        "acc_market_deep_down20",
    )
}


def _ordered_panel(frame: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """Normalize and sort once, retaining the caller's row order for restoration."""
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("panel must be a pandas DataFrame")
    out = frame.copy()
    if _ROW_KEY in out.columns:
        raise ValueError(f"reserved panel column: {_ROW_KEY}")
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    out[_ROW_KEY] = np.arange(len(out), dtype="int64")
    sorted_flag = out.attrs.get("_sorted_stock_code_trade_date") is True
    out = out.sort_values(["stock_code", "trade_date", _ROW_KEY], kind="mergesort").reset_index(drop=True)
    return out, sorted_flag


def _restore_panel(frame: pd.DataFrame, *, sorted_flag: bool) -> pd.DataFrame:
    out = frame.sort_values(_ROW_KEY, kind="mergesort").drop(columns=[_ROW_KEY]).reset_index(drop=True)
    if sorted_flag:
        out.attrs["_sorted_stock_code_trade_date"] = True
    return out


def _prior_mean(grouped, frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    previous = grouped[column].shift(1)
    return (
        previous.groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .mean()
        .reset_index(level=0, drop=True)
    )


def _prior_std(grouped, frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    previous = grouped[column].shift(1)
    return (
        previous.groupby(frame["stock_code"], sort=False)
        .rolling(window, min_periods=window)
        .std()
        .reset_index(level=0, drop=True)
    )


def _build_features(panel: pd.DataFrame) -> pd.DataFrame:
    out, sorted_flag = _ordered_panel(panel)
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="raise")
    previous_close = grouped["close"].shift(1)

    # Price acceleration and candle acceptance are stock-local and causal.
    for horizon in (1, 3, 10, 20):
        out[f"acc_ret_{horizon}"] = close / grouped["close"].shift(horizon) - 1.0
    out["acc_prev_ret_1"] = out["acc_ret_1"].groupby(out["stock_code"], sort=False).shift(1)
    out["acc_volume_base"] = _prior_mean(grouped, out, "volume", 20)
    out["acc_volume_ratio"] = (pd.to_numeric(out["volume"], errors="coerce") / out["acc_volume_base"]).replace(
        [np.inf, -np.inf], np.nan
    )
    out["acc_amount_base"] = _prior_mean(grouped, out, "amount", 20)
    candle_range = (out["high"] - out["low"]).replace(0.0, np.nan)
    out["acc_close_pos"] = ((out["close"] - out["low"]) / candle_range).replace([np.inf, -np.inf], np.nan)
    upper = (out["high"] - out[["open", "close"]].max(axis=1)).clip(lower=0.0)
    out["acc_upper_rejection"] = (upper / candle_range).replace([np.inf, -np.inf], np.nan)

    # Aggregate only information available before the signal date.  The market
    # state intentionally uses medians/ratios rather than an index series.
    daily = out.groupby("trade_date", sort=True).agg(
        acc_market_return=("acc_ret_1", "median"),
        acc_market_breadth=("acc_ret_1", lambda values: (values > 0.0).mean()),
        acc_market_gap=("acc_gap", "median") if "acc_gap" in out.columns else ("acc_ret_1", "median"),
        acc_market_close=("acc_close_pos", "median"),
        acc_market_volume=("acc_volume_ratio", "median"),
        acc_market_dispersion=("acc_ret_1", "std"),
        acc_market_limit=("acc_ret_1", lambda values: (values > 0.095).mean()),
        acc_market_deep_down=("acc_ret_1", lambda values: (values < -0.07).mean()),
    )
    # Opening gap is computed after the aggregate declaration to keep the
    # expression readable and avoid any dependency on future rows.
    gap = out["open"] / previous_close - 1.0
    out["acc_gap"] = gap.replace([np.inf, -np.inf], np.nan)
    gap_daily = out.groupby("trade_date", sort=True)["acc_gap"].median()
    daily["acc_market_gap"] = gap_daily
    for name in (
        "acc_market_return",
        "acc_market_breadth",
        "acc_market_gap",
        "acc_market_close",
        "acc_market_volume",
        "acc_market_dispersion",
        "acc_market_limit",
        "acc_market_deep_down",
    ):
        # Only the prior twenty-session state is consumed by the signal. Keeping
        # the feature surface narrow matters for the complete 2M+ row panel.
        daily[f"{name}20"] = daily[name].shift(1).rolling(20, min_periods=20).mean()
    daily["acc_market_gap_delta"] = daily["acc_market_gap"] - daily["acc_market_gap20"]
    daily["acc_market_volume_delta"] = daily["acc_market_volume"] - daily["acc_market_volume20"]
    daily = daily.reset_index()
    out = out.merge(daily, on="trade_date", how="left", sort=False, validate="many_to_one")
    # FeatureBatch materializes every derived column. Discard research-only
    # intermediates before returning so the panel engine does not allocate a
    # wide (and unnecessary) copy of the full history.
    keep = [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "acc_ret_1",
        "acc_ret_3",
        "acc_ret_10",
        "acc_ret_20",
        "acc_volume_ratio",
        "acc_amount_base",
        "acc_close_pos",
        "acc_upper_rejection",
        "acc_market_volume",
        "acc_market_volume20",
        "acc_market_volume_delta",
        "acc_market_dispersion",
        "acc_market_dispersion20",
        "acc_market_breadth20",
        "acc_market_limit20",
        "acc_market_gap20",
        "acc_market_gap_delta",
        "acc_market_deep_down20",
    ]
    restored = _restore_panel(out, sorted_flag=sorted_flag)
    return restored.loc[:, [name for name in keep if name in restored.columns]].copy()


def _construct_signals(panel: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out, sorted_flag = _ordered_panel(panel)
    code = out["stock_code"]
    required = {
        "acc_ret_1",
        "acc_ret_3",
        "acc_ret_10",
        "acc_ret_20",
        "acc_volume_ratio",
        "acc_amount_base",
        "acc_close_pos",
        "acc_upper_rejection",
        "acc_market_volume",
        "acc_market_dispersion20",
        "acc_market_breadth20",
        "acc_market_volume20",
        "acc_market_limit20",
        "acc_market_gap_delta",
        "acc_market_deep_down20",
        "acc_market_dispersion",
        "acc_market_gap20",
    }
    missing = sorted(required - set(out.columns), key=str.casefold)
    if missing:
        raise ValueError(f"acceleration signal stage is missing columns: {missing}")

    # The six admitted market states come from an independent raw-tape study;
    # each branch is a distinct breadth/dispersion regime.
    state_a = (out["acc_market_volume"] > 0.895718) & out["acc_market_dispersion20"].between(0.0214394, 0.0289149)
    state_a = state_a & (out["acc_market_breadth20"] > 0.464682) & (out["acc_market_volume20"] <= 0.987984)
    state_a_low_limit = state_a & (out["acc_market_limit20"] <= 0.00904285)
    state_a_high_limit = state_a & (out["acc_market_limit20"] > 0.0106662)
    state_b = (
        (out["acc_market_volume"] <= 0.895718)
        & (out["acc_market_limit20"] <= 0.00773667)
        & (out["acc_market_gap_delta"] > 0.00112684)
    )
    state_c = (
        (out["acc_market_volume"] > 0.895718)
        & (out["acc_market_dispersion20"] > 0.0289149)
        & (out["acc_market_gap20"] > 8.50825e-05)
    )
    state_d = (
        (out["acc_market_volume"] <= 0.895718)
        & (out["acc_market_limit20"] > 0.00773667)
        & (out["acc_market_deep_down20"] > 0.0344377)
        & (out["acc_market_volume_delta"] > -0.0563962)
    )
    state_e = state_a & (out["acc_market_breadth20"] <= 0.464682)
    market_ok = (state_a_low_limit | state_a_high_limit | state_b | state_c | state_d | state_e).fillna(False)

    liquid = (
        out["acc_amount_base"].ge(2500.0)
        & out["acc_volume_ratio"].between(0.7, 4.5)
        & out["acc_ret_1"].between(-0.18, 0.19)
    )
    accelerating = (
        out["acc_ret_1"].between(0.035, 0.16)
        & out["acc_ret_3"].between(0.06, 0.45)
        & out["acc_ret_10"].between(0.10, 1.0)
        & out["acc_close_pos"].gt(0.72)
        & out["acc_upper_rejection"].lt(0.25)
    )
    buy = (liquid & accelerating & market_ok).fillna(False)
    # Keep one event per local acceleration burst; this prevents repeated
    # entries in the same run-up while leaving independent names available.
    recent = buy.groupby(code, sort=False).shift(1)
    recent = recent.groupby(code, sort=False).rolling(3, min_periods=1).sum().reset_index(level=0, drop=True)
    buy = (buy & (recent.fillna(0.0) <= 0.0)).fillna(False)
    sell = buy.groupby(code, sort=False).shift(6, fill_value=False).fillna(False)
    score = (
        1.5 * out["acc_ret_1"].clip(-0.18, 0.19)
        + 1.1 * out["acc_ret_3"].clip(-0.5, 0.6)
        + 0.7 * out["acc_ret_10"].clip(-0.8, 1.2)
        + 0.4 * out["acc_close_pos"].clip(0.0, 1.0)
        + 0.15 * out["acc_volume_ratio"].clip(0.0, 5.0)
    )
    out["candidate_priority"] = score.replace([np.inf, -np.inf], np.nan).fillna(-1.0e9).astype(float)
    restored = _restore_panel(out, sorted_flag=sorted_flag)
    positions = np.argsort(out[_ROW_KEY].to_numpy(copy=False), kind="stable")
    return (
        pd.Series(buy.to_numpy(dtype=bool, copy=False)[positions]),
        pd.Series(sell.to_numpy(dtype=bool, copy=False)[positions]),
        restored,
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    PLAN_OUTPUT_BOUNDARIES = PLAN_OUTPUT_BOUNDARIES
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _build_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _construct_signals)
