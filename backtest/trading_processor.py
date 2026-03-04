"""
Trading processor facade.
"""
from __future__ import annotations

from .trading_allocator import build_trade_segments, clear_folder
from .trading_segment import extract_trade_segment

__all__ = [
    "build_trade_segments",
    "clear_folder",
    "extract_trade_segment",
]
