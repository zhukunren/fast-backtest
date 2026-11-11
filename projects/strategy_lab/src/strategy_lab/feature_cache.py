from __future__ import annotations

import hashlib
import time
import weakref
from collections import OrderedDict
from types import MappingProxyType

import numpy as np

from .identity import canonical, digest


def _sealed_storage(array: np.ndarray) -> bool:
    current = array
    while isinstance(current, np.ndarray):
        if current.flags.writeable:
            return False
        if isinstance(current, np.memmap):
            return current.mode == "r"
        parent = current.base
        if parent is None:
            return True
        if not isinstance(parent, np.ndarray):
            return isinstance(parent, bytes) or (
                isinstance(parent, memoryview) and parent.readonly and isinstance(parent.obj, bytes)
            )
        current = parent
    return False


class FeatureBank:
    """Bounded immutable feature batches, within one frozen source/input owner.

    The callback receives only declared feature parameters. Signal parameters,
    account state and the batch scheduler are not part of its callable inputs.
    This is a trusted-local authoring contract, not a sandbox.
    """

    def __init__(self, max_bytes: int, max_entries: int = 128):
        if max_bytes < 0:
            raise ValueError("feature cache budget must be non-negative")
        self.max_bytes = max_bytes
        if max_entries < 1:
            raise ValueError("feature cache entry limit must be positive")
        self.max_entries = max_entries
        self._entries = OrderedDict()
        self._fingerprints = OrderedDict()
        self.bytes = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.oversize = 0
        self.compute_sec = 0.0
        self.identity_sec = 0.0
        self.identity_hits = 0
        self.identity_hashed_bytes = 0

    def _panel_key(self, panel) -> str:
        started = time.perf_counter()
        arrays = [(name, np.asarray(panel.column(name))) for name in sorted(set(panel.column_names), key=str.casefold)]
        for name in ("stock_id_by_row", "date_id_by_row"):
            value = getattr(panel, name, None)
            if value is not None:
                arrays.append((f"__batch_{name}__", np.asarray(value)))
        eligibility = panel.universe_eligible
        if eligibility is not None:
            arrays.append(("__batch_eligibility__", np.asarray(eligibility)))
        signature = tuple((name, id(value), value.dtype.str, value.shape, value.strides) for name, value in arrays)
        immutable = all(_sealed_storage(value) for _, value in arrays)
        if immutable and signature in self._fingerprints:
            key, references = self._fingerprints[signature]
            if len(references) == len(arrays) and all(
                reference() is value for reference, (_, value) in zip(references, arrays)
            ):
                self._fingerprints.move_to_end(signature)
                self.identity_hits += 1
                self.identity_sec += time.perf_counter() - started
                return key
            self._fingerprints.pop(signature)
        result = hashlib.sha256()
        for name, value in arrays:
            result.update(canonical({"name": name, "dtype": value.dtype.str, "shape": value.shape}).encode("utf-8"))
            if value.dtype.hasobject or value.dtype.kind in "US":
                import pandas as pd

                hashed = pd.util.hash_pandas_object(pd.Series(value, copy=False), index=False, categorize=True)
                raw = hashed.to_numpy()
            else:
                raw = np.ascontiguousarray(value)
            # Hash sealed contiguous columns directly; do not allocate a full
            # bytes copy of each large price/index column before every digest.
            view = raw.view(np.uint8)
            result.update(memoryview(view))
            self.identity_hashed_bytes += int(view.nbytes)
        key = result.hexdigest()
        if immutable:
            # Weak references neither extend input leases nor hide raw arrays
            # outside the feature budget. Identity reuse also requires object
            # equality with every live referent, so recycled IDs cannot hit.
            self._fingerprints[signature] = (key, tuple(weakref.ref(value) for _, value in arrays))
            while len(self._fingerprints) > 2:
                self._fingerprints.popitem(last=False)
        self.identity_sec += time.perf_counter() - started
        return key

    def get_or_compute(self, *, panel, context_identity: str, source_identity: str, parameters, builder):
        from strategies.api import FeatureBatch

        key = None
        if self.max_bytes:
            key = digest(
                {
                    "schema": 1,
                    "context": context_identity,
                    "source": source_identity,
                    "parameters": parameters,
                    "panel": self._panel_key(panel),
                }
            )
            if key in self._entries:
                self.hits += 1
                self._entries.move_to_end(key)
                return FeatureBatch(columns=self._entries[key][0])
        self.misses += 1
        started = time.perf_counter()
        result = builder(panel, MappingProxyType(dict(parameters)))
        self.compute_sec += time.perf_counter() - started
        if not isinstance(result, FeatureBatch):
            raise TypeError("build_features must return FeatureBatch")
        columns = {}
        for name, values in result.columns.items():
            if not isinstance(name, str) or not name or name in panel.column_names:
                raise ValueError(f"feature must have a new nonempty column name: {name!r}")
            array = np.asarray(values)
            if array.ndim != 1 or len(array) != panel.row_count or array.dtype.kind not in "biuf":
                raise ValueError(f"feature {name!r} must be a one-dimensional aligned numeric/bool array")
            owned = np.array(array, copy=True, order="C")
            owned.flags.writeable = False
            columns[name] = owned
        frozen = MappingProxyType(columns)
        size = sum(value.nbytes for value in columns.values())
        if key is not None and size <= self.max_bytes:
            while self._entries and (self.bytes + size > self.max_bytes or len(self._entries) >= self.max_entries):
                _, (_, removed_size) = self._entries.popitem(last=False)
                self.bytes -= removed_size
                self.evictions += 1
            self._entries[key] = (frozen, size)
            self.bytes += size
        elif key is not None:
            self.oversize += 1
        return FeatureBatch(columns=frozen)

    def stats(self) -> dict:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "entries": len(self._entries),
            "bytes": self.bytes,
            "evictions": self.evictions,
            "oversize": self.oversize,
            "compute_sec": self.compute_sec,
            "identity_sec": self.identity_sec,
            "identity_hits": self.identity_hits,
            "identity_hashed_bytes": self.identity_hashed_bytes,
        }

    def get_node(self, *, context, source, panel_key, node, row_count, output_type, compute):
        """Share pure nodes within one frozen composition library/input owner."""
        key = (
            digest(
                {
                    "schema": "composition-node-v1",
                    "context": context,
                    "source": source,
                    "panel": panel_key,
                    "node": node,
                }
            )
            if self.max_bytes
            else None
        )
        if key is not None and key in self._entries:
            self.hits += 1
            self._entries.move_to_end(key)
            return self._entries[key][0]["value"]
        self.misses += 1
        started = time.perf_counter()
        array = np.asarray(compute())
        if array.ndim != 1 or len(array) != row_count:
            raise ValueError("composition operators must return aligned one-dimensional arrays")
        if (output_type == "bool" and array.dtype.kind != "b") or (
            output_type == "number" and array.dtype.kind not in "iuf"
        ):
            raise TypeError(f"composition operator must return {output_type}")
        owned = np.array(array, copy=True, order="C")
        owned.flags.writeable = False
        self.compute_sec += time.perf_counter() - started
        if key is not None and owned.nbytes <= self.max_bytes:
            while self._entries and (
                self.bytes + owned.nbytes > self.max_bytes or len(self._entries) >= self.max_entries
            ):
                _, (_, removed_size) = self._entries.popitem(last=False)
                self.bytes -= removed_size
                self.evictions += 1
            self._entries[key] = (MappingProxyType({"value": owned}), owned.nbytes)
            self.bytes += owned.nbytes
        elif key is not None:
            self.oversize += 1
        return owned

    def clear(self) -> None:
        self._entries.clear()
        self._fingerprints.clear()
        self.bytes = 0
