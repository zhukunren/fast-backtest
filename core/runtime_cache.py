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


@runtime_checkable
class OutputSink(Protocol):
    def clear(self) -> None: ...


@runtime_checkable
class RuntimeCacheLike(OutputSink, Protocol):
    prices: PriceFrameCache


@dataclass(slots=True)
class RuntimeCache:
    """Minimal runtime cache boundary for price frames and output cleanup."""

    prices: PriceFrameCache = field(default_factory=PriceFrameCache)

    def clear(self) -> None:
        self.prices.clear()


def create_runtime_cache() -> RuntimeCache:
    return RuntimeCache()


def clear_runtime_cache(*, runtime_cache: OutputSink) -> None:
    runtime_cache.clear()
