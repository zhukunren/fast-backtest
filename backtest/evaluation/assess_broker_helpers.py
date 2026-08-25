"""Small policy helpers for broker assessment summaries."""
from __future__ import annotations

import pandas as pd


def assess_nv_ratio(
    value: float,
    *,
    enabled: bool,
    warn: float,
    danger: float,
    clear: float,
    ratios: tuple[float, float, float, float],
) -> float:
    if not enabled:
        return 1.0
    if value < clear:
        return ratios[3]
    if value < danger:
        return ratios[2]
    if value < warn:
        return ratios[1]
    return ratios[0]


def needs_broker_weight_rebuild(weight_df: object, risk_cfg: object) -> bool:
    return (
        isinstance(weight_df, pd.DataFrame)
        and not weight_df.empty
        and bool(getattr(risk_cfg, "enabled", False))
        and "final_position_ratio" not in weight_df.columns
    )


__all__ = ["assess_nv_ratio", "needs_broker_weight_rebuild"]
