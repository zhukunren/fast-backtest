"""Feature graph validation, topological ordering and CSE."""
from __future__ import annotations

from dataclasses import dataclass
from core.research_identity import stable_hash

from ..exceptions import CausalityError, ContractError
from ..features.graph import FeatureGraph, FeatureNodeSpec
from ..features.kernels import SUPPORTED_STANDARD_OPERATIONS
from ..stores import BaseRef, FeatureRef, LabelRef
from .execution_plan import CompiledFeaturePlan
from .memory_plan import MemoryPlan


@dataclass(frozen=True, slots=True)
class FeatureCompiler:
    """Compile only causal feature nodes; labels are a different phase."""

    schema_version: str = "feature-compiler-v1"

    def compile(self, graph: FeatureGraph) -> CompiledFeaturePlan:
        if not isinstance(graph, FeatureGraph):
            raise TypeError("FeatureCompiler.compile expects FeatureGraph")
        nodes = tuple(graph.nodes)
        by_id = {node.node_id: node for node in nodes}
        dependencies: dict[str, set[str]] = {node.node_id: set() for node in nodes}
        dependents: dict[str, set[str]] = {node.node_id: set() for node in nodes}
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
                    dependents[dependency.node_id].add(node.node_id)
                elif not isinstance(ref, BaseRef):
                    raise ContractError(f"unsupported feature input ref: {type(ref).__name__}")
            if node.custom_kernel is not None:
                kernel_inputs = tuple(getattr(node.custom_kernel, "inputs", ()))
                if kernel_inputs and kernel_inputs != node.inputs:
                    raise ContractError(f"custom kernel inputs do not match node {node.node_id}")
        ready = sorted((node_id for node_id, deps in dependencies.items() if not deps), key=str.casefold)
        ordered: list[FeatureNodeSpec] = []
        while ready:
            node_id = ready.pop(0)
            ordered.append(by_id[node_id])
            for dependent in sorted(dependents[node_id], key=str.casefold):
                dependencies[dependent].discard(node_id)
                if not dependencies[dependent]:
                    ready.append(dependent)
                    ready.sort(key=str.casefold)
        if len(ordered) != len(nodes):
            raise ContractError("feature graph contains a dependency cycle")
        aliases: dict[FeatureRef, FeatureRef] = {}
        fingerprints: dict[tuple[object, ...], FeatureRef] = {}
        canonical_nodes: list[FeatureNodeSpec] = []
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
                )
            fingerprint = node.fingerprint()
            canonical = fingerprints.get(fingerprint)
            if canonical is not None:
                aliases[node.output] = canonical
                continue
            fingerprints[fingerprint] = node.output
            canonical_nodes.append(node)
        serializable = [
            {
                "node_id": node.node_id,
                "operation_id": node.operation_id,
                "inputs": [
                    (type(ref).__name__, ref.name, getattr(ref, "node_id", ""))
                    for ref in node.inputs
                ],
                "output": (node.output.name, node.output.node_id),
                "params": node.params,
                "scope": node.scope,
                "lookback": node.lookback,
                "warmup": node.warmup,
                "kernel_source_hash": getattr(node.custom_kernel, "source_hash", ""),
            }
            for node in canonical_nodes
        ]
        return CompiledFeaturePlan(
            nodes=tuple(canonical_nodes),
            aliases=aliases,
            memory_plan=MemoryPlan.from_nodes(tuple(canonical_nodes)),
            graph_hash=stable_hash({"schema_version": self.schema_version, "nodes": serializable}),
        )


__all__ = ["FeatureCompiler"]
