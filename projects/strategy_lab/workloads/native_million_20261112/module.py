"""Self-contained native assembly workload for engineering-scale generation.

All custom calculations and wiring live here. The finite choices below are this
workload's research design, not an operator vocabulary imposed by the composer.
No market-return or behavioral-independence claim follows from this workload.
"""

from __future__ import annotations

import copy
import hashlib
import json
from itertools import combinations
from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, resolve_declared_parameters

ENTRY_NAMES = [
    "trend_follow",
    "liquidity_expansion",
    "range_reversal",
    "price_breakout",
    "low_volatility",
    "cross_strength",
    "breadth_support",
    "drawdown_recovery",
    "efficient_trend",
    "positive_slope",
    "directional_flow",
    "accumulation_positive",
    "gap_follow",
    "band_reversion",
    "downside_stable",
    "range_compression",
    "volume_stability",
    "serial_persistence",
    "close_strength",
    "support_hold",
]
EXIT_NAMES = [
    "exit_momentum",
    "exit_trend",
    "exit_range",
    "exit_volatility",
    "exit_flow",
    "exit_support",
    "exit_band",
    "exit_efficiency",
]
SCORE_NAMES = [
    "score_momentum",
    "score_quality",
    "score_pressure",
    "score_reversal",
    "score_efficient",
    "score_flow",
    "score_slope",
    "score_stability",
]
MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "self_contained_native_million",
    "description": "OHLCV causal blocks, custom market breadth, native rank/zscore and engine drawdown policy.",
    "choices": {
        "entry": [list(items) for size in (1, 2, 3, 4) for items in combinations(ENTRY_NAMES, size)],
        "join": ["all", "any"],
        "exit": EXIT_NAMES,
        "score": SCORE_NAMES,
        "risk": ["none", "drawdown"],
    },
    "parameter_grid": {},
}
CHOICE_KEYS = MappingProxyType(
    {
        name: frozenset(json.dumps(item, sort_keys=True, allow_nan=False) for item in values)
        for name, values in MODULE_SPEC["choices"].items()
    }
)

DEFAULT_SELECTION = {
    "entry": ["trend_follow"],
    "join": "all",
    "exit": "exit_momentum",
    "score": "score_momentum",
    "risk": "none",
}
BASE_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "self_contained_native_million",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "strategy_parameter_specs": {
        "window": {"type": "int", "default": 20, "min": 2, "max": 500},
        "return_period": {"type": "int", "default": 10, "min": 1, "max": 500},
        "short_period": {"type": "int", "default": 5, "min": 1, "max": 500},
    },
    "cross_section_specs": [
        {
            "method": "rank",
            "source_col": "momentum",
            "pct_col": "momentum_pct",
            "ascending": True,
            "rank_method": "average",
            "denominator": "valid",
            "group_by": [],
            "sample": {
                "population": "eligible",
                "mask_col": "",
                "missing": "drop",
                "finite_only": True,
                "group_missing": "drop",
            },
        },
        {
            "method": "zscore",
            "source_col": "volatility",
            "output_col": "volatility_z",
            "min_samples": 3,
            "sample": {
                "population": "eligible",
                "mask_col": "",
                "missing": "drop",
                "finite_only": True,
                "group_missing": "drop",
            },
        },
    ],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_META = BASE_META
PARAMETER_NOTES = {
    "window": "positive trading bars; full-window warmup",
    "return_period": "positive return lag in trading bars",
    "short_period": "positive short-return lag in trading bars",
}


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({name: _freeze(item) for name, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _divide(left, right):
    left, right = np.broadcast_arrays(np.asarray(left, dtype=float), np.asarray(right, dtype=float))
    with np.errstate(all="ignore"):
        return np.divide(left, right, out=np.full(left.shape, np.nan), where=np.isfinite(right) & (right != 0))


def _stock_series(panel, values):
    frame = pd.DataFrame(
        {
            "stock_id": panel.stock_id_by_row,
            "trade_date": panel.column("trade_date"),
            "value": np.asarray(values, dtype=float),
            "position": np.arange(panel.row_count),
        }
    )
    return frame.sort_values(["stock_id", "trade_date"], kind="stable")


def _restore(frame, values):
    result = np.empty(len(frame), dtype=float)
    result[frame["position"].to_numpy()] = np.asarray(values, dtype=float)
    return result


def _lag(panel, values, periods):
    if type(periods) is not int or periods < 1:
        raise ValueError("lag must use positive trading bars")
    frame = _stock_series(panel, values)
    result = frame.groupby("stock_id", sort=False)["value"].shift(periods)
    return _restore(frame, result)


def _rolling(panel, values, window, method):
    if type(window) is not int or window < 2:
        raise ValueError("window must use positive trading bars >=2")
    frame = _stock_series(panel, values)

    def calculate(group):
        rolling = group.rolling(window, min_periods=window)
        return rolling.std(ddof=0) if method == "std" else getattr(rolling, method)()

    result = frame.groupby("stock_id", sort=False)["value"].transform(calculate)
    return _restore(frame, result)


def return_features(panel, parameters):
    close = panel.column("close")
    return {
        "momentum": _divide(close, _lag(panel, close, parameters["return_period"])) - 1,
        "short_return": _divide(close, _lag(panel, close, parameters["short_period"])) - 1,
    }


def trend_features(panel, parameters):
    close = panel.column("close")
    mean = _rolling(panel, close, parameters["window"], "mean")
    return {"trend_deviation": _divide(close, mean) - 1}


def volume_features(panel, parameters):
    volume = panel.column("volume")
    mean = _rolling(panel, volume, parameters["window"], "mean")
    return {
        "volume_relative": _divide(volume, mean),
        "volume_cv": _divide(_rolling(panel, volume, parameters["window"], "std"), mean),
    }


def range_features(panel, parameters):
    low = _rolling(panel, panel.column("low"), parameters["window"], "min")
    high = _rolling(panel, panel.column("high"), parameters["window"], "max")
    return {
        "range_position": _divide(panel.column("close") - low, high - low),
        "breakout_level": _lag(panel, high, 1),
        "support_level": _lag(panel, low, 1),
    }


def volatility_features(panel, parameters):
    close = panel.column("close")
    changes = _divide(close, _lag(panel, close, 1)) - 1
    return {"volatility": _rolling(panel, changes, parameters["window"], "std")}


def candle_features(panel, parameters):
    return {
        "candle_pressure": _divide(
            panel.column("close") - panel.column("open"), panel.column("high") - panel.column("low")
        )
    }


def breadth_features(panel, parameters):
    # Full same-date sample, eligible + finite stock histories only. Fill all
    # original positions, preserving unknown dates as NaN rather than false zero.
    close = panel.column("close")
    mean = _rolling(panel, close, parameters["window"], "mean")
    eligible = (
        np.ones(panel.row_count, dtype=bool)
        if panel.universe_eligible is None
        else np.asarray(panel.universe_eligible, dtype=bool)
    )
    valid = eligible & np.isfinite(close) & np.isfinite(mean)
    observations = np.where(valid, (close > mean).astype(float), np.nan)
    breadth = pd.Series(observations).groupby(np.asarray(panel.column("trade_date")), sort=False).transform("mean")
    return {"market_breadth": breadth.to_numpy(copy=True)}


def drawdown_features(panel, parameters):
    close = panel.column("close")
    peak = _rolling(panel, close, parameters["window"], "max")
    return {"price_drawdown": _divide(close, peak) - 1}


def trend_follow(panel, parameters):
    trend, momentum = panel.column("trend_deviation"), panel.column("momentum")
    return np.isfinite(trend) & np.isfinite(momentum) & (trend > 0) & (momentum > 0)


def liquidity_expansion(panel, parameters):
    values = panel.column("volume_relative")
    return np.isfinite(values) & (values > 1.15)


def range_reversal(panel, parameters):
    position, pressure = panel.column("range_position"), panel.column("candle_pressure")
    return np.isfinite(position) & np.isfinite(pressure) & (position < 0.3) & (pressure > 0)


def price_breakout(panel, parameters):
    close, previous_high = panel.column("close"), panel.column("breakout_level")
    return np.isfinite(close) & np.isfinite(previous_high) & (close > previous_high)


def low_volatility(panel, parameters):
    values = panel.column("volatility_z")
    return np.isfinite(values) & (values < 0)


def cross_strength(panel, parameters):
    values = panel.column("momentum_pct")
    return np.isfinite(values) & (values > 0.65)


def breadth_support(panel, parameters):
    values = panel.column("market_breadth")
    return np.isfinite(values) & (values > 0.55)


def drawdown_recovery(panel, parameters):
    values, change = panel.column("price_drawdown"), panel.column("short_return")
    return np.isfinite(values) & np.isfinite(change) & (values < -0.03) & (change > 0)


def entry_all(masks):
    return np.logical_and.reduce(masks)


def entry_any(masks):
    return np.logical_or.reduce(masks)


def exit_momentum(panel, parameters):
    values = panel.column("momentum")
    return np.isfinite(values) & (values < -0.02)


def exit_trend(panel, parameters):
    values = panel.column("trend_deviation")
    return np.isfinite(values) & (values < -0.01)


def exit_range(panel, parameters):
    values, change = panel.column("range_position"), panel.column("short_return")
    return np.isfinite(values) & np.isfinite(change) & (values > 0.8) & (change < 0)


def exit_volatility(panel, parameters):
    values, change = panel.column("volatility_z"), panel.column("momentum")
    return np.isfinite(values) & np.isfinite(change) & (values > 1.5) & (change < 0)


def score_momentum(panel, parameters):
    return panel.column("momentum").copy()


def score_quality(panel, parameters):
    return _divide(panel.column("momentum"), panel.column("volatility"))


def score_pressure(panel, parameters):
    return panel.column("candle_pressure") * panel.column("volume_relative")


def score_reversal(panel, parameters):
    return (1 - panel.column("range_position")) * (-panel.column("price_drawdown"))


def efficiency_features(panel, parameters):
    close = panel.column("close")
    step = np.abs(close - _lag(panel, close, 1))
    path = _rolling(panel, step, parameters["window"], "sum")
    displacement = np.abs(close - _lag(panel, close, parameters["window"]))
    return {"efficiency": _divide(displacement, path)}


def slope_features(panel, parameters):
    frame = _stock_series(panel, panel.column("close"))
    window = parameters["window"]
    weights = np.arange(window, dtype=float)
    weights -= weights.mean()
    denominator = float(np.dot(weights, weights))

    def slope(values):
        return float(np.dot(values, weights) / denominator / values[-1]) if values[-1] > 0 else np.nan

    result = frame.groupby("stock_id", sort=False)["value"].transform(
        lambda group: group.rolling(window, min_periods=window).apply(slope, raw=True)
    )
    return {"normalized_slope": _restore(frame, result)}


def flow_features(panel, parameters):
    close, volume = panel.column("close"), panel.column("volume")
    direction = np.sign(close - _lag(panel, close, 1))
    denominator = _rolling(panel, volume, parameters["window"], "sum")
    signed = _rolling(panel, direction * volume, parameters["window"], "sum")
    location = _divide(
        2 * close - panel.column("high") - panel.column("low"), panel.column("high") - panel.column("low")
    )
    accumulated = _rolling(panel, location * volume, parameters["window"], "sum")
    return {"signed_flow": _divide(signed, denominator), "accumulation": _divide(accumulated, denominator)}


def range_risk_features(panel, parameters):
    close, high, low = panel.column("close"), panel.column("high"), panel.column("low")
    previous = _lag(panel, close, 1)
    true_range = np.maximum.reduce((high - low, np.abs(high - previous), np.abs(low - previous)))
    long_atr = _divide(_rolling(panel, true_range, parameters["window"], "mean"), close)
    short_atr = _divide(_rolling(panel, true_range, parameters["short_period"], "mean"), close)
    return {
        "atr_relative": long_atr,
        "short_atr_relative": short_atr,
        "gap": _divide(panel.column("open"), previous) - 1,
        "close_location": _divide(2 * close - high - low, high - low),
        "day_range": _divide(high - low, previous),
    }


def distribution_features(panel, parameters):
    close = panel.column("close")
    change = _divide(close, _lag(panel, close, 1)) - 1
    mean = _rolling(panel, close, parameters["window"], "mean")
    price_std = _rolling(panel, close, parameters["window"], "std")
    downside = np.sqrt(_rolling(panel, np.minimum(change, 0) ** 2, parameters["window"], "mean"))
    frame = _stock_series(panel, change)

    def persistence(group):
        return group.rolling(parameters["window"], min_periods=parameters["window"]).corr(group.shift(1))

    correlated = frame.groupby("stock_id", sort=False)["value"].transform(persistence)
    return {
        "price_z": _divide(close - mean, price_std),
        "downside_deviation": downside,
        "return_autocorrelation": _restore(frame, correlated),
    }


def efficient_trend(panel, parameters):
    value, change = panel.column("efficiency"), panel.column("short_return")
    return np.isfinite(value) & np.isfinite(change) & (value > 0.35) & (change > 0)


def positive_slope(panel, parameters):
    value, trend = panel.column("normalized_slope"), panel.column("trend_deviation")
    return np.isfinite(value) & np.isfinite(trend) & (value > 0) & (trend > 0)


def directional_flow(panel, parameters):
    value, change = panel.column("signed_flow"), panel.column("momentum")
    return np.isfinite(value) & np.isfinite(change) & (value > 0) & (change > 0)


def accumulation_positive(panel, parameters):
    value, volume = panel.column("accumulation"), panel.column("volume_relative")
    return np.isfinite(value) & np.isfinite(volume) & (value > 0) & (volume > 1)


def gap_follow(panel, parameters):
    value, pressure = panel.column("gap"), panel.column("candle_pressure")
    return np.isfinite(value) & np.isfinite(pressure) & (value > 0) & (pressure > 0)


def band_reversion(panel, parameters):
    value, pressure = panel.column("price_z"), panel.column("candle_pressure")
    return np.isfinite(value) & np.isfinite(pressure) & (value < -1) & (pressure > 0)


def downside_stable(panel, parameters):
    downside, volatility, change = (
        panel.column("downside_deviation"),
        panel.column("volatility"),
        panel.column("momentum"),
    )
    return (
        np.isfinite(downside) & np.isfinite(volatility) & np.isfinite(change) & (downside < volatility) & (change > 0)
    )


def range_compression(panel, parameters):
    short, long, trend = (
        panel.column("short_atr_relative"),
        panel.column("atr_relative"),
        panel.column("trend_deviation"),
    )
    return np.isfinite(short) & np.isfinite(long) & np.isfinite(trend) & (short < long) & (trend > 0)


def volume_stability(panel, parameters):
    variation, volume = panel.column("volume_cv"), panel.column("volume_relative")
    return np.isfinite(variation) & np.isfinite(volume) & (variation < 1) & (volume > 1)


def serial_persistence(panel, parameters):
    value, change = panel.column("return_autocorrelation"), panel.column("momentum")
    return np.isfinite(value) & np.isfinite(change) & (value > 0) & (change > 0)


def close_strength(panel, parameters):
    location, change = panel.column("close_location"), panel.column("day_range")
    return np.isfinite(location) & np.isfinite(change) & (location > 0.5) & (change > 0.01)


def support_hold(panel, parameters):
    close, support, change = panel.column("close"), panel.column("support_level"), panel.column("short_return")
    return np.isfinite(close) & np.isfinite(support) & np.isfinite(change) & (close > support) & (change > 0)


def exit_flow(panel, parameters):
    value, pressure = panel.column("signed_flow"), panel.column("candle_pressure")
    return np.isfinite(value) & np.isfinite(pressure) & (value < 0) & (pressure < 0)


def exit_support(panel, parameters):
    close, support = panel.column("close"), panel.column("support_level")
    return np.isfinite(close) & np.isfinite(support) & (close < support)


def exit_band(panel, parameters):
    value, change = panel.column("price_z"), panel.column("short_return")
    return np.isfinite(value) & np.isfinite(change) & (value > 1) & (change < 0)


def exit_efficiency(panel, parameters):
    value, change = panel.column("efficiency"), panel.column("momentum")
    return np.isfinite(value) & np.isfinite(change) & (value < 0.15) & (change < 0)


def score_efficient(panel, parameters):
    return _divide(panel.column("momentum") * panel.column("efficiency"), panel.column("atr_relative"))


def score_flow(panel, parameters):
    return panel.column("signed_flow") + panel.column("accumulation")


def score_slope(panel, parameters):
    return _divide(panel.column("normalized_slope"), panel.column("volatility") + panel.column("atr_relative"))


def score_stability(panel, parameters):
    return _divide(
        panel.column("momentum"),
        panel.column("downside_deviation") + panel.column("volatility") * panel.column("volume_cv"),
    )


# This module owns its function organization and may freely replace or extend
# these blocks. The generator never executes or interprets these dictionaries.
FUNCTIONS = {
    "return_features": return_features,
    "trend_features": trend_features,
    "volume_features": volume_features,
    "range_features": range_features,
    "volatility_features": volatility_features,
    "candle_features": candle_features,
    "breadth_features": breadth_features,
    "drawdown_features": drawdown_features,
    "trend_follow": trend_follow,
    "liquidity_expansion": liquidity_expansion,
    "range_reversal": range_reversal,
    "price_breakout": price_breakout,
    "low_volatility": low_volatility,
    "cross_strength": cross_strength,
    "breadth_support": breadth_support,
    "drawdown_recovery": drawdown_recovery,
    "entry_all": entry_all,
    "entry_any": entry_any,
    "exit_momentum": exit_momentum,
    "exit_trend": exit_trend,
    "exit_range": exit_range,
    "exit_volatility": exit_volatility,
    "score_momentum": score_momentum,
    "score_quality": score_quality,
    "score_pressure": score_pressure,
    "score_reversal": score_reversal,
}
DEPENDENCIES = {
    "trend_follow": ["trend_features"],
    "liquidity_expansion": ["volume_features"],
    "range_reversal": ["range_features", "candle_features"],
    "price_breakout": ["range_features"],
    "low_volatility": [],
    "cross_strength": [],
    "breadth_support": ["breadth_features"],
    "drawdown_recovery": ["drawdown_features"],
    "exit_momentum": [],
    "exit_trend": ["trend_features"],
    "exit_range": ["range_features"],
    "exit_volatility": [],
    "score_momentum": [],
    "score_quality": [],
    "score_pressure": ["candle_features", "volume_features"],
    "score_reversal": ["range_features", "drawdown_features"],
}


FUNCTIONS.update(
    {
        "efficiency_features": efficiency_features,
        "slope_features": slope_features,
        "flow_features": flow_features,
        "range_risk_features": range_risk_features,
        "distribution_features": distribution_features,
        "efficient_trend": efficient_trend,
        "positive_slope": positive_slope,
        "directional_flow": directional_flow,
        "accumulation_positive": accumulation_positive,
        "gap_follow": gap_follow,
        "band_reversion": band_reversion,
        "downside_stable": downside_stable,
        "range_compression": range_compression,
        "volume_stability": volume_stability,
        "serial_persistence": serial_persistence,
        "close_strength": close_strength,
        "support_hold": support_hold,
        "exit_flow": exit_flow,
        "exit_support": exit_support,
        "exit_band": exit_band,
        "exit_efficiency": exit_efficiency,
        "score_efficient": score_efficient,
        "score_flow": score_flow,
        "score_slope": score_slope,
        "score_stability": score_stability,
    }
)
DEPENDENCIES.update(
    {
        "efficient_trend": ["efficiency_features"],
        "positive_slope": ["slope_features", "trend_features"],
        "directional_flow": ["flow_features"],
        "accumulation_positive": ["flow_features", "volume_features"],
        "gap_follow": ["range_risk_features", "candle_features"],
        "band_reversion": ["distribution_features", "candle_features"],
        "downside_stable": ["distribution_features"],
        "range_compression": ["range_risk_features", "trend_features"],
        "volume_stability": ["volume_features"],
        "serial_persistence": ["distribution_features"],
        "close_strength": ["range_risk_features"],
        "support_hold": ["range_features"],
        "exit_flow": ["flow_features", "candle_features"],
        "exit_support": ["range_features"],
        "exit_band": ["distribution_features"],
        "exit_efficiency": ["efficiency_features"],
        "score_efficient": ["efficiency_features", "range_risk_features"],
        "score_flow": ["flow_features"],
        "score_slope": ["slope_features", "range_risk_features"],
        "score_stability": ["distribution_features", "volume_features"],
    }
)


def feature_functions(selection):
    names = {"return_features", "volatility_features"}  # also feed the native cross-section stages
    for name in [*selection["entry"], selection["exit"], selection["score"]]:
        names.update(DEPENDENCIES[name])
    return sorted(names, key=str.casefold)


def accept_selection(selection, parameters):
    return bool(selection["entry"]) and len(set(selection["entry"])) == len(selection["entry"])


def build_metadata(selection, parameters):
    metadata = copy.deepcopy(BASE_META)
    metadata["feature_scope"] = "cross_section" if "breadth_features" in feature_functions(selection) else "stock"
    metadata["runtime_parameters"] = dict(parameters)
    if selection["risk"] == "drawdown":
        metadata["risk_control"] = {
            "enable_nv": False,
            "enable_dd": True,
            "warn_dd": -0.1,
            "danger_dd": -0.2,
            "lock_dd": -0.3,
            "dd_ratios": [1.0, 0.7, 0.4, 0.0],
        }
    return metadata


def build_features(selection, panel, parameters):
    columns = {}
    for name in feature_functions(selection):
        outputs = FUNCTIONS[name](panel, parameters)
        if set(outputs) & set(columns):
            raise ValueError("feature output collision")
        columns.update(outputs)
    return FeatureBatch(columns={name: values.copy() for name, values in columns.items()})


def build_signals(selection, panel, parameters):
    masks = [FUNCTIONS[name](panel, parameters) for name in selection["entry"]]
    buy = masks[0] if len(masks) == 1 else FUNCTIONS["entry_" + selection["join"]](masks)
    score = FUNCTIONS[selection["score"]](panel, parameters)
    sell = FUNCTIONS[selection["exit"]](panel, parameters)
    return SignalBatch(
        buy_raw=(buy & np.isfinite(score)).copy(),
        sell_raw=sell.copy(),
        columns={"score": np.where(np.isfinite(score), score, 0.0)},
    )


def describe_selection(selection, parameters):
    features = feature_functions(selection)
    assembly = {
        "features": [{"function": name} for name in features],
        "entry": {
            "conditions": [{"function": name} for name in selection["entry"]],
            "combiner": {"function": "entry_" + selection["join"]} if len(selection["entry"]) > 1 else None,
        },
        "exit": {"function": selection["exit"]},
        "score": {"function": selection["score"]},
    }
    return {
        "assembly": assembly,
        "effective_functions": features + list(selection["entry"]) + [selection["exit"], selection["score"]],
        "active_parameters": list(parameters),
        "input_fields": BASE_META["required_fields"],
        "capabilities": ["panel_features", "panel_signals", "time_series_rules", "cross_section", "typed_parameters"]
        + (["drawdown_risk"] if selection["risk"] == "drawdown" else []),
        "native_declarations": ["cross_section_specs", "risk_control"],
        "unused_selection_dimensions": ["join"] if len(selection["entry"]) == 1 else [],
    }


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    ASSEMBLY_SELECTION = DEFAULT_SELECTION

    def __init__(self):
        if MODULE_SPEC["authoring_status"] != "ready":
            raise ValueError("unfinished native module")
        self.selection = _freeze(self.ASSEMBLY_SELECTION)
        values = dict(resolve_declared_parameters(self.STRATEGY_META))
        values.pop("module_selection_identity", None)
        self.parameters = MappingProxyType(values)

    def compute_features(self, panel):
        return build_features(self.selection, panel, self.parameters)

    def compute_signals(self, panel):
        return build_signals(self.selection, panel, self.parameters)


def build_strategy(selection, parameters):
    if MODULE_SPEC["authoring_status"] != "ready" or set(selection) != set(MODULE_SPEC["choices"]):
        raise ValueError("unfinished module or invalid selection dimensions")
    for name, value in selection.items():
        if json.dumps(value, sort_keys=True, allow_nan=False) not in CHOICE_KEYS[name]:
            raise ValueError("unknown selection choice")
    metadata = build_metadata(selection, parameters)
    resolved = dict(resolve_declared_parameters(metadata))
    if not accept_selection(_freeze(selection), MappingProxyType(resolved)):
        raise ValueError("incompatible native selection")
    identity = hashlib.sha256(json.dumps([selection, resolved], sort_keys=True, allow_nan=False).encode()).hexdigest()
    metadata["strategy_parameter_specs"]["module_selection_identity"] = {"type": "str", "default": identity}
    metadata["runtime_parameters"] = {**resolved, "module_selection_identity": identity}
    selected = _freeze(selection)

    class AssembledStrategy(Strategy):
        STRATEGY_META = metadata
        ASSEMBLY_SELECTION = selected

    return AssembledStrategy()
