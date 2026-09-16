"""Immutable executable feature plan."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Iterable
from typing import Any, Mapping

import numpy as np

from ..exceptions import ContractError, ExecutionError
from ..features.custom_kernel import CustomKernel
from ..features.graph import (
    FeatureNodeSpec,
    node_to_dict,
    resolve_parameter_refs,
)
from ..features.kernels import ArrayBatchKernel
from ..features.kernels import execute_standard_kernel
from ..stores import BaseColumnStore, BaseRef, FeatureRef, FeatureStore
from .fusion import FusionBlock, build_fusion_blocks, execute_fused_block
from .memory_plan import MemoryPlan


def _is_batch_kernel(kernel: object | None) -> bool:
    return isinstance(kernel, ArrayBatchKernel) or callable(
        getattr(kernel, "execute_batch", None)
    )


def _node_cache_skip_reason(
    node: FeatureNodeSpec,
    *,
    identity: Mapping[str, Any] | None,
    upstream_keys_complete: bool,
) -> str | None:
    """Return a stable reason when a node cannot safely enter the cache."""

    if not node.pure:
        return "impure_node"
    if not node.deterministic:
        return "nondeterministic_node"
    if identity is None:
        return "identity_unavailable"
    snapshot_identity = identity.get("snapshot_identity")
    if not isinstance(snapshot_identity, Mapping) or not snapshot_identity:
        return "snapshot_identity_unavailable"
    row_space_identity = str(identity.get("row_space_identity") or "").strip()
    if not row_space_identity:
        return "row_space_identity_unavailable"
    base_window = identity.get("window")
    if not isinstance(base_window, Mapping) or not base_window:
        return "window_identity_unavailable"
    custom_kernel = node.custom_kernel
    if custom_kernel is not None and not str(
        getattr(custom_kernel, "source_hash", "") or ""
    ).strip():
        return "opaque_kernel"
    if not upstream_keys_complete:
        return "upstream_key_unavailable"
    return None


def _record_node_cache_miss(node_cache: Any, reason: str) -> None:
    recorder = getattr(node_cache, "record_node_miss", None)
    if callable(recorder):
        recorder(reason)


def _node_cache_key(
    node: FeatureNodeSpec,
    *,
    parameters: Mapping[str, Any],
    upstream_key_digests: tuple[str, ...],
    upstream_keys_complete: bool,
    identity: Mapping[str, Any] | None,
):
    """Build a complete pure-node identity, or disable caching conservatively."""

    if identity is None or not node.pure or not node.deterministic or not upstream_keys_complete:
        return None
    snapshot_identity = identity.get("snapshot_identity")
    row_space_identity = str(identity.get("row_space_identity") or "").strip()
    base_window = identity.get("window")
    if not isinstance(snapshot_identity, Mapping) or not row_space_identity:
        return None
    if not isinstance(base_window, Mapping) or not base_window:
        return None
    custom_kernel = node.custom_kernel
    if custom_kernel is not None:
        source_closure = str(getattr(custom_kernel, "source_hash", "") or "").strip()
        if not source_closure:
            # Unknown extension provenance is opaque and must not be cached.
            return None
    else:
        source_closure = f"standard:{node.operation_id}:{node.kernel_schema_version}"
    from core.caching.plan_cache import NodeCacheKey, parameter_digest

    window = dict(base_window)
    window.update(
        {
            "node_id": node.node_id,
            "lookback": node.lookback,
            "warmup": node.warmup,
        }
    )
    return NodeCacheKey(
        snapshot_identity=snapshot_identity,
        row_space_identity=row_space_identity,
        window=window,
        operation_id=node.operation_id,
        operation_version=node.kernel_schema_version,
        parameter_digest=parameter_digest(parameters),
        source_closure_sha256=source_closure,
        upstream_key_digests=upstream_key_digests,
        numeric_semantics={
            "inputs": tuple(
                {
                    "type": type(ref).__name__,
                    "name": ref.name,
                    "node_id": ref.node_id if isinstance(ref, FeatureRef) else "",
                    "dtype": ref.dtype,
                }
                for ref in node.inputs
            ),
            "dtype": node.output_dtype,
            "null_policy": node.null_policy,
            "tie_policy": node.tie_policy,
            "reduction": node.reduction,
            "observation_time": node.observation_time,
            "row_space": node.row_space,
        },
        output_schema={
            "node_id": node.node_id,
            "name": node.output.name,
            "dtype": node.output_dtype,
            "stage": node.output_stage,
        },
    )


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
        object.__setattr__(
            self,
            "parameter_dependencies",
            MappingProxyType(dependencies),
        )
        object.__setattr__(self, "fusion_blocks", tuple(self.fusion_blocks))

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
    ) -> FeatureStore:
        if not base_store.sealed:
            raise ContractError("BaseColumnStore must be sealed before feature execution")
        values: dict[object, np.ndarray] = {}
        output_store = FeatureStore(base_store.row_space)
        batch_results: dict[int, Mapping[str, object]] = {}
        node_key_by_ref: dict[FeatureRef, str] = {}
        resolved_parameters = parameters if parameters is not None else {}
        nodes_by_name = {node.output.name: node.output for node in self.nodes}
        release_by_position: dict[int, tuple[str, ...]] = {}
        for name, position in self.memory_plan.release_after_node.items():
            release_by_position.setdefault(int(position), ())
            release_by_position[int(position)] = tuple(
                (*release_by_position[int(position)], str(name))
            )
        retained_names = set(self.memory_plan.retained_outputs)
        if requested_outputs is not None:
            requested_names = {
                item.name if isinstance(item, FeatureRef) else str(item).strip()
                for item in requested_outputs
            }
            known_names = {
                node.output.name for node in self.nodes
            } | {alias.name for alias in self.aliases}
            unknown = sorted(
                name for name in requested_names if name and name not in known_names
            )
            if unknown:
                raise ContractError(
                    f"requested feature outputs are unknown: {unknown}"
                )
            alias_targets = {
                alias.name: canonical.name
                for alias, canonical in self.aliases.items()
            }
            for name in requested_names:
                if not name:
                    continue
                retained_names.add(alias_targets.get(name, name))
            if requested_names:
                release_by_position = {
                    position: tuple(
                        name for name in names if name not in retained_names
                    )
                    for position, names in release_by_position.items()
                }
        planned_blocks = self.fusion_blocks or build_fusion_blocks(
            self.nodes,
            use_counts=self.memory_plan.use_counts,
            aliases=self.aliases,
        )
        fusion_enabled = bool(
            enable_fusion
            and node_cache is None
            and requested_outputs is None
            and any(block.fused for block in planned_blocks)
        )
        execution_blocks = (
            planned_blocks
            if fusion_enabled
            else tuple(FusionBlock((node,)) for node in self.nodes)
        )
        positions_by_node_id = {
            node.node_id: position for position, node in enumerate(self.nodes)
        }
        batch_last_position: dict[int, int] = {}
        for position, node in enumerate(self.nodes):
            if _is_batch_kernel(node.custom_kernel):
                batch_last_position[id(node.custom_kernel)] = position

        live_buffer_counts: list[int] = []
        live_buffer_bytes: list[int] = []
        released_outputs: list[str] = []

        def record_live_buffers() -> None:
            live_buffer_counts.append(output_store.live_buffer_count)
            live_buffer_bytes.append(output_store.memory_bytes)

        for block in execution_blocks:
            start_position = positions_by_node_id[block.nodes[0].node_id]
            end_position = positions_by_node_id[block.nodes[-1].node_id]
            if block.fused:
                resolved_nodes = tuple(
                    node.with_params(
                        resolve_parameter_refs(
                            node.params,
                            resolved_parameters,
                            path=f"{node.node_id}.params",
                        )
                    )
                    if node.parameter_dependencies
                    else node
                    for node in block.nodes
                )
                external_inputs: dict[object, np.ndarray] = {}
                first_node = resolved_nodes[0]
                for ref in first_node.inputs:
                    if isinstance(ref, BaseRef):
                        external_inputs[ref] = base_store.get(ref)
                    else:
                        resolved = self.aliases.get(ref, ref)
                        try:
                            external_inputs[ref] = values[resolved]
                        except KeyError as exc:
                            raise ExecutionError(
                                f"feature dependency was not executed: {ref}"
                            ) from exc
                try:
                    result = execute_fused_block(
                        FusionBlock(resolved_nodes),
                        external_inputs=external_inputs,
                        row_space=base_store.row_space,
                    )
                except Exception as exc:
                    if isinstance(exc, (ContractError, ExecutionError)):
                        raise
                    raise ExecutionError(
                        f"fused feature block {block.node_ids} failed: {exc}"
                    ) from exc
                node = resolved_nodes[-1]
            else:
                node = block.nodes[0]
                if node.parameter_dependencies:
                    node_params = resolve_parameter_refs(
                        node.params,
                        resolved_parameters,
                        path=f"{node.node_id}.params",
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
                            raise ExecutionError(
                                f"feature dependency was not executed: {ref}"
                            ) from exc
                    input_values[
                        ref.name if ref.name not in input_values else f"input_{index}"
                    ] = array
                feature_inputs = tuple(
                    self.aliases.get(ref, ref)
                    for ref in node.inputs
                    if isinstance(ref, FeatureRef)
                )
                upstream_keys_complete = all(
                    ref in node_key_by_ref for ref in feature_inputs
                )
                upstream_key_digests = (
                    tuple(node_key_by_ref[ref] for ref in feature_inputs)
                    if upstream_keys_complete
                    else ()
                )

                def _compute_node() -> object:
                    if isinstance(node.custom_kernel, CustomKernel):
                        return node.custom_kernel.execute(
                            input_values,
                            base_store.row_space,
                        )
                    if _is_batch_kernel(node.custom_kernel):
                        cache_key = id(node.custom_kernel)
                        batch = batch_results.get(cache_key)
                        if batch is None:
                            batch = node.custom_kernel.execute_batch(
                                input_values,
                                base_store.row_space,
                            )
                            batch_results[cache_key] = batch
                        try:
                            return batch[node.output.name]
                        except KeyError as exc:
                            raise ExecutionError(
                                f"batch kernel {getattr(node.custom_kernel, 'kernel_id', node.node_id)} omitted "
                                f"output {node.output.name!r}"
                            ) from exc
                    return execute_standard_kernel(
                        node.operation_id,
                        input_values,
                        params=node.params,
                        row_space=base_store.row_space,
                    )

                try:
                    cache_key = _node_cache_key(
                        node,
                        parameters=node.params,
                        upstream_key_digests=upstream_key_digests,
                        upstream_keys_complete=upstream_keys_complete,
                        identity=node_cache_identity,
                    )
                    cache_method = (
                        getattr(node_cache, "get_or_compute_node", None)
                        if node_cache is not None
                        else None
                    )
                    if cache_key is not None and callable(cache_method):
                        result = node_cache.get_or_compute_node(
                            cache_key,
                            _compute_node,
                        )
                        node_key_by_ref[node.output] = cache_key.digest
                    else:
                        if node_cache is not None:
                            reason = _node_cache_skip_reason(
                                node,
                                identity=node_cache_identity,
                                upstream_keys_complete=upstream_keys_complete,
                            )
                            if reason is None and cache_key is not None:
                                reason = "cache_contract_unavailable"
                            _record_node_cache_miss(
                                node_cache,
                                reason or "cache_key_unavailable",
                            )
                            record_computation = getattr(
                                node_cache,
                                "record_node_computation",
                                None,
                            )
                            if callable(record_computation):
                                record_computation()
                        result = _compute_node()
                except Exception as exc:
                    if isinstance(exc, (ContractError, ExecutionError)):
                        raise
                    raise ExecutionError(
                        f"feature node {node.node_id} failed: {exc}"
                    ) from exc

            output = np.asarray(result, dtype=node.output_dtype)
            if output.ndim != 1 or len(output) != base_store.row_space.n_rows:
                raise ExecutionError(
                    f"feature node {node.node_id} returned an unaligned array"
                )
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
                    if batch_last_position.get(kernel_key) == position:
                        batch_results.pop(kernel_key, None)
            record_live_buffers()
        for alias, canonical in self.aliases.items():
            if output_store.has(alias):
                continue
            if not output_store.has(canonical):
                raise ExecutionError(f"feature alias target was not executed: {canonical}")
            output_store.register_alias(alias, canonical)
        execution_diagnostics = {
            "node_count": len(self.nodes),
            "fusion_enabled": fusion_enabled,
            "fusion_blocks": tuple(
                block.node_ids for block in execution_blocks if block.fused
            ),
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
            payload["parameter_dependencies"] = list(
                self.parameter_dependencies.get(node.node_id, ())
            )
            node_payloads.append(payload)
        return {
            "graph_hash": self.graph_hash,
            "parameter_dependencies": {
                node_id: list(names)
                for node_id, names in self.parameter_dependencies.items()
            },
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
            "fusion_blocks": [
                list(block.node_ids) for block in self.fusion_blocks if block.fused
            ],
        }

    def explain(self) -> dict[str, object]:
        """Return the stable, reviewable representation used by explain tools."""

        return self.to_dict()


__all__ = ["CompiledFeaturePlan"]
