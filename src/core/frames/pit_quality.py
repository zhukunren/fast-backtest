"""Data-quality audit for bitemporal point-in-time datasets."""

from __future__ import annotations

from typing import Iterable

import pandas as pd

from core.constants import COL_STOCK_CODE
from core.frames.normalizers import parse_local_calendar_dates
from core.frames.quality import DataQualityIssue, DataQualityReport, _add_issue, _safe_sample


def check_pit_dataset_frame(
    df: pd.DataFrame,
    *,
    source: str = "",
    key_columns: Iterable[str] = (COL_STOCK_CODE,),
    effective_from_col: str = "effective_from",
    effective_to_col: str = "effective_to",
    available_at_col: str = "available_at",
    trade_date_col: str | None = None,
    allow_open_ended: bool = True,
) -> DataQualityReport:
    """Audit a bitemporal PIT table before provider construction."""
    keys = tuple(str(column).strip() for column in key_columns if str(column).strip())
    required = (*keys, effective_from_col, effective_to_col, available_at_col)
    issues: list[DataQualityIssue] = []
    report = DataQualityReport(
        dataset_type="pit_dataset",
        source=str(source or "unknown"),
        row_count=int(len(df)) if isinstance(df, pd.DataFrame) else 0,
        column_count=int(len(df.columns)) if isinstance(df, pd.DataFrame) else 0,
        issues=issues,
    )
    if not isinstance(df, pd.DataFrame) or df.empty:
        _add_issue(issues, severity="error", code="empty_frame", message="PIT dataset is empty")
        return report
    missing = [column for column in required if column not in df.columns]
    if missing:
        _add_issue(
            issues,
            severity="error",
            code="missing_pit_dataset_columns",
            message=f"missing PIT dataset columns: {missing}",
            count=len(missing),
        )
        return report

    work = df.copy()
    normalized_keys: dict[str, pd.Series] = {}
    for column in keys:
        values = work[column]
        missing_keys = values.isna() | values.astype(str).str.strip().eq("")
        if missing_keys.any():
            _add_issue(
                issues,
                severity="error",
                code="null_pit_key",
                message=f"{column} contains null or empty PIT keys",
                count=int(missing_keys.sum()),
                sample=_safe_sample(work.loc[missing_keys], list(keys)),
            )
        normalized = values.astype(str).str.strip()
        if column.casefold() in {"stock_code", "ts_code", "symbol", "ticker"}:
            normalized = normalized.str.upper()
        normalized_keys[column] = normalized

    effective_from = parse_local_calendar_dates(work[effective_from_col])
    effective_to = parse_local_calendar_dates(work[effective_to_col])
    available_at = parse_local_calendar_dates(work[available_at_col])
    for column, parsed, allow_missing in (
        (effective_from_col, effective_from, False),
        (effective_to_col, effective_to, allow_open_ended),
        (available_at_col, available_at, False),
    ):
        raw = work[column]
        raw_missing = raw.isna() | raw.astype(str).str.strip().str.casefold().isin({"", "nat", "none", "null", "nan"})
        invalid = parsed.isna() & ~raw_missing
        if invalid.any():
            _add_issue(
                issues,
                severity="error",
                code=f"invalid_{column}",
                message=f"{column} contains invalid dates",
                count=int(invalid.sum()),
                sample=_safe_sample(work.loc[invalid], [*keys, column]),
            )
        if not allow_missing and parsed.isna().any():
            _add_issue(
                issues,
                severity="error",
                code=f"missing_{column}",
                message=f"{column} contains missing dates",
                count=int(parsed.isna().sum()),
                sample=_safe_sample(work.loc[parsed.isna()], [*keys, column]),
            )

    reversed_rows = effective_to.notna() & effective_to.lt(effective_from)
    if reversed_rows.any():
        _add_issue(
            issues,
            severity="error",
            code="invalid_effective_interval",
            message=f"{effective_to_col} must be >= {effective_from_col}",
            count=int(reversed_rows.sum()),
            sample=_safe_sample(work.loc[reversed_rows], [*keys, effective_from_col, effective_to_col]),
        )

    duplicate_frame = pd.DataFrame(normalized_keys, index=work.index)
    duplicate_frame[effective_from_col] = effective_from
    duplicate_frame[effective_to_col] = effective_to
    duplicate_frame[available_at_col] = available_at
    duplicate_mask = duplicate_frame.duplicated(keep=False)
    if duplicate_mask.any():
        _add_issue(
            issues,
            severity="error",
            code="duplicate_pit_key",
            message="PIT dataset contains duplicate normalized bitemporal keys",
            count=int(duplicate_mask.sum()),
            sample=_safe_sample(
                work.loc[duplicate_mask], [*keys, effective_from_col, effective_to_col, available_at_col]
            ),
        )

    if trade_date_col:
        if trade_date_col not in work.columns:
            _add_issue(
                issues,
                severity="error",
                code="missing_trade_date_reference",
                message=f"missing PIT reference date column: {trade_date_col}",
                count=1,
            )
        else:
            trade_dates = parse_local_calendar_dates(work[trade_date_col])
            future = available_at.notna() & trade_dates.notna() & available_at.gt(trade_dates)
            if future.any():
                _add_issue(
                    issues,
                    severity="error",
                    code="future_available_at",
                    message=f"{available_at_col} must be <= {trade_date_col}",
                    count=int(future.sum()),
                    sample=_safe_sample(work.loc[future], [*keys, trade_date_col, available_at_col]),
                )

    sort_columns = [*keys, effective_from_col, available_at_col, effective_to_col]
    sorted_frame = work.assign(
        **{
            effective_from_col: effective_from,
            effective_to_col: effective_to,
            available_at_col: available_at,
            **normalized_keys,
        }
    ).sort_values(sort_columns, kind="mergesort")
    if not sorted_frame.index.equals(work.index):
        _add_issue(
            issues,
            severity="error",
            code="pit_rows_not_sorted",
            message="PIT dataset rows must be sorted by normalized key and effective dates",
            count=len(work),
            sample=_safe_sample(work, sort_columns),
        )
    return report


__all__ = ["check_pit_dataset_frame"]
