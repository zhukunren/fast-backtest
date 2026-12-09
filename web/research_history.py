"""Read-only, generation-pinned research views. Never activate a generation."""

from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any

from backtest.artifacts import ArtifactGenerationError
from web.cache_generation import (
    WebCacheSnapshot,
    list_web_cache_generations,
    resolve_current_web_cache,
    resolve_web_cache_generation,
)
from web.cache_payload_contracts import meta_status


def read_artifact(snapshot: WebCacheSnapshot, filename: str) -> dict[str, Any]:
    try:
        path = snapshot.artifact_path(filename)
    except (ArtifactGenerationError, KeyError):
        return {}
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parameters(meta: dict[str, Any]) -> dict[str, Any]:
    identity = _mapping(meta.get("evaluation_identity"))
    config = _mapping(identity.get("resolved_config")) or _mapping(meta.get("config"))
    # Public research inputs only. Never expose DB, filesystem or credential settings.
    sections = ("backtest", "portfolio", "transaction_cost", "trade_constraints", "fixed_rebalance")
    parameters = {
        f"{section}.{key}": value
        for section in sections
        for key, value in sorted(_mapping(config.get(section)).items())
        if isinstance(value, (str, int, float, bool, list)) or value is None
    }
    for section in ("risk_control", "execution_policy"):
        for key, value in sorted(_mapping(meta.get(section)).items()):
            if isinstance(value, (str, int, float, bool, list)) or value is None:
                parameters[f"{section}.{key}"] = value
    return parameters


def generation_summary(snapshot: WebCacheSnapshot) -> dict[str, Any]:
    meta = read_artifact(snapshot, "meta.json")
    identity = _mapping(meta.get("evaluation_identity"))
    strategy = _mapping(identity.get("strategy"))
    curve = read_artifact(snapshot, "net_value.json")
    dates = curve.get("dates", [])
    values = curve.get("net_value", [])
    usable = (
        meta_status(meta) in ("", "ok", "success", "completed")
        and len(dates) >= 2
        and len(dates) == len(values)
        and all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in values)
    )
    return {
        "generation_id": snapshot.generation_id,
        "timestamp": str(meta.get("timestamp") or ""),
        "run_id": str(meta.get("run_id") or ""),
        "status": "available" if usable else "unavailable",
        "start": str(dates[0]) if dates else "",
        "end": str(dates[-1]) if dates else "",
        "source_hash": _mapping(strategy.get("source")).get("sha256") or "",
        "data_hash": identity.get("data_manifest_hash") or _mapping(identity.get("provenance")).get("data_hash") or "",
        "engine": _parameters(meta).get("portfolio.engine", ""),
        "parameters": _parameters(meta),
    }


def list_history(directory: Path) -> dict[str, Any]:
    try:
        current = resolve_current_web_cache(directory).generation_id
    except ArtifactGenerationError:
        current = ""
    items = []
    invalid_count = 0
    for generation_id in list_web_cache_generations(directory):
        try:
            items.append(generation_summary(resolve_web_cache_generation(directory, generation_id)))
        except (ArtifactGenerationError, OSError, ValueError, TypeError):
            invalid_count += 1
    items.sort(key=lambda item: (item["timestamp"], item["generation_id"]), reverse=True)
    return {"current": current, "items": items, "invalid_count": invalid_count}


def history_detail(directory: Path, generation_id: str) -> dict[str, Any]:
    snapshot = resolve_web_cache_generation(directory, generation_id)
    summary = generation_summary(snapshot)
    return {**summary, "curve": read_artifact(snapshot, "net_value.json") if summary["status"] == "available" else None}


def parse_date(value: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    return date.fromisoformat(value)


def validate_stock_request(symbol: str, start: str, end: str) -> None:
    if not re.fullmatch(r"\d{6}\.(SZ|SH|BJ)", symbol):
        raise ValueError("股票代码格式无效")
    first, last = parse_date(start), parse_date(end)
    if not 0 <= (last - first).days <= 3660:
        raise ValueError("请选择起止有序、最长十年的行情区间")


def stock_executions(snapshot: WebCacheSnapshot, symbol: str, start: str, end: str) -> list[dict[str, Any]]:
    payload = read_artifact(snapshot, "trades.json")
    records = payload.get("execution_records") or []
    result = []
    for row in records:
        if not isinstance(row, dict) or str(row.get("股票代码") or "").upper() != symbol:
            continue
        day = str(row.get("日期") or "")[:10]
        if not start <= day <= end or row.get("方向") not in ("买入", "卖出"):
            continue
        price, shares = row.get("成交价"), row.get("股数")
        if not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            continue
        result.append(
            {
                "date": day,
                "side": "buy" if row["方向"] == "买入" else "sell",
                "price": price,
                "shares": shares,
                "source": str(row.get("来源") or "策略"),
            }
        )
    return sorted(result, key=lambda item: item["date"])


def load_stock_prices(symbol: str, start: str, end: str) -> dict[str, Any]:
    from config import get_config
    from data.market_panel import read_price_panel_from_parquet, resolve_panel_path
    from data.panel_contract import PANEL_CONTRACT

    cfg = get_config()
    path = resolve_panel_path(None, cfg=cfg)
    manifest = PANEL_CONTRACT.load_manifest(path) or {}
    panel = read_price_panel_from_parquet(
        [symbol],
        start_date=start.replace("-", ""),
        end_date=end.replace("-", ""),
        columns=["stock_code", "trade_date", "open", "high", "low", "close", "volume"],
        path=path,
        cfg=cfg,
    )
    bars = []
    for row in panel.sort_values("trade_date").itertuples(index=False):
        values = [float(getattr(row, key)) for key in ("open", "close", "low", "high", "volume")]
        if not all(math.isfinite(value) for value in values) or min(values[:4]) <= 0:
            continue
        bars.append({"date": row.trade_date.strftime("%Y-%m-%d"), "ohlc": values[:4], "volume": values[4]})
    return {
        "bars": bars,
        "price_adjustment": str(manifest.get("price_adjustment") or "unknown"),
        "data_as_of": str(manifest.get("max_trade_date") or ""),
        "data_hash": str(manifest.get("canonical_manifest_sha256") or ""),
    }
