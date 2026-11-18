"""Load arbitrary self-contained native strategy factories, without a formula DSL."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import weakref
from pathlib import Path
from types import MappingProxyType

from .identity import canonical, digest, json_value
from .native_identity import FunctionShapes, native_contract_shape
from .parameters import active_variants, normalize_grid
from .parameters import decode as _decode
from .parameters import permuted as _permuted
from .source_owner import load_source_owner

LEGACY_PROGRAM_SCHEMA = "native-module-program-v1"
NATIVE_PROGRAM_SCHEMA = "native-module-program-v2"
COUNT_UNIT = "source_backed_native_assemblies"


class SelectionRejected(ValueError):
    pass


class NativeModuleProgram:
    def __init__(self, path, *, compile_cache=True, protocol=NATIVE_PROGRAM_SCHEMA):
        self._initialize(path, load_source_owner(path), compile_cache=compile_cache, protocol=protocol)

    @classmethod
    def _from_source_owner(cls, path, loaded):
        instance = cls.__new__(cls)
        instance._initialize(path, loaded)
        return instance

    def _initialize(self, path, loaded, *, compile_cache=True, protocol=NATIVE_PROGRAM_SCHEMA):
        from strategies.api import LoadedStrategyDescriptor, StrategyCompilationContext

        self.path = Path(path).resolve()
        if protocol not in {LEGACY_PROGRAM_SCHEMA, NATIVE_PROGRAM_SCHEMA}:
            raise ValueError("unknown native program identity protocol")
        self.protocol = protocol
        self._live_instances = weakref.WeakValueDictionary()
        self.module, self.source_bytes, self.source_text, self.source_sha256 = loaded
        self.spec = copy.deepcopy(getattr(self.module, "MODULE_SPEC", None))
        if (
            not isinstance(self.spec, dict)
            or self.spec.get("kind") != "native_composition"
            or self.spec.get("schema_version") != 1
        ):
            raise ValueError("expected MODULE_SPEC kind=native_composition, schema_version=1")
        if self.spec.get("authoring_status") != "ready":
            raise ValueError("native module is draft; unfinished templates cannot be generated")
        self.name = self.spec.get("name")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("MODULE_SPEC.name is required")
        for name in ("accept_selection", "build_strategy", "describe_selection", "Strategy"):
            if not callable(getattr(self.module, name, None)):
                raise ValueError(f"native module must provide {name}")
        self.choices = self._domains(self.spec.get("choices"), scalars=False)
        self.choice_keys = {
            name: frozenset(canonical(item) for item in values) for name, values in self.choices.items()
        }
        self.grid = self._domains(self.spec.get("parameter_grid"), scalars=True)
        self.choice_names = tuple(sorted(self.choices, key=str.casefold))
        self.parameter_names = tuple(sorted(self.grid, key=str.casefold))
        self.capacity = math.prod(len(items) for items in self.choices.values())
        self.parameter_capacity = math.prod(len(items) for items in self.grid.values())
        self.owner = f"native_module.{self.source_sha256}"
        self.functions = FunctionShapes(self.module, self.path)
        self.compilation_context = StrategyCompilationContext() if compile_cache else None
        default = LoadedStrategyDescriptor.build(
            module_path=self.owner,
            strategy=self.module.Strategy(),
            module=self.module,
            compilation_context=self.compilation_context,
        )
        self.defaults = {
            name: value for name, value in default.parameters.items() if name != "module_selection_identity"
        }
        self.metadata = copy.deepcopy(default.strategy.STRATEGY_META)
        self.metadata.get("strategy_parameter_specs", {}).pop("module_selection_identity", None)
        self.metadata["runtime_parameters"] = dict(self.defaults)
        if protocol != LEGACY_PROGRAM_SCHEMA:
            self.grid = normalize_grid(self.metadata, self.grid)
        self.identity = digest({"schema": protocol, "source": self.source_sha256, "spec": self.spec})

    @staticmethod
    def _domains(value, *, scalars):
        if not isinstance(value, dict):
            raise ValueError("choices and parameter_grid must be objects")
        for name, items in value.items():
            if not isinstance(name, str) or not name.isidentifier() or not isinstance(items, list) or not items:
                raise ValueError("selection/parameter domains need identifier keys and nonempty lists")
            if scalars and any(type(item) not in {str, bool, int, float} for item in items):
                raise ValueError("parameter grids require finite scalar values")
            encoded = [canonical(item) for item in items]
            if len(set(encoded)) != len(encoded):
                raise ValueError(f"duplicate domain choices: {name}")
        return value

    def selection(self, index, seed):
        if type(index) is not int or not 0 <= index < self.capacity:
            raise IndexError("native assembly space exhausted")
        index = _permuted(index, self.capacity, f"{seed}:native_assembly")
        return copy.deepcopy(_decode(index, self.choice_names, self.choices))

    def parameter_options(self, selection, seed):
        if self.protocol != LEGACY_PROGRAM_SCHEMA:
            yield from active_variants(
                self.grid,
                self.defaults,
                self.active_parameters(selection),
                key=f"{seed}:native_parameters:{canonical(selection)}",
            )
            return
        for index in range(self.parameter_capacity):
            permuted = _permuted(index, self.parameter_capacity, f"{seed}:native_parameters:{canonical(selection)}")
            yield copy.deepcopy(_decode(permuted, self.parameter_names, self.grid))

    def active_parameters(self, selection, parameters=None):
        description = self.module.describe_selection(
            copy.deepcopy(selection), MappingProxyType(dict(self.defaults if parameters is None else parameters))
        )
        names = description.get("active_parameters") if isinstance(description, dict) else None
        if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
            raise ValueError("describe_selection must declare active_parameters for native v3 catalogs")
        if len(set(names)) != len(names) or set(names) - set(self.defaults):
            raise ValueError(
                "active_parameters must be unique declared parameters, including enabled policy parameters"
            )
        return tuple(sorted(names, key=str.casefold))

    def feature_group(self, payload):
        """Cheap conservative locality hint, never a computation/result identity.

        All actual cache lookups still require the compiled descriptor and full
        input/dependency key. Grouping different assemblies authorizes no reuse.
        """
        return digest(
            {
                "policy": "native-source-effective-parameters-v1",
                "source": self.source_sha256,
                "parameters": payload["values"],
            }
        )

    def compile(self, selection, overrides):
        from strategies.api import LoadedStrategyDescriptor, resolve_declared_parameters

        if set(selection) != set(self.choices) or any(
            canonical(value) not in self.choice_keys[name] for name, value in selection.items()
        ):
            raise ValueError("selection does not match native module domains")
        if set(overrides) - set(self.defaults) - set(self.grid) or "module_selection_identity" in overrides:
            raise ValueError("unknown or reserved parameter overrides")
        if self.protocol != LEGACY_PROGRAM_SCHEMA:
            resolved = dict(
                resolve_declared_parameters({**self.metadata, "runtime_parameters": {**self.defaults, **overrides}})
            )
            active = self.active_parameters(selection)
            if any(resolved[name] != self.defaults[name] for name in set(resolved) - set(active)):
                raise ValueError("inactive parameters cannot vary in native v3 candidates")
            overrides = resolved
        accepted = self.module.accept_selection(
            copy.deepcopy(selection), MappingProxyType({**self.defaults, **overrides})
        )
        if type(accepted) is not bool:
            raise ValueError("accept_selection must return bool")
        if not accepted:
            raise SelectionRejected("module rejected static selection/parameter compatibility")
        # Factory, metadata or compiler failures are errors, not candidates to silently skip.
        strategy = self.module.build_strategy(copy.deepcopy(selection), copy.deepcopy(overrides))
        if id(strategy) in self._live_instances:
            raise ValueError("native factory reused a live strategy instance; each candidate requires a new instance")
        self._live_instances[id(strategy)] = strategy
        descriptor = LoadedStrategyDescriptor.build(
            module_path=self.owner, strategy=strategy, module=self.module, compilation_context=self.compilation_context
        )
        parameters = {
            name: value for name, value in descriptor.parameters.items() if name != "module_selection_identity"
        }
        if self.protocol != LEGACY_PROGRAM_SCHEMA:
            if canonical(parameters) != canonical(overrides):
                raise ValueError("native factory changed resolved parameter values")
            if self.active_parameters(selection, parameters) != active:
                raise ValueError("active parameter dependencies must be fixed by assembly selection")
        description = json_value(self.module.describe_selection(copy.deepcopy(selection), MappingProxyType(parameters)))
        if (
            not isinstance(description, dict)
            or not isinstance(description.get("assembly"), dict)
            or not description["assembly"]
        ):
            raise ValueError("describe_selection must provide a nonempty effective assembly wiring object")
        if self.module.accept_selection(copy.deepcopy(selection), MappingProxyType(parameters)) is not True:
            raise SelectionRejected("module rejected resolved selection/parameter compatibility")
        structure = {
            "assembly": self.functions.bind(description["assembly"], tuple(parameters)),
            "native": native_contract_shape(descriptor),
        }
        assembly_id = digest({"schema": self.protocol, "source": self.source_sha256, "structure": structure})
        candidate_id = digest(
            {
                "schema": self.protocol,
                "source": self.source_sha256,
                "assembly": assembly_id,
                "parameters": parameters,
            }
        )
        return {
            "candidate_id": candidate_id,
            "assembly_id": assembly_id,
            "selection": json_value(selection),
            "parameters": parameters,
            "structure": structure,
            "description": description,
            "contract_hash": descriptor.contract_hash,
            "plan_hash": descriptor.plan.plan_hash,
            "descriptor": descriptor,
        }


def audit_candidate(program, row):
    candidate = program.compile(json.loads(row[3]), json.loads(row[4]))
    return (
        candidate["candidate_id"],
        candidate["assembly_id"],
        candidate["contract_hash"],
        candidate["plan_hash"],
        hashlib.sha256(canonical(candidate["structure"]).encode("utf-8")).hexdigest(),
        hashlib.sha256(canonical(candidate["description"]).encode("utf-8")).hexdigest(),
    )
