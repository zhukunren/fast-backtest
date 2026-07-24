"""Small helpers for batch market-data preloading."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TypeVar


_ItemT = TypeVar("_ItemT")


def build_preload_ohlcv_iterator(
    symbol_codes: Iterable[_ItemT],
    *,
    progress_desc: str | None,
    show_progress: bool,
) -> Iterable[_ItemT]:
    if not show_progress:
        return symbol_codes

    from tqdm import tqdm

    return tqdm(symbol_codes, desc=progress_desc or "Preload", unit="stock", dynamic_ncols=True)


__all__ = ["build_preload_ohlcv_iterator"]
