"""Declarative causal feature graph."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from core.array_ops import topological_order
from core.research_identity import stable_hash

from ..exceptions import CausalityError, ContractError
from ..stores import BaseRef, FeatureRef, LabelRef


Ref = BaseRef | FeatureRef


_PARAMETER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
_OUTPUT_STAGES = frozenset({"feature", "market", "raw_signal", "selection"})


@dataclass(frozen=True, slots=True)
class ParamRef:
    """A restricted reference to one declared runtime parameter.

    Parameter references are deliberately data, rather than arbitrary callables
    or expressions.  The compiler can therefore collect the real dependency
    closure even when an author does not maintain a parallel string list.
    """

    name: str

    def __post_init__(self) -> None:
        name = str(self.name or "").strip()
        if not name or _PARAMETER_NAME.fullmatch(name) is None:
            raise ContractError(
                "parameter reference names must match [A-Za-z_][A-Za-z0-9_.-]*"
            )
        if name.casefold().startswith(("label.", "future.", "forward.")):
            raise CausalityError(f"future-label parameter reference is not allowed: {name!r}")
        object.__setattr__(self, "name", name)

    def to_dict(self) -> dict[str, str]:
        return {"type": "param_ref", "name": self.name}


def collect_parameter_dependencies(value: Any) -> tuple[str, ...]:
    """Collect only explicit :class:`ParamRef` values in deterministic order."""

    found: set[str] = set()

    def visit(item: Any) -> None:
        if isinstance(item, ParamRef):
            found.add(item.name)
            return
        if isinstance(item, Mapping):
            for key, child in sorted(item.items(), key=lambda pair: str(pair[0]).casefold()):
                visit(key)
                visit(child)
            return
        if isinstance(item, (list, tuple, set, frozenset)):
            children = item if not isinstance(item, (set, frozenset)) else sorted(item, key=repr)
            for child in children:
                visit(child)

    visit(value)
    return tuple(sorted(found, key=str.casefold))


def resolve_parameter_refs(
    value: Any,
    parameters: Mapping[str, Any],
    *,
    path: str = "params",
) -> Any:
    """Resolve explicit parameter references without evaluating author code."""

    if isinstance(value, ParamRef):
        if value.name not in parameters:
            raise ContractError(f"missing value for parameter reference {value.name!r} at {path}")
        return parameters[value.name]
    if isinstance(value, Mapping):
        return {
            key: resolve_parameter_refs(child, parameters, path=f"{path}.{key}")
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [resolve_parameter_refs(child, parameters, path=f"{path}[{index}]") for index, child in enumerate(value)]
    if isinstance(value, tuple):
        return tuple(
            resolve_parameter_refs(child, parameters, path=f"{path}[{index}]")
            for index, child in enumerate(value)
        )
    if isinstance(value, (set, frozenset)):
        return type(value)(
            resolve_parameter_refs(child, parameters, path=f"{path}[]")
            for child in value
        )
    return value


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
    row_space: str = "panel"
    tie_policy: str = "stable"
    reduction: str = "none"
    observation_time: str = "available_at_observation"
    pure: bool = True
    scratch_bytes_per_row: int = 0
    export: bool = True
    output_stage: str = "feature"

    def __post_init__(self) -> None:
        node_id = str(self.node_id).strip()
        operation_id = str(self.operation_id).strip().casefold()
        if not node_id or not operation_id:
            raise ContractError("feature node_id and operation_id are required")
        if self.output.node_id != node_id:
            raise ContractError("FeatureRef.node_id must match its FeatureNodeSpec")
        scope = str(self.scope or "").strip().casefold()
        if scope not in {"stock", "cross_section", "date", "date_group", "row", "panel"}:
            raise ContractError(f"unsupported feature scope: {scope!r}")
        if int(self.lookback) < 0 or int(self.warmup) < 0:
            raise ContractError("feature lookback and warmup must be non-negative")
        if int(self.scratch_bytes_per_row) < 0:
            raise ContractError("feature scratch_bytes_per_row must be non-negative")
        row_space = str(self.row_space or "").strip()
        if not row_space:
            raise ContractError("feature row_space is required")
        output_stage = str(self.output_stage or "feature").strip().casefold()
        if output_stage not in _OUTPUT_STAGES:
            raise ContractError(f"unsupported feature output stage: {output_stage!r}")
        for field_name, value in (
            ("tie_policy", self.tie_policy),
            ("reduction", self.reduction),
            ("observation_time", self.observation_time),
        ):
            if not str(value or "").strip():
                raise ContractError(f"feature {field_name} is required")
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
        object.__setattr__(self, "scope", scope)
        object.__setattr__(self, "output_dtype", str(self.output_dtype))
        object.__setattr__(self, "row_space", row_space)
        object.__setattr__(self, "tie_policy", str(self.tie_policy).strip().casefold())
        object.__setattr__(self, "reduction", str(self.reduction).strip().casefold())
        object.__setattr__(self, "observation_time", str(self.observation_time).strip())
        object.__setattr__(self, "pure", bool(self.pure))
        object.__setattr__(self, "scratch_bytes_per_row", int(self.scratch_bytes_per_row))
        object.__setattr__(self, "export", bool(self.export))
        object.__setattr__(self, "output_stage", output_stage)
        if self.operation_id in {"pct_change", "return", "diff"}:
            periods = self.params.get("periods", self.params.get("window", 1))
        else:
            periods = self.params.get("periods", self.params.get("lag", 1))
        if (
            self.operation_id in {"shift", "lag", "pct_change", "return", "diff"}
            and not isinstance(periods, ParamRef)
            and int(periods) < 0
        ):
            raise CausalityError(f"feature node {node_id} uses a negative time shift")
        center = self.params.get("center", False)
        if not isinstance(center, ParamRef) and bool(center):
            raise CausalityError(f"feature node {node_id} uses centered rolling")

    @property
    def input_names(self) -> tuple[str, ...]:
        """Compatibility projection for native multi-output graph authors."""

        return tuple(ref.name for ref in self.inputs)

    @property
    def output_names(self) -> tuple[str, ...]:
        """Expose a batch kernel's declared outputs at the node boundary."""

        declared = getattr(self.custom_kernel, "output_names", ())
        if declared:
            return tuple(str(name) for name in declared)
        return (self.output.name,)

    @property
    def kernel(self) -> object | None:
        """Stable authoring projection of the node's typed kernel."""

        return self.custom_kernel

    @property
    def halo(self) -> int:
        """Return extension halo metadata when the kernel declares it."""

        return max(0, int(getattr(self.custom_kernel, "halo", 0)))

    @property
    def implementation_hash(self) -> str:
        return str(getattr(self.custom_kernel, "source_hash", "") or "")

    @property
    def parameter_dependencies(self) -> tuple[str, ...]:
        return collect_parameter_dependencies(self.params)

    def with_params(self, params: Mapping[str, Any]) -> "FeatureNodeSpec":
        return FeatureNodeSpec(
            node_id=self.node_id,
            operation_id=self.operation_id,
            inputs=self.inputs,
            output=self.output,
            params=params,
            required_raw_fields=self.required_raw_fields,
            lookback=self.lookback,
            warmup=self.warmup,
            scope=self.scope,
            observation_semantics=self.observation_semantics,
            output_dtype=self.output_dtype,
            null_policy=self.null_policy,
            deterministic=self.deterministic,
            kernel_schema_version=self.kernel_schema_version,
            custom_kernel=self.custom_kernel,
            row_space=self.row_space,
            tie_policy=self.tie_policy,
            reduction=self.reduction,
            observation_time=self.observation_time,
            pure=self.pure,
            scratch_bytes_per_row=self.scratch_bytes_per_row,
            export=self.export,
            output_stage=self.output_stage,
        )

    @property
    def dtype(self) -> str:
        return self.output_dtype

    @property
    def exported(self) -> bool:
        return self.export

    @property
    def is_pure(self) -> bool:
        return self.pure

    def fingerprint(self) -> tuple[Any, ...]:
        return (
            self.operation_id,
            tuple((type(ref).__name__, ref.name, getattr(ref, "node_id", "")) for ref in self.inputs),
            repr(self.params),
            self.required_raw_fields,
            self.lookback,
            self.warmup,
            self.scope,
            self.row_space,
            self.tie_policy,
            self.reduction,
            self.observation_time,
            self.pure,
            self.scratch_bytes_per_row,
            self.export,
            self.output_stage,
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
        self._sealed = False

    @property
    def nodes(self) -> tuple[FeatureNodeSpec, ...]:
        return tuple(self._nodes)

    def add_node(self, node: FeatureNodeSpec) -> FeatureRef:
        if self._sealed:
            raise ContractError("feature graph is sealed")
        if node.output in self._outputs or node.output.name in self._output_names:
            raise ContractError(f"duplicate feature output: {node.output}")
        if node.node_id in {item.node_id for item in self._nodes}:
            raise ContractError(f"duplicate feature node_id: {node.node_id}")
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
        row_space: str = "panel",
        tie_policy: str = "stable",
        reduction: str = "none",
        observation_time: str = "available_at_observation",
        pure: bool = True,
        scratch_bytes_per_row: int = 0,
        export: bool = True,
        output_stage: str = "feature",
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
            row_space=row_space,
            tie_policy=tie_policy,
            reduction=reduction,
            observation_time=observation_time,
            pure=pure,
            scratch_bytes_per_row=scratch_bytes_per_row,
            export=export,
            output_stage=output_stage,
        )
        return self.add_node(node)

    def topological_nodes(self) -> tuple[FeatureNodeSpec, ...]:
        return self._canonical_topological_nodes()

    def canonical_topological_nodes(self) -> tuple[FeatureNodeSpec, ...]:
        """Return every independent IR node in deterministic dependency order.

        Authoring adapters may override ``topological_nodes()`` with a grouped
        view for compatibility.  Compiler and loading-boundary consumers use
        this explicit projection so output boundaries never lose nodes from a
        multi-output batch kernel.
        """

        return self._canonical_topological_nodes()

    def _canonical_topological_nodes(self) -> tuple[FeatureNodeSpec, ...]:
        """Return the individual IR nodes in dependency order.

        Some native authoring adapters expose a grouped compatibility view from
        ``topological_nodes()``.  Compiler, hashing, and serialization code
        must continue to use the independent output nodes that make up the
        shared IR, so those paths call this non-virtual helper.
        """
        by_output = {node.output.name: node for node in self._nodes}
        dependencies = {
            node.node_id: {
                by_output[ref.name].node_id
                for ref in node.inputs
                if isinstance(ref, FeatureRef) and ref.name in by_output
            }
            for node in self._nodes
        }
        by_id = {node.node_id: node for node in self._nodes}
        try:
            return tuple(by_id[node_id] for node_id in topological_order(dependencies))
        except ValueError as exc:
            raise ContractError(str(exc)) from exc

    def freeze(self) -> "FeatureGraph":
        self._canonical_topological_nodes()
        self._sealed = True
        return self

    @property
    def parameter_dependencies(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    name
                    for node in self._nodes
                    for name in node.parameter_dependencies
                },
                key=str.casefold,
            )
        )

    def to_dict(self) -> dict[str, object]:
        nodes = self._canonical_topological_nodes()
        payload = {
            "nodes": [node_to_dict(node) for node in nodes],
            "parameter_dependencies": list(self.parameter_dependencies),
        }
        payload["graph_hash"] = stable_hash(payload)
        return payload

    @property
    def graph_hash(self) -> str:
        return str(self.to_dict()["graph_hash"])


def _json_value(value: Any) -> Any:
    if isinstance(value, ParamRef):
        return value.to_dict()
    if isinstance(value, Mapping):
        return {
            str(key): _json_value(child)
            for key, child in sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return [_json_value(child) for child in value]
    if isinstance(value, (set, frozenset)):
        return [_json_value(child) for child in sorted(value, key=repr)]
    return value


def node_to_dict(node: FeatureNodeSpec) -> dict[str, object]:
    return {
        "node_id": node.node_id,
        "operation_id": node.operation_id,
        "inputs": [
            {
                "type": type(ref).__name__,
                "name": ref.name,
                "node_id": getattr(ref, "node_id", ""),
            }
            for ref in node.inputs
        ],
        "output": {"name": node.output.name, "node_id": node.output.node_id},
        "params": _json_value(node.params),
        "parameter_dependencies": list(node.parameter_dependencies),
        "required_raw_fields": list(node.required_raw_fields),
        "scope": node.scope,
        "row_space": node.row_space,
        "output_dtype": node.output_dtype,
        "null_policy": node.null_policy,
        "tie_policy": node.tie_policy,
        "reduction": node.reduction,
        "observation_time": node.observation_time,
        "lookback": node.lookback,
        "warmup": node.warmup,
        "pure": node.pure,
        "deterministic": node.deterministic,
        "scratch_bytes_per_row": node.scratch_bytes_per_row,
        "export": node.export,
        "output_stage": node.output_stage,
        "kernel_schema_version": node.kernel_schema_version,
        "custom_kernel_source_hash": getattr(node.custom_kernel, "source_hash", ""),
    }


__all__ = [
    "FeatureGraph",
    "FeatureNodeSpec",
    "ParamRef",
    "Ref",
    "collect_parameter_dependencies",
    "node_to_dict",
    "resolve_parameter_refs",
]
