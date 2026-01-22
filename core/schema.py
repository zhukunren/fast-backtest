from __future__ import annotations

from typing import Iterable

import pandas as pd


def _extract_sort_columns(sort_spec: object) -> list[str]:
    if sort_spec is None:
        return []
    if isinstance(sort_spec, str):
        tokens = [x.strip() for x in sort_spec.split(",")]
    elif isinstance(sort_spec, (list, tuple)):
        tokens = list(sort_spec)
    else:
        raise ValueError(f"sort_spec type not supported: {type(sort_spec).__name__}")

    cols: list[str] = []
    for tok in tokens:
        if tok is None:
            continue
        if isinstance(tok, (list, tuple)) and len(tok) == 2:
            col = str(tok[0]).strip()
        else:
            s = str(tok).strip()
            if s.startswith("-") or s.startswith("+"):
                s = s[1:].strip()
            col = s
        if not col or col.lower() == "trade_date":
            continue
        cols.append(col)
    return cols


def normalize_signal_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize a signal frame (trade_date/stock_code/direction)."""
    if df is None or df.empty:
        raise ValueError("signal_df is empty")

    required = {"trade_date", "stock_code", "direction"}
    missing = required - set(df.columns)
    if missing:
        raise KeyError(f"signal_df missing columns: {sorted(missing)}")

    out = df.copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="raise").dt.normalize()
    if out["trade_date"].isna().any():
        bad = out.loc[out["trade_date"].isna()].head(5).to_dict(orient="records")
        raise ValueError(f"signal_df trade_date has NaT (sample): {bad}")

    out["stock_code"] = out["stock_code"].astype(str).str.strip()
    if (out["stock_code"] == "").any():
        bad = out.loc[out["stock_code"] == "", ["trade_date", "stock_code"]].head(5).to_dict(orient="records")
        raise ValueError(f"signal_df stock_code empty (sample): {bad}")

    out["direction"] = out["direction"].fillna("").astype(str).str.strip().str.lower()
    invalid = set(out["direction"].unique()) - {"", "buy", "sell"}
    if invalid:
        raise ValueError(f"signal_df direction invalid values: {sorted(invalid)}")

    return out


def normalize_trade_output(df: pd.DataFrame, *, sort_spec: object | None = None) -> pd.DataFrame:
    """Normalize trade_function output and validate required columns."""
    out = normalize_signal_frame(df)

    if sort_spec is not None:
        cols = _extract_sort_columns(sort_spec)
        missing = [c for c in cols if c not in out.columns]
        if missing:
            raise KeyError(f"trade_function output missing sort_spec columns: {missing}")

    return out
