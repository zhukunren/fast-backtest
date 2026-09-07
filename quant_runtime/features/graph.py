"""Declarative causal feature graph."""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from ..exceptions import CausalityError, ContractError
from ..stores import BaseRef, FeatureRef, LabelRef


Ref = BaseRef | FeatureRef


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({
            str(key): _freeze(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        })
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


@dataclass(frozen=True, slots=True)
class FeatureNodeSpec:
    node_id: str
    operation_id: str
    inputs: tuple[Ref, ...]
    output: FeatureRef
    params: Mapping[str, Any] = field(default_factory=dict)
    required_raw_fields: tuple[str, ...] = ()
    lookback: int = 0
    warmup: int = 0
    scope: str = "stock"
    observation_semantics: str = "available_at_observation"
    output_dtype: str = "float64"
    null_policy: str = "propagate"
    deterministic: bool = True
    kernel_schema_version: str = "kernel-v1"
    custom_kernel: object | None = None

    def __post_init__(self) -> None:
        node_id = str(self.node_id).strip()
        operation_id = str(self.operation_id).strip().casefold()
        if not node_id or not operation_id:
            raise ContractError("feature node_id and operation_id are required")
        if self.output.node_id != node_id:
            raise ContractError("FeatureRef.node_id must match its FeatureNodeSpec")
        if self.scope not in {"stock", "cross_section"}:
            raise ContractError("feature scope must be stock or cross_section")
        if int(self.lookback) < 0 or int(self.warmup) < 0:
            raise ContractError("feature lookback and warmup must be non-negative")
        for ref in self.inputs:
            if isinstance(ref, LabelRef):
                raise CausalityError("FeatureNodeSpec cannot reference LabelRef")
            if not isinstance(ref, (BaseRef, FeatureRef)):
                raise ContractError(f"unsupported feature input ref: {type(ref).__name__}")
        object.__setattr__(self, "node_id", node_id)
        object.__setattr__(self, "operation_id", operation_id)
        object.__setattr__(self, "inputs", tuple(self.inputs))
        object.__setattr__(self, "params", _freeze(self.params))
        object.__setattr__(self, "required_raw_fields", tuple(sorted({str(item) for item in self.required_raw_fields}, key=str.casefold)))
        object.__setattr__(self, "lookback", int(self.lookback))
        object.__setattr__(self, "warmup", int(self.warmup))
        object.__setattr__(self, "output_dtype", str(self.output_dtype))
        if self.operation_id in {"pct_change", "return", "diff"}:
            periods = self.params.get("periods", self.params.get("window", 1))
        else:
            periods = self.params.get("periods", self.params.get("lag", 1))
        if self.operation_id in {"shift", "lag", "pct_change", "return", "diff"} and int(periods) < 0:
            raise CausalityError(f"feature node {node_id} uses a negative time shift")
        if bool(self.params.get("center", False)):
            raise CausalityError(f"feature node {node_id} uses centered rolling")

    def fingerprint(self) -> tuple[Any, ...]:
        return (
            self.operation_id,
            tuple((type(ref).__name__, ref.name, getattr(ref, "node_id", "")) for ref in self.inputs),
            repr(self.params),
            self.required_raw_fields,
            self.lookback,
            self.warmup,
            self.scope,
            self.observation_semantics,
            self.output_dtype,
            self.null_policy,
            self.kernel_schema_version,
            getattr(self.custom_kernel, "source_hash", ""),
        )


class FeatureGraph:
    """Mutable authoring object that freezes into a compiler plan."""

    def __init__(self) -> None:
        self._nodes: list[FeatureNodeSpec] = []
        self._outputs: set[FeatureRef] = set()
        self._output_names: set[str] = set()

    @property
    def nodes(self) -> tuple[FeatureNodeSpec, ...]:
        return tuple(self._nodes)

    def add_node(self, node: FeatureNodeSpec) -> FeatureRef:
        if node.node_id in {item.node_id for item in self._nodes}:
            raise ContractError(f"duplicate feature node_id: {node.node_id}")
        if node.output in self._outputs or node.output.name in self._output_names:
            raise ContractError(f"duplicate feature output: {node.output}")
        self._nodes.append(node)
        self._outputs.add(node.output)
        self._output_names.add(node.output.name)
        return node.output

    def add(
        self,
        operation_id: str,
        inputs: Iterable[Ref],
        *,
        output_name: str,
        node_id: str | None = None,
        params: Mapping[str, Any] | None = None,
        required_raw_fields: Iterable[str] = (),
        lookback: int = 0,
        warmup: int = 0,
        scope: str = "stock",
        output_dtype: str = "float64",
        null_policy: str = "propagate",
        custom_kernel: object | None = None,
    ) -> FeatureRef:
        resolved_node_id = str(node_id or output_name).strip()
        output = FeatureRef(str(output_name).strip(), node_id=resolved_node_id, dtype=output_dtype)
        node = FeatureNodeSpec(
            node_id=resolved_node_id,
            operation_id=operation_id,
            inputs=tuple(inputs),
            output=output,
            params=params or {},
            required_raw_fields=tuple(required_raw_fields),
            lookback=lookback,
            warmup=warmup,
            scope=scope,
            output_dtype=output_dtype,
            null_policy=null_policy,
            custom_kernel=custom_kernel,
        )
        return self.add_node(node)


__all__ = ["FeatureGraph", "FeatureNodeSpec", "Ref"]
