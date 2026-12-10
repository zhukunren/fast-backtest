"""REFERENCE_ONLY: native multi-instance account workflow on offline fixtures.

Roles describe this example's wiring; they do not prescribe execution stages.
All cross-sectional calculations see the complete supplied same-date sample.
"""

from __future__ import annotations

import copy
import hashlib
import json
from types import MappingProxyType

import numpy as np
import pandas as pd
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, resolve_declared_parameters, stock_pct_change

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "ready",
    "name": "native_account_demo",
    "description": "Engineering fixture for native account execution and independent screening.",
    "choices": {
        "transform": ["rank", "reverse_rank", "neutralize", "custom"],
        "sample": ["eligible", "qualified"],
        "join": ["all", "any"],
        "market": ["none", "admission", "admission_and_exit"],
        "risk": ["none", "drawdown"],
    },
    "parameter_grid": {"lookback": [2, 4, 6], "entry": [0.0, 0.01], "unused": [10, 20]},
}
DEFAULT_SELECTION = {"transform": "rank", "sample": "eligible", "join": "all", "market": "none", "risk": "none"}
BASE_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "native_account_demo",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "strategy_parameter_specs": {
        "lookback": {"type": "int", "default": 4, "min": 1, "max": 60},
        "entry": {"type": "float", "default": 0.0, "min": -1.0, "max": 1.0},
        "exit": {"type": "float", "default": -0.02, "min": -1.0, "max": 1.0},
        "minimum_volume": {"type": "float", "default": 10000.0, "min": 0.0},
        "market_floor": {"type": "float", "default": -0.01, "min": -1.0, "max": 1.0},
        "dd_limit": {"type": "float", "default": 0.05, "min": 0.001, "max": 0.3},
        "unused": {"type": "int", "default": 10, "min": 1, "max": 100},
    },
}
STRATEGY_META = {
    **BASE_META,
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [
        {
            "method": "rank",
            "source_col": "momentum",
            "pct_col": "priority",
            "ascending": True,
            "rank_method": "average",
            "denominator": "valid",
            "sample": {"population": "eligible", "finite_only": True},
        }
    ],
}

# These are descriptions of real functions, not a second executable phase or
# caching protocol. Native computations are deliberately uncached across candidates.
BLOCK_NOTES = {
    "features": {
        "inputs": ["close", "volume", "stock_code", "trade_date"],
        "outputs": ["momentum", "qualified", "market_change", "custom_priority"],
        "parameters": ["lookback", "minimum_volume"],
        "scope": ["stock", "date"],
        "warmup": "lookback prior stock bars",
        "available_at": "same-day close",
        "sample": "complete same-date eligible population; optional volume qualification before ranking",
        "grouping": "stock for history, date for cross-section; no stock shards",
        "ranking": "average ties, valid finite denominator, direction explicit in metadata",
    },
    "signals": {
        "roles": ["entry", "exit", "score", "market_admission"],
        "parameters": ["entry", "exit", "market_floor"],
        "available_at": "same-day close",
        "market_admission": "blocks new buys only; admission_and_exit explicitly adds a sell rule",
    },
    "risk": {
        "owner": "native risk_control metadata and account engine",
        "parameters": ["dd_limit"],
        "pure_feature": False,
    },
}


def accept_selection(selection, parameters):
    return parameters["exit"] < parameters["entry"]


def build_metadata(selection, parameters):
    metadata = copy.deepcopy(BASE_META)
    metadata["runtime_parameters"] = dict(parameters)
    sample = {
        "population": "eligible",
        "finite_only": True,
        "mask_col": "qualified" if selection["sample"] == "qualified" else "",
    }
    if selection["transform"] != "custom":
        operation = {
            "method": "rank",
            "source_col": "momentum",
            "pct_col": "priority",
            "ascending": selection["transform"] != "reverse_rank",
            "rank_method": "average",
            "denominator": "valid",
            "sample": sample,
        }
        if selection["transform"] == "neutralize":
            operation = {
                "method": "neutralize",
                "source_col": "momentum",
                "output_col": "priority",
                "exposure_cols": ["volume"],
                "min_samples": 3,
                "rank_deficiency": "allow",
                "sample": sample,
            }
        metadata["cross_section_specs"] = [operation]
    metadata["risk_control"] = {"enable_nv": False, "enable_dd": selection["risk"] == "drawdown"}
    if selection["risk"] == "drawdown":
        limit = parameters["dd_limit"]
        metadata["risk_control"].update(
            warn_dd=-limit, danger_dd=-2 * limit, lock_dd=-3 * limit, dd_ratios=[1.0, 0.7, 0.4, 0.0]
        )
    return metadata


def build_features(selection, panel, parameters):
    # PanelView guarantees stock/date ascending order before the public shift helper.
    momentum = stock_pct_change(panel.column("close"), panel.stock_id_by_row, periods=parameters["lookback"])
    eligible = (
        np.ones(panel.row_count, dtype=bool) if panel.universe_eligible is None else np.asarray(panel.universe_eligible)
    )
    qualified = eligible.copy()
    if selection["sample"] == "qualified":
        qualified &= panel.column("volume") >= parameters["minimum_volume"]
    market = np.full(panel.row_count, np.nan)
    custom = np.full(panel.row_count, np.nan)
    for date_id in np.unique(panel.date_id_by_row):
        rows = panel.date_rows(int(date_id))
        sample = rows[qualified[rows] & np.isfinite(momentum[rows])]
        if len(sample):
            market[rows] = np.mean(momentum[sample])
            if selection["transform"] == "custom":
                custom[sample] = pd.Series(momentum[sample]).rank(method="average", ascending=True).to_numpy() / len(
                    sample
                )
    columns = {"momentum": momentum.copy(), "qualified": qualified.copy()}
    if selection["market"] != "none":
        columns["market_change"] = market
    if selection["transform"] == "custom":
        columns["custom_priority"] = custom
    return FeatureBatch(columns=columns)


def build_signals(selection, panel, parameters):
    change = panel.column("momentum")
    priority = panel.column("custom_priority" if selection["transform"] == "custom" else "priority")
    positive, stronger = change > parameters["entry"], change > 2 * parameters["entry"]
    entry = positive & stronger if selection["join"] == "all" else positive | stronger
    buy = entry & panel.column("qualified") & np.isfinite(priority)
    sell = np.isfinite(change) & (change < parameters["exit"])
    if selection["market"] != "none":
        market = panel.column("market_change")
        admission = np.isfinite(market) & (market >= parameters["market_floor"])
        buy &= admission
        if selection["market"] == "admission_and_exit":
            sell |= np.isfinite(market) & (market < parameters["market_floor"])
    return SignalBatch(
        buy_raw=buy.copy(), sell_raw=sell.copy(), columns={"score": np.where(np.isfinite(priority), priority, 0.0)}
    )


def describe_selection(selection, parameters):
    active = ["lookback", "entry", "exit"]
    if selection["sample"] == "qualified":
        active.append("minimum_volume")
    if selection["market"] != "none":
        active.append("market_floor")
    if selection["risk"] == "drawdown":
        active.append("dd_limit")
    return {
        "assembly": {
            "features": {"function": "build_features"},
            "signals": {"function": "build_signals"},
            "transform": selection["transform"],
            "sample": selection["sample"],
            "join": selection["join"],
            "market": selection["market"],
            "risk": selection["risk"],
        },
        "active_parameters": active,
        "blocks": BLOCK_NOTES,
    }


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    SELECTION = DEFAULT_SELECTION

    def __init__(self):
        self.selection = MappingProxyType(dict(self.SELECTION))
        parameters = dict(resolve_declared_parameters(self.STRATEGY_META))
        parameters.pop("module_selection_identity", None)
        self.parameters = MappingProxyType(parameters)

    def compute_features(self, panel):
        return build_features(self.selection, panel, self.parameters)

    def compute_signals(self, panel):
        return build_signals(self.selection, panel, self.parameters)


def build_strategy(selection, parameters):
    if set(selection) != set(MODULE_SPEC["choices"]) or any(
        value not in MODULE_SPEC["choices"][name] for name, value in selection.items()
    ):
        raise ValueError("unknown native assembly selection")
    resolved = dict(resolve_declared_parameters({**BASE_META, "runtime_parameters": dict(parameters)}))
    metadata = build_metadata(selection, resolved)
    identity = hashlib.sha256(json.dumps([selection, resolved], sort_keys=True, allow_nan=False).encode()).hexdigest()
    metadata["strategy_parameter_specs"]["module_selection_identity"] = {"type": "str", "default": identity}
    metadata["runtime_parameters"]["module_selection_identity"] = identity
    bound = type("AssembledStrategy", (Strategy,), {"STRATEGY_META": metadata, "SELECTION": dict(selection)})
    return bound()
