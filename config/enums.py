"""
Legacy configuration enums for run mode and engine selection.
"""

from __future__ import annotations

from enum import Enum

from core.enums import EngineId as _RuntimeEngineId
from core.enums import RunMode as _RuntimeRunMode


class RunMode(str, Enum):
    """
    Run-mode compatibility contract exposed by the config package.
    """

    CURVE = _RuntimeRunMode.CURVE.value
    """Complete panel signal -> TopN -> portfolio net value"""

    SINGLE = _RuntimeRunMode.SINGLE.value
    """Single stock backtest with build_single_signals"""

    ASSESS = _RuntimeRunMode.ASSESS.value
    """Complete panel signal -> trade segment assessment"""

    FIXED_REBALANCE = _RuntimeEngineId.FIXED_REBALANCE.value
    """Historical configuration member for target weight rebalancing"""


class EngineId(str, Enum):
    """
    Built-in engine preset identifiers exposed by the config package.

    Engine IDs reference immutable presets in the engine registry. Each preset
    defines a complete accounting and execution pipeline configuration.
    """

    LEGACY = _RuntimeEngineId.LEGACY.value
    """Vectorized preset with legacy accounting"""

    SLOT = _RuntimeEngineId.SLOT.value
    """Vectorized preset with rolling slot allocation"""

    SLOT_BROKER = _RuntimeEngineId.SLOT_BROKER.value
    """Vectorized preset with slot allocation and broker ledger"""

    BROKER = _RuntimeEngineId.BROKER.value
    """Full broker ledger preset with orders/fills/rejections"""

    FIXED_REBALANCE = _RuntimeEngineId.FIXED_REBALANCE.value
    """Target weight rebalancing preset"""

    TARGET_WEIGHT = _RuntimeEngineId.TARGET_WEIGHT.value
    """Strategy-driven target weight preset with an execution ledger"""


__all__ = ["RunMode", "EngineId"]
