"""
Configuration enums for run mode and engine selection.
"""
from __future__ import annotations

from enum import Enum


class RunMode(str, Enum):
    """
    Backtest run mode determining the execution path.

    Used across orchestration, session service, and configuration to control
    the backtest workflow variant.
    """

    CURVE = "curve"
    """Complete panel signal -> TopN -> portfolio net value"""

    SINGLE = "single"
    """Single stock backtest with build_single_signals"""

    ASSESS = "assess"
    """Complete panel signal -> trade segment assessment"""

    FIXED_REBALANCE = "fixed_rebalance"
    """Target weight rebalancing without signal generation"""


class EngineId(str, Enum):
    """
    Built-in engine preset identifiers.

    Engine IDs reference immutable presets in the engine registry. Each preset
    defines a complete accounting and execution pipeline configuration.
    """

    LEGACY = "legacy"
    """Vectorized preset with legacy accounting"""

    SLOT = "slot"
    """Vectorized preset with rolling slot allocation"""

    SLOT_BROKER = "slot_broker"
    """Vectorized preset with slot allocation and broker ledger"""

    BROKER = "broker"
    """Full broker ledger preset with orders/fills/rejections"""

    FIXED_REBALANCE = "fixed_rebalance"
    """Target weight rebalancing preset"""

    TARGET_WEIGHT = "target_weight"
    """Strategy-driven target weight preset with an execution ledger"""


__all__ = [
    "RunMode",
    "EngineId",
]
