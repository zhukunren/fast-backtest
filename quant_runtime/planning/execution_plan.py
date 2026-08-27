"""Immutable executable feature plan."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

import numpy as np

from ..exceptions import ContractError, ExecutionError
from ..features.custom_kernel import CustomKernel
from ..features.graph import FeatureNodeSpec
from ..features.kernels import execute_standard_kernel
from ..stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore
from .memory_plan import MemoryPlan


@dataclass(frozen=True, slots=True)
class CompiledFeaturePlan:
    nodes: tuple[FeatureNodeSpec, ...]
    aliases: Mapping[FeatureRef, FeatureRef]
    memory_plan: MemoryPlan
    graph_hash: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "nodes", tuple(self.nodes))
        object.__setattr__(self, "aliases", MappingProxyType(dict(self.aliases)))

    def execute(self, base_store: BaseColumnStore) -> FeatureStore:
        if not base_store.sealed:
            raise ContractError("BaseColumnStore must be sealed before feature execution")
        values: dict[object, np.ndarray] = {}
        output_store = FeatureStore(base_store.row_space)
        for node in self.nodes:
            input_values: dict[str, np.ndarray] = {}
            for index, ref in enumerate(node.inputs):
                if isinstance(ref, BaseRef):
                    array = base_store.get(ref)
                else:
                    resolved = self.aliases.get(ref, ref)
                    try:
                        array = values[resolved]
                    except KeyError as exc:
                        raise ExecutionError(f"feature dependency was not executed: {ref}") from exc
                input_values[ref.name if ref.name not in input_values else f"input_{index}"] = array
            try:
                if isinstance(node.custom_kernel, CustomKernel):
                    result = node.custom_kernel.execute(input_values, base_store.row_space)
                else:
                    result = execute_standard_kernel(
                        node.operation_id,
                        input_values,
                        params=node.params,
                        row_space=base_store.row_space,
                    )
            except Exception as exc:
                if isinstance(exc, (ContractError, ExecutionError)):
                    raise
                raise ExecutionError(f"feature node {node.node_id} failed: {exc}") from exc
            output = np.asarray(result, dtype=node.output_dtype)
            if output.ndim != 1 or len(output) != base_store.row_space.n_rows:
                raise ExecutionError(f"feature node {node.node_id} returned an unaligned array")
            output_store.register(node.output, output)
            values[node.output] = output_store.get(node.output)
        for alias, canonical in self.aliases.items():
            if alias in values:
                continue
            if canonical not in values:
                raise ExecutionError(f"feature alias target was not executed: {canonical}")
            output_store.register(alias, values[canonical])
            values[alias] = output_store.get(alias)
        return output_store.seal()  # type: ignore[return-value]

    def to_dict(self) -> dict[str, object]:
        return {
            "graph_hash": self.graph_hash,
            "nodes": [
                {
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
                    "output": node.output.name,
                    "lookback": node.lookback,
                    "warmup": node.warmup,
                    "scope": node.scope,
                    "params": node.params,
                }
                for node in self.nodes
            ],
            "memory_plan": {
                "use_counts": self.memory_plan.use_counts,
                "release_after_node": self.memory_plan.release_after_node,
            },
        }


__all__ = ["CompiledFeaturePlan"]
