"""Artifact catalog and atomic generation publication."""

from .catalog import (
    ARTIFACT_CATALOG,
    ArtifactCatalogEntry,
    ArtifactPathRule,
    ArtifactSpec,
    build_artifact_catalog,
    catalog_entry,
    infer_catalog_key,
    validate_catalog_path,
)
from .generation import (
    GENERATION_PROTOCOL_VERSION,
    RELEASE_ID,
    ArtifactGenerationError,
    ArtifactSource,
    GenerationSnapshot,
    abort_pending_generation,
    activate_generation,
    current_pointer_path,
    has_pending_generation,
    list_ready_generations,
    publish_artifact_generation,
    resolve_generation,
    resolve_current_generation,
    stage_artifact_generation,
)
from .policy import ArtifactPolicy
from .runtime import stage_run_result_artifacts, write_run_result_artifacts
from .sources import artifact_source_from_output_path, sources_from_output_paths

__all__ = [
    "ARTIFACT_CATALOG",
    "GENERATION_PROTOCOL_VERSION",
    "RELEASE_ID",
    "ArtifactCatalogEntry",
    "ArtifactGenerationError",
    "ArtifactPathRule",
    "ArtifactPolicy",
    "ArtifactSource",
    "ArtifactSpec",
    "GenerationSnapshot",
    "abort_pending_generation",
    "activate_generation",
    "artifact_source_from_output_path",
    "build_artifact_catalog",
    "catalog_entry",
    "current_pointer_path",
    "has_pending_generation",
    "infer_catalog_key",
    "list_ready_generations",
    "publish_artifact_generation",
    "resolve_generation",
    "resolve_current_generation",
    "sources_from_output_paths",
    "stage_artifact_generation",
    "stage_run_result_artifacts",
    "validate_catalog_path",
    "write_run_result_artifacts",
]
