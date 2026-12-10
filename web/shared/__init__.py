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

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    return {"task_coordinator": "web.shared.research_tasks"}


_register_moved_modules(__path__, _previous_names)
