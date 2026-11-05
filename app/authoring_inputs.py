"""Inspect task inputs on the trusted host; disclose only field-level facts.

Statistics describe raw source rows in the requested window and resolved stock
universe, before warm-up and execution filtering. They never assert PIT quality
or that optional columns have already been loaded by a strategy.
"""

from __future__ import annotations

import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from strategies.authoring.fields import (
    BASE_INPUT_FIELDS,
    field_catalog_payload,
    field_definition,
    normalize_field_names,
)


def _identity(path: Path) -> tuple:
    paths = sorted(path.rglob("*.parquet"), key=lambda item: str(item).casefold()) if path.is_dir() else [path]
    return tuple((str(item), item.stat().st_size, item.stat().st_mtime_ns) for item in paths)


def inspect_task_inputs(*, cfg, request: dict, stock_codes=None, price_columns=()) -> dict:
    """Return facts or an explicit unavailable status, without private paths/errors."""
    backtest, panel = getattr(cfg, "backtest", None), getattr(cfg, "panel", None)
    start = str(request.get("start_date", request.get("start_time", getattr(backtest, "start_time", ""))))
    end = str(request.get("end_date", request.get("end_time", getattr(backtest, "end_time", ""))))
    configured_mode = getattr(getattr(cfg, "run", None), "run_mode", "curve")
    mode = request.get("run_mode", str(getattr(configured_mode, "value", configured_mode)))
    payload = {
        "version": "1",
        "status": "unavailable",
        "scope": "task_window_raw_source",
        "window": {"start_date": start, "end_date": end},
        "panel_source": str(getattr(panel, "source", "unknown")),
        "row_count": None,
        "stock_count": None,
        "fields": [],
        "reference_inputs": {"index": "not_inspected", "board": "not_inspected", "pit": "not_inspected"},
        "note": "原始数据窗口统计；不含预热区间，不证明发布时点合规或可成交。可选字段仍须在策略中声明。",
    }
    if mode == "single" or str(getattr(panel, "source", "")) != "parquet" or getattr(panel, "pit_snapshot_root", ""):
        payload["reason"] = "input_path_not_inspected"
        return payload
    try:
        from backtest.engine_batch_support import resolve_backtest_universe
        from data.market_panel import _resolve_panel_path
        from data.panel_contract import PANEL_CONTRACT

        path = _resolve_panel_path(None, cfg=cfg)
        before = _identity(path)
        PANEL_CONTRACT.validate_manifest(path, start_date=None, end_date=None, required_columns=list(BASE_INPUT_FIELDS))
        codes = resolve_backtest_universe(cfg=cfg, stock_code_list=stock_codes).stock_code_list
        facts = deepcopy(
            _scan_task(path, before, start=start, end=end, codes=tuple(codes), price_columns=tuple(price_columns))
        )
        if _identity(path) != before:
            payload["reason"] = "source_changed_during_inspection"
            return payload
        payload.update(facts)
        payload["status"] = "available" if facts["row_count"] else "empty"
        payload["universe_stock_count"] = len(codes)
    except Exception:
        # Configuration, paths, SQL errors and arbitrary exception strings must
        # never be forwarded into an external model's authoring context.
        payload["reason"] = "input_inspection_failed"
    return payload


@lru_cache(maxsize=4)
def _scan_task(path, source_identity, *, start, end, codes, price_columns):
    import numpy as np
    import pandas as pd
    import pyarrow as pa
    import pyarrow.dataset as ds

    from data.panel_contract import _coerce_trade_date_series

    dataset = ds.dataset(path, format="parquet")
    physical = set(dataset.schema.names)
    names = sorted(
        {item["name"] for item in field_catalog_payload()["fields"]}
        | {name for name in physical if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,119}", name)},
        key=str.casefold,
    )
    requested = set(BASE_INPUT_FIELDS) | set(normalize_field_names(price_columns))
    names = sorted(set(names) | requested, key=str.casefold)
    records = {}
    for name in names:
        definition = field_definition(name)
        present = name in physical
        records[name] = {
            "name": name,
            "unit": definition.unit if definition else "unknown",
            "dtype": str(dataset.schema.field(name).type) if present else None,
            "present": present,
            "requested": name in requested,
            "delivery": "requested" if name in requested else "requires_declaration",
            "non_null_count": 0 if present else None,
            "nonfinite_count": 0 if present else None,
            "first_valid_date": None,
            "last_valid_date": None,
        }
    columns = [name for name in names if name in physical]
    if not {"stock_code", "trade_date"} <= physical:
        raise ValueError("panel keys unavailable")
    selected_codes = set(codes)
    start_date, end_date = pd.Timestamp(start), pd.Timestamp(end)
    if start_date > end_date:
        raise ValueError("invalid task window")
    rows, stocks, first, last = 0, set(), None, None
    # Bounded batches avoid loading a second full panel just to describe inputs.
    date_type = dataset.schema.field("trade_date").type
    predicate = None
    if pa.types.is_timestamp(date_type) or pa.types.is_date(date_type):
        predicate = (ds.field("trade_date") >= pa.scalar(start_date.to_pydatetime(), type=date_type)) & (
            ds.field("trade_date") <= pa.scalar(end_date.to_pydatetime(), type=date_type)
        )
    for batch in dataset.scanner(columns=columns, filter=predicate, batch_size=65536, use_threads=False).to_batches():
        frame = batch.to_pandas()
        dates = _coerce_trade_date_series(frame["trade_date"])
        symbols = frame["stock_code"].astype(str).str.strip().str.upper()
        mask = symbols.isin(selected_codes) & dates.between(start_date, end_date)
        frame, dates = frame.loc[mask], dates.loc[mask]
        if frame.empty:
            continue
        rows += len(frame)
        stocks.update(symbols.loc[mask])
        earliest, latest = dates.min().strftime("%Y%m%d"), dates.max().strftime("%Y%m%d")
        first, last = min(first or earliest, earliest), max(last or latest, latest)
        for name in columns:
            record, values = records[name], frame[name]
            valid = values.notna()
            record["non_null_count"] += int(valid.sum())
            if pd.api.types.is_numeric_dtype(values):
                nonfinite = valid & ~np.isfinite(values)
                record["nonfinite_count"] += int(nonfinite.sum())
                valid &= ~nonfinite
            if valid.any():
                earliest = dates.loc[valid].min().strftime("%Y%m%d")
                latest = dates.loc[valid].max().strftime("%Y%m%d")
                record["first_valid_date"] = min(record["first_valid_date"] or earliest, earliest)
                record["last_valid_date"] = max(record["last_valid_date"] or latest, latest)
    for record in records.values():
        record["null_count"] = rows - record["non_null_count"] if record["present"] else None
        record["usable_count"] = record["non_null_count"] - record["nonfinite_count"] if record["present"] else None
        record["availability"] = (
            "absent"
            if not record["present"]
            else "empty"
            if not rows
            else "all_missing"
            if not record["usable_count"]
            else "complete"
            if record["usable_count"] == rows
            else "partial"
        )
    return {
        "row_count": rows,
        "stock_count": len(stocks),
        "first_date": first,
        "last_date": last,
        "fields": list(records.values()),
    }


def configured_task_inputs(request: dict) -> dict:
    """Inspect the configured local panel with the task's public window/mode."""
    from config import get_config

    return inspect_task_inputs(cfg=get_config(), request=request)


def project_input_inventory(value: object) -> dict:
    """Allowlist persisted statistics before returning them to a model or user."""
    if not isinstance(value, dict):
        return {"status": "not_inspected"}
    status = value.get("status")
    if status not in {"available", "empty", "unavailable", "not_inspected"}:
        return {"status": "not_inspected"}
    out = {"status": status, "scope": "task_window_raw_source"}
    if value.get("reason") in {
        "input_path_not_inspected",
        "input_inspection_failed",
        "source_changed_during_inspection",
    }:
        out["reason"] = value["reason"]
    for key in ("row_count", "stock_count", "universe_stock_count"):
        item = value.get(key)
        out[key] = item if type(item) is int and item >= 0 else None
    for key in ("first_date", "last_date"):
        item = value.get(key)
        out[key] = item if isinstance(item, str) and re.fullmatch(r"\d{8}", item) else None
    window = value.get("window")
    out["window"] = {
        key: item
        for key, item in (window.items() if isinstance(window, dict) else ())
        if key in {"start_date", "end_date"} and isinstance(item, str) and re.fullmatch(r"\d{8}", item)
    }
    out["fields"] = []
    incoming = value.get("fields")
    for record in incoming[:256] if isinstance(incoming, list) else ():
        if (
            not isinstance(record, dict)
            or not isinstance(record.get("name"), str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,119}", record["name"])
        ):
            continue
        definition = field_definition(record["name"])
        clean = {"name": record["name"], "unit": definition.unit if definition else "unknown"}
        dtype = record.get("dtype")
        clean["dtype"] = dtype if isinstance(dtype, str) and re.fullmatch(r"[a-zA-Z0-9_\[\],= ]{1,80}", dtype) else None
        for key in ("present", "requested"):
            clean[key] = record.get(key) is True
        for key in ("non_null_count", "null_count", "nonfinite_count", "usable_count"):
            item = record.get(key)
            clean[key] = item if type(item) is int and item >= 0 else None
        for key in ("first_valid_date", "last_valid_date"):
            item = record.get(key)
            clean[key] = item if isinstance(item, str) and re.fullmatch(r"\d{8}", item) else None
        clean["availability"] = (
            record.get("availability")
            if record.get("availability") in {"absent", "empty", "all_missing", "complete", "partial"}
            else "not_inspected"
        )
        clean["delivery"] = "requested" if clean["requested"] else "requires_declaration"
        out["fields"].append(clean)
    return out
