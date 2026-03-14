"""
Export backtest MemoryStore data to web-readable JSON files.

Usage after a backtest run:
    from web.exporter import export_run
    export_run(store, run_id)
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd


def _web_data_dir(run_id: str) -> Path:
    return Path(__file__).resolve().parent / "data" / run_id


def _safe_float(v: Any) -> float:
    try:
        f = float(v)
        if pd.isna(f):
            return 0.0
        return f
    except Exception:
        return 0.0


def _df_to_json_safe(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert DataFrame to JSON-safe list of dicts."""
    records = []
    for _, row in df.iterrows():
        rec = {}
        for col in df.columns:
            val = row[col]
            if pd.isna(val):
                rec[col] = None
            elif isinstance(val, (pd.Timestamp,)):
                rec[col] = val.strftime("%Y-%m-%d")
            elif hasattr(val, "item"):
                rec[col] = val.item()
            else:
                rec[col] = val
        records.append(rec)
    return records


def export_run(store, run_id: str) -> Path:
    """
    Export MemoryStore data to web/data/{run_id}/ as JSON files.

    Returns the export directory path.
    """
    out_dir = _web_data_dir(run_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    _export_net_value(store, out_dir)
    _export_trades(store, out_dir)
    _export_positions(store, out_dir)

    return out_dir


def _export_net_value(store, out_dir: Path) -> None:
    """Export merged net value curve."""
    df = getattr(store.portfolio, "merged_net_value_df", None)
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    df = df.copy()
    if "trade_date" not in df.columns:
        return

    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
    data: dict[str, Any] = {"dates": df["trade_date"].tolist()}

    if "sum_net_value" in df.columns:
        nv = pd.to_numeric(df["sum_net_value"], errors="coerce").fillna(1.0)
        data["net_value"] = [round(_safe_float(v), 6) for v in nv]
        peak = nv.cummax()
        dd = (nv - peak) / peak
        data["drawdown"] = [round(_safe_float(v), 6) for v in dd]

    if "utilization_rate" in df.columns:
        util = pd.to_numeric(df["utilization_rate"], errors="coerce").fillna(0.0)
        data["utilization"] = [round(_safe_float(v), 4) for v in util]

    # Per-portfolio columns
    nv_cols = [
        c for c in df.columns
        if c.endswith("_net_value") and c not in ("sum_net_value", "avg_net_value")
    ]
    if nv_cols:
        data["portfolios"] = {}
        for col in nv_cols:
            name = col.replace("_with_returns_net_value", "")
            vals = pd.to_numeric(df[col], errors="coerce").fillna(1.0)
            data["portfolios"][name] = [round(_safe_float(v), 6) for v in vals]

    (out_dir / "net_value.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def _export_trades(store, out_dir: Path) -> None:
    """Export trade segment summary."""
    df = getattr(store.portfolio, "trade_segments_df", None)
    if not isinstance(df, pd.DataFrame) or df.empty:
        # Try summary
        df = getattr(store.portfolio, "trade_segments_summary_df", None)
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    records = _df_to_json_safe(df)
    columns = list(df.columns)
    data = {"columns": columns, "records": records}

    (out_dir / "trades.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )


def _export_positions(store, out_dir: Path) -> None:
    """Export per-portfolio position details."""
    rwr = getattr(store.portfolio, "return_date_with_returns_dict", None)
    if not isinstance(rwr, dict) or not rwr:
        return

    result = []
    for name, df in sorted(rwr.items(), key=lambda x: str(x[0]).casefold()):
        if not isinstance(df, pd.DataFrame) or df.empty:
            continue
        keep_cols = []
        for col in ("trade_date", "stock_code", "direction", "open", "close",
                     "net_value", "position", "buy_trade", "sell_trade",
                     "return_pct", "utilization_rate", "effective_position_ratio"):
            if col in df.columns:
                keep_cols.append(col)
        if not keep_cols:
            continue
        sub = df[keep_cols].copy()
        if "trade_date" in sub.columns:
            sub["trade_date"] = pd.to_datetime(sub["trade_date"]).dt.strftime("%Y-%m-%d")
        records = _df_to_json_safe(sub)
        result.append({"name": name, "records": records})

    if result:
        (out_dir / "positions.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf-8"
        )
