"""Install state-aware forwarders for split update-script runners."""
from __future__ import annotations

import sys
from functools import wraps
from types import ModuleType
from typing import Any


def install_runner_facade(root_globals: dict[str, Any], runner: ModuleType) -> dict[str, Any]:
    implementations = {
        name: value
        for name, value in tuple(vars(runner).items())
        if callable(value) and getattr(value, "__module__", None) == runner.__name__
    }
    forwarders: dict[str, Any] = {}

    def sync() -> None:
        runner._ROOT_CONTEXT = sys.modules[root_globals["__name__"]]
        for name, root_value in tuple(root_globals.items()):
            if name.startswith("__"):
                continue
            if name in implementations:
                value = implementations[name] if root_value is forwarders.get(name) else root_value
            else:
                value = root_value
            if name in vars(runner):
                setattr(runner, name, value)

    def make_forwarder(name: str, implementation: Any):
        @wraps(implementation)
        def forward(*args, **kwargs):
            sync()
            return implementation(*args, **kwargs)

        forward.__name__ = name
        return forward

    for name, implementation in implementations.items():
        forwarders[name] = make_forwarder(name, implementation)
    root_globals.update(forwarders)
    sync()
    return forwarders

