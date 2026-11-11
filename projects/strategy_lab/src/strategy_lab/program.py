from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import linecache
import math
import sys
from collections.abc import Mapping
from pathlib import Path

from .identity import canonical, digest, file_sha256

PROGRAM_SCHEMA = 1


def formula_shape(path: Path, *, code: str | None = None) -> str:
    """A syntax grouping aid, never proof of financial/semantic independence."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8-sig") if code is None else code)
    functions = [
        copy.deepcopy(node)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name != "accept_parameters"
    ]
    for function in functions:
        if (
            function.body
            and isinstance(function.body[0], ast.Expr)
            and isinstance(function.body[0].value, ast.Constant)
        ):
            if isinstance(function.body[0].value.value, str):
                function.body = function.body[1:]
        for node in ast.walk(function):
            if isinstance(node, ast.Constant) and type(node.value) in {int, float, complex}:
                node.value = "<number>"
    return digest([ast.dump(node, include_attributes=False) for node in functions])


def _permuted(index: int, size: int, seed: str) -> int:
    if size <= 1:
        return 0
    key = int(digest(seed), 16)
    multiplier = key % size or 1
    while math.gcd(multiplier, size) != 1:
        multiplier = (multiplier + 1) % size or 1
    return (multiplier * index + (key // size) % size) % size


def _decode(index: int, names: tuple[str, ...], grid: Mapping) -> dict:
    output = {}
    for name in reversed(names):
        choices = grid[name]
        index, choice = divmod(index, len(choices))
        output[name] = choices[choice]
    return output


class BatchProgram:
    """One self-contained trusted source owner, with parameters as task data."""

    def __init__(self, path: Path):
        self.composition = None
        self.enumerator = "affine-round-robin-v1"
        self.count_unit = "parameter_instances"
        self.path = Path(path).resolve()
        from .checks import source_checks

        self.source_bytes = self.path.read_bytes()
        source_text = self.source_bytes.decode("utf-8-sig")
        issues = source_checks(self.path, code=source_text)
        if issues:
            raise ValueError(f"source checks failed: {issues}")
        self.source_sha256 = hashlib.sha256(self.source_bytes).hexdigest()
        module_name = f"_strategy_lab_source_{self.source_sha256}"
        specification = importlib.util.spec_from_file_location(module_name, self.path)
        if specification is None or specification.loader is None:
            raise ValueError(f"cannot load batch source: {self.path}")
        module = importlib.util.module_from_spec(specification)
        sys.modules[module_name] = module
        try:
            # Execute the exact bytes that were screened and hashed. A timestamp
            # .pyc can be stale after an equal-sized edit within the same second.
            linecache.cache[str(self.path)] = (
                len(self.source_bytes),
                None,
                source_text.splitlines(keepends=True),
                str(self.path),
            )
            exec(compile(source_text, str(self.path), "exec"), module.__dict__)
            module.__strategy_source_sha256__ = self.source_sha256
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
        if file_sha256(self.path) != self.source_sha256:
            raise ValueError("source changed during loading")
        self.module = module
        self.spec = copy.deepcopy(getattr(module, "BATCH_SPEC", None))
        if isinstance(self.spec, dict) and self.spec.get("schema_version") == 2:
            from .composition_program import CompositionProgram

            self.composition = CompositionProgram(self)
            for name in (
                "enumerator",
                "count_unit",
                "name",
                "capacity",
                "feature_names",
                "strategy_type",
                "metadata",
                "parameter_specs",
                "defaults",
                "identity",
                "formula_shape_id",
            ):
                setattr(self, name, getattr(self.composition, name))
            return
        if not isinstance(self.spec, dict) or self.spec.get("schema_version") != PROGRAM_SCHEMA:
            raise ValueError("BATCH_SPEC must have schema_version=1")
        unknown = set(self.spec) - {
            "schema_version",
            "name",
            "description",
            "parameter_grid",
            "feature_parameters",
            "capabilities",
        }
        if unknown:
            raise ValueError(f"unknown BATCH_SPEC fields: {sorted(unknown, key=str.casefold)}")
        self.name = self.spec.get("name")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("BATCH_SPEC.name is required")
        self.grid = self.spec.get("parameter_grid")
        if not isinstance(self.grid, dict):
            raise ValueError("parameter_grid must be an object; an empty grid represents one fixed formula")
        for name, values in self.grid.items():
            if not isinstance(name, str) or not name.isidentifier():
                raise ValueError(f"invalid parameter name: {name!r}")
            if not isinstance(values, list) or not values:
                raise ValueError(f"{name}: grid choices must be a nonempty list")
            if any(not isinstance(item, (str, bool, int, float)) for item in values):
                raise ValueError(f"{name}: use scalar declared parameters")
            encoded = [canonical(item) for item in values]
            if len(set(encoded)) != len(encoded):
                raise ValueError(f"{name}: duplicate grid choices")
        self.feature_names = tuple(self.spec.get("feature_parameters", ()))
        if any(not isinstance(name, str) for name in self.feature_names):
            raise ValueError("feature_parameters must contain parameter names")
        if len(set(self.feature_names)) != len(self.feature_names) or set(self.feature_names) - set(self.grid):
            raise ValueError("feature_parameters must be unique grid names")
        self.feature_names = tuple(sorted(self.feature_names, key=str.casefold))
        self.signal_names = tuple(sorted(set(self.grid) - set(self.feature_names), key=str.casefold))
        self.feature_capacity = math.prod(len(self.grid[name]) for name in self.feature_names)
        self.signal_capacity = math.prod(len(self.grid[name]) for name in self.signal_names)
        self.capacity = self.feature_capacity * self.signal_capacity
        self.strategy_type = getattr(module, "Strategy", None)
        from strategies.api import resolve_declared_parameters

        from .api import BatchSignalStrategy

        if not isinstance(self.strategy_type, type) or not issubclass(self.strategy_type, BatchSignalStrategy):
            raise ValueError("Strategy must inherit strategy_lab.api.BatchSignalStrategy")
        if not isinstance(self.strategy_type.__dict__.get("build_features"), staticmethod):
            raise ValueError("Strategy.build_features must be a staticmethod(panel, feature_parameters)")
        forbidden_overrides = {"__init__", "compute_features", "bind_feature_bank", "FEATURE_GRAPH"} & set(
            self.strategy_type.__dict__
        )
        if forbidden_overrides:
            raise ValueError(f"batch lifecycle/feature wrapper is framework-owned: {sorted(forbidden_overrides)}")
        if "compute_signals" not in self.strategy_type.__dict__:
            raise ValueError("Strategy must implement compute_signals")
        self.metadata = copy.deepcopy(self.strategy_type.STRATEGY_META)
        if self.metadata.get("execution_mode") != "panel":
            raise ValueError("this batch adapter supports panel signal strategies")
        if self.metadata.get("portfolio_construction", {}).get("mode") == "target_weight":
            raise ValueError("target_weight requires a separate batch adapter")
        self.parameter_specs = self.metadata.get("strategy_parameter_specs")
        if not isinstance(self.parameter_specs, dict) or set(self.grid) - set(self.parameter_specs):
            raise ValueError("every grid parameter needs a strategy_parameter_specs declaration")
        defaults = dict(resolve_declared_parameters(self.metadata))
        self.defaults = defaults
        for name, choices in self.grid.items():
            normalized = []
            for choice in choices:
                resolved = resolve_declared_parameters(
                    {**self.metadata, "runtime_parameters": {**defaults, name: choice}}
                )
                normalized.append(resolved[name])
            if len({canonical(value) for value in normalized}) != len(normalized):
                raise ValueError(f"{name}: duplicate choices after declared-type normalization")
            self.grid[name] = normalized
        capabilities = self.spec.get("capabilities", [])
        if not isinstance(capabilities, list) or any(not isinstance(name, str) for name in capabilities):
            raise ValueError("capabilities must be a list of framework capability IDs")
        from .engine import framework_capability_ids

        unknown_capabilities = sorted(set(capabilities) - set(framework_capability_ids()), key=str.casefold)
        if unknown_capabilities:
            raise ValueError(f"unknown framework capabilities: {unknown_capabilities}")
        self.constraint = getattr(module, "accept_parameters", None)
        if self.constraint is not None and not callable(self.constraint):
            raise ValueError("accept_parameters must be callable")
        self.identity = digest({"schema": PROGRAM_SCHEMA, "source": self.source_sha256, "spec": self.spec})
        self.formula_shape_id = formula_shape(self.path, code=source_text)

    def proposal(self, index: int, seed: int) -> dict:
        if self.composition is not None:
            return self.composition.proposal(index, seed)
        if not 0 <= index < self.capacity:
            raise IndexError("parameter space exhausted")
        feature_index = _permuted(index % self.feature_capacity, self.feature_capacity, f"{seed}:features")
        signal_index = _permuted(
            index // self.feature_capacity, self.signal_capacity, f"{seed}:signals:{feature_index}"
        )
        return {
            **self.defaults,
            **_decode(feature_index, self.feature_names, self.grid),
            **_decode(signal_index, self.signal_names, self.grid),
        }

    def accepts(self, parameters: dict) -> bool:
        if self.composition is not None:
            return self.composition.accepts(parameters)
        if self.constraint is None:
            return True
        from types import MappingProxyType

        result = self.constraint(MappingProxyType(dict(parameters)))
        if type(result) is not bool:
            raise ValueError("accept_parameters must return bool")
        return result

    def candidate_id(self, parameters: Mapping) -> str:
        if self.composition is not None:
            return self.composition.candidate_id(parameters)
        return digest({"schema": 1, "source": self.source_sha256, "parameters": parameters})

    def feature_group(self, parameters: Mapping) -> str:
        if self.composition is not None:
            return self.composition.feature_group(parameters)
        return digest(
            {"source": self.source_sha256, "feature_parameters": {k: parameters[k] for k in self.feature_names}}
        )

    def make_strategy(self, parameters: dict):
        if self.composition is not None:
            return self.composition.make_strategy(parameters)
        from strategies.api import resolve_declared_parameters

        resolved = dict(resolve_declared_parameters({**self.metadata, "runtime_parameters": parameters}))
        if resolved != parameters:
            raise ValueError("candidate must contain all resolved declared parameters")
        metadata = {**copy.deepcopy(self.metadata), "runtime_parameters": resolved}
        bound = type(
            self.strategy_type.__name__,
            (self.strategy_type,),
            {"STRATEGY_META": metadata, "__module__": self.module.__name__},
        )
        instance = bound()
        instance._feature_parameter_names = self.feature_names
        instance._batch_source_identity = self.source_sha256
        return instance

    def logic_id(self, parameters):
        return self.composition.logic_id(parameters) if self.composition is not None else self.formula_shape_id
