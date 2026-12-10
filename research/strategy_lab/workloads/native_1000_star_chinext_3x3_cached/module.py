"""Self-contained native assembly workload for engineering-scale generation.

All custom calculations and wiring live here. The finite choices below are this
workload's research design, not an operator vocabulary imposed by the composer.
No market-return or behavioral-independence claim follows from this workload.
"""

from __future__ import annotations

import copy
import hashlib
import json
from functools import partial
from itertools import combinations
from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    SharedArrayBatchKernel,
    SharedArrayPanelView,
    SharedBaseRef,
    SharedFeatureGraph,
    SharedFeatureNodeSpec,
    SharedFeatureRef,
    SignalBatch,
    resolve_declared_parameters,
    stock_rolling,
    stock_shift,
)

ENTRY_NAMES = [
    "trend_follow",
    "liquidity_expansion",
    "range_reversal",
    "price_breakout",
    "low_volatility",
    "cross_strength",
    "breadth_support",
    "drawdown_recovery",
]
EXIT_NAMES = ["exit_momentum", "exit_trend", "exit_range", "exit_volatility"]
SCORE_NAMES = ["score_momentum", "score_quality", "score_pressure", "score_reversal"]
MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "self_contained_native_1000",
    "description": "OHLCV causal blocks, custom market breadth, native rank/zscore and engine drawdown policy.",
    "choices": {
        "entry": [list(items) for size in (1, 2, 3) for items in combinations(ENTRY_NAMES, size)],
        "join": ["all", "any"],
        "exit": EXIT_NAMES,
        "score": SCORE_NAMES,
        "risk": ["none", "drawdown"],
    },
    "parameter_grid": {},
}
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
    "name": "self_contained_native_1000",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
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
    return stock_shift(values, panel.stock_id_by_row, periods=periods)


def _rolling(panel, values, window, method):
    if type(window) is not int or window < 2:
        raise ValueError("window must use positive trading bars >=2")
    return stock_rolling(values, panel.stock_id_by_row, window, min_periods=window, mode=method, ddof=0)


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
    return {"volume_relative": _divide(volume, _rolling(panel, volume, parameters["window"], "mean"))}


def range_features(panel, parameters):
    low = _rolling(panel, panel.column("low"), parameters["window"], "min")
    high = _rolling(panel, panel.column("high"), parameters["window"], "max")
    return {"range_position": _divide(panel.column("close") - low, high - low), "breakout_level": _lag(panel, high, 1)}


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


# Each entry describes the existing function's actual numerical inputs and
# outputs. Execution/caching use the framework's FeatureGraph contract.
FEATURE_BLOCKS = {
    "return_features": (("close",), ("momentum", "short_return"), ("return_period", "short_period")),
    "volatility_features": (("close",), ("volatility",), ("window",)),
    "trend_features": (("close",), ("trend_deviation",), ("window",)),
    "volume_features": (("volume",), ("volume_relative",), ("window",)),
    "range_features": (("close", "low", "high"), ("range_position", "breakout_level"), ("window",)),
    "candle_features": (("close", "open", "high", "low"), ("candle_pressure",), ()),
    "breadth_features": (("close", "trade_date"), ("market_breadth",), ("window",)),
    "drawdown_features": (("close",), ("price_drawdown",), ("window",)),
}


def execute_feature_block(block, parameters, values, row_space):
    return FUNCTIONS[block](SharedArrayPanelView(values, row_space), parameters)


def build_feature_graph(selection, parameters):
    graph = SharedFeatureGraph()
    for block in feature_functions(selection):
        fields, outputs, names = FEATURE_BLOCKS[block]
        bound = {name: parameters[name] for name in names}
        inputs = tuple(SharedBaseRef(name) for name in fields)
        implementation = hashlib.sha256(
            json.dumps(["pure-native-block-v1", block, fields, outputs], sort_keys=True).encode()
        ).hexdigest()
        kernel = SharedArrayBatchKernel(
            kernel_id=block,
            inputs=inputs,
            output_names=outputs,
            executor=partial(execute_feature_block, block, MappingProxyType(bound)),
            source_hash=implementation,
        )
        for output in outputs:
            if block == "return_features":
                warmup = parameters["return_period"] if output == "momentum" else parameters["short_period"]
            elif block == "candle_features":
                warmup = 0
            else:
                warmup = parameters["window"] - 1
                if block == "volatility_features" or output == "breakout_level":
                    warmup += 1
            node_id = block + ":" + output
            graph.add_node(
                SharedFeatureNodeSpec(
                    node_id=node_id,
                    operation_id="extension:native_pure_block",
                    inputs=inputs,
                    output=SharedFeatureRef(output, node_id=node_id, dtype="float64"),
                    params=bound,
                    required_raw_fields=fields,
                    lookback=warmup,
                    warmup=warmup,
                    scope="panel" if block == "breadth_features" else "stock",
                    output_dtype="float64",
                    custom_kernel=kernel,
                    row_space="panel",
                    deterministic=True,
                    pure=True,
                    export=True,
                    output_stage="feature",
                )
            )
    return graph.freeze()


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
        self.FEATURE_GRAPH = build_feature_graph(self.selection, self.parameters)

    def compute_features(self, panel):
        return build_features(self.selection, panel, self.parameters)

    def compute_signals(self, panel):
        return build_signals(self.selection, panel, self.parameters)


def build_strategy(selection, parameters):
    if MODULE_SPEC["authoring_status"] != "ready" or set(selection) != set(MODULE_SPEC["choices"]):
        raise ValueError("unfinished module or invalid selection dimensions")
    for name, value in selection.items():
        if json.dumps(value, sort_keys=True, allow_nan=False) not in {
            json.dumps(item, sort_keys=True, allow_nan=False) for item in MODULE_SPEC["choices"][name]
        }:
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
