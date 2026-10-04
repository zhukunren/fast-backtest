"""Public facade for deterministic broker shadow-cost artifacts."""

from __future__ import annotations

import pandas as pd

from .shadow_costs_replay import apply_shadow_strategy_fills


def build_shadow_strategy_fills_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    """Publish applied strategy fills in deterministic ledger order."""
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["_publish_seq"] = pd.Series(range(len(frame)), index=frame.index, dtype="int64")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    order_number = (
        frame["order_id"].astype(str).str.extract(r"(\d+)$", expand=False)
        if "order_id" in frame.columns
        else pd.Series(index=frame.index, dtype="object")
    )
    frame["_publish_order"] = pd.to_numeric(order_number, errors="coerce")
    frame = frame.sort_values(["trade_date", "_publish_order", "_publish_seq"], kind="mergesort")
    return frame.drop(columns=["_slot_event_seq", "_publish_order", "_publish_seq"], errors="ignore").reset_index(
        drop=True
    )


def build_shadow_strategy_rejections_frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    """Publish rejected shadow strategy orders in the same deterministic order."""
    return build_shadow_strategy_fills_frame(rows)


def starting_risk_order_index(fills_df: pd.DataFrame) -> int:
    """Reserve risk order numbers after every strategy fill number."""
    if fills_df.empty:
        return 1
    values = fills_df["_order_num"] if "_order_num" in fills_df.columns else pd.Series(dtype="float64")
    order_numbers = pd.to_numeric(values, errors="coerce")
    max_order = int(order_numbers.max()) if order_numbers.notna().any() else 0
    return max(max_order, len(fills_df)) + 1


__all__ = [
    "apply_shadow_strategy_fills",
    "build_shadow_strategy_fills_frame",
    "build_shadow_strategy_rejections_frame",
    "starting_risk_order_index",
]
