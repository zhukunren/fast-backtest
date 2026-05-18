"""Web-facing production runtime adapter for Engine V2."""
from __future__ import annotations

from engine_v2.adapters.production_runtime import (
    ProductionRuntimeRequest,
    ProductionRuntimeResult,
    run_production_runtime,
)


def run_web_runtime(request: ProductionRuntimeRequest) -> ProductionRuntimeResult:
    return run_production_runtime(request)


__all__ = ["run_web_runtime"]
