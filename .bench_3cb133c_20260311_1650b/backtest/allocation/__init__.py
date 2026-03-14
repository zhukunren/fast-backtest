"""
Allocation package.
"""

from .allocator import build_trade_segments
from .candidates import load_candidate_signals
from .segment import extract_trade_segment
from .trade_extraction import build_all_trade_segments

__all__ = [
    "build_trade_segments",
    "load_candidate_signals",
    "extract_trade_segment",
    "build_all_trade_segments",
]
