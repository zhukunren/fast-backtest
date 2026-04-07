"""Errors raised by the Engine V2 API surface."""
from __future__ import annotations


class EngineV2Error(RuntimeError):
    """Base exception for Engine V2 failures."""


class InvalidEngineRequestError(EngineV2Error):
    """Raised when a request violates the Engine V2 contract."""


class EngineV2NotImplementedError(EngineV2Error):
    """Raised while the package only exposes the contract skeleton."""
