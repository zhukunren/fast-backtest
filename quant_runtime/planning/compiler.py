"""Feature graph validation, topological ordering and CSE."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from core.research_identity import stable_hash
from core.array_ops import topological_order

from ..exceptions import CausalityError, ContractError
from ..features.graph import (
    FeatureGraph,
    FeatureNodeSpec,
    collect_parameter_dependencies,
    resolve_parameter_refs,
    node_to_dict,
)
from ..features.kernels import ArrayBatchKernel, SUPPORTED_STANDARD_OPERATIONS
from ..stores import BaseRef, FeatureRef, LabelRef
from .execution_plan import CompiledFeaturePlan
from .fusion import build_fusion_blocks
from .memory_plan import MemoryPlan


def _is_batch_kernel(kernel: object | None) -> bool:
    return isinstance(kernel, ArrayBatchKernel) or callable(
        getattr(kernel, "execute_batch", None)
    )


@dataclass(frozen=True, slots=True)
class FeatureCompiler:
    """Compile only causal feature nodes; labels are a different phase."""

    schema_version: str = "feature-compiler-v1"

    def compile(
        self,
        graph: FeatureGraph,
        *,
        parameters: Mapping[str, Any] | None = None,
        parameter_values: Mapping[str, Any] | None = None,
    ) -> CompiledFeaturePlan:
        if not isinstance(graph, FeatureGraph):
            raise TypeError("FeatureCompiler.compile expects FeatureGraph")
        if parameters is not None and parameter_values is not None:
            raise TypeError("pass only one of parameters or parameter_values")
        resolved_values = parameters if parameters is not None else parameter_values
        nodes = tuple(graph.nodes)
        by_id = {node.node_id: node for node in nodes}
        dependencies: dict[str, set[str]] = {node.node_id: set() for node in nodes}
        for node in nodes:
            if node.custom_kernel is None and node.operation_id not in SUPPORTED_STANDARD_OPERATIONS:
                raise ContractError(f"unsupported standard feature operation: {node.operation_id}")
            for ref in node.inputs:
                if isinstance(ref, LabelRef):
                    raise CausalityError("FeatureCompiler rejects LabelRef inputs")
                if isinstance(ref, FeatureRef):
                    dependency = by_id.get(ref.node_id)
                    if dependency is None:
                        raise ContractError(f"feature node {node.node_id} references unknown node {ref.node_id}")
                    dependencies[node.node_id].add(dependency.node_id)
                elif not isinstance(ref, BaseRef):
                    raise ContractError(f"unsupported feature input ref: {type(ref).__name__}")
            if node.custom_kernel is not None:
                kernel_inputs = tuple(getattr(node.custom_kernel, "inputs", ()))
                if kernel_inputs and kernel_inputs != node.inputs:
                    raise ContractError(f"custom kernel inputs do not match node {node.node_id}")
        try:
            ordered = tuple(by_id[node_id] for node_id in topological_order(dependencies))
        except ValueError as exc:
            raise ContractError(str(exc)) from exc
        aliases: dict[FeatureRef, FeatureRef] = {}
        fingerprints: dict[tuple[object, ...], FeatureRef] = {}
        canonical_nodes: list[FeatureNodeSpec] = []
        parameter_dependencies: dict[str, tuple[str, ...]] = {}
        for node in ordered:
            resolved_inputs = tuple(aliases.get(ref, ref) for ref in node.inputs)
            if resolved_inputs != node.inputs:
                node = FeatureNodeSpec(
                    node_id=node.node_id,
                    operation_id=node.operation_id,
                    inputs=resolved_inputs,
                    output=node.output,
                    params=node.params,
                    required_raw_fields=node.required_raw_fields,
                    lookback=node.lookback,
                    warmup=node.warmup,
                    scope=node.scope,
                    observation_semantics=node.observation_semantics,
                    output_dtype=node.output_dtype,
                    null_policy=node.null_policy,
                    deterministic=node.deterministic,
                    kernel_schema_version=node.kernel_schema_version,
                    custom_kernel=node.custom_kernel,
                    row_space=node.row_space,
                    tie_policy=node.tie_policy,
                    reduction=node.reduction,
                    observation_time=node.observation_time,
                    pure=node.pure,
                    scratch_bytes_per_row=node.scratch_bytes_per_row,
                    export=node.export,
                    output_stage=node.output_stage,
                )
            dependencies_for_node = collect_parameter_dependencies(node.params)
            if resolved_values is not None and dependencies_for_node:
                node = node.with_params(
                    resolve_parameter_refs(
                        node.params,
                        resolved_values,
                        path=f"{node.node_id}.params",
                    )
                )
            parameter_dependencies[node.node_id] = dependencies_for_node
            fingerprint = node.fingerprint()
            # A multi-output batch kernel uses one invocation to produce
            # several named arrays.  Its individual output nodes must stay
            # addressable so execution can register every output while the
            # plan executor still shares the batch result by kernel identity.
            if _is_batch_kernel(node.custom_kernel):
                fingerprint = (*fingerprint, node.output.name)
            canonical = fingerprints.get(fingerprint)
            if canonical is not None:
                aliases[node.output] = canonical
                continue
            fingerprints[fingerprint] = node.output
            canonical_nodes.append(node)
        serializable = [node_to_dict(node) for node in canonical_nodes]
        memory_plan = MemoryPlan.from_nodes(
            tuple(canonical_nodes),
            aliases=aliases,
            retained_outputs=(
                node.output.name
                for node in canonical_nodes
                if node.export
            ),
        )
        fusion_blocks = build_fusion_blocks(
            tuple(canonical_nodes),
            use_counts=memory_plan.use_counts,
            aliases=aliases,
        )
        return CompiledFeaturePlan(
            nodes=tuple(canonical_nodes),
            aliases=aliases,
            memory_plan=memory_plan,
            graph_hash=stable_hash({"schema_version": self.schema_version, "nodes": serializable}),
            parameter_dependencies=parameter_dependencies,
            fusion_blocks=tuple(fusion_blocks),
        )

    def explain(
        self,
        graph: FeatureGraph,
        *,
        parameters: Mapping[str, Any] | None = None,
        parameter_values: Mapping[str, Any] | None = None,
    ) -> dict[str, object]:
        """Compile and return the stable plan explanation in one call."""

        return self.compile(
            graph,
            parameters=parameters,
            parameter_values=parameter_values,
        ).explain()


__all__ = ["FeatureCompiler"]
