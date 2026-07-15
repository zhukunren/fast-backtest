"""
Structured result for broker portfolio execution.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class BrokerPortfolioResult:
    merged_df: pd.DataFrame
    orders_df: pd.DataFrame
    fills_df: pd.DataFrame
    risk_fills_df: pd.DataFrame
    daily_position_snapshots: tuple[dict[str, object], ...]


__all__ = ["BrokerPortfolioResult"]
