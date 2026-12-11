"""Immutable identities and value normalization for execution caches."""

from __future__ import annotations

import math
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np

from core.research_identity import stable_hash

NODE_CACHE_KEY_SCHEMA_VERSION = 2
DEFAULT_NODE_CACHE_BYTES = 64 * 1024 * 1024


def _required_text(value: object, *, name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{name} is required for cache identity")
    return text


def _freeze_identity(value: Any) -> Any:
    """Recursively normalize an identity payload into immutable values."""
    if isinstance(value, Mapping):
        return MappingProxyType(
            {
                str(key): _freeze_identity(item)
                for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
            }
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_identity(item) for item in value)
    if isinstance(value, (set, frozenset)):
        frozen = [_freeze_identity(item) for item in value]
        return tuple(sorted(frozen, key=repr))
    if isinstance(value, np.generic):
        return _freeze_identity(value.item())
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, float) and not math.isfinite(value):
        return repr(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return repr(value)


def _require_identity_mapping(value: object, *, name: str, required_keys: tuple[str, ...] = ()) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{name} must be a mapping for cache identity")
    frozen = _freeze_identity(value)
    if not isinstance(frozen, Mapping):
        raise TypeError(f"{name} must be a mapping for cache identity")
    missing = [key for key in required_keys if key not in frozen]
    if missing:
        raise ValueError(f"{name} is missing required identity fields: {missing}")
    if not frozen:
        raise ValueError(f"{name} must not be empty for cache identity")
    return frozen


def _thaw_identity(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw_identity(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_identity(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class NodeCacheKey:
    """Complete identity for one pure, row-aligned execution node.

    ``snapshot_identity`` deliberately requires explicit fields instead of
    accepting a single caller-owned digest.  This keeps PIT, sidecar and row
    space changes visible to the cache contract and gives later cache layers a
    stable place to add versioned identity fields.
    """

    snapshot_identity: Mapping[str, Any]
    row_space_identity: str
    window: Mapping[str, Any]
    operation_id: str
    operation_version: str
    parameter_digest: str
    source_closure_sha256: str
    upstream_key_digests: tuple[str, ...]
    numeric_semantics: Mapping[str, Any]
    output_schema: Mapping[str, Any]
    strategy_identity: Mapping[str, Any]
    schema_version: int = NODE_CACHE_KEY_SCHEMA_VERSION
    _digest: str = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        snapshot = _require_identity_mapping(
            self.snapshot_identity,
            name="snapshot_identity",
            required_keys=(
                "dataset_id",
                "content_sha256",
                "manifest_sha256",
                "semantic_fingerprint",
                "source_config_hash",
                "pit_identity",
                "sidecar_hash",
                "row_space_hash",
            ),
        )
        window = _require_identity_mapping(self.window, name="window")
        numeric_semantics = _require_identity_mapping(self.numeric_semantics, name="numeric_semantics")
        output_schema = _require_identity_mapping(self.output_schema, name="output_schema")
        strategy_identity = _require_identity_mapping(
            self.strategy_identity,
            name="strategy_identity",
            required_keys=("owner", "source_sha256", "contract_hash", "plan_hash"),
        )
        for name in ("owner", "source_sha256", "contract_hash", "plan_hash"):
            _required_text(strategy_identity[name], name=f"strategy_identity.{name}")
        if int(self.schema_version) < 1:
            raise ValueError("schema_version must be >= 1")
        if not isinstance(self.upstream_key_digests, (list, tuple)):
            raise TypeError("upstream_key_digests must be a sequence")
        upstream = tuple(_required_text(item, name="upstream_key_digest") for item in self.upstream_key_digests)
        object.__setattr__(self, "snapshot_identity", snapshot)
        object.__setattr__(
            self, "row_space_identity", _required_text(self.row_space_identity, name="row_space_identity")
        )
        object.__setattr__(self, "window", window)
        object.__setattr__(self, "operation_id", _required_text(self.operation_id, name="operation_id"))
        object.__setattr__(self, "operation_version", _required_text(self.operation_version, name="operation_version"))
        object.__setattr__(self, "parameter_digest", _required_text(self.parameter_digest, name="parameter_digest"))
        object.__setattr__(
            self, "source_closure_sha256", _required_text(self.source_closure_sha256, name="source_closure_sha256")
        )
        object.__setattr__(self, "upstream_key_digests", upstream)
        object.__setattr__(self, "numeric_semantics", numeric_semantics)
        object.__setattr__(self, "output_schema", output_schema)
        object.__setattr__(self, "strategy_identity", strategy_identity)
        object.__setattr__(self, "schema_version", int(self.schema_version))
        object.__setattr__(self, "_digest", stable_hash(self.to_dict()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "snapshot_identity": _thaw_identity(self.snapshot_identity),
            "row_space_identity": self.row_space_identity,
            "window": _thaw_identity(self.window),
            "operation_id": self.operation_id,
            "operation_version": self.operation_version,
            "parameter_digest": self.parameter_digest,
            "source_closure_sha256": self.source_closure_sha256,
            "upstream_key_digests": list(self.upstream_key_digests),
            "numeric_semantics": _thaw_identity(self.numeric_semantics),
            "output_schema": _thaw_identity(self.output_schema),
            "strategy_identity": _thaw_identity(self.strategy_identity),
        }

    @property
    def digest(self) -> str:
        return self._digest

    def __hash__(self) -> int:
        return hash(self.digest)


@dataclass(frozen=True, slots=True)
class SourceNodeCacheKey:
    """Explicit source-library scope for a complete pure-node contract.

    Candidate contract/plan identities are still validated by the bound cache
    provider, but are not the identity of a shared pure subcomputation.
    Every actual node dependency remains in ``node_identity``.
    """

    owner: str
    source_sha256: str
    node_identity: Mapping[str, Any]
    schema_version: str = "source-node-cache-v1"
    _digest: str = field(init=False, repr=False, compare=False)

    @classmethod
    def from_execution_key(cls, key: NodeCacheKey):
        values = key.to_dict()
        strategy = values.pop("strategy_identity")
        return cls(str(strategy["owner"]), str(strategy["source_sha256"]), values)

    def __post_init__(self):
        object.__setattr__(self, "owner", _required_text(self.owner, name="source owner"))
        object.__setattr__(self, "source_sha256", _required_text(self.source_sha256, name="source sha256"))
        node = _require_identity_mapping(
            self.node_identity,
            name="source node identity",
            required_keys=(
                "snapshot_identity",
                "row_space_identity",
                "window",
                "operation_id",
                "operation_version",
                "parameter_digest",
                "source_closure_sha256",
                "upstream_key_digests",
                "numeric_semantics",
                "output_schema",
            ),
        )
        object.__setattr__(self, "node_identity", node)
        object.__setattr__(self, "_digest", stable_hash(self.to_dict()))

    def to_dict(self):
        return {
            "schema_version": self.schema_version,
            "owner": self.owner,
            "source_sha256": self.source_sha256,
            "node_identity": _thaw_identity(self.node_identity),
        }

    @property
    def digest(self):
        return self._digest

    def __hash__(self):
        return hash(self.digest)


@dataclass(slots=True)
class _NodeFlight:
    generation: int
    event: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: BaseException | None = None


def _freeze_node_value(value: Any) -> Any:
    """Copy a node result and expose mutable containers as read-only values."""
    if isinstance(value, Mapping):
        frozen: dict[str, Any] = {}
        for raw_key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold()):
            key = str(raw_key)
            if key in frozen:
                raise ValueError(f"duplicate node result key: {key!r}")
            frozen[key] = _freeze_node_value(item)
        return MappingProxyType(frozen)
    if isinstance(value, np.ndarray):
        copied = np.array(value, copy=True, order="C")
        copied.setflags(write=False)
        return copied
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, list):
        return tuple(_freeze_node_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_node_value(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze_node_value(item) for item in value)
    if value is None or isinstance(value, (str, bytes, int, float, bool)):
        return value
    raise TypeError(
        f"node result values must be mappings, arrays, sequences, sets, or scalars; got {type(value).__name__}"
    )


def _node_value_bytes(value: Any, *, _seen: set[int] | None = None) -> int:
    """Estimate retained node memory, counting shared objects once."""
    seen = _seen if _seen is not None else set()
    identity = id(value)
    if identity in seen:
        return 0
    seen.add(identity)
    if isinstance(value, np.ndarray):
        # getsizeof(owned ndarray) already includes its data buffer.
        return sys.getsizeof(value) + (0 if value.flags.owndata else int(value.nbytes))
    if isinstance(value, Mapping):
        return sys.getsizeof(value) + sum(
            _node_value_bytes(key, _seen=seen) + _node_value_bytes(item, _seen=seen) for key, item in value.items()
        )
    if isinstance(value, (tuple, list, set, frozenset)):
        return sys.getsizeof(value) + sum(_node_value_bytes(item, _seen=seen) for item in value)
    return sys.getsizeof(value)
