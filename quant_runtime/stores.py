"""Position-aligned, owner-specific column stores."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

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

    def register(self, ref: object, values: object) -> object:
        if self._sealed:
            raise OwnershipError("sealed column store cannot be modified")
        if not isinstance(ref, self._ref_type):
            raise OwnershipError(
                f"{type(self).__name__} accepts {self._ref_type.__name__}, got {type(ref).__name__}"
            )
        if ref in self._columns:
            raise OwnershipError(f"column already registered: {ref}")
        dtype = getattr(ref, "dtype", None)
        array = _readonly_vector(values, length=int(self.row_space.n_rows), name=ref.name, dtype=dtype)
        self._columns[ref] = array
        return ref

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


class LabelStore(_ColumnStore):
    """Future labels only; no FeatureRef conversion is provided."""

    _ref_type = LabelRef

    def register(self, ref: object, values: object) -> LabelRef:
        if isinstance(ref, FeatureRef):
            raise OwnershipError("LabelStore cannot own FeatureRef")
        return super().register(ref, values)


__all__ = [
    "BaseColumnStore",
    "BaseRef",
    "FeatureRef",
    "FeatureStore",
    "LabelRef",
    "LabelStore",
]
