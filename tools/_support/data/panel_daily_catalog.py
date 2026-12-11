"""Latest security catalog maintenance; it never defines historical eligibility."""

from __future__ import annotations

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from core.frames.normalizers import parse_local_calendar_dates


def merge_security_catalog(old: pd.DataFrame, responses: list[pd.DataFrame], *, panel_codes=()) -> pd.DataFrame:
    old = old.rename(columns={"ts_code": "stock_code", "name": "stock_name"}).copy()
    nonempty = [frame for frame in responses if not frame.empty]
    new = (pd.concat(nonempty, ignore_index=True) if nonempty else responses[0].iloc[:0].copy()).rename(
        columns={"ts_code": "stock_code", "name": "stock_name"}
    )
    for frame in (old, new):
        if "stock_code" not in frame:
            frame["stock_code"] = pd.Series(dtype="string")
        frame["stock_code"] = frame["stock_code"].astype("string").str.strip().str.upper()
        if frame["stock_code"].isna().any() or frame.duplicated("stock_code").any():
            raise DataValidationError("security catalog has missing/duplicate codes across L/D/P")
        for column in frame.columns:
            if column != "stock_code":
                frame[column] = frame[column].replace("", pd.NA)
    result = new.set_index("stock_code").combine_first(old.set_index("stock_code"))
    codes = sorted(set(result.index) | {str(code).strip().upper() for code in panel_codes}, key=str.casefold)
    result = result.reindex(codes)
    verified_codes = set(new["stock_code"])
    result["metadata_status"] = ["verified" if code in verified_codes else "pending" for code in codes]
    if "stock_name" not in result:
        result["stock_name"] = pd.NA
    return result.rename_axis("stock_code").reset_index()


def refresh_security_catalog(fetch, old: pd.DataFrame, *, panel_codes=()) -> tuple[pd.DataFrame, dict]:
    responses = []
    records = []
    try:
        for status in ("L", "D", "P"):
            frame, record = fetch("stock_basic", {"list_status": status}, force=True)
            if status in {"L", "D"} and frame.empty:
                raise DataSourceError(f"stock_basic {status} unexpectedly empty")
            if not frame.empty and not frame["list_status"].eq(status).all():
                raise DataValidationError("stock_basic status disagrees with request")
            responses.append(frame)
            records.append(record)
    except DataSourceError as exc:
        if old.empty:
            raise
        # A partially refreshed lifecycle table must not look current.
        return old.copy(), {"status": "stale", "message": str(exc), "responses": records}
    return merge_security_catalog(old, responses, panel_codes=panel_codes), {
        "status": "refreshed",
        "responses": records,
    }


def fetch_trade_calendar(request, *, start: str, end: str, exchange: str = "SSE") -> pd.DataFrame:
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    if first > last:
        raise DataValidationError("trade calendar range is reversed")
    parts = []
    for year in range(first.year, last.year + 1):
        lower = max(first, pd.Timestamp(year=year, month=1, day=1)).strftime("%Y%m%d")
        upper = min(last, pd.Timestamp(year=year, month=12, day=31)).strftime("%Y%m%d")
        frame = request(
            "trade_cal",
            exchange=exchange or "SSE",
            start_date=lower,
            end_date=upper,
            is_open="1",
            fields="exchange,cal_date,is_open,pretrade_date",
        )
        if not isinstance(frame, pd.DataFrame):
            raise DataSourceError("trade calendar response is invalid")
        if frame.empty:
            continue
        if "cal_date" not in frame:
            raise DataValidationError("trade calendar is missing cal_date")
        dates = parse_local_calendar_dates(frame["cal_date"])
        if dates.isna().any():
            raise DataValidationError("trade calendar contains invalid dates")
        out = frame.assign(cal_date=dates.dt.strftime("%Y%m%d"))
        if not out["cal_date"].between(lower, upper).all():
            raise DataValidationError("trade calendar contains out-of-range dates")
        if "is_open" in out:
            out = out.loc[pd.to_numeric(out["is_open"], errors="coerce").eq(1)]
        if not out.empty:
            parts.append(out)
    if not parts:
        raise DataSourceError("trade calendar response is empty")
    calendar = pd.concat(parts, ignore_index=True).sort_values("cal_date", kind="mergesort")
    calendar = calendar.drop_duplicates("cal_date").reset_index(drop=True)
    if "pretrade_date" in calendar:
        preceding = parse_local_calendar_dates(calendar["pretrade_date"]).dt.strftime("%Y%m%d")
        expected = calendar["cal_date"].shift()
        if (preceding.notna() & expected.notna() & preceding.ne(expected)).any():
            raise DataValidationError("trade calendar contains a gap between open dates")
    return calendar
