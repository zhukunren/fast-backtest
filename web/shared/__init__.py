"""Domain-neutral Web infrastructure for candidate research workspaces."""

from web.shared.research_tasks import (
    ResearchTask,
    ResearchTaskCoordinator,
    ResourceBusyError,
    TaskNotFoundError,
    TaskOwnershipError,
)

from .generations import ArtifactSpec, GenerationError, GenerationSnapshot, GenerationStore

__all__ = [
    "ArtifactSpec",
    "GenerationError",
    "GenerationSnapshot",
    "GenerationStore",
    "ResearchTask",
    "ResearchTaskCoordinator",
    "ResourceBusyError",
    "TaskNotFoundError",
    "TaskOwnershipError",
]
