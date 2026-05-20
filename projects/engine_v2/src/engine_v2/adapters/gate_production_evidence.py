"""Compatibility wrapper for production gate evidence helpers.

Canonical imports live under ``engine_v2.adapters.gates.production_evidence``.
"""
from __future__ import annotations

from engine_v2.adapters.gates.production_evidence import *  # noqa: F401,F403
from engine_v2.adapters.gates.production_evidence import __all__ as _GATE_PRODUCTION_EVIDENCE_ALL

__all__ = list(_GATE_PRODUCTION_EVIDENCE_ALL)
