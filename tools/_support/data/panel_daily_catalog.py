"""Latest security catalog maintenance; it never defines historical eligibility."""

from __future__ import annotations

import pandas as pd

from core.exceptions import DataSourceError, DataValidationError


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
    frame = request(
        "trade_cal",
        exchange=exchange or "SSE",
        start_date=start,
        end_date=end,
        is_open="1",
        fields="exchange,cal_date,is_open,pretrade_date",
    )
    if not isinstance(frame, pd.DataFrame) or frame.empty or "cal_date" not in frame:
        raise DataSourceError("trade calendar response is empty")
    out = frame.copy()
    dates = pd.to_datetime(out["cal_date"], format="%Y%m%d", errors="coerce")
    if dates.isna().any():
        raise DataValidationError("trade calendar contains invalid dates")
    out["cal_date"] = dates.dt.strftime("%Y%m%d")
    if out["cal_date"].lt(start).any() or out["cal_date"].gt(end).any():
        raise DataValidationError("trade calendar contains out-of-range dates")
    if "is_open" in out:
        out = out.loc[out["is_open"].astype(str).eq("1")]
    return out.drop_duplicates("cal_date").sort_values("cal_date", kind="mergesort").reset_index(drop=True)
