"""
Structured result for the portfolio stage.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class PortfolioStageResult:
    merged_df: pd.DataFrame | None = None
    trading_dfs: dict[str, pd.DataFrame] | None = None
    trade_segments_df: pd.DataFrame | None = None
    trade_segments_summary_df: pd.DataFrame | None = None


__all__ = ["PortfolioStageResult"]
