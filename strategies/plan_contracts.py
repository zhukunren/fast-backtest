"""Low-level shared strategy plan contracts.

This module contains the immutable plan envelope and its output boundaries.
It deliberately has no dependency on the protocol facade or the lowering
implementation so that strategy loading remains a one-way dependency.
"""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType
from typing import Any

from core.exceptions import StrategyError

PLAN_SCHEMA_VERSION = "strategy-plan-v1"
SHARED_PLAN_SCHEMA_VERSION = "shared-strategy-plan-v1"
_PLAN_OUTPUT_STAGES = ("feature", "market", "raw_signal", "selection")


def _freeze_contract(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze_contract(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_contract(item) for item in value)
    return value


def _serialize_contract(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _serialize_contract(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_serialize_contract(item) for item in value]
    return value


def _plan_owner(value: object) -> str:
    owner = str(value or "").replace("\\", "/").strip()
    if not owner:
        raise StrategyError("strategy plan owner is required")
    return owner


def _plan_callable_hash(function: object | None) -> str:
    if not callable(function):
        return ""
    target = getattr(function, "__func__", function)
    if inspect.isfunction(target):
        return _cached_callable_hash(target, target.__code__)
    return _uncached_callable_hash(function)


def _uncached_callable_hash(function: object) -> str:
    try:
        source = inspect.getsource(function)
    except (OSError, TypeError):
        code = getattr(function, "__code__", None)
        source = repr(code) if code is not None else repr(function)
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


@lru_cache(maxsize=64)
def _cached_callable_hash(function: object, code: object) -> str:
    # Never retain bound instances or arrays. Code replacement gets a new key.
    return _uncached_callable_hash(function)


def _output_names(value: object, *, field: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        values = (value,)
    else:
        try:
            values = tuple(value)  # type: ignore[arg-type]
        except TypeError as exc:
            raise StrategyError(f"plan output boundary {field} must be a string sequence") from exc
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        name = str(item or "").strip()
        if not name:
            continue
        if name.casefold() in seen:
            raise StrategyError(f"plan output boundary {field} contains duplicate {name!r}")
        seen.add(name.casefold())
        result.append(name)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class PlanOutputBoundaries:
    """Named ownership boundaries between calculation and trading stages."""

    feature: tuple[str, ...] = ()
    market: tuple[str, ...] = ()
    raw_signal: tuple[str, ...] = ()
    selection: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        normalized: dict[str, tuple[str, ...]] = {}
        owners: dict[str, str] = {}
        for stage in _PLAN_OUTPUT_STAGES:
            names = _output_names(getattr(self, stage), field=stage)
            normalized[stage] = names
            for name in names:
                key = name.casefold()
                previous = owners.get(key)
                if previous is not None:
                    raise StrategyError(f"plan output {name!r} has mixed stage ownership: {previous} and {stage}")
                owners[key] = stage
        for stage, names in normalized.items():
            object.__setattr__(self, stage, names)

    @classmethod
    def from_mapping(cls, value: Mapping[str, object] | None) -> "PlanOutputBoundaries":
        if value is None:
            return cls()
        aliases = {"raw_signals": "raw_signal", "target_weights": "selection"}
        unknown = sorted(
            {str(key) for key in value if str(key) not in _PLAN_OUTPUT_STAGES and str(key) not in aliases},
            key=str.casefold,
        )
        if unknown:
            raise StrategyError(f"unsupported plan output boundary keys: {unknown}")
        payload: dict[str, object] = {}
        for key, item in value.items():
            stage = aliases.get(str(key), str(key))
            if stage in payload:
                raise StrategyError(f"plan output boundary {stage!r} was declared twice")
            payload[stage] = item
        return cls(**payload)  # type: ignore[arg-type]

    def names(self, stage: str) -> tuple[str, ...]:
        normalized = str(stage or "").strip().casefold()
        if normalized not in _PLAN_OUTPUT_STAGES:
            raise KeyError(stage)
        return getattr(self, normalized)

    def __getitem__(self, stage: str) -> tuple[str, ...]:
        return self.names(stage)

    @property
    def raw_signals(self) -> tuple[str, ...]:
        return self.raw_signal

    def to_dict(self) -> dict[str, list[str]]:
        return {stage: list(getattr(self, stage)) for stage in _PLAN_OUTPUT_STAGES}


@dataclass(frozen=True, slots=True)
class SharedStrategyPlan:
    """Versioned IR envelope shared by authoring and runtime consumers."""

    schema_version: str = SHARED_PLAN_SCHEMA_VERSION
    owner: str = ""
    execution_mode: str = "panel"
    feature_plan: Any | None = None
    cross_section_plan: Any | None = None
    output_boundaries: PlanOutputBoundaries = PlanOutputBoundaries()
    parameter_dependencies: Mapping[str, tuple[str, ...]] = MappingProxyType({})
    transition: Mapping[str, Any] = MappingProxyType({})
    extension_capabilities: tuple[str, ...] = ()
    graph_hash: str = ""
    plan_hash: str = ""
    mode_contract: Mapping[str, Any] = MappingProxyType({})
    source_sha256: str = ""

    def __post_init__(self) -> None:
        schema = str(self.schema_version or "").strip()
        if schema != SHARED_PLAN_SCHEMA_VERSION:
            raise StrategyError(f"unsupported shared strategy plan schema: {schema or '<missing>'!r}")
        mode = str(self.execution_mode or "").strip().casefold()
        if mode not in {"panel", "single", "fixed_rebalance"}:
            raise StrategyError(f"unsupported shared strategy plan mode: {mode!r}")
        if not isinstance(self.output_boundaries, PlanOutputBoundaries):
            raise StrategyError("shared strategy plan output_boundaries must be PlanOutputBoundaries")
        if not isinstance(self.mode_contract, Mapping):
            raise StrategyError("shared strategy plan mode_contract must be a mapping")
        dependencies = {
            str(node_id): tuple(sorted({str(name) for name in names}, key=str.casefold))
            for node_id, names in self.parameter_dependencies.items()
        }
        transition = {str(key): value for key, value in self.transition.items()}
        extensions = tuple(
            sorted({str(item).strip() for item in self.extension_capabilities if str(item).strip()}, key=str.casefold)
        )
        object.__setattr__(self, "schema_version", schema)
        object.__setattr__(self, "owner", str(self.owner or "").strip())
        object.__setattr__(self, "execution_mode", mode)
        object.__setattr__(self, "parameter_dependencies", MappingProxyType(dependencies))
        object.__setattr__(self, "transition", MappingProxyType(transition))
        object.__setattr__(self, "extension_capabilities", extensions)
        object.__setattr__(self, "graph_hash", str(self.graph_hash or "").strip())
        object.__setattr__(self, "plan_hash", str(self.plan_hash or "").strip())
        object.__setattr__(self, "source_sha256", str(self.source_sha256 or "").strip())
        mode_contract = self.mode_contract
        if mode_contract.get("kind") == "target_weight_program":
            mode_contract = _freeze_contract(mode_contract)
        else:
            mode_contract = MappingProxyType(dict(mode_contract))
        object.__setattr__(self, "mode_contract", mode_contract)

    @property
    def nodes(self) -> tuple[Any, ...]:
        return tuple(getattr(self.feature_plan, "nodes", ()))

    def explain(self) -> dict[str, Any]:
        return self.to_dict()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "owner": self.owner,
            "source_sha256": self.source_sha256,
            "execution_mode": self.execution_mode,
            "graph_hash": self.graph_hash,
            "plan_hash": self.plan_hash,
            "output_boundaries": self.output_boundaries.to_dict(),
            "parameter_dependencies": {node_id: list(names) for node_id, names in self.parameter_dependencies.items()},
            "transition": dict(self.transition),
            "extension_capabilities": list(self.extension_capabilities),
            "mode_contract": _serialize_contract(self.mode_contract),
            "feature_plan": (
                self.feature_plan.to_dict()
                if self.feature_plan is not None and hasattr(self.feature_plan, "to_dict")
                else None
            ),
            "cross_section_plan": self.cross_section_plan.to_dict() if self.cross_section_plan is not None else None,
        }


__all__ = ["PLAN_SCHEMA_VERSION", "SHARED_PLAN_SCHEMA_VERSION", "PlanOutputBoundaries", "SharedStrategyPlan"]
