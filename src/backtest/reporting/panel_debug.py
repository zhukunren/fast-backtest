"""Read-only projection of one stock after full-panel feature computation."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


def project_panel_stock(panel, store, symbol: str, *, selection=None, trade_days=None) -> pd.DataFrame | None:
    code = str(symbol or "").strip().upper()
    if not code:
        return None
    try:
        stock_id = panel.index.stock_codes.index(code)
    except ValueError:
        return pd.DataFrame(columns=["trade_date", "stock_code"])
    block = panel.index.stock_slice(stock_id)
    rows = np.arange(block.start, block.stop, dtype=np.int64)
    if trade_days is not None:
        rows = rows[np.isin(panel.index.trade_dates[rows], pd.DatetimeIndex(trade_days).to_numpy())]
    if selection is not None:
        from backtest.panel_native import project_selection_frame

        frame = project_selection_frame(panel, store, selection, rows)
    else:
        columns = {**panel.columns, **store.columns}
        frame = pd.DataFrame({name: np.asarray(values)[rows] for name, values in columns.items()})
    date_ids = panel.index.date_id_by_row
    total = np.diff(panel.index.date_offsets)
    eligible = panel.universe_eligible
    eligible_count = total if eligible is None else np.bincount(date_ids, weights=eligible, minlength=len(total))
    frame["panel_population_count"] = total[date_ids[rows]]
    frame["panel_eligible_count"] = eligible_count[date_ids[rows]]
    return frame.reset_index(drop=True)


def write_panel_debug(result, symbol: str, output_dir: Path) -> dict:
    if not symbol:
        return {}
    artifacts = getattr(getattr(result, "payload", None), "decision_artifacts", None)
    frame = getattr(artifacts, "panel_debug_df", None)
    if not isinstance(frame, pd.DataFrame):
        return {"status": "unavailable", "stock_code": symbol, "reason": "panel projection was not collected"}
    path = output_dir / "panel_debug.csv"
    frame.to_csv(path, index=False, encoding="utf-8")
    columns = [str(name) for name in frame.columns if not str(name).startswith("__") and len(str(name)) <= 120]
    preview_columns = columns[:80]
    preview = frame.loc[:, preview_columns].tail(200).replace([np.inf, -np.inf], np.nan)
    for name in preview_columns:
        if pd.api.types.is_object_dtype(preview[name]) or pd.api.types.is_string_dtype(preview[name]):
            preview[name] = preview[name].map(lambda value: value[:120] if isinstance(value, str) else value)
    return {
        "status": "available" if len(frame) else "not_in_panel",
        "stock_code": symbol,
        "scope": "full_panel_then_stock_projection",
        "row_count": len(frame),
        "column_count": len(columns),
        "columns": preview_columns,
        "rows": json.loads(preview.to_json(orient="records", date_format="iso")),
        "preview_truncated": len(frame) > 200 or len(columns) > 80,
        "csv_path": str(path),
    }
