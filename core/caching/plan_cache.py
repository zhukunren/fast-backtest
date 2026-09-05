"""Bounded, identity-keyed caches for panel execution plans.

The cache is deliberately explicit and in-memory. A caller owns its lifetime,
so strategy workers cannot accidentally share mutable state through a process
global. Cached arrays are copied once and then exposed read-only.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import threading
from types import MappingProxyType
from typing import Any

import numpy as np

from core.research_identity import stable_hash


PLAN_CACHE_SCHEMA_VERSION = 1


def _required_text(value: object, *, name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{name} is required for cache identity")
    return text


@dataclass(frozen=True, slots=True)
class PanelSnapshotKey:
    """Stable identity for one immutable panel/PIT/window view."""

    dataset_id: str
    manifest_sha256: str
    source_config_hash: str
    pit_identity: str
    sidecar_hash: str
    schema_hash: str
    universe_hash: str
    start_date: str
    end_date: str

    def __post_init__(self) -> None:
        for name in (
            "dataset_id",
            "manifest_sha256",
            "source_config_hash",
            "sidecar_hash",
            "schema_hash",
            "universe_hash",
            "start_date",
            "end_date",
        ):
            object.__setattr__(self, name, _required_text(getattr(self, name), name=name))
        object.__setattr__(self, "pit_identity", str(self.pit_identity or "").strip())

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": PLAN_CACHE_SCHEMA_VERSION,
            "dataset_id": self.dataset_id,
            "manifest_sha256": self.manifest_sha256,
            "source_config_hash": self.source_config_hash,
            "pit_identity": self.pit_identity,
            "sidecar_hash": self.sidecar_hash,
            "schema_hash": self.schema_hash,
            "universe_hash": self.universe_hash,
            "start_date": self.start_date,
            "end_date": self.end_date,
        }

    @property
    def digest(self) -> str:
        return stable_hash(self.to_dict())


@dataclass(frozen=True, slots=True)
class FeatureCacheKey:
    snapshot: PanelSnapshotKey
    strategy_plan_hash: str
    parameters_hash: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "strategy_plan_hash",
            _required_text(self.strategy_plan_hash, name="strategy_plan_hash"),
        )
        object.__setattr__(
            self,
            "parameters_hash",
            _required_text(self.parameters_hash, name="parameters_hash"),
        )

    @property
    def digest(self) -> str:
        return stable_hash(
            {
                "schema_version": PLAN_CACHE_SCHEMA_VERSION,
                "snapshot": self.snapshot.to_dict(),
                "strategy_plan_hash": self.strategy_plan_hash,
                "parameters_hash": self.parameters_hash,
            }
        )


@dataclass(frozen=True, slots=True)
class SignalCacheKey:
    snapshot: PanelSnapshotKey
    feature_key_digest: str
    strategy_plan_hash: str
    parameters_hash: str

    def __post_init__(self) -> None:
        for name in (
            "feature_key_digest",
            "strategy_plan_hash",
            "parameters_hash",
        ):
            object.__setattr__(self, name, _required_text(getattr(self, name), name=name))

    @property
    def digest(self) -> str:
        return stable_hash(
            {
                "schema_version": PLAN_CACHE_SCHEMA_VERSION,
                "snapshot": self.snapshot.to_dict(),
                "feature_key_digest": self.feature_key_digest,
                "strategy_plan_hash": self.strategy_plan_hash,
                "parameters_hash": self.parameters_hash,
            }
        )


@dataclass(frozen=True, slots=True)
class CachedSignalBatch:
    """Immutable signal-stage arrays plus the order needed to rebuild a store."""

    feature_names: tuple[str, ...]
    signal_names: tuple[str, ...]
    columns: Mapping[str, np.ndarray]
    buy_raw: np.ndarray
    sell_raw: np.ndarray


def _freeze_array(values: object, *, row_count: int, name: str) -> np.ndarray:
    array = np.asarray(values)
    if array.ndim != 1 or len(array) != int(row_count):
        raise ValueError(
            f"cached array {name!r} must have length {row_count}; got {array.shape}"
        )
    frozen = np.array(array, copy=True, order="C")
    frozen.setflags(write=False)
    return frozen


def _freeze_columns(
    columns: Mapping[str, object],
    *,
    row_count: int,
) -> Mapping[str, np.ndarray]:
    frozen: dict[str, np.ndarray] = {}
    for raw_name, values in columns.items():
        name = str(raw_name).strip()
        if not name:
            raise ValueError("cached column names must not be blank")
        if name in frozen:
            raise ValueError(f"duplicate cached column: {name!r}")
        frozen[name] = _freeze_array(values, row_count=row_count, name=name)
    return MappingProxyType(frozen)


class ExecutionCache:
    """Explicit bounded cache for feature and signal plan results."""

    def __init__(self, *, max_feature_entries: int = 2, max_signal_entries: int = 2) -> None:
        if int(max_feature_entries) < 1 or int(max_signal_entries) < 1:
            raise ValueError("cache entry limits must be >= 1")
        self.max_feature_entries = int(max_feature_entries)
        self.max_signal_entries = int(max_signal_entries)
        self._features: dict[FeatureCacheKey, Mapping[str, np.ndarray]] = {}
        self._signals: dict[SignalCacheKey, CachedSignalBatch] = {}
        self._lock = threading.RLock()
        self._hits = {"feature": 0, "signal": 0}
        self._misses = {"feature": 0, "signal": 0}

    def get_features(
        self,
        key: FeatureCacheKey,
    ) -> Mapping[str, np.ndarray] | None:
        with self._lock:
            value = self._features.get(key)
            self._hits["feature"] += int(value is not None)
            self._misses["feature"] += int(value is None)
            return value

    def put_features(
        self,
        key: FeatureCacheKey,
        columns: Mapping[str, object],
        *,
        row_count: int,
    ) -> None:
        value = _freeze_columns(columns, row_count=row_count)
        with self._lock:
            self._features.pop(key, None)
            self._features[key] = value
            while len(self._features) > self.max_feature_entries:
                self._features.pop(next(iter(self._features)))

    def get_signal(self, key: SignalCacheKey) -> CachedSignalBatch | None:
        with self._lock:
            value = self._signals.get(key)
            self._hits["signal"] += int(value is not None)
            self._misses["signal"] += int(value is None)
            return value

    def put_signal(
        self,
        key: SignalCacheKey,
        *,
        feature_names: tuple[str, ...],
        signal_names: tuple[str, ...],
        columns: Mapping[str, object],
        buy_raw: object,
        sell_raw: object,
        row_count: int,
    ) -> None:
        normalized_feature_names = tuple(str(name).strip() for name in feature_names)
        normalized_signal_names = tuple(str(name).strip() for name in signal_names)
        all_names = normalized_feature_names + normalized_signal_names
        if len(set(all_names)) != len(all_names):
            raise ValueError("feature and signal cache column names must be unique")
        frozen_columns = _freeze_columns(columns, row_count=row_count)
        if tuple(frozen_columns) != all_names:
            raise ValueError(
                "signal cache columns do not match feature/signal name order: "
                f"expected={all_names} got={tuple(frozen_columns)}"
            )
        value = CachedSignalBatch(
            feature_names=normalized_feature_names,
            signal_names=normalized_signal_names,
            columns=frozen_columns,
            buy_raw=_freeze_array(buy_raw, row_count=row_count, name="buy_raw"),
            sell_raw=_freeze_array(sell_raw, row_count=row_count, name="sell_raw"),
        )
        if value.buy_raw.dtype != np.dtype(bool) or value.sell_raw.dtype != np.dtype(bool):
            raise ValueError("cached buy_raw and sell_raw must use bool dtype")
        with self._lock:
            self._signals.pop(key, None)
            self._signals[key] = value
            while len(self._signals) > self.max_signal_entries:
                self._signals.pop(next(iter(self._signals)))

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "feature_entries": len(self._features),
                "signal_entries": len(self._signals),
                "feature_hits": self._hits["feature"],
                "feature_misses": self._misses["feature"],
                "signal_hits": self._hits["signal"],
                "signal_misses": self._misses["signal"],
            }

    def clear(self) -> None:
        with self._lock:
            self._features.clear()
            self._signals.clear()
            self._hits = {"feature": 0, "signal": 0}
            self._misses = {"feature": 0, "signal": 0}


def parameter_digest(value: Any) -> str:
    """Hash a declared feature/signal parameter payload."""

    return stable_hash(value)


__all__ = [
    "CachedSignalBatch",
    "ExecutionCache",
    "FeatureCacheKey",
    "PLAN_CACHE_SCHEMA_VERSION",
    "PanelSnapshotKey",
    "SignalCacheKey",
    "parameter_digest",
]
