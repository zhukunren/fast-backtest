"""Strategy layer contracts for Engine V2."""
from __future__ import annotations

from .legacy_signal_adapter import (
    LegacySignalAdapter,
    LegacySignalAdapterColumns,
    convert_legacy_trade_frame_to_intents,
    default_legacy_frame_provider,
)
from .protocol import Strategy

__all__ = [
    "LegacySignalAdapter",
    "LegacySignalAdapterColumns",
    "Strategy",
    "convert_legacy_trade_frame_to_intents",
    "default_legacy_frame_provider",
]
