"""Adapter entrypoints for Engine V2."""
from __future__ import annotations

from engine_v2.adapters.shadow import (
    ShadowAdapterRequest,
    ShadowAdapterResult,
    list_shadow_adapter_selectors,
    run_shadow_adapter,
)

__all__ = [
    "ShadowAdapterRequest",
    "ShadowAdapterResult",
    "list_shadow_adapter_selectors",
    "run_shadow_adapter",
]
