"""Web tasks modules."""

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    return {"coordinator": "web.tasks.progress"}


_register_moved_modules(__path__, _previous_names)
