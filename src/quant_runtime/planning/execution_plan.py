"""Immutable executable feature plan."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

import numpy as np

from core.numerics.array_ops import reuse_rolling_windows

from ..exceptions import ContractError, ExecutionError
from ..features.graph import FeatureNodeSpec, node_to_dict, resolve_parameter_refs
from ..stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore
from .fusion import FusionBlock, build_fusion_blocks, execute_fused_block
from .memory_plan import MemoryPlan
from .node_execution import FeatureNodeExecutor, _is_batch_kernel
from .parallel_execution import parallel_eligible


@dataclass(frozen=True, slots=True)
class CompiledFeaturePlan:
    nodes: tuple[FeatureNodeSpec, ...]
    aliases: Mapping[FeatureRef, FeatureRef]
    memory_plan: MemoryPlan
    graph_hash: str
    parameter_dependencies: Mapping[str, tuple[str, ...]] = MappingProxyType({})
    fusion_blocks: tuple[FusionBlock, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "nodes", tuple(self.nodes))
        object.__setattr__(self, "aliases", MappingProxyType(dict(self.aliases)))
        dependencies = {
            str(node_id): tuple(sorted(set(names), key=str.casefold))
            for node_id, names in self.parameter_dependencies.items()
        }
        object.__setattr__(self, "parameter_dependencies", MappingProxyType(dependencies))
        object.__setattr__(self, "fusion_blocks", tuple(self.fusion_blocks))

    @property
    def partition_parallel_safe(self) -> bool:
        return any(parallel_eligible(node) for node in self.nodes)

    @reuse_rolling_windows()
    def execute(
        self,
        base_store: BaseColumnStore,
        *,
        parameters: Mapping[str, Any] | None = None,
        node_cache: Any | None = None,
        node_cache_identity: Mapping[str, Any] | None = None,
        requested_outputs: Iterable[str | FeatureRef] | None = None,
        diagnostics: dict[str, object] | None = None,
        enable_fusion: bool = True,
        parallel_executor=None,
        parallel_workers: int = 1,
    ) -> FeatureStore:
        if not base_store.sealed:
            raise ContractError("BaseColumnStore must be sealed before feature execution")
        values: dict[object, np.ndarray] = {}
        output_store = FeatureStore(base_store.row_space)
        node_executor = FeatureNodeExecutor(
            base_store.row_space, node_cache, node_cache_identity, parallel_executor, parallel_workers
        )
        node_key_by_ref: dict[FeatureRef, str] = {}
        resolved_parameters = parameters if parameters is not None else {}
        nodes_by_name = {node.output.name: node.output for node in self.nodes}
        release_by_position: dict[int, tuple[str, ...]] = {}
        for name, position in self.memory_plan.release_after_node.items():
            release_by_position.setdefault(int(position), ())
            release_by_position[int(position)] = tuple((*release_by_position[int(position)], str(name)))
        retained_names = set(self.memory_plan.retained_outputs)
        if requested_outputs is not None:
            requested_names = {
                item.name if isinstance(item, FeatureRef) else str(item).strip() for item in requested_outputs
            }
            known_names = {node.output.name for node in self.nodes} | {alias.name for alias in self.aliases}
            unknown = sorted(name for name in requested_names if name and name not in known_names)
            if unknown:
                raise ContractError(f"requested feature outputs are unknown: {unknown}")
            alias_targets = {alias.name: canonical.name for alias, canonical in self.aliases.items()}
            for name in requested_names:
                if not name:
                    continue
                retained_names.add(alias_targets.get(name, name))
            if requested_names:
                release_by_position = {
                    position: tuple(name for name in names if name not in retained_names)
                    for position, names in release_by_position.items()
                }
        planned_blocks = self.fusion_blocks if requested_outputs is None else ()
        planned_blocks = planned_blocks or build_fusion_blocks(
            self.nodes, use_counts=self.memory_plan.use_counts, aliases=self.aliases, retained_outputs=retained_names
        )
        fusion_enabled = bool(
            enable_fusion
            and (node_cache is None or node_cache_identity is None)
            and any(block.fused for block in planned_blocks)
        )
        execution_blocks = planned_blocks if fusion_enabled else tuple(FusionBlock((node,)) for node in self.nodes)
        positions_by_node_id = {node.node_id: position for position, node in enumerate(self.nodes)}
        batch_last_position: dict[int, int] = {}
        batch_output_last_position: dict[tuple[int, str], int] = {}
        for position, node in enumerate(self.nodes):
            if _is_batch_kernel(node.custom_kernel):
                batch_last_position[id(node.custom_kernel)] = position
                batch_output_last_position[id(node.custom_kernel), node.output.name] = position

        live_buffer_counts: list[int] = []
        live_buffer_bytes: list[int] = []
        released_outputs: list[str] = []

        def record_live_buffers() -> None:
            live_buffer_counts.append(output_store.live_buffer_count)
            live_buffer_bytes.append(output_store.memory_bytes)

        for block in execution_blocks:
            borrow_cached_output = False
            start_position = positions_by_node_id[block.nodes[0].node_id]
            end_position = positions_by_node_id[block.nodes[-1].node_id]
            if block.fused:
                node_executor.record_uncached(len(block.nodes))
                resolved_nodes = tuple(
                    node.with_params(
                        resolve_parameter_refs(node.params, resolved_parameters, path=f"{node.node_id}.params")
                    )
                    if node.parameter_dependencies
                    else node
                    for node in block.nodes
                )
                external_inputs: dict[object, np.ndarray] = {}
                internal_outputs = set()
                for fused_node in resolved_nodes:
                    for ref in fused_node.inputs:
                        if ref in internal_outputs or ref in external_inputs:
                            continue
                        if isinstance(ref, BaseRef):
                            external_inputs[ref] = base_store.get(ref)
                        else:
                            resolved = self.aliases.get(ref, ref)
                            try:
                                external_inputs[ref] = values[resolved]
                            except KeyError as exc:
                                raise ExecutionError(f"feature dependency was not executed: {ref}") from exc
                    internal_outputs.add(fused_node.output)
                try:
                    result = execute_fused_block(
                        FusionBlock(resolved_nodes), external_inputs=external_inputs, row_space=base_store.row_space
                    )
                except Exception as exc:
                    if isinstance(exc, (ContractError, ExecutionError)):
                        raise
                    raise ExecutionError(f"fused feature block {block.node_ids} failed: {exc}") from exc
                node = resolved_nodes[-1]
            else:
                node = block.nodes[0]
                if node.parameter_dependencies:
                    node_params = resolve_parameter_refs(
                        node.params, resolved_parameters, path=f"{node.node_id}.params"
                    )
                    node = node.with_params(node_params)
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
                feature_inputs = tuple(self.aliases.get(ref, ref) for ref in node.inputs if isinstance(ref, FeatureRef))
                upstream_keys_complete = all(ref in node_key_by_ref for ref in feature_inputs)
                upstream_key_digests = (
                    tuple(node_key_by_ref[ref] for ref in feature_inputs) if upstream_keys_complete else ()
                )

                try:
                    result, key_digest, borrow_cached_output = node_executor.evaluate(
                        node, input_values, upstream_key_digests, upstream_keys_complete
                    )
                    if key_digest is not None:
                        node_key_by_ref[node.output] = key_digest
                except Exception as exc:
                    if isinstance(exc, (ContractError, ExecutionError)):
                        raise
                    raise ExecutionError(f"feature node {node.node_id} failed: {exc}") from exc

            output = np.asarray(result, dtype=node.output_dtype)
            if output.ndim != 1 or len(output) != base_store.row_space.n_rows:
                raise ExecutionError(f"feature node {node.node_id} returned an unaligned array")
            if borrow_cached_output and output is result:
                output_store._register_runtime_output(node.output, output)
            else:
                output_store.register(node.output, output)
            values[node.output] = output_store.get(node.output)
            for position in range(start_position, end_position + 1):
                for name in release_by_position.get(position, ()):
                    ref = nodes_by_name.get(name)
                    if ref is None:
                        continue
                    values.pop(ref, None)
                    node_key_by_ref.pop(ref, None)
                    released = output_store.release(ref)
                    if released is not None:
                        released_outputs.append(name)
            for position in range(start_position, end_position + 1):
                node_at_position = self.nodes[position]
                if _is_batch_kernel(node_at_position.custom_kernel):
                    kernel_key = id(node_at_position.custom_kernel)
                    if batch_output_last_position.get((kernel_key, node_at_position.output.name)) == position:
                        node_executor.release_batch_output(node_at_position)
                    if batch_last_position.get(kernel_key) == position:
                        node_executor.batch_results.pop(kernel_key, None)
            record_live_buffers()
        for alias, canonical in self.aliases.items():
            if output_store.has(alias):
                continue
            if not output_store.has(canonical):
                raise ExecutionError(f"feature alias target was not executed: {canonical}")
            output_store.register_alias(alias, canonical)
        execution_diagnostics = {
            **node_executor.parallel.diagnostics,
            "node_count": len(self.nodes),
            "fusion_enabled": fusion_enabled,
            "fusion_blocks": tuple(block.node_ids for block in execution_blocks if block.fused),
            "released_outputs": tuple(released_outputs),
            "live_buffer_counts": tuple(live_buffer_counts),
            "live_buffer_bytes": tuple(live_buffer_bytes),
            "peak_live_buffer_count": max(live_buffer_counts, default=0),
            "peak_live_buffer_bytes": max(live_buffer_bytes, default=0),
            "final_live_buffer_count": output_store.live_buffer_count,
            "final_live_buffer_bytes": output_store.memory_bytes,
            "retained_outputs": tuple(sorted(retained_names, key=str.casefold)),
        }
        if diagnostics is not None:
            diagnostics.clear()
            diagnostics.update(execution_diagnostics)
        output_store.set_execution_diagnostics(execution_diagnostics)
        return output_store.seal()  # type: ignore[return-value]

    def to_dict(self) -> dict[str, object]:
        node_payloads = []
        for node in self.nodes:
            payload = node_to_dict(node)
            payload["parameter_dependencies"] = list(self.parameter_dependencies.get(node.node_id, ()))
            node_payloads.append(payload)
        return {
            "graph_hash": self.graph_hash,
            "parameter_dependencies": {node_id: list(names) for node_id, names in self.parameter_dependencies.items()},
            "nodes": node_payloads,
            "memory_plan": {
                # MemoryPlan keeps immutable mappings during execution.  The
                # public plan/artifact contract must expose ordinary JSON
                # mappings so runtime metadata can be serialized directly.
                "use_counts": dict(self.memory_plan.use_counts),
                "release_after_node": dict(self.memory_plan.release_after_node),
                "retained_outputs": list(self.memory_plan.retained_outputs),
                "live_buffer_counts": list(self.memory_plan.live_buffer_counts),
            },
            "fusion_blocks": [list(block.node_ids) for block in self.fusion_blocks if block.fused],
        }

    def explain(self) -> dict[str, object]:
        """Return the stable, reviewable representation used by explain tools."""

        return self.to_dict()


__all__ = ["CompiledFeaturePlan"]
