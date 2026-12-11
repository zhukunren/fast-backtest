"""Node cache identity and kernel execution for shared feature plans."""

from __future__ import annotations

from typing import Any, Mapping

from ..exceptions import ExecutionError
from ..features.custom_kernel import CustomKernel
from ..features.graph import FeatureNodeSpec
from ..features.kernels import ArrayBatchKernel
from ..stores import FeatureRef
from .parallel_execution import ParallelFeatureExecutor


def _is_batch_kernel(kernel: object | None) -> bool:
    return isinstance(kernel, ArrayBatchKernel) or callable(getattr(kernel, "execute_batch", None))


def _node_cache_skip_reason(
    node: FeatureNodeSpec, *, identity: Mapping[str, Any] | None, upstream_keys_complete: bool
) -> str | None:
    """Return a stable reason when a node cannot safely enter the cache."""

    if not node.pure:
        return "impure_node"
    if not node.deterministic:
        return "nondeterministic_node"
    if identity is None:
        return "identity_unavailable"
    strategy = identity.get("strategy_identity")
    if not isinstance(strategy, Mapping) or not all(
        str(strategy.get(name) or "").strip() for name in ("owner", "source_sha256", "contract_hash", "plan_hash")
    ):
        return "strategy_identity_unavailable"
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
    if custom_kernel is not None and not str(getattr(custom_kernel, "source_hash", "") or "").strip():
        return "opaque_kernel"
    if not upstream_keys_complete:
        return "upstream_key_unavailable"
    return None


def _record_node_cache_miss(node_cache: Any, reason: str) -> None:
    recorder = getattr(node_cache, "record_node_miss", None)
    if callable(recorder):
        recorder(reason)
    record_computation = getattr(node_cache, "record_node_computation", None)
    if callable(record_computation):
        record_computation()


def _node_cache_key(
    node: FeatureNodeSpec,
    *,
    parameters: Mapping[str, Any],
    upstream_key_digests: tuple[str, ...],
    upstream_keys_complete: bool,
    identity: Mapping[str, Any] | None,
    input_content_sha256: str | None = None,
):
    """Build a complete pure-node identity, or disable caching conservatively."""

    if _node_cache_skip_reason(node, identity=identity, upstream_keys_complete=upstream_keys_complete) is not None:
        return None
    assert identity is not None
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
    window.update({"node_id": node.node_id, "lookback": node.lookback, "warmup": node.warmup})
    return NodeCacheKey(
        strategy_identity=identity["strategy_identity"],
        snapshot_identity=snapshot_identity,
        row_space_identity=row_space_identity,
        window=window,
        operation_id=node.operation_id,
        operation_version=node.kernel_schema_version,
        parameter_digest=parameter_digest(parameters),
        source_closure_sha256=source_closure,
        upstream_key_digests=upstream_key_digests,
        numeric_semantics={
            **({"input_content_sha256": input_content_sha256} if input_content_sha256 else {}),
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
            "scope": node.scope,
            "observation_semantics": node.observation_semantics,
        },
        output_schema={
            "node_id": node.node_id,
            "name": node.output.name,
            "dtype": node.output_dtype,
            "stage": node.output_stage,
        },
    )


class FeatureNodeExecutor:
    """Own one execution's cache metadata and multi-output kernel lifetimes."""

    def __init__(self, row_space, node_cache, identity, parallel_executor, workers):
        self.row_space = row_space
        self.node_cache = node_cache
        self.identity = identity
        self.parallel = ParallelFeatureExecutor(parallel_executor, workers)
        self.batch_results = {}

    def _compute(self, node, inputs):
        if isinstance(node.custom_kernel, CustomKernel):
            return node.custom_kernel.execute(inputs, self.row_space), False
        if _is_batch_kernel(node.custom_kernel):
            key = id(node.custom_kernel)
            batch = self.batch_results.get(key)
            if batch is None:
                outputs, owned = self.parallel.execute(node, inputs, self.row_space)
                # Keep a private mapping so consumed outputs can be released
                # without changing a kernel/author-owned result mapping.
                batch = (dict(outputs), owned)
                self.batch_results[key] = batch
            values, owned = batch
            if node.output.name not in values:
                raise ExecutionError(f"batch kernel omitted output {node.output.name!r}")
            return values[node.output.name], owned
        return self.parallel.execute(node, inputs, self.row_space)

    def release_batch_output(self, node):
        batch = self.batch_results.get(id(node.custom_kernel))
        if batch is not None:
            batch[0].pop(node.output.name, None)

    def evaluate(self, node, inputs, upstream_digests, complete):
        from core.caching.array_identity import InputFingerprintUnavailable

        fingerprint = getattr(self.node_cache, "fingerprint_inputs", None)
        eligible = _node_cache_skip_reason(node, identity=self.identity, upstream_keys_complete=complete) is None
        unavailable = False
        try:
            input_content = fingerprint(inputs, self.row_space) if callable(fingerprint) and eligible else None
        except InputFingerprintUnavailable:
            input_content, unavailable = None, True
        key = _node_cache_key(
            node,
            parameters=node.params,
            upstream_key_digests=upstream_digests,
            upstream_keys_complete=complete,
            identity=self.identity,
            input_content_sha256=input_content,
        )
        if unavailable:
            key = None
        cache_method = getattr(self.node_cache, "get_or_compute_node", None)
        owned = False

        def compute():
            nonlocal owned
            result, owned = self._compute(node, inputs)
            return result

        if key is not None and callable(cache_method):
            from core.caching.plan_cache import ExecutionCache
            from core.caching.source_node_cache import BoundSourceNodeCache

            digest_method = getattr(self.node_cache, "node_digest", None)
            digest = digest_method(key) if callable(digest_method) else key.digest
            return cache_method(key, compute), digest, type(self.node_cache) in (ExecutionCache, BoundSourceNodeCache)
        if self.node_cache is not None:
            reason = _node_cache_skip_reason(node, identity=self.identity, upstream_keys_complete=complete)
            _record_node_cache_miss(
                self.node_cache,
                reason or ("input_content_unavailable" if unavailable else "cache_contract_unavailable"),
            )
        result = compute()
        return result, None, owned

    def record_uncached(self, count):
        if self.node_cache is not None:
            for _ in range(count):
                _record_node_cache_miss(self.node_cache, "identity_unavailable")
