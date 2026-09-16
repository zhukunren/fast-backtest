"""Assessment inputs derived from the dynamic execution ledger."""
from __future__ import annotations

import math
from typing import Any, cast

import pandas as pd

from core.exceptions import DataValidationError


def terminal_marks_from_positions(
    positions_df: pd.DataFrame,
) -> dict[str, tuple[pd.Timestamp, float]]:
    """Return one explicit close mark for every open target-weight position."""
    if not isinstance(positions_df, pd.DataFrame):
        raise DataValidationError("target_weight assess requires final position marks")
    required = {"stock_code", "qty", "last_price", "last_date"}
    missing = sorted(required.difference(positions_df.columns), key=str.casefold)
    if missing:
        raise DataValidationError(
            f"target_weight assess final positions are missing columns: {missing}"
        )

    def positive_finite(value: object) -> float | None:
        try:
            number = float(cast(Any, value))
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) and number > 0 else None

    marks: dict[str, tuple[pd.Timestamp, float]] = {}
    records = positions_df.to_dict(orient="records")
    for record in sorted(records, key=lambda item: str(item.get("stock_code") or "").casefold()):
        code = str(record.get("stock_code") or "").strip()
        qty = positive_finite(record.get("qty"))
        if not code or qty is None:
            raise DataValidationError("target_weight assess final position is invalid")
        last_date = pd.to_datetime(str(record.get("last_date")), errors="coerce")
        last_price = positive_finite(record.get("last_price"))
        if pd.isna(last_date) or last_price is None:
            raise DataValidationError(
                f"target_weight assess final mark is invalid: {code}"
            )
        if code in marks:
            raise DataValidationError(
                f"target_weight assess has duplicate final position mark: {code}"
            )
        marks[code] = (pd.Timestamp(str(last_date)).normalize(), last_price)
    return marks


__all__ = ["terminal_marks_from_positions"]
