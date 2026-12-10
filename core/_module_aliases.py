"""Load historical module names without creating a second copy of module state."""

from __future__ import annotations

import sys
from importlib import import_module
from importlib.machinery import ModuleSpec, SourceFileLoader
from importlib.util import find_spec, spec_from_file_location
from types import ModuleType


class _MovedSourceLoader(SourceFileLoader):
    def __init__(self, original: str, location: str, current: str):
        super().__init__(original, location)
        self.current = current

    def exec_module(self, module: ModuleType) -> None:
        # Both names share caches, public types and monkeypatches.
        sys.modules[module.__name__] = import_module(self.current)


def moved_module_spec(previous: str, current: str) -> ModuleSpec | None:
    try:
        spec = find_spec(current)
    except ModuleNotFoundError as exc:
        if exc.name and current.startswith(exc.name + "."):
            return None  # A partial distribution can omit the owner package.
        raise
    if spec is None or spec.origin is None:
        return None
    return spec_from_file_location(previous, spec.origin, loader=_MovedSourceLoader(previous, spec.origin, current))
