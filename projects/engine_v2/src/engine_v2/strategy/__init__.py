"""Strategy layer contracts for Engine V2."""
from __future__ import annotations

from .legacy_signal_adapter import (
    LegacySignalAdapter,
    LegacySignalAdapterColumns,
    convert_legacy_trade_frame_to_intents,
    default_legacy_frame_provider,
)
from .panel_signal_adapter import (
    PanelSignalAdapter,
    PanelSignalAdapterColumns,
    build_panel_from_market_data,
    convert_panel_signal_frame_to_intents,
    supports_native_panel_signals,
)
from .protocol import Strategy

__all__ = [
    "LegacySignalAdapter",
    "LegacySignalAdapterColumns",
    "PanelSignalAdapter",
    "PanelSignalAdapterColumns",
    "Strategy",
    "build_panel_from_market_data",
    "convert_legacy_trade_frame_to_intents",
    "convert_panel_signal_frame_to_intents",
    "default_legacy_frame_provider",
    "supports_native_panel_signals",
]
