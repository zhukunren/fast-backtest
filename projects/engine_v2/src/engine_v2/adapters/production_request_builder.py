"""Compatibility wrapper for the production request builder.

Canonical imports live under ``engine_v2.adapters.production.request_builder``.
"""
from __future__ import annotations

from engine_v2.adapters.production.request_builder import *  # noqa: F401,F403
from engine_v2.adapters.production.request_builder import __all__ as _REQUEST_BUILDER_ALL

__all__ = list(_REQUEST_BUILDER_ALL)
