"""Opt-in, descriptor-bound pure-node sharing within one frozen source library.

The account descriptor is never replaced or weakened. Only result-cache keys
use this explicitly named source scope, with complete actual input contents.
"""

from __future__ import annotations

from core.caching.array_identity import ArrayFingerprintMemo
from core.caching.plan_cache import ExecutionCache
from core.caching.plan_cache_keys import NodeCacheKey, SourceNodeCacheKey


class SourceNodeCache:
    def __init__(self, max_bytes: int, *, owner: str, source_sha256: str):
        if not owner or not source_sha256:
            raise ValueError("source node reuse requires a frozen owner and source hash")
        self.owner, self.source_sha256 = owner, source_sha256
        self.cache = ExecutionCache(max_node_entries=256, max_node_bytes=max_bytes)
        self.fingerprints = ArrayFingerprintMemo(256)

    def bind(self, descriptor):
        plan = descriptor.plan
        shared = plan.shared_plan
        if plan.owner != self.owner or shared.source_sha256 != self.source_sha256:
            raise ValueError("descriptor differs from the frozen source cache owner")
        if shared.transition.get("sandbox_session_bound"):
            raise ValueError("sandbox-bound plans cannot use a source-library result cache")
        return BoundSourceNodeCache(
            self,
            {
                "owner": plan.owner,
                "source_sha256": shared.source_sha256,
                "contract_hash": plan.contract_hash,
                "plan_hash": plan.plan_hash,
            },
        )

    def stats(self):
        return {
            **self.cache.stats(),
            "input_identity_hits": self.fingerprints.hits,
            "input_identity_hashed_bytes": self.fingerprints.hashed_bytes,
            "input_identity_sec": self.fingerprints.seconds,
        }

    def clear(self):
        self.cache.clear()
        self.fingerprints.clear()


class BoundSourceNodeCache:
    """One run's immutable authorization; storage outlives this binding only."""

    def __init__(self, owner, strategy_identity):
        self.owner = owner
        self.strategy_identity = dict(strategy_identity)

    def _key(self, key):
        if not isinstance(key, NodeCacheKey) or dict(key.strategy_identity) != self.strategy_identity:
            raise ValueError("pure-node cache request is not owned by the bound descriptor")
        if "input_content_sha256" not in key.numeric_semantics:
            raise ValueError("source reuse requires complete actual input fingerprints")
        return SourceNodeCacheKey.from_execution_key(key)

    def get_or_compute_node(self, key, factory):
        return self.owner.cache.get_or_compute_node(self._key(key), factory)

    def node_digest(self, key):
        return self._key(key).digest

    def fingerprint_inputs(self, inputs, row_space):
        values = dict(inputs)
        for name in ("asset_id_by_row", "date_id_by_row", "eligibility_mask", "universe_mask"):
            array = getattr(row_space, name, None)
            if array is not None:
                values["__row_space_" + name] = array
        return self.owner.fingerprints.fingerprint(values)

    def record_node_miss(self, reason):
        self.owner.cache.record_node_miss(reason)

    def record_node_computation(self):
        self.owner.cache.record_node_computation()
