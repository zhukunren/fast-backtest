"""Weak, bounded content fingerprints for sealed computation inputs."""

from __future__ import annotations

import hashlib
import json
import struct
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import Mapping

import numpy as np

_IMMUTABLE_SCALAR_TYPES = frozenset((type(None), str, bytes, bool, int, float))


class InputFingerprintUnavailable(TypeError):
    """A Python object has no safe immutable scalar-content contract."""


def _object_content(array, result):
    amount = 0
    encoded, encoded_bytes = {}, 0
    buffered = bytearray()
    for item in array.flat:
        kind = type(item)
        if kind not in _IMMUTABLE_SCALAR_TYPES:
            raise InputFingerprintUnavailable(f"unsupported object scalar: {kind.__module__}.{kind.__name__}")
        # Python equates +/-0 and bool/int/float values. Cache encoded immutable
        # scalars by exact type and float bits, preserving the original stream.
        key = (kind, struct.pack("!d", item) if kind is float else item)
        entry = encoded.get(key)
        if entry is None:
            if kind is type(None):
                payload = b"none"
            elif kind is str:
                payload = b"str:" + item.encode("utf-8")
            elif kind is bytes:
                payload = b"bytes:" + item
            elif kind is bool:
                payload = b"bool:1" if item else b"bool:0"
            elif kind is int:
                try:
                    payload = b"int:" + str(item).encode("ascii")
                except ValueError as exc:
                    raise InputFingerprintUnavailable("integer scalar encoding unavailable") from exc
            else:
                payload = b"float:" + key[1]
            entry = struct.pack("!Q", len(payload)) + payload
            if len(entry) <= 65536:
                if len(encoded) >= 4096 or encoded_bytes + len(entry) > 1024**2:
                    encoded.clear()
                    encoded_bytes = 0
                encoded[key] = entry
                encoded_bytes += len(entry)
        if len(entry) > 65536:
            result.update(buffered)
            buffered.clear()
            result.update(entry)
        else:
            buffered.extend(entry)
            if len(buffered) >= 65536:
                result.update(buffered)
                buffered.clear()
        amount += len(entry)
    result.update(buffered)
    return amount


def sealed_storage(array: np.ndarray) -> bool:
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


class ArrayFingerprintMemo:
    """Object identity is only a memo hint, never a substitute for content.

    Writable backing storage is always rehashed. Weak references do not retain
    arrays beyond the caller's leases, and recycled object ids cannot hit.
    """

    def __init__(self, max_entries: int = 128):
        if max_entries < 1:
            raise ValueError("fingerprint entry limit must be positive")
        self.max_entries = max_entries
        self._entries = OrderedDict()
        self._lock = threading.RLock()
        self.hits = self.hashed_bytes = 0
        self.seconds = 0.0

    def fingerprint(self, arrays: Mapping[str, object]) -> str:
        with self._lock:
            started = time.perf_counter()
            try:
                return self._fingerprint(arrays)
            finally:
                self.seconds += time.perf_counter() - started

    def _fingerprint(self, arrays):
        output = hashlib.sha256()
        for name in sorted(arrays, key=str.casefold):
            array = np.asarray(arrays[name])
            signature = (id(array), array.dtype.str, array.shape, array.strides)
            cached = self._entries.get(signature)
            immutable = sealed_storage(array)
            if immutable and cached is not None and cached[0]() is array:
                value = cached[1]
                self._entries.move_to_end(signature)
                self.hits += 1
            else:
                self._entries.pop(signature, None)
                result = hashlib.sha256()
                result.update(json.dumps([array.dtype.str, array.shape], separators=(",", ":")).encode())
                if array.dtype.hasobject:
                    self.hashed_bytes += _object_content(array, result)
                else:
                    raw = np.ascontiguousarray(array)
                    view = raw.view(np.uint8)
                    result.update(memoryview(view))
                    self.hashed_bytes += int(view.nbytes)
                value = result.hexdigest()
                if immutable:
                    self._entries[signature] = (weakref.ref(array), value)
                    while len(self._entries) > self.max_entries:
                        self._entries.popitem(last=False)
            output.update(json.dumps(name, ensure_ascii=False).encode())
            output.update(bytes.fromhex(value))
        return output.hexdigest()

    def clear(self):
        with self._lock:
            self._entries.clear()
