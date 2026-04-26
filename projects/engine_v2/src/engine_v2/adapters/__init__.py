"""Adapter entrypoints for Engine V2."""
from __future__ import annotations

from engine_v2.adapters.shadow import (
    ShadowAdapterRequest,
    ShadowAdapterResult,
    list_shadow_adapter_selectors,
    run_shadow_adapter,
)
from engine_v2.adapters.runtime import (
    RuntimeSurfaceContract,
    RuntimeAdapterRequest,
    RuntimeAdapterResult,
    describe_runtime_surface_contract,
    run_runtime_adapter,
)

__all__ = [
    "RuntimeAdapterRequest",
    "RuntimeAdapterResult",
    "RuntimeSurfaceContract",
    "ShadowAdapterRequest",
    "ShadowAdapterResult",
    "describe_runtime_surface_contract",
    "list_shadow_adapter_selectors",
    "run_runtime_adapter",
    "run_shadow_adapter",
]
