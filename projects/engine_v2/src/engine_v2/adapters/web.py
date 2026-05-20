"""Compatibility wrapper for the web production entrypoint.

Canonical imports live under ``engine_v2.adapters.production.web``.
"""
from __future__ import annotations

from engine_v2.adapters.production.web import *  # noqa: F401,F403
from engine_v2.adapters.production.web import __all__ as _WEB_ALL

__all__ = list(_WEB_ALL)
