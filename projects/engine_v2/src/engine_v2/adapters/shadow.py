"""In-process shadow adapter API for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from engine_v2.adapters.shadow_runner import (
    ENGINE_MODES,
    run_shadow_suite,
)
from engine_v2.adapters.shadow_case_registry import get_cached_shadow_case_registry
from engine_v2.adapters.shadow_contracts import (
    SHADOW_CASE_SELECTORS,
    ShadowSuiteArtifacts,
    _resolve_shadow_case_selector,
)


@dataclass(frozen=True, slots=True)
class ShadowAdapterRequest:
    """Stable non-CLI request object for repo-local V2 shadow runs."""

    selector: str = "all"
    engine_mode: str = "v2_shadow"
    output_root: str | Path | None = None


@dataclass(frozen=True, slots=True)
class ShadowAdapterResult:
    """Stable non-CLI result object for repo-local V2 shadow runs."""

    selector: str
    engine_mode: str
    case_ids: tuple[str, ...]
    output_root: Path
    suite_manifest: dict[str, Any]
    gate_assessment: dict[str, Any]
    unexpected_diff_total: int
    artifacts: ShadowSuiteArtifacts


def list_shadow_adapter_selectors() -> tuple[str, ...]:
    return tuple(SHADOW_CASE_SELECTORS)


def run_shadow_adapter(request: ShadowAdapterRequest) -> ShadowAdapterResult:
    if not isinstance(request, ShadowAdapterRequest):
        raise TypeError("run_shadow_adapter() expects a ShadowAdapterRequest.")
    if request.engine_mode not in ENGINE_MODES:
        raise ValueError(f"Unsupported engine_mode={request.engine_mode!r}.")

    registry = get_cached_shadow_case_registry()
    case_ids = _resolve_shadow_case_selector(selector=request.selector, registry=registry)
    artifacts = run_shadow_suite(
        case_ids=case_ids,
        engine_mode=request.engine_mode,
        output_root=request.output_root,
    )
    suite_manifest = artifacts.suite_manifest
    return ShadowAdapterResult(
        selector=request.selector,
        engine_mode=request.engine_mode,
        case_ids=case_ids,
        output_root=artifacts.output_root,
        suite_manifest=suite_manifest,
        gate_assessment=suite_manifest["gate_assessment"],
        unexpected_diff_total=int(suite_manifest["summary"].get("unexpected_diff_total", 0)),
        artifacts=artifacts,
    )


__all__ = [
    "ShadowAdapterRequest",
    "ShadowAdapterResult",
    "list_shadow_adapter_selectors",
    "run_shadow_adapter",
]
