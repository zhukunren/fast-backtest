"""Compatibility wrapper for the AI production entrypoint.

Canonical imports live under ``engine_v2.adapters.production.ai``.
"""
from __future__ import annotations

from engine_v2.adapters.production.ai import *  # noqa: F401,F403
from engine_v2.adapters.production.ai import __all__ as _AI_ALL

__all__ = list(_AI_ALL)
