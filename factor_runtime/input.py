"""Input normalization helpers for the factor evaluation CLI."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd


def availability_masks_from_frame(frame: pd.DataFrame, fields: Sequence[str]) -> dict[str, np.ndarray]:
    """Convert declared availability columns into strict row-aligned masks."""
    masks: dict[str, np.ndarray] = {}
    for field in fields:
        if field not in frame.columns:
            raise ValueError(f"availability field is missing from panel: {field}")
        series = frame[field]
        if pd.api.types.is_bool_dtype(series):
            masks[field] = series.fillna(False).to_numpy(dtype=bool)
            continue
        text = series.astype("string").str.strip().str.casefold()
        recognized = text.map({
            "true": True,
            "yes": True,
            "y": True,
            "1": True,
            "false": False,
            "no": False,
            "n": False,
            "0": False,
        })
        if bool(recognized.notna().all()):
            masks[field] = recognized.to_numpy(dtype=bool)
            continue
        numeric = pd.to_numeric(series, errors="coerce")
        if bool(numeric.notna().all()) and bool(numeric.isin([0, 1]).all()):
            masks[field] = numeric.to_numpy(dtype=bool)
            continue
        raise ValueError(f"availability field must contain boolean or 0/1 values: {field}")
    return masks


__all__ = ["availability_masks_from_frame"]
