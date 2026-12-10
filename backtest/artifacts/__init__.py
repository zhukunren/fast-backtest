"""Artifact public surface; load publication and retention only when used."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS = {
    "abort_pending_generation": (".generation", "abort_pending_generation"),
    "activate_generation": (".generation", "activate_generation"),
    "ARTIFACT_CATALOG": (".catalog", "ARTIFACT_CATALOG"),
    "artifact_source_from_output_path": (".generation", "artifact_source_from_output_path"),
    "ArtifactGenerationError": (".generation", "ArtifactGenerationError"),
    "ArtifactPathRule": (".catalog", "ArtifactPathRule"),
    "ArtifactPolicy": (".policy", "ArtifactPolicy"),
    "ArtifactSource": (".generation", "ArtifactSource"),
    "ArtifactSpec": (".catalog", "ArtifactSpec"),
    "build_artifact_catalog": (".catalog", "build_artifact_catalog"),
    "catalog_entry": (".catalog", "catalog_entry"),
    "current_pointer_path": (".generation", "current_pointer_path"),
    "GENERATION_PROTOCOL_VERSION": (".protocols", "GENERATION_PROTOCOL_VERSION"),
    "GenerationSnapshot": (".generation", "GenerationSnapshot"),
    "has_pending_generation": (".generation", "has_pending_generation"),
    "list_ready_generations": (".generation", "list_ready_generations"),
    "output_run_lock": ("core.runtime.output_lock", "output_run_lock"),
    "OutputRunLockTimeout": ("core.runtime.output_lock", "OutputRunLockTimeout"),
    "plan_generation_prune": (".generation_pruning", "plan_generation_prune"),
    "prune_artifact_generations": (".generation_pruning", "prune_artifact_generations"),
    "publish_artifact_generation": (".generation", "publish_artifact_generation"),
    "RELEASE_ID": (".protocols", "RELEASE_ID"),
    "resolve_current_generation": (".generation", "resolve_current_generation"),
    "resolve_generation": (".generation", "resolve_generation"),
    "stage_artifact_generation": (".generation", "stage_artifact_generation"),
    "stage_run_result_artifacts": (".runtime", "stage_run_result_artifacts"),
    "validate_catalog_path": (".catalog", "validate_catalog_path"),
    "write_run_result_artifacts": (".runtime", "write_run_result_artifacts"),
}

__all__ = tuple(_EXPORTS)


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    value = getattr(import_module(module_name, __name__), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
