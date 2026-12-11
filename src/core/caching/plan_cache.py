"""Bounded, identity-keyed caches for panel execution plans.

The cache is deliberately explicit and in-memory. A caller owns its lifetime,
so strategy workers cannot accidentally share mutable state through a process
global. Cached arrays are copied once and then exposed read-only.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, TypedDict

from core.research_identity import stable_hash

from .array_identity import ArrayFingerprintMemo
from .plan_cache_keys import (
    DEFAULT_NODE_CACHE_BYTES,
    NODE_CACHE_KEY_SCHEMA_VERSION,
    NodeCacheKey,
    SourceNodeCacheKey,
    _freeze_node_value,
    _node_value_bytes,
    _NodeFlight,
)


class _NodeStats(TypedDict):
    hits: int
    misses: int
    waits: int
    computations: int
    hit_bytes: int
    failures: int
    invalidations: int
    evictions: int
    reclaims: int
    reclaimed_bytes: int
    oversize: int
    stale_results: int
    miss_reasons: dict[str, int]


class _ExecutionCacheStats(TypedDict):
    node_entries: int
    node_bytes: int
    memory_bytes: int
    node_inflight: int
    node_hits: int
    node_misses: int
    node_waits: int
    node_computations: int
    node_hit_bytes: int
    node_failures: int
    node_invalidations: int
    node_evictions: int
    node_reclaims: int
    node_reclaimed_bytes: int
    node_oversize: int
    node_stale_results: int
    node_miss_reasons: dict[str, int]


class ExecutionCache:
    """Explicit bounded cache for pure execution node results."""

    def __init__(self, *, max_node_entries: int = 128, max_node_bytes: int = DEFAULT_NODE_CACHE_BYTES) -> None:
        if int(max_node_entries) < 1 or int(max_node_bytes) < 1:
            raise ValueError("cache entry limits must be >= 1")
        self.max_node_entries = int(max_node_entries)
        self.max_node_bytes = int(max_node_bytes)
        self._nodes: dict[NodeCacheKey | SourceNodeCacheKey, Any] = {}
        self._node_bytes = 0
        self._node_generations: dict[str, int] = {}
        self._node_inflight: dict[tuple[str, int], _NodeFlight] = {}
        self._lock = threading.RLock()
        self._memory_bytes = 0
        self._memory_accountant: Callable[[int], bool | None] | None = None
        self._input_fingerprints = ArrayFingerprintMemo(256)
        self._node_stats: _NodeStats = {
            "hits": 0,
            "misses": 0,
            "waits": 0,
            "computations": 0,
            "hit_bytes": 0,
            "failures": 0,
            "invalidations": 0,
            "evictions": 0,
            "reclaims": 0,
            "reclaimed_bytes": 0,
            "oversize": 0,
            "stale_results": 0,
            "miss_reasons": {},
        }

    def bind_memory_accountant(self, accountant: Callable[[int], bool | None] | None) -> None:
        with self._lock:
            if accountant is not None:
                if self._memory_accountant is not None:
                    raise ValueError("execution cache already has a memory owner")
                if accountant(self._memory_bytes) is False:
                    raise ValueError("execution cache exceeds the memory owner's budget")
            self._memory_accountant = accountant

    def _account_memory_locked(self, *, nodes=None) -> bool:
        seen: set[int] = set()
        node_values = self._nodes if nodes is None else nodes
        amount = sum(_node_value_bytes(value, _seen=seen) for value in node_values.values())
        if self._memory_accountant is not None and self._memory_accountant(amount) is False:
            return False
        self._memory_bytes = amount
        return True

    def _record_node_miss_locked(self, reason: str) -> None:
        normalized = str(reason or "unknown").strip().casefold() or "unknown"
        reasons = self._node_stats["miss_reasons"]
        reasons[normalized] = int(reasons.get(normalized, 0)) + 1

    def record_node_miss(self, reason: str) -> None:
        """Record a node that was deliberately bypassed before cache lookup."""

        with self._lock:
            self._node_stats["misses"] += 1
            self._record_node_miss_locked(reason)

    def record_node_computation(self) -> None:
        """Record a node computed outside the cache factory path."""

        with self._lock:
            self._node_stats["computations"] += 1

    def fingerprint_inputs(self, inputs, row_space):
        values = dict(inputs)
        for name in ("asset_id_by_row", "date_id_by_row", "eligibility_mask", "universe_mask"):
            array = getattr(row_space, name, None)
            if array is not None:
                values["__row_space_" + name] = array
        return self._input_fingerprints.fingerprint(values)

    @staticmethod
    def _require_node_key(key: object) -> NodeCacheKey | SourceNodeCacheKey:
        if not isinstance(key, (NodeCacheKey, SourceNodeCacheKey)):
            raise TypeError("node cache requires the complete NodeCacheKey contract")
        return key

    def get_node(self, key: NodeCacheKey | SourceNodeCacheKey) -> Any | None:
        node_key = self._require_node_key(key)
        with self._lock:
            value = self._nodes.get(node_key)
            if value is None:
                self._node_stats["misses"] += 1
                self._record_node_miss_locked("cache_lookup")
                return None
            self._node_stats["hits"] += 1
            self._node_stats["hit_bytes"] += _node_value_bytes(value)
            self._nodes.pop(node_key)
            self._nodes[node_key] = value
            return value

    def _remove_node_locked(self, key: NodeCacheKey | SourceNodeCacheKey) -> bool:
        value = self._nodes.pop(key, None)
        if value is None:
            return False
        reclaimed = _node_value_bytes(value)
        self._node_bytes = max(0, self._node_bytes - reclaimed)
        self._node_stats["reclaims"] += 1
        self._node_stats["reclaimed_bytes"] += reclaimed
        self._account_memory_locked()
        return True

    def _publish_node_locked(self, key: NodeCacheKey | SourceNodeCacheKey, value: Any, size: int) -> None:
        if size > self.max_node_bytes:
            self._node_stats["oversize"] += 1
            return
        nodes = dict(self._nodes)
        removed = []
        previous = nodes.pop(key, None)
        if previous is not None:
            removed.append(previous)
        retained = self._node_bytes - sum(_node_value_bytes(item) for item in removed)
        evictions = 0
        while nodes and (len(nodes) >= self.max_node_entries or retained + size > self.max_node_bytes):
            oldest = nodes.pop(next(iter(nodes)))
            retained -= _node_value_bytes(oldest)
            removed.append(oldest)
            evictions += 1
        nodes[key] = value
        if not self._account_memory_locked(nodes=nodes):
            self._record_node_miss_locked("memory_budget")
            return
        self._nodes = nodes
        self._node_bytes = retained + size
        self._node_stats["evictions"] += evictions
        self._node_stats["reclaims"] += len(removed)
        self._node_stats["reclaimed_bytes"] += sum(_node_value_bytes(item) for item in removed)

    def get_or_compute_node(self, key: NodeCacheKey | SourceNodeCacheKey, factory) -> Any:
        """Return a node result, computing one result per key generation."""
        node_key = self._require_node_key(key)
        if not callable(factory):
            raise TypeError("node factory must be callable")
        digest = node_key.digest
        with self._lock:
            cached = self._nodes.get(node_key)
            if cached is not None:
                self._node_stats["hits"] += 1
                self._node_stats["hit_bytes"] += _node_value_bytes(cached)
                self._nodes.pop(node_key)
                self._nodes[node_key] = cached
                return cached
            self._node_stats["misses"] += 1
            generation = self._node_generations.get(digest, 0)
            flight_key = (digest, generation)
            flight = self._node_inflight.get(flight_key)
            if flight is None:
                owner = True
                self._record_node_miss_locked("cache_lookup")
                flight = _NodeFlight(generation=generation)
                self._node_inflight[flight_key] = flight
            else:
                owner = False
                self._record_node_miss_locked("inflight")
                self._node_stats["waits"] += 1

        if not owner:
            flight.event.wait()
            if flight.error is not None:
                raise flight.error
            with self._lock:
                self._node_stats["hit_bytes"] += _node_value_bytes(flight.result)
            return flight.result

        try:
            with self._lock:
                self._node_stats["computations"] += 1
            frozen = _freeze_node_value(factory())
            size = _node_value_bytes(frozen)
        except BaseException as exc:
            with self._lock:
                if self._node_inflight.get(flight_key) is flight:
                    self._node_inflight.pop(flight_key, None)
                flight.error = exc
                self._node_stats["failures"] += 1
                flight.event.set()
            raise

        with self._lock:
            if self._node_inflight.get(flight_key) is flight:
                self._node_inflight.pop(flight_key, None)
            try:
                if self._node_generations.get(digest, 0) == generation:
                    self._publish_node_locked(node_key, frozen, size)
                else:
                    self._node_stats["stale_results"] += 1
            except BaseException as exc:
                flight.error = exc
                self._node_stats["failures"] += 1
                flight.event.set()
                raise
            flight.result = frozen
            flight.event.set()
        return frozen

    def invalidate_nodes(self, keys) -> tuple[str, ...]:
        """Invalidate node generations and remove any published matching result."""
        if isinstance(keys, (NodeCacheKey, SourceNodeCacheKey, str)):
            requested = (keys,)
        else:
            requested = tuple(keys)
        digests: list[str] = []
        with self._lock:
            for raw_key in requested:
                if isinstance(raw_key, (NodeCacheKey, SourceNodeCacheKey)):
                    digest = raw_key.digest
                elif isinstance(raw_key, str) and raw_key.strip():
                    digest = raw_key.strip()
                else:
                    raise TypeError("node invalidation requires NodeCacheKey or digest")
                if digest in digests:
                    continue
                digests.append(digest)
                self._node_generations[digest] = self._node_generations.get(digest, 0) + 1
                for cached_key in tuple(self._nodes):
                    if cached_key.digest == digest:
                        self._remove_node_locked(cached_key)
                self._node_stats["invalidations"] += 1
        return tuple(digests)

    def stats(self) -> _ExecutionCacheStats:
        with self._lock:
            return {
                "node_entries": len(self._nodes),
                "node_bytes": self._node_bytes,
                "memory_bytes": self._memory_bytes,
                "node_inflight": len(self._node_inflight),
                "node_hits": self._node_stats["hits"],
                "node_misses": self._node_stats["misses"],
                "node_waits": self._node_stats["waits"],
                "node_computations": self._node_stats["computations"],
                "node_hit_bytes": self._node_stats["hit_bytes"],
                "node_failures": self._node_stats["failures"],
                "node_invalidations": self._node_stats["invalidations"],
                "node_evictions": self._node_stats["evictions"],
                "node_reclaims": self._node_stats["reclaims"],
                "node_reclaimed_bytes": self._node_stats["reclaimed_bytes"],
                "node_oversize": self._node_stats["oversize"],
                "node_stale_results": self._node_stats["stale_results"],
                "node_miss_reasons": dict(self._node_stats["miss_reasons"]),
            }

    def clear(self) -> None:
        with self._lock:
            self._input_fingerprints.clear()
            self._account_memory_locked(nodes={})
            for digest in {
                *self._node_generations,
                *(digest for digest, _generation in self._node_inflight),
                *(key.digest for key in self._nodes),
            }:
                self._node_generations[digest] = self._node_generations.get(digest, 0) + 1
            self._nodes.clear()
            self._node_bytes = 0
            self._node_stats = {
                "hits": 0,
                "misses": 0,
                "waits": 0,
                "computations": 0,
                "hit_bytes": 0,
                "failures": 0,
                "invalidations": 0,
                "evictions": 0,
                "reclaims": 0,
                "reclaimed_bytes": 0,
                "oversize": 0,
                "stale_results": 0,
                "miss_reasons": {},
            }


def parameter_digest(value: Any) -> str:
    """Hash a declared node parameter payload."""

    return stable_hash(value)


__all__ = ["ExecutionCache", "NodeCacheKey", "NODE_CACHE_KEY_SCHEMA_VERSION", "parameter_digest"]
