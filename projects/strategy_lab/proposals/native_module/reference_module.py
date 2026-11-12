"""REFERENCE_ONLY: native assembly wiring, not a recommended research library.

All custom calculations are local. Choices/functions may be freely replaced
or extended. Do not expand this small example and call it broad research.
This proposal has not yet been connected to strategy_lab generate/run.
"""

from __future__ import annotations

import copy
import hashlib
import json
from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, resolve_declared_parameters

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "native_assembly_reference",
    "description": "Self-contained calculations + native cross-section and account-risk declarations.",
    "choices": {
        "features": [
            ["momentum", "trend"],
            ["momentum", "liquidity"],
            ["momentum", "range"],
            ["momentum", "trend", "liquidity", "range"],
        ],
        "entry": ["trend", "liquidity", "range"],
        "ranking": ["momentum", "percentile"],
        "risk": ["none", "drawdown"],
    },
    "parameter_grid": {"window": [10, 20, 40], "return_period": [5, 10, 20]},
}

CHOICE_KEYS = MappingProxyType(
    {
        name: frozenset(json.dumps(item, sort_keys=True, allow_nan=False) for item in values)
        for name, values in MODULE_SPEC["choices"].items()
    }
)

DEFAULT_SELECTION = {"features": ["momentum", "trend"], "entry": "trend", "ranking": "percentile", "risk": "none"}
BASE_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "native_assembly_reference",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "strategy_parameter_specs": {
        "window": {"type": "int", "default": 20, "min": 2, "max": 500},
        "return_period": {"type": "int", "default": 10, "min": 1, "max": 500},
        "momentum_entry": {"type": "float", "default": 0.0, "min": -1.0, "max": 5.0},
        "momentum_exit": {"type": "float", "default": -0.02, "min": -1.0, "max": 5.0},
        "trend_entry": {"type": "float", "default": 0.0, "min": -1.0, "max": 5.0},
        "volume_entry": {"type": "float", "default": 1.2, "min": 0.0, "max": 100.0},
        "range_entry": {"type": "float", "default": 0.25, "min": 0.0, "max": 1.0},
    },
}
PARAMETER_NOTES = {
    "window": "positive trading bars",
    "return_period": "positive trading bars",
    "momentum_entry": "return fraction, 0.05 = 5%",
    "momentum_exit": "return fraction",
    "trend_entry": "price/mean(price)-1, dimensionless deviation",
    "volume_entry": "volume/mean(volume), relative multiple",
    "range_entry": "(close-lowest)/(highest-lowest), fraction in [0,1] on valid bars",
}
PERCENTILE_SPECS = [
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
    }
]
STRATEGY_META = {
    **BASE_META,
    "cross_section_specs": PERCENTILE_SPECS,
    "risk_control": {"enable_nv": False, "enable_dd": False},
}


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _divide(left, right):
    left, right = np.asarray(left, dtype=float), np.asarray(right, dtype=float)
    with np.errstate(all="ignore"):
        return np.divide(left, right, out=np.full(left.shape, np.nan), where=np.isfinite(right) & (right != 0))


def _stock_series(panel, values):
    # Sort a temporary view before every shift/rolling calculation and restore
    # the input positions. Never sort or mutate the caller's panel itself.
    frame = pd.DataFrame(
        {
            "stock_id": np.asarray(panel.stock_id_by_row),
            "trade_date": np.asarray(panel.column("trade_date")),
            "value": np.asarray(values, dtype=float),
            "position": np.arange(panel.row_count),
        }
    )
    return frame.sort_values(["stock_id", "trade_date"], kind="stable")


def _restore_positions(frame, values):
    result = np.empty(len(frame), dtype=float)
    result[frame["position"].to_numpy()] = np.asarray(values, dtype=float)
    return result


def _rolling(panel, values, window, method):
    if type(window) is not int or window < 1:
        raise ValueError("window must be positive trading bars")
    frame = _stock_series(panel, values)
    groups = frame.groupby("stock_id", sort=False)["value"]
    values = groups.transform(lambda group: getattr(group.rolling(window, min_periods=window), method)())
    return _restore_positions(frame, values)


def momentum(panel, parameters):
    close = np.asarray(panel.column("close"), dtype=float)
    frame = _stock_series(panel, close)
    shifted = frame.groupby("stock_id", sort=False)["value"].shift(parameters["return_period"])
    previous = _restore_positions(frame, shifted)
    return {"momentum": _divide(close, previous) - 1.0}


def trend(panel, parameters):
    close = np.asarray(panel.column("close"), dtype=float)
    mean = _rolling(panel, close, parameters["window"], "mean")
    return {"trend_deviation": _divide(close, mean) - 1.0}


def liquidity(panel, parameters):
    volume = np.asarray(panel.column("volume"), dtype=float)
    mean = _rolling(panel, volume, parameters["window"], "mean")
    return {"volume_relative": _divide(volume, mean)}


def price_range(panel, parameters):
    low = _rolling(panel, panel.column("low"), parameters["window"], "min")
    high = _rolling(panel, panel.column("high"), parameters["window"], "max")
    return {"range_position": _divide(panel.column("close") - low, high - low)}


# This is the module's own function organization, not a system operator
# vocabulary. New calculations require edits only to this self-contained file.
_FEATURES = {"momentum": momentum, "trend": trend, "liquidity": liquidity, "range": price_range}


def _required_features(selection):
    return {"momentum", selection["entry"]}


def accept_selection(selection, parameters):
    return _required_features(selection).issubset(selection["features"])


def build_metadata(selection, parameters):
    metadata = copy.deepcopy(BASE_META)
    metadata["runtime_parameters"] = dict(parameters)
    metadata["risk_control"] = {"enable_nv": False, "enable_dd": selection["risk"] == "drawdown"}
    if selection["risk"] == "drawdown":
        metadata["risk_control"].update(warn_dd=-0.1, danger_dd=-0.2, lock_dd=-0.3, dd_ratios=[1.0, 0.7, 0.4, 0.0])
    if selection["ranking"] == "percentile":
        metadata["cross_section_specs"] = copy.deepcopy(PERCENTILE_SPECS)
    return metadata


def build_features(selection, panel, parameters):
    columns = {}
    for name in sorted(_required_features(selection)):
        columns.update(_FEATURES[name](panel, parameters))
    return FeatureBatch(columns={name: values.copy() for name, values in columns.items()})


def entry_trend(panel, parameters):
    values, change = panel.column("trend_deviation"), panel.column("momentum")
    return (
        np.isfinite(values)
        & np.isfinite(change)
        & (values > parameters["trend_entry"])
        & (change > parameters["momentum_entry"])
    )


def entry_liquidity(panel, parameters):
    values, change = panel.column("volume_relative"), panel.column("momentum")
    return (
        np.isfinite(values)
        & np.isfinite(change)
        & (values > parameters["volume_entry"])
        & (change > parameters["momentum_entry"])
    )


def entry_range(panel, parameters):
    values, change = panel.column("range_position"), panel.column("momentum")
    return (
        np.isfinite(values)
        & np.isfinite(change)
        & (values < parameters["range_entry"])
        & (change > parameters["momentum_exit"])
    )


_ENTRIES = {"trend": entry_trend, "liquidity": entry_liquidity, "range": entry_range}


def build_signals(selection, panel, parameters):
    change = np.asarray(panel.column("momentum"))
    score = np.asarray(panel.column("momentum_pct" if selection["ranking"] == "percentile" else "momentum"))
    buy = _ENTRIES[selection["entry"]](panel, parameters) & np.isfinite(score)
    sell = np.isfinite(change) & (change < parameters["momentum_exit"])
    return SignalBatch(
        buy_raw=buy.copy(), sell_raw=sell.copy(), columns={"score": np.where(np.isfinite(score), score, 0.0)}
    )


def describe_selection(selection, parameters):
    active = sorted(_required_features(selection))
    native = ["STRATEGY_META.cross_section_specs"] if selection["ranking"] == "percentile" else []
    if selection["risk"] == "drawdown":
        native.append("STRATEGY_META.risk_control")
    active_parameters = ["return_period", "window", "momentum_exit"]
    active_parameters += {
        "trend": ["trend_entry", "momentum_entry"],
        "liquidity": ["volume_entry", "momentum_entry"],
        "range": ["range_entry"],
    }[selection["entry"]]
    return {
        "assembly": {
            "features": [{"function": "price_range" if name == "range" else name} for name in active],
            "entry": {"function": "entry_" + selection["entry"]},
            "ranking": {"source_column": "momentum_pct" if selection["ranking"] == "percentile" else "momentum"},
        },
        "execution_shape": "panel_signals",
        "effective_functions": ["price_range" if name == "range" else name for name in active]
        + [
            "entry_" + selection["entry"],
            "build_features",
            "build_signals",
            "_divide",
            "_stock_series",
            "_restore_positions",
            "_rolling",
        ],
        "active_parameters": sorted(set(active_parameters)),
        "input_fields": BASE_META["required_fields"],
        "native_declarations": native,
        "unused_selected_features": sorted(set(selection["features"]) - set(active)),
        "capabilities": ["panel_features", "panel_signals", "time_series_rules", "typed_parameters"]
        + (["cross_section"] if selection["ranking"] == "percentile" else [])
        + (["drawdown_risk"] if selection["risk"] == "drawdown" else []),
    }


# Optional future cache declarations; no cache is activated by this proposal.
# Account-dependent decisions must not appear here.
CACHEABLE_BLOCKS = [
    {
        "function": "momentum",
        "scope": "stock",
        "parameters": ["return_period"],
        "inputs": ["stock_code", "trade_date", "close"],
        "outputs": ["momentum"],
    },
    {
        "function": "trend",
        "scope": "stock",
        "parameters": ["window"],
        "inputs": ["stock_code", "trade_date", "close"],
        "outputs": ["trend_deviation"],
    },
    {
        "function": "liquidity",
        "scope": "stock",
        "parameters": ["window"],
        "inputs": ["stock_code", "trade_date", "volume"],
        "outputs": ["volume_relative"],
    },
    {
        "function": "price_range",
        "scope": "stock",
        "parameters": ["window"],
        "inputs": ["stock_code", "trade_date", "high", "low", "close"],
        "outputs": ["range_position"],
    },
]


class Strategy(BaseStrategy):
    # Keep default metadata statically readable by the canonical author checker.
    # Selected assemblies still use the actual metadata produced above.
    STRATEGY_META = STRATEGY_META
    ASSEMBLY_SELECTION = DEFAULT_SELECTION

    def __init__(self):
        if MODULE_SPEC["authoring_status"] != "ready":
            raise ValueError("Finish and verify the module before marking it ready")
        self.selection = _freeze(self.ASSEMBLY_SELECTION)
        parameters = dict(resolve_declared_parameters(self.STRATEGY_META))
        parameters.pop("module_selection_identity", None)
        self.parameters = MappingProxyType(parameters)

    def compute_features(self, panel):
        return build_features(self.selection, panel, self.parameters)

    def compute_signals(self, panel):
        return build_signals(self.selection, panel, self.parameters)


def build_strategy(selection, parameters):
    if MODULE_SPEC["authoring_status"] != "ready":
        raise ValueError("module is an unfinished authoring template")
    if set(selection) != set(MODULE_SPEC["choices"]):
        raise ValueError("selection dimensions must match choices")
    for name, value in selection.items():
        if json.dumps(value, sort_keys=True, allow_nan=False) not in CHOICE_KEYS[name]:
            raise ValueError(f"unknown composition choice: {name}")
    metadata = build_metadata(selection, parameters)
    resolved = dict(resolve_declared_parameters(metadata))
    if not accept_selection(_freeze(selection), MappingProxyType(resolved)):
        raise ValueError("entry dependencies are not provided by the chosen feature plan")
    identity = hashlib.sha256(json.dumps([selection, resolved], sort_keys=True, allow_nan=False).encode()).hexdigest()
    metadata["strategy_parameter_specs"]["module_selection_identity"] = {"type": "str", "default": identity}
    metadata["runtime_parameters"] = {**resolved, "module_selection_identity": identity}
    selected = _freeze(selection)

    class AssembledStrategy(Strategy):
        STRATEGY_META = metadata
        ASSEMBLY_SELECTION = selected

    return AssembledStrategy()
