"""Shared Engine V2 exceptions.

This module is intentionally below the API and adapter layers so domain,
execution, portfolio, accounting, data, and rules code can raise common
contract errors without depending on the public API package.
"""
from __future__ import annotations


class EngineV2Error(RuntimeError):
    """Base exception for Engine V2 failures."""


class InvalidEngineRequestError(EngineV2Error):
    """Raised when a request violates the Engine V2 contract."""


class EngineV2NotImplementedError(EngineV2Error):
    """Raised while a surface only exposes a contract skeleton."""


__all__ = [
    "EngineV2Error",
    "EngineV2NotImplementedError",
    "InvalidEngineRequestError",
]
