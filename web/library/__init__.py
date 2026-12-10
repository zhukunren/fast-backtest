"""Web library modules."""

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    return {"catalog": "web.domains.library.catalog", "reports": "web.domains.library.reports"}


_register_moved_modules(__path__, _previous_names)
