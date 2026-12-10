"""Domain-neutral Web infrastructure for candidate research workspaces."""

from .generations import ArtifactSpec, GenerationError, GenerationSnapshot, GenerationStore
from .research_tasks import (
    ResearchTask,
    ResearchTaskCoordinator,
    ResourceBusyError,
    TaskNotFoundError,
    TaskOwnershipError,
)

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
