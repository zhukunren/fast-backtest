"""Compatibility wrapper for the default production entrypoint.

Canonical imports live under ``engine_v2.adapters.production.app``.
"""
from __future__ import annotations

from engine_v2.adapters.production.app import *  # noqa: F401,F403
from engine_v2.adapters.production.app import __all__ as _APP_ALL

__all__ = list(_APP_ALL)
