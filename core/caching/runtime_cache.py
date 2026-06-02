from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import pandas as pd


@dataclass(slots=True)
class PriceFrameCache:
    """In-process price frame cache used during one backtest run."""

    stock_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)
    trade_data_dict: dict[str, pd.DataFrame] = field(default_factory=dict)

    def clear(self) -> None:
        self.stock_data_dict.clear()
        self.trade_data_dict.clear()


@dataclass(slots=True)
class PriceCacheDiagnostics:
    """Counters for price-frame cache behavior during one run."""

    hits: int = 0
    misses: int = 0
    frame_hits: int = 0
    runtime_hits: int = 0
    mem_hits: int = 0
    l2_hits: int = 0
    disk_reads: int = 0
    missing_files: int = 0
    read_errors: int = 0
    l2_read_errors: int = 0
    l2_write_errors: int = 0
    normalized_frames: int = 0
    frame_writes: int = 0
    runtime_writes: int = 0
    mem_writes: int = 0
    l2_writes: int = 0

    def record_hit(self, source: str) -> None:
        self.hits += 1
        source = str(source or "").strip().lower()
        if source == "frames":
            self.frame_hits += 1
        elif source == "runtime":
            self.runtime_hits += 1
        elif source == "mem":
            self.mem_hits += 1
        elif source in {"l2", "l2_parquet"}:
            self.l2_hits += 1

    def record_miss(self, reason: str) -> None:
        self.misses += 1
        reason = str(reason or "").strip().lower()
        if reason == "disk_read":
            self.disk_reads += 1
        elif reason == "missing_file":
            self.missing_files += 1
        elif reason == "read_error":
            self.read_errors += 1
        elif reason == "l2_read_error":
            self.l2_read_errors += 1
        elif reason == "l2_write_error":
            self.l2_write_errors += 1

    def record_normalized(self) -> None:
        self.normalized_frames += 1

    def record_write(self, target: str) -> None:
        target = str(target or "").strip().lower()
        if target == "frames":
            self.frame_writes += 1
        elif target == "runtime":
            self.runtime_writes += 1
        elif target == "mem":
            self.mem_writes += 1
        elif target in {"l2", "l2_parquet"}:
            self.l2_writes += 1

    def snapshot(self) -> dict[str, object]:
        total = self.hits + self.misses
        return {
            "hits": int(self.hits),
            "misses": int(self.misses),
            "hit_rate": float(self.hits / total) if total else 0.0,
            "frame_hits": int(self.frame_hits),
            "runtime_hits": int(self.runtime_hits),
            "mem_hits": int(self.mem_hits),
            "l2_hits": int(self.l2_hits),
            "disk_reads": int(self.disk_reads),
            "missing_files": int(self.missing_files),
            "read_errors": int(self.read_errors),
            "l2_read_errors": int(self.l2_read_errors),
            "l2_write_errors": int(self.l2_write_errors),
            "normalized_frames": int(self.normalized_frames),
            "frame_writes": int(self.frame_writes),
            "runtime_writes": int(self.runtime_writes),
            "mem_writes": int(self.mem_writes),
            "l2_writes": int(self.l2_writes),
        }

    def clear(self) -> None:
        self.hits = 0
        self.misses = 0
        self.frame_hits = 0
        self.runtime_hits = 0
        self.mem_hits = 0
        self.l2_hits = 0
        self.disk_reads = 0
        self.missing_files = 0
        self.read_errors = 0
        self.l2_read_errors = 0
        self.l2_write_errors = 0
        self.normalized_frames = 0
        self.frame_writes = 0
        self.runtime_writes = 0
        self.mem_writes = 0
        self.l2_writes = 0


@dataclass(slots=True)
class RuntimeDiagnostics:
    """Run-scoped diagnostics owned by RuntimeCache."""

    price_cache: PriceCacheDiagnostics = field(default_factory=PriceCacheDiagnostics)

    def snapshot(self, *, prices: PriceFrameCache | None = None) -> dict[str, object]:
        payload: dict[str, object] = {"price_cache": self.price_cache.snapshot()}
        if isinstance(prices, PriceFrameCache):
            payload["price_frames"] = {
                "stock_data_dict": len(prices.stock_data_dict),
                "trade_data_dict": len(prices.trade_data_dict),
            }
        return payload

    def clear(self) -> None:
        self.price_cache.clear()


@runtime_checkable
class OutputSink(Protocol):
    def clear(self) -> None: ...


@runtime_checkable
class RuntimeCacheLike(OutputSink, Protocol):
    prices: PriceFrameCache
    diagnostics: RuntimeDiagnostics


@dataclass(slots=True)
class RuntimeCache:
    """Minimal runtime cache boundary for price frames and output cleanup."""

    prices: PriceFrameCache = field(default_factory=PriceFrameCache)
    diagnostics: RuntimeDiagnostics = field(default_factory=RuntimeDiagnostics)

    def clear(self) -> None:
        self.prices.clear()
        self.diagnostics.clear()

    def diagnostics_snapshot(self) -> dict[str, object]:
        return self.diagnostics.snapshot(prices=self.prices)


def create_runtime_cache() -> RuntimeCache:
    return RuntimeCache()


def clear_runtime_cache(*, runtime_cache: OutputSink) -> None:
    runtime_cache.clear()


__all__ = [
    "OutputSink",
    "PriceCacheDiagnostics",
    "PriceFrameCache",
    "RuntimeCache",
    "RuntimeCacheLike",
    "RuntimeDiagnostics",
    "clear_runtime_cache",
    "create_runtime_cache",
]
