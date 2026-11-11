"""Frozen source contract for structurally distinct, typed strategy programs."""

from __future__ import annotations

import copy
import hashlib
import math
from types import MappingProxyType

from .composition_runtime import CompositionSignalStrategy
from .expressions import ExpressionSpace, expression_key, parameter_names
from .identity import canonical, digest
from .operators import BUILTIN_OPERATORS, Operator


class CompositionProgram:
    enumerator = "typed-expression-unranking-v2"
    count_unit = "normalized_logic_structures"

    def __init__(self, owner):
        from strategies.api import resolve_declared_parameters

        self.owner = owner
        self.spec = owner.spec
        if set(self.spec) - {"schema_version", "name", "description", "capabilities", "parameter_grid", "search"}:
            raise ValueError("unknown composition BATCH_SPEC fields")
        self.strategy_type = getattr(owner.module, "Strategy", None)
        if not isinstance(self.strategy_type, type) or not issubclass(self.strategy_type, CompositionSignalStrategy):
            raise ValueError("composition Strategy must inherit CompositionSignalStrategy")
        forbidden = {
            "__init__",
            "compute_features",
            "build_features",
            "compute_signals",
            "bind_feature_bank",
            "FEATURE_GRAPH",
        }
        if forbidden & set(self.strategy_type.__dict__):
            raise ValueError("composition adapter owns feature/signal lifecycle; author operators instead")
        self.metadata = copy.deepcopy(self.strategy_type.STRATEGY_META)
        if self.metadata.get("execution_mode") != "panel":
            raise ValueError("composition adapter requires panel signals")
        if self.metadata.get("portfolio_construction", {}).get("mode") == "target_weight":
            raise ValueError("target_weight requires a separate composition adapter")
        if self.metadata.get("cross_section_specs"):
            raise ValueError(
                "composition expressions use explicit date operators; external cross_section_specs need another adapter"
            )
        self.parameter_specs = self.metadata.get("strategy_parameter_specs", {})
        if "composition_identity" in self.parameter_specs:
            raise ValueError("composition_identity is reserved for execution-plan binding")
        self.defaults = dict(resolve_declared_parameters(self.metadata))
        self.grid = copy.deepcopy(self.spec.get("parameter_grid", {}))
        if not isinstance(self.grid, dict) or set(self.grid) - set(self.defaults):
            raise ValueError("composition parameter_grid must use declared parameters")
        for name, choices in self.grid.items():
            if not isinstance(choices, list) or not choices:
                raise ValueError(f"{name}: parameter grid must be a nonempty list")
            normalized = []
            for value in choices:
                canonical(value)
                resolved = resolve_declared_parameters(
                    {**self.metadata, "runtime_parameters": {**self.defaults, name: value}}
                )
                normalized.append(resolved[name])
            if len({canonical(value) for value in normalized}) != len(normalized):
                raise ValueError(f"{name}: duplicate normalized parameter choices")
            self.grid[name] = normalized
        self.operators = dict(BUILTIN_OPERATORS)
        custom = getattr(owner.module, "OPERATORS", {})
        if not isinstance(custom, dict) or set(custom) & set(self.operators):
            raise ValueError("OPERATORS must be a mapping without builtin overrides")
        for name, operator in custom.items():
            if not isinstance(name, str) or not name.isidentifier() or not isinstance(operator, Operator):
                raise ValueError("custom operators need identifier names and Operator definitions")
            if getattr(operator.function, "__module__", None) != owner.module.__name__:
                raise ValueError("custom operator callbacks must be defined in the frozen batch source")
        self.operators.update(custom)
        definitions = {}
        aliases = {}
        for name in sorted(self.operators, key=str.casefold):
            operator = self.operators[name]
            signature = (
                id(operator.function),
                tuple(operator.input_types),
                operator.output_type,
                tuple(sorted(operator.parameter_names)),
                operator.scope,
                operator.variadic,
            )
            aliases[name] = definitions.setdefault(signature, name)
        self.space = ExpressionSpace(
            self.spec.get("search"),
            operators=self.operators,
            fields=self.metadata.get("required_fields", ()),
            parameter_specs=self.parameter_specs,
            feature_scope=self.metadata.get("feature_scope", "stock"),
            operator_aliases=aliases,
        )
        self.capacity = self.space.capacity
        self.feature_names = tuple(sorted(self.grid, key=str.casefold))
        self.name = self.spec.get("name")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("BATCH_SPEC.name is required")
        capabilities = self.spec.get("capabilities", [])
        from .engine import framework_capability_ids

        if not isinstance(capabilities, list) or set(capabilities) - set(framework_capability_ids()):
            raise ValueError("unknown composition capabilities")
        self.constraint = getattr(owner.module, "accept_parameters", None)
        if self.constraint is not None and not callable(self.constraint):
            raise ValueError("accept_parameters must be callable")
        self.identity = digest({"schema": 2, "source": owner.source_sha256, "spec": self.spec})
        self.formula_shape_id = digest({"library": owner.source_sha256, "search": self.spec["search"]})

    def proposal(self, index, seed=0):
        from .program import _permuted

        logic = self.space.unrank(_permuted(index, self.capacity, f"{seed}:structure"))
        return next(self.variants(logic, seed=seed), None)

    def variants(self, logic, *, seed, logic_id=None):
        from .program import _decode, _permuted

        names = tuple(sorted(parameter_names(logic), key=str.casefold))
        grid = {name: self.grid.get(name, [self.defaults[name]]) for name in names}
        capacity = math.prod(len(grid[name]) for name in names)
        key = f"{seed}:parameters:{logic_id or self.space.logic_id(logic)}"
        for index in range(capacity):
            values = _decode(_permuted(index, capacity, key), names, grid)
            yield {"logic": logic, "values": values}

    def validate(self, payload):
        from strategies.api import resolve_declared_parameters

        if not isinstance(payload, dict) or set(payload) != {"logic", "values"}:
            raise ValueError("composition candidate needs logic and values")
        logic, values = payload["logic"], payload["values"]
        self.space.validate_logic(logic)
        if not isinstance(values, dict) or set(values) != parameter_names(logic):
            raise ValueError("candidate parameters must exactly match active expression dependencies")
        resolved = dict(
            resolve_declared_parameters({**self.metadata, "runtime_parameters": {**self.defaults, **values}})
        )
        if any(type(resolved[name]) is not type(value) or resolved[name] != value for name, value in values.items()):
            raise ValueError("composition parameters must use their canonical declared types")

    def accepts(self, payload):
        if self.constraint is None:
            return True
        result = self.constraint(MappingProxyType(dict(payload["values"])))
        if type(result) is not bool:
            raise ValueError("accept_parameters must return bool")
        return result

    def logic_id(self, payload):
        return self.space.logic_id(payload["logic"])

    def candidate_id(self, payload):
        value = {"schema": "composition-instance-v1", "source": self.owner.source_sha256, "candidate": payload}
        return hashlib.sha256(expression_key(value).encode("utf-8")).hexdigest()

    def feature_group(self, payload):
        from .composition_runtime import _bound, _materialized

        nodes = _materialized(payload["logic"], self.operators)
        return digest(
            {
                "source": self.owner.source_sha256,
                "features": sorted(digest(_bound(node, payload["values"])) for node in nodes),
            }
        )

    def make_strategy(self, payload):
        self.validate(payload)
        metadata = {
            **copy.deepcopy(self.metadata),
            "sort_spec": ["-composition_score"],
            "runtime_parameters": {**self.defaults, **payload["values"]},
        }
        identity = self.candidate_id(payload)
        metadata["strategy_parameter_specs"]["composition_identity"] = {"type": "str", "default": identity}
        metadata["runtime_parameters"]["composition_identity"] = identity
        bound = type(
            self.strategy_type.__name__,
            (self.strategy_type,),
            {"STRATEGY_META": metadata, "__module__": self.owner.module.__name__},
        )
        instance = bound()
        instance._parameters = MappingProxyType(dict(payload["values"]))
        instance._batch_source_identity = self.owner.source_sha256
        instance._composition_logic = copy.deepcopy(payload["logic"])
        instance._composition_operators = MappingProxyType(self.operators)
        instance._composition_logic_id = self.logic_id(payload)
        return instance
