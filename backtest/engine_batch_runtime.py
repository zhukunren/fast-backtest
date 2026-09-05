"""Compatibility facade for the panel execution owners."""
from __future__ import annotations


def load_and_seal_panel(*args, **kwargs):
    from .engine_batch_support import load_and_seal_panel as _impl

    return _impl(*args, **kwargs)


def execute_panel_plan(*args, **kwargs):
    from .engine_batch_support import execute_panel_plan as _impl

    return _impl(*args, **kwargs)


__all__ = ["execute_panel_plan", "load_and_seal_panel"]
