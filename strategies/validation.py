from __future__ import annotations

import pandas as pd

from core.constants import COL_TRADE_DATE


def validate_sort_spec_columns(df: pd.DataFrame, sort_spec: object) -> None:
    """Validate that every sort_spec column exists in the signal DataFrame."""
    if sort_spec is None:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")

    if isinstance(sort_spec, str):
        tokens = [item.strip() for item in sort_spec.split(",")]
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
            raw = str(tok).strip()
            if raw.startswith("-") or raw.startswith("+"):
                raw = raw[1:].strip()
            col = raw
        if not col or col.lower() == COL_TRADE_DATE:
            continue
        cols.append(col)

    if not cols:
        raise ValueError("sort_spec 不能为空（需要至少一个排序字段）")

    missing = [col for col in cols if col not in df.columns]
    if missing:
        raise ValueError(f"sort_spec columns missing: {missing}")
