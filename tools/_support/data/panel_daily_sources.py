"""Validated, paginated daily TuShare transport used by every stock update mode."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from core.exceptions import DataSourceError, DataValidationError
from core.research_identity import stable_hash

STOCK_PRICE_FIRST_DATE = "19901219"
RAW_FIELDS = (
    "pre_close",
    "adj_factor",
    "stock_name",
    "up_limit",
    "down_limit",
    "net_mf_amount",
    "float_share",
    "total_share",
)
DEFAULT_STOCK_COLUMNS = (
    "trade_date",
    "stock_code",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    *RAW_FIELDS,
    "stock_name_source",
)
FIELD_SOURCES = {
    **{name: {"interface": "daily", "unit": "CNY"} for name in ("open", "high", "low", "close", "pre_close")},
    "volume": {"interface": "daily", "source_unit": "hundred_shares", "unit": "share", "import_multiplier": 100},
    "amount": {"interface": "daily", "unit": "CNY_thousand"},
    "adj_factor": {"interface": "adj_factor", "unit": "dimensionless"},
    "stock_name": {"interface": "namechange", "unit": "text"},
    "up_limit": {"interface": "stk_limit", "unit": "CNY"},
    "down_limit": {"interface": "stk_limit", "unit": "CNY"},
    "net_mf_amount": {"interface": "moneyflow", "unit": "CNY_ten_thousand"},
    "float_share": {"interface": "daily_basic", "unit": "ten_thousand_shares"},
    "total_share": {"interface": "daily_basic", "unit": "ten_thousand_shares"},
}


@dataclass(frozen=True)
class Endpoint:
    fields: tuple[str, ...]
    page_size: int
    first_date: str = STOCK_PRICE_FIRST_DATE
    keys: tuple[str, ...] = ("ts_code", "trade_date")


ENDPOINTS = {
    "daily": Endpoint(("ts_code", "trade_date", "open", "high", "low", "close", "pre_close", "vol", "amount"), 6000),
    "adj_factor": Endpoint(("ts_code", "trade_date", "adj_factor"), 6000),
    "stk_limit": Endpoint(("ts_code", "trade_date", "up_limit", "down_limit"), 5800, "20070104"),
    "moneyflow": Endpoint(("ts_code", "trade_date", "net_mf_amount"), 6000, "20100104"),
    "daily_basic": Endpoint(("ts_code", "trade_date", "float_share", "total_share"), 6000, "19990104"),
    "namechange": Endpoint(
        ("ts_code", "name", "start_date", "end_date", "ann_date", "change_reason"),
        5000,
        keys=("ts_code", "start_date", "end_date", "ann_date", "name"),
    ),
    "stock_basic": Endpoint(
        (
            "ts_code",
            "symbol",
            "name",
            "area",
            "industry",
            "market",
            "exchange",
            "list_status",
            "list_date",
            "delist_date",
        ),
        6000,
        keys=("ts_code",),
    ),
}


def inconsistent_ohlc_mask(frame: pd.DataFrame) -> pd.Series:
    ohlc = frame[["open", "high", "low", "close"]]
    return frame["vol"].gt(0) & (frame["high"].lt(ohlc.max(axis=1) - 1e-8) | frame["low"].gt(ohlc.min(axis=1) + 1e-8))


def normalize_response(raw: pd.DataFrame, *, endpoint: str, query: dict) -> pd.DataFrame:
    spec = ENDPOINTS[endpoint]
    missing = sorted(set(spec.fields) - set(raw.columns), key=str.casefold)
    if missing:
        raise DataValidationError(f"{endpoint} response missing fields: {missing}")
    out = raw.loc[:, spec.fields].copy()
    out["ts_code"] = out["ts_code"].astype("string").str.strip().str.upper()
    # TuShare retains historical identities such as T600018.SH when a numeric
    # code has been reused. Never strip the prefix and merge two securities.
    code_pattern = r"[A-Z]?\d{5,6}\.(SH|SZ|BJ)" if endpoint in {"stock_basic", "namechange"} else r"T?\d{6}\.(SH|SZ|BJ)"
    if not out["ts_code"].str.fullmatch(code_pattern, na=False).all():
        raise DataValidationError(f"{endpoint} response contains invalid stock codes")
    for name in ("trade_date", "start_date", "end_date", "ann_date", "list_date", "delist_date"):
        if name not in out:
            continue
        values = out[name].replace("", None).astype("string")
        dates = pd.to_datetime(values, format="%Y%m%d", errors="coerce")
        if (values.notna() & dates.isna()).any():
            raise DataValidationError(f"{endpoint} response contains invalid {name}")
        out[name] = dates.dt.strftime("%Y%m%d").astype("string")
    if "trade_date" in query and not out["trade_date"].eq(query["trade_date"]).all():
        raise DataValidationError(f"{endpoint} response contains out-of-range trade dates")
    if query.get("ts_code") and not out["ts_code"].eq(query["ts_code"]).all():
        raise DataValidationError(f"{endpoint} response contains an unrequested stock")
    for field in (
        "open",
        "high",
        "low",
        "close",
        "pre_close",
        "vol",
        "amount",
        "adj_factor",
        "up_limit",
        "down_limit",
        "net_mf_amount",
        "float_share",
        "total_share",
    ):
        if field not in out:
            continue
        try:
            values = pd.to_numeric(out[field], errors="raise").astype("float64")
        except (ValueError, TypeError) as exc:
            raise DataValidationError(f"{endpoint}.{field} is not numeric") from exc
        if np.isinf(values.to_numpy()).any():
            raise DataValidationError(f"{endpoint}.{field} contains infinity")
        if field != "net_mf_amount" and values.lt(0).any():
            raise DataValidationError(f"{endpoint}.{field} contains negative values")
        if field in {"adj_factor", "pre_close"} and values.le(0).any():
            raise DataValidationError(f"{endpoint}.{field} must be positive or missing")
        out[field] = values
    if endpoint == "stk_limit" and out["up_limit"].lt(out["down_limit"]).any():
        raise DataValidationError("stk_limit upper price is below lower price")
    if endpoint == "daily":
        ohlc = out[["open", "high", "low", "close"]]
        if not np.isfinite(ohlc.to_numpy()).all() or out["vol"].isna().any():
            raise DataValidationError("daily response contains invalid required OHLCV values")
        traded = out["vol"].gt(0)
        if (traded & ohlc.le(0).any(axis=1)).any():
            raise DataValidationError("daily response contains non-positive traded OHLC prices")
        invalid = inconsistent_ohlc_mask(out)
        if invalid.any():
            samples = (
                out.loc[invalid, ["ts_code", "trade_date", "open", "high", "low", "close", "vol"]]
                .head(3)
                .to_dict("records")
            )
            print(
                f"[PANEL_DATA_WARN] daily inconsistent OHLC; retained original rows and prices; "
                f"count={int(invalid.sum())} samples={samples}",
                file=sys.stderr,
                flush=True,
            )
    if out.duplicated(list(spec.keys)).any():
        raise DataValidationError(f"{endpoint} response contains duplicate keys")
    return out


def fetch_endpoint(request: Callable, endpoint: str, *, max_pages: int = 100, **query) -> tuple[pd.DataFrame, dict]:
    """Finish pagination, or fail without declaring the query complete.

    The bounded pages are a *single date*, not the full history. An ignored
    offset is detected by repeated keys, including for the 5800-row limit API.
    """
    spec = ENDPOINTS[endpoint]
    pages: list[pd.DataFrame] = []
    seen: set[tuple] = set()
    query = {k: v for k, v in query.items() if v is not None}
    for number in range(max_pages):
        raw = request(
            endpoint, **query, fields=",".join(spec.fields), limit=spec.page_size, offset=number * spec.page_size
        )
        if raw is None or not isinstance(raw, pd.DataFrame):
            raise DataSourceError(f"{endpoint} returned no tabular response")
        if raw.empty:
            break
        if len(raw) > spec.page_size:
            raise DataValidationError(f"{endpoint} exceeded its registered page size")
        page = normalize_response(raw, endpoint=endpoint, query=query)
        keys = set(page.loc[:, spec.keys].fillna("").itertuples(index=False, name=None))
        if seen.intersection(keys):
            raise DataValidationError(f"{endpoint} pagination repeats keys; offset may be unsupported")
        seen.update(keys)
        pages.append(page)
        if len(page) < spec.page_size:
            break
    else:
        raise DataValidationError(f"{endpoint} pagination did not reach a terminal page")
    frame = pd.concat(pages, ignore_index=True) if pages else pd.DataFrame(columns=spec.fields)
    if not frame.empty:
        frame = frame.sort_values(list(spec.keys), kind="mergesort", na_position="last").reset_index(drop=True)
    identity = stable_hash({"endpoint": endpoint, "query": query, "records": frame.fillna("").to_dict("records")})
    return frame, {
        "endpoint": endpoint,
        "query": query,
        "fields": list(spec.fields),
        "page_size": spec.page_size,
        "pages": number + 1,
        "pagination_terminal": True,
        "rows": len(frame),
        "source_content_id": identity,
        "request_status": "complete",
    }
