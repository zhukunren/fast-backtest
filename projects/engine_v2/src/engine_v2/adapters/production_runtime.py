"""Compatibility wrapper for production runtime surfaces.

Canonical imports live under ``engine_v2.adapters.production.runtime``.
"""
from __future__ import annotations

from engine_v2.adapters.production.runtime import *  # noqa: F401,F403
from engine_v2.adapters.production.runtime import __all__ as _RUNTIME_ALL

__all__ = list(_RUNTIME_ALL)
