"""
Typing contracts for strategy runtime objects.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

import pandas as pd

TradeFunction = Callable[[pd.DataFrame], pd.DataFrame]


@runtime_checkable
class StrategyLike(Protocol):
    def trade_function(self, df: pd.DataFrame) -> pd.DataFrame:
        ...


__all__ = [
    "StrategyLike",
    "TradeFunction",
]
