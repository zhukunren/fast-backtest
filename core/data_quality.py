"""Lightweight data quality checks for price DataFrames."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from core.constants import COL_STOCK_CODE, COL_TRADE_DATE


DATA_QUALITY_REPORT_SCHEMA_VERSION = 1
PRICE_REQUIRED_COLUMNS = (COL_TRADE_DATE, COL_STOCK_CODE, "open", "high", "low", "close")


@dataclass(slots=True)
class DataQualityIssue:
    severity: str
    code: str
    message: str
    count: int = 0
    sample: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "count": int(self.count),
            "sample": self.sample,
        }


@dataclass(slots=True)
class DataQualityReport:
    dataset_type: str
    source: str
    row_count: int
    column_count: int
    issues: list[DataQualityIssue] = field(default_factory=list)
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def ok(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_type": "data_quality_report",
            "schema_version": DATA_QUALITY_REPORT_SCHEMA_VERSION,
            "generated_at": self.generated_at,
            "dataset_type": self.dataset_type,
            "source": self.source,
            "ok": self.ok,
            "row_count": int(self.row_count),
            "column_count": int(self.column_count),
            "issues": [issue.to_dict() for issue in self.issues],
        }


def _safe_sample(df: pd.DataFrame, columns: Iterable[str], *, limit: int = 5) -> list[dict[str, Any]]:
    safe_columns = [col for col in columns if col in df.columns]
    if not safe_columns:
        safe_columns = list(df.columns[: min(len(df.columns), 6)])
    payload = df.loc[:, safe_columns].head(limit).copy()
    for col in payload.columns:
        if pd.api.types.is_datetime64_any_dtype(payload[col]):
            payload[col] = payload[col].dt.strftime("%Y-%m-%d")
    return payload.astype(object).where(pd.notna(payload), None).to_dict(orient="records")


def _add_issue(
    issues: list[DataQualityIssue],
    *,
    severity: str,
    code: str,
    message: str,
    count: int = 0,
    sample: list[dict[str, Any]] | None = None,
) -> None:
    issues.append(
        DataQualityIssue(
            severity=str(severity),
            code=str(code),
            message=str(message),
            count=int(count or 0),
            sample=list(sample or []),
        )
    )


def check_price_frame_quality(
    df: pd.DataFrame,
    *,
    source: str = "",
    stock_code: str | None = None,
    max_abs_daily_return: float = 0.5,
) -> DataQualityReport:
    issues: list[DataQualityIssue] = []
    report = DataQualityReport(
        dataset_type="price_frame",
        source=str(source or stock_code or "unknown"),
        row_count=int(len(df)) if isinstance(df, pd.DataFrame) else 0,
        column_count=int(len(df.columns)) if isinstance(df, pd.DataFrame) else 0,
        issues=issues,
    )
    if not isinstance(df, pd.DataFrame) or df.empty:
        _add_issue(issues, severity="error", code="empty_frame", message="price frame is empty")
        return report

    missing = [col for col in PRICE_REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        _add_issue(
            issues,
            severity="error",
            code="missing_required_columns",
            message=f"missing required columns: {missing}",
            count=len(missing),
        )
        return report

    work = df.copy()
    trade_dates = pd.to_datetime(work[COL_TRADE_DATE], errors="coerce")
    bad_dates = trade_dates.isna()
    if bad_dates.any():
        bad_rows = work.loc[bad_dates]
        _add_issue(
            issues,
            severity="error",
            code="invalid_trade_date",
            message="trade_date contains invalid values",
            count=int(bad_dates.sum()),
            sample=_safe_sample(bad_rows, [COL_TRADE_DATE, COL_STOCK_CODE]),
        )
    if trade_dates.notna().any() and not trade_dates.dropna().is_monotonic_increasing:
        _add_issue(
            issues,
            severity="error",
            code="trade_date_not_sorted",
            message="trade_date must be sorted before shift or rolling operations",
            count=int(len(work)),
            sample=_safe_sample(work, [COL_TRADE_DATE, COL_STOCK_CODE]),
        )

    duplicate_mask = trade_dates.duplicated(keep=False)
    if duplicate_mask.any():
        duplicate_rows = work.loc[duplicate_mask]
        _add_issue(
            issues,
            severity="error",
            code="duplicate_trade_date",
            message="trade_date contains duplicate rows",
            count=int(duplicate_mask.sum()),
            sample=_safe_sample(duplicate_rows, [COL_TRADE_DATE, COL_STOCK_CODE]),
        )

    numeric_cols = ["open", "high", "low", "close"]
    for col in numeric_cols:
        numeric = pd.to_numeric(work[col], errors="coerce")
        missing_mask = numeric.isna()
        if missing_mask.any():
            _add_issue(
                issues,
                severity="error",
                code=f"{col}_missing_or_invalid",
                message=f"{col} contains missing or non-numeric values",
                count=int(missing_mask.sum()),
                sample=_safe_sample(work.loc[missing_mask], [COL_TRADE_DATE, COL_STOCK_CODE, col]),
            )
        non_positive = numeric <= 0
        if non_positive.any():
            _add_issue(
                issues,
                severity="error",
                code=f"{col}_non_positive",
                message=f"{col} contains non-positive values",
                count=int(non_positive.sum()),
                sample=_safe_sample(work.loc[non_positive], [COL_TRADE_DATE, COL_STOCK_CODE, col]),
            )
        work[col] = numeric

    ohlc_bad = (
        (work["high"] < work[["open", "close", "low"]].max(axis=1))
        | (work["low"] > work[["open", "close", "high"]].min(axis=1))
    )
    if ohlc_bad.any():
        _add_issue(
            issues,
            severity="error",
            code="ohlc_inconsistent",
            message="OHLC relationship is inconsistent",
            count=int(ohlc_bad.sum()),
            sample=_safe_sample(work.loc[ohlc_bad], [COL_TRADE_DATE, COL_STOCK_CODE, "open", "high", "low", "close"]),
        )

    if "volume" in work.columns:
        volume = pd.to_numeric(work["volume"], errors="coerce")
        bad_volume = volume.isna() | (volume < 0)
        if bad_volume.any():
            _add_issue(
                issues,
                severity="warning",
                code="volume_missing_or_negative",
                message="volume contains missing or negative values",
                count=int(bad_volume.sum()),
                sample=_safe_sample(work.loc[bad_volume], [COL_TRADE_DATE, COL_STOCK_CODE, "volume"]),
            )

    returns = work["close"].pct_change()
    extreme = returns.abs() > float(max_abs_daily_return)
    if extreme.any():
        _add_issue(
            issues,
            severity="warning",
            code="extreme_close_return",
            message=f"absolute close-to-close return exceeds {float(max_abs_daily_return):.2%}",
            count=int(extreme.sum()),
            sample=_safe_sample(work.loc[extreme], [COL_TRADE_DATE, COL_STOCK_CODE, "close"]),
        )
    return report


def write_data_quality_report(path: Path | str, report: DataQualityReport) -> Path:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return out_path


__all__ = [
    "DATA_QUALITY_REPORT_SCHEMA_VERSION",
    "PRICE_REQUIRED_COLUMNS",
    "DataQualityIssue",
    "DataQualityReport",
    "check_price_frame_quality",
    "write_data_quality_report",
]
