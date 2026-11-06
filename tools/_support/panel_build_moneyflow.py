"""Raw daily vendor-field transport; no strategy features are computed here."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

from core.exceptions import DataSourceError, DataValidationError

MONEYFLOW_FIELD = "net_mf_amount"
FLOAT_SHARE_FIELD = "float_share"
TOTAL_SHARE_FIELD = "total_share"
RAW_DAILY_FIELDS = {
    MONEYFLOW_FIELD: ("moneyflow", "CNY_ten_thousand"),
    FLOAT_SHARE_FIELD: ("daily_basic", "ten_thousand_shares"),
    TOTAL_SHARE_FIELD: ("daily_basic", "ten_thousand_shares"),
}


def normalize_raw_field(frame: pd.DataFrame, *, field: str, trade_date: str | None = None) -> pd.DataFrame:
    if field not in RAW_DAILY_FIELDS:
        raise DataValidationError("unsupported raw daily field")
    columns = ["ts_code", "trade_date", field]
    if not isinstance(frame, pd.DataFrame) or any(column not in frame for column in columns):
        raise DataValidationError(f"{field} response is missing required raw fields")
    out = frame.loc[:, columns].copy()
    out["ts_code"] = out["ts_code"].astype(str).str.strip().str.upper()
    out["trade_date"] = out["trade_date"].astype(str)
    valid_codes = out["ts_code"].str.fullmatch(r"\d{6}\.(SH|SZ|BJ)")
    dates = pd.to_datetime(out["trade_date"], format="%Y%m%d", errors="coerce")
    if not valid_codes.all() or dates.isna().any():
        raise DataValidationError(f"{field} response contains invalid keys")
    if trade_date is not None and not out["trade_date"].eq(trade_date).all():
        raise DataValidationError(f"{field} response contains a different trade date")
    if out.duplicated(["ts_code", "trade_date"]).any():
        raise DataValidationError(f"{field} response contains duplicate keys")
    try:
        out[field] = pd.to_numeric(out[field], errors="raise").astype(float)
    except (TypeError, ValueError) as exc:
        raise DataValidationError(f"{field} raw values are not numeric") from exc
    if np.isinf(out[field].to_numpy()).any():
        raise DataValidationError(f"{field} raw values contain infinity")
    if field in {FLOAT_SHARE_FIELD, TOTAL_SHARE_FIELD} and out[field].lt(0).any():
        raise DataValidationError(f"{field} raw values cannot be negative")
    return out


def fetch_raw_field(
    request: Callable[..., pd.DataFrame],
    *,
    field: str,
    trade_date: str | None = None,
    stock_code: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    allow_empty: bool = False,
    page_size: int = 6000,
) -> pd.DataFrame:
    if field not in RAW_DAILY_FIELDS:
        raise DataValidationError("unsupported raw daily field")
    query = {"fields": f"ts_code,trade_date,{field}"}
    if trade_date is not None:
        query["trade_date"] = trade_date
    else:
        query.update(ts_code=stock_code, start_date=start_date, end_date=end_date)
    pages = []
    seen = set()
    for page_number in range(20):
        raw = request(**query, limit=page_size, offset=page_number * page_size)
        if raw is None or (isinstance(raw, pd.DataFrame) and raw.empty):
            break
        page = normalize_raw_field(raw, field=field, trade_date=trade_date)
        if stock_code is not None and not page["ts_code"].eq(stock_code).all():
            raise DataValidationError(f"{field} response contains a different stock")
        if start_date and page["trade_date"].lt(start_date).any():
            raise DataValidationError(f"{field} response predates the requested range")
        if end_date and page["trade_date"].gt(end_date).any():
            raise DataValidationError(f"{field} response exceeds the requested range")
        keys = set(zip(page["ts_code"], page["trade_date"]))
        if seen.intersection(keys):
            raise DataValidationError(f"{field} pagination repeats keys")
        seen.update(keys)
        pages.append(page)
        if len(page) < page_size:
            break
    else:
        raise DataValidationError(f"{field} pagination exceeded its bounded page count")
    if not pages:
        if not allow_empty:
            raise DataSourceError(f"{field} response is empty for a requested trading day")
        return pd.DataFrame(columns=["ts_code", "trade_date", field])
    return pd.concat(pages, ignore_index=True)


def attach_raw_field(prices: pd.DataFrame, raw: pd.DataFrame, *, field: str) -> pd.DataFrame:
    """Align raw values without changing any original key, price, dtype or row order."""
    if field not in RAW_DAILY_FIELDS:
        raise DataValidationError("unsupported raw daily field")
    out = prices.copy()
    if out.empty:
        out[field] = pd.Series(index=out.index, dtype=float)
        return out
    codes = out["ts_code"] if "ts_code" in out else out["stock_code"]
    dates = pd.to_datetime(out["trade_date"].astype(str), format="mixed", errors="raise").dt.strftime("%Y%m%d")
    keys = pd.MultiIndex.from_arrays([codes.astype(str).str.strip().str.upper(), dates])
    normalized = normalize_raw_field(raw, field=field)
    values = normalized.set_index(["ts_code", "trade_date"])[field]
    out[field] = values.reindex(keys).to_numpy(dtype=float)
    return out


def normalize_moneyflow(frame: pd.DataFrame, *, trade_date: str | None = None) -> pd.DataFrame:
    return normalize_raw_field(frame, field=MONEYFLOW_FIELD, trade_date=trade_date)


def fetch_moneyflow(request: Callable[..., pd.DataFrame], **query) -> pd.DataFrame:
    return fetch_raw_field(request, field=MONEYFLOW_FIELD, **query)


def attach_moneyflow(prices: pd.DataFrame, moneyflow: pd.DataFrame) -> pd.DataFrame:
    return attach_raw_field(prices, moneyflow, field=MONEYFLOW_FIELD)
