"""Position-aligned, owner-specific column stores."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Iterable

import numpy as np

from core.panel_storage import _has_readonly_storage

from .exceptions import ContractError, OwnershipError


@dataclass(frozen=True, slots=True)
class BaseRef:
    name: str
    dtype: str = "float64"

    def __post_init__(self) -> None:
        if not str(self.name).strip():
            raise ValueError("BaseRef.name is required")


@dataclass(frozen=True, slots=True)
class FeatureRef:
    name: str
    node_id: str = ""
    dtype: str = "float64"

    def __post_init__(self) -> None:
        if not str(self.name).strip():
            raise ValueError("FeatureRef.name is required")
        if not str(self.node_id or self.name).strip():
            raise ValueError("FeatureRef.node_id is required")
        if not self.node_id:
            object.__setattr__(self, "node_id", self.name)


@dataclass(frozen=True, slots=True)
class LabelRef:
    name: str
    node_id: str = ""
    dtype: str = "float64"

    def __post_init__(self) -> None:
        if not str(self.name).strip():
            raise ValueError("LabelRef.name is required")
        if not self.node_id:
            object.__setattr__(self, "node_id", self.name)


def _ref_key(ref: BaseRef | FeatureRef | LabelRef) -> tuple[type, str, str]:
    return (type(ref), str(ref.name), str(getattr(ref, "node_id", "")))


def _readonly_vector(values: object, *, length: int, name: str, dtype: str | None = None) -> np.ndarray:
    array = np.asarray(values, dtype=dtype)
    if array.ndim != 1:
        raise ContractError(f"{name} must be a one-dimensional array")
    if len(array) != length:
        raise ContractError(f"{name} length {len(array)} does not match RowSpace length {length}")
    owned = np.array(array, copy=True)
    owned.setflags(write=False)
    return owned


class _ColumnStore:
    _ref_type: type

    def __init__(self, row_space: object, columns: Iterable[tuple[object, object]] | None = None) -> None:
        self.row_space = row_space
        self._columns: dict[object, np.ndarray] = {}
        self._sealed = False
        self._execution_diagnostics: Mapping[str, object] = MappingProxyType({})
        length = int(getattr(row_space, "n_rows", -1))
        if length < 0:
            raise TypeError("row_space must expose n_rows")
        for ref, values in columns or ():
            self.register(ref, values)

    @property
    def sealed(self) -> bool:
        return self._sealed

    @property
    def refs(self) -> tuple[object, ...]:
        return tuple(sorted(self._columns, key=lambda ref: _ref_key(ref)[1].casefold()))

    @property
    def column_count(self) -> int:
        """Number of registered names, including read-only aliases."""

        return len(self._columns)

    @property
    def live_buffer_count(self) -> int:
        """Number of distinct array objects currently retained by the store."""

        return len({id(array) for array in self._columns.values()})

    @property
    def memory_bytes(self) -> int:
        """Retained backing bytes, including full parents of borrowed slices."""
        arrays: dict[int, int] = {}
        for array in self._columns.values():
            owner = array
            while isinstance(owner.base, np.ndarray):
                owner = owner.base
            backing = owner.base
            if isinstance(backing, memoryview) and isinstance(backing.obj, bytes):
                backing = backing.obj
            if isinstance(backing, bytes):
                arrays[id(backing)] = len(backing)
            else:
                arrays[id(owner)] = int(owner.nbytes)
        return sum(arrays.values())

    @property
    def execution_diagnostics(self) -> Mapping[str, object]:
        return self._execution_diagnostics

    def register(self, ref: object, values: object) -> object:
        if self._sealed:
            raise OwnershipError("sealed column store cannot be modified")
        if not isinstance(ref, self._ref_type):
            raise OwnershipError(f"{type(self).__name__} accepts {self._ref_type.__name__}, got {type(ref).__name__}")
        if ref in self._columns:
            raise OwnershipError(f"column already registered: {ref}")
        dtype = getattr(ref, "dtype", None)
        array = _readonly_vector(values, length=int(self.row_space.n_rows), name=ref.name, dtype=dtype)
        self._columns[ref] = array
        return ref

    def register_alias(self, alias: object, canonical: object) -> object:
        """Register another name for an existing read-only array.

        Aliases share the canonical array and therefore do not create a second
        retained buffer.  This is intentionally limited to an unsealed store;
        callers still get the normal ownership and duplicate-name checks.
        """

        if self._sealed:
            raise OwnershipError("sealed column store cannot be modified")
        if not isinstance(alias, self._ref_type) or not isinstance(canonical, self._ref_type):
            raise OwnershipError(f"{type(self).__name__} aliases must use {self._ref_type.__name__} refs")
        if alias in self._columns:
            raise OwnershipError(f"column already registered: {alias}")
        try:
            array = self._columns[canonical]
        except KeyError as exc:
            raise ContractError(f"unknown canonical alias column: {canonical!r}") from exc
        if str(getattr(alias, "dtype", "")) != str(getattr(canonical, "dtype", "")):
            raise ContractError("feature aliases must preserve dtype")
        self._columns[alias] = array
        return alias

    def release(self, ref: object) -> np.ndarray | None:
        """Release one unexported buffer before the store is sealed."""

        if self._sealed:
            raise OwnershipError("sealed column store cannot release a buffer")
        return self._columns.pop(ref, None)

    def set_execution_diagnostics(self, diagnostics: Mapping[str, object]) -> None:
        if self._sealed:
            raise OwnershipError("sealed column store cannot change diagnostics")
        self._execution_diagnostics = MappingProxyType(dict(diagnostics))

    def get(self, ref: object) -> np.ndarray:
        try:
            return self._columns[ref]
        except KeyError as exc:
            raise ContractError(f"unknown {type(self).__name__} column: {ref!r}") from exc

    def has(self, ref: object) -> bool:
        return ref in self._columns

    def seal(self) -> "_ColumnStore":
        self._sealed = True
        return self

    def __getitem__(self, ref: object) -> np.ndarray:
        return self.get(ref)

    def __len__(self) -> int:
        return len(self._columns)


class BaseColumnStore(_ColumnStore):
    """Sealed raw inputs only."""

    _ref_type = BaseRef

    @classmethod
    def borrowed(cls, row_space: object, columns: Iterable[tuple[BaseRef, object]]) -> "BaseColumnStore":
        """Build a sealed store over already sealed read-only arrays."""

        store = cls(row_space)
        length = int(getattr(row_space, "n_rows", -1))
        for ref, values in columns:
            if not isinstance(ref, BaseRef):
                raise OwnershipError("borrowed BaseColumnStore accepts BaseRef values")
            array = np.asarray(values)
            if array.ndim != 1 or len(array) != length:
                raise ContractError(f"borrowed base column {ref.name!r} is not row aligned")
            if not _has_readonly_storage(array):
                raise OwnershipError(f"borrowed base column {ref.name!r} must already be read-only")
            if ref in store._columns:
                raise OwnershipError(f"column already registered: {ref}")
            store._columns[ref] = array
        store._sealed = True
        return store

    def register(self, ref: object, values: object) -> BaseRef:
        if isinstance(ref, (FeatureRef, LabelRef)):
            raise OwnershipError("BaseColumnStore cannot own derived or future-label refs")
        if isinstance(ref, str):
            ref = BaseRef(ref)
        return super().register(ref, values)


class FeatureStore(_ColumnStore):
    """Causal feature outputs only."""

    _ref_type = FeatureRef

    def register(self, ref: object, values: object) -> FeatureRef:
        if isinstance(ref, LabelRef):
            raise OwnershipError("FeatureStore cannot own LabelRef")
        return super().register(ref, values)

    def _register_runtime_output(self, ref: FeatureRef, array: np.ndarray) -> None:
        """Borrow an owned immutable cache/partition result; author registration still copies."""
        if self._sealed:
            raise OwnershipError("sealed column store cannot be modified")
        if not isinstance(ref, FeatureRef):
            raise OwnershipError("cached feature output must use FeatureRef")
        if ref in self._columns:
            raise OwnershipError(f"column already registered: {ref}")
        if array.ndim != 1 or len(array) != int(self.row_space.n_rows):
            raise ContractError(f"cached feature {ref.name!r} is not row aligned")
        if array.dtype != np.dtype(ref.dtype) or array.flags.writeable or not array.flags.owndata:
            raise OwnershipError(f"cached feature {ref.name!r} must own read-only storage with its declared dtype")
        self._columns[ref] = array


class LabelStore(_ColumnStore):
    """Future labels only; no FeatureRef conversion is provided."""

    _ref_type = LabelRef

    def register(self, ref: object, values: object) -> LabelRef:
        if isinstance(ref, FeatureRef):
            raise OwnershipError("LabelStore cannot own FeatureRef")
        return super().register(ref, values)


__all__ = ["BaseColumnStore", "BaseRef", "FeatureRef", "FeatureStore", "LabelRef", "LabelStore"]
