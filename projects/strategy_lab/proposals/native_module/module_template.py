"""DRAFT: self-contained composable research module, not a runnable strategy.

Native generation uses generate-module/audit-module. Mathematical implementations,
selection dimensions and wiring are authored here by Codex. Read the project's
AUTHORING.md and proposals/native_module/authoring_guide.md before implementation.
"""

from __future__ import annotations

import copy
import hashlib
import json
from types import MappingProxyType

from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, resolve_declared_parameters

MODULE_SPEC = {
    "kind": "native_composition",
    "schema_version": 1,
    "authoring_status": "draft",
    "name": "replace_with_research_name",
    "description": "Describe information sources, hypotheses and actual capability use.",
    # Dimension names and values belong to this module. Empty choices express
    # one fixed assembly; do not add artificial choices just to increase count.
    # Plan enough effective function wiring for the requested count. The raw
    # product is only an upper bound: reject incompatible, unused and equivalent
    # selections; numeric parameter changes never fill a structural shortfall.
    # native-reference is a separate scale example, not an algorithm catalog.
    "choices": {},
    "parameter_grid": {},
}

CHOICE_KEYS = MappingProxyType(
    {
        name: frozenset(json.dumps(item, sort_keys=True, allow_nan=False) for item in values)
        for name, values in MODULE_SPEC["choices"].items()
    }
)

DEFAULT_SELECTION = {}
BASE_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "replace_with_research_name",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "strategy_parameter_specs": {},
}
STRATEGY_META = BASE_META

# Optional author-owned documentation. This is not a second framework catalog.
PARAMETER_NOTES = {}
# Describe actual producer/consumer functions, inputs/outputs, units, scope,
# lookback, warmup, missing values and observation times for the chosen stages.
# Names and the number of stages/blocks are chosen by the module author.
BLOCK_NOTES = {}
CACHEABLE_BLOCKS = []  # Only explicitly pure functions with complete dependencies.


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(_freeze(item) for item in value)
    return value


def accept_selection(selection, parameters):
    """Static compatibility only; never inspect market data or performance."""
    return True


def build_metadata(selection, parameters):
    """Assemble actual native metadata, including chosen cross-section/policies.

    For a target-weight mode, use the native mode contract and its hooks;
    replace the signal class below instead of retaining incompatible hooks.
    """
    metadata = copy.deepcopy(BASE_META)
    metadata["runtime_parameters"] = dict(parameters)
    return metadata


def build_features(selection, panel, parameters) -> FeatureBatch:
    """Write all chosen causal calculations and helper functions in this file.

    Native cross_section_specs execute after this stage. Custom complete-date
    calculations use feature_scope=cross_section. Do not read future rows,
    change keys/OHLCV, remove warmup rows, or return writable aliases.
    """
    raise NotImplementedError("Codex must author the research feature implementations")


def build_signals(selection, panel, parameters) -> SignalBatch:
    """Consume the prepared features and emit aligned raw intent + finite score.

    This function may contain arbitrary causal rule logic and call any local
    helper functions. The template does not restrict it to AND/OR or a fixed
    number of conditions. Account/execution semantics remain framework-owned.
    """
    raise NotImplementedError("Codex must author the chosen native decision hook")


def describe_selection(selection, parameters):
    """Author declarations; runner compilation/execution must verify them.

    List effective functions and dependencies, not just every available
    function. Unused functions or renamed IDs do not establish new logic.
    """
    return {
        "assembly": {},  # Describe effective wiring; {"function": "local_name"} binds source-backed references.
        "execution_shape": "panel_signals",
        "effective_functions": [],
        "active_parameters": [],  # Include actual feature, decision and enabled policy dependencies.
        "unused_selection_dimensions": [],
        "input_fields": [],
        "native_declarations": [],
        "capabilities": [],
    }


class Strategy(BaseStrategy):
    """Default native assembly; adapt this class to the selected native mode."""

    STRATEGY_META = STRATEGY_META
    ASSEMBLY_SELECTION = DEFAULT_SELECTION

    def __init__(self):
        if MODULE_SPEC["authoring_status"] != "ready":
            raise ValueError("Finish and verify the module before marking it ready")
        self.selection = _freeze(self.ASSEMBLY_SELECTION)
        resolved = dict(resolve_declared_parameters(self.STRATEGY_META))
        resolved.pop("module_selection_identity", None)
        self.parameters = MappingProxyType(resolved)

    def compute_features(self, panel):
        return build_features(self.selection, panel, self.parameters)

    def compute_signals(self, panel):
        return build_signals(self.selection, panel, self.parameters)

    # Add native hooks here when selected: build_time_ok, build_board_time_ok,
    # build_single_signals, build_target_weights, etc. For another execution
    # shape, replace this class with the hooks required by that native contract.
    # Incompatible shapes must not inherit signal hooks from this example.


def build_strategy(selection, parameters):
    """Return a zero-argument native Strategy instance for one composition."""
    if MODULE_SPEC["authoring_status"] != "ready":
        raise ValueError("module is an unfinished authoring template")
    if set(selection) != set(MODULE_SPEC["choices"]):
        raise ValueError("selection dimensions must match the module's choices")
    for name, value in selection.items():
        encoded = json.dumps(value, sort_keys=True, allow_nan=False)
        if encoded not in CHOICE_KEYS[name]:
            raise ValueError(f"unknown selection value: {name}")
    metadata = build_metadata(selection, parameters)
    resolved = dict(resolve_declared_parameters(metadata))
    if not accept_selection(_freeze(selection), MappingProxyType(resolved)):
        raise ValueError("incompatible composition")
    # Identity protects the native compiled plan. It is an instance identity,
    # never proof that this is a new logical structure or economic strategy.
    identity = hashlib.sha256(json.dumps([selection, resolved], sort_keys=True, allow_nan=False).encode()).hexdigest()
    metadata.setdefault("strategy_parameter_specs", {})["module_selection_identity"] = {
        "type": "str",
        "default": identity,
    }
    metadata["runtime_parameters"] = {**resolved, "module_selection_identity": identity}
    selected = _freeze(selection)

    class AssembledStrategy(Strategy):
        STRATEGY_META = metadata
        ASSEMBLY_SELECTION = selected

    return AssembledStrategy()
