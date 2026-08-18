"""Cached curve, timing, trade, and holding readers for the web library."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

from config import apply_config_overrides, get_config, session_config_scope
from data.tushare_client import configure_tushare_client
from web.cache_generation import WebCacheSnapshot
from web.library_catalog import (
    _cache_compatible_with_config,
    _read_cached_meta,
    _resolve_library_cache_snapshot,
    _snapshot_artifact_path,
)
from web.library_metadata import (
    LIBRARY_ROOT,
    _BENCHMARK_DISPLAY_CODE,
    _BENCHMARK_NAME,
    _BENCHMARK_SOURCE_CODES,
    _extract_strategy_meta,
    _is_local_strategy_module,
    _parse_int_text,
    _parse_strategy_config,
    _pick_strategy_meta,
    _relative_source_path,
    _resolve_library_strategy_file,
    _resolve_module_file,
)

def _read_benchmark_daily(
    symbol_code: str,
    trade_dates: list[str],
    *,
    start_date: str,
    end_date: str,
):
    import pandas as pd

    request_df = pd.DataFrame({
        "trade_date": pd.to_datetime(trade_dates, errors="coerce"),
    })

    try:
        from data.timing_readers import read_index_for_timing

        return read_index_for_timing(
            symbol_code,
            request_df,
            start_date=start_date,
            end_date=end_date,
            columns=["trade_date", "close"],
            cfg=get_config(reload=True),
        )
    except Exception:
        return _read_benchmark_daily_from_tushare(
            symbol_code,
            start_date=start_date,
            end_date=end_date,
        )


def _read_benchmark_daily_from_tushare(
    symbol_code: str,
    *,
    start_date: str,
    end_date: str,
):
    import pandas as pd

    token = str(os.environ.get("TUSHARE_TOKEN") or "").strip()
    if not token:
        try:
            from config.app_config import get_config

            token = str(get_config().tushare.token or "").strip()
        except Exception:
            token = ""

    try:
        from tushare.pro.data_pro import pro_api
    except Exception as exc:
        raise RuntimeError(f"Tushare 导入失败: {exc}") from exc

    pro = configure_tushare_client(pro_api(token=token) if token else pro_api())
    try:
        df = pro.index_daily(
            ts_code=str(symbol_code),
            start_date=start_date,
            end_date=end_date,
            fields="ts_code,trade_date,close",
        )
    except Exception as exc:
        raise RuntimeError(
            f"Tushare index_daily 获取失败: symbol_code={symbol_code!r} err={exc}"
        ) from exc

    if df is None or df.empty:
        raise FileNotFoundError(f"Tushare index_daily 返回为空: {symbol_code!r}")

    out = df.copy()
    if "trade_date" not in out.columns or "close" not in out.columns:
        raise ValueError(f"Tushare index_daily 返回列不完整: {list(out.columns)}")
    out["trade_date"] = pd.to_datetime(out["trade_date"], format="%Y%m%d", errors="coerce")
    out["close"] = pd.to_numeric(out["close"], errors="coerce")
    out = out.dropna(subset=["trade_date", "close"])
    out = out.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    if out.empty:
        raise ValueError(f"Tushare index_daily 清洗后为空: {symbol_code!r}")
    return out.loc[:, ["trade_date", "close"]].copy()


def _round_curve_values(values: Any) -> list[float]:
    rounded: list[float] = []
    for value in values:
        num = float(value)
        if not math.isfinite(num):
            raise ValueError("curve contains non-finite values")
        rounded.append(round(num, 6))
    return rounded


_ALIGNED_NET_VALUE_KEYS = {
    "net_value",
    "drawdown",
    "utilization",
    "benchmark_net_value",
    "excess_net_value",
}


def _normalize_net_value_payload(payload: Any) -> dict[str, Any] | None:
    """Return one sorted, de-duplicated curve for every Web consumer."""
    if not isinstance(payload, dict):
        return None
    dates = payload.get("dates")
    raw_values = payload.get("net_value")
    if not isinstance(dates, list) or not isinstance(raw_values, list):
        return None
    if not dates or len(dates) != len(raw_values):
        return None

    try:
        import pandas as pd

        # Parse each scalar independently so legacy caches may mix YYYYMMDD
        # and ISO date strings without pandas format inference dropping rows.
        parsed_dates = pd.Series(
            [pd.to_datetime(value, errors="coerce") for value in dates]
        ).dt.normalize()
    except Exception:
        return None
    if parsed_dates.isna().any():
        return None

    values: list[float] = []
    for value in raw_values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number) or number <= 0:
            return None
        values.append(number)

    # Keep the latest row for a duplicate date, matching the exporter contract.
    latest_by_date: dict[Any, int] = {}
    for index, date_value in enumerate(parsed_dates.tolist()):
        latest_by_date[date_value] = index
    selected = [
        latest_by_date[date_value]
        for date_value in sorted(latest_by_date)
    ]
    normalized: dict[str, Any] = dict(payload)
    normalized["dates"] = [
        parsed_dates.iloc[index].strftime("%Y-%m-%d")
        for index in selected
    ]
    normalized["net_value"] = [values[index] for index in selected]

    row_count = len(dates)
    for key in _ALIGNED_NET_VALUE_KEYS - {"net_value"}:
        raw_series = payload.get(key)
        if raw_series is None:
            continue
        if not isinstance(raw_series, list) or len(raw_series) != row_count:
            normalized.pop(key, None)
            continue
        converted: list[float] = []
        try:
            for value in raw_series:
                number = float(value)
                if not math.isfinite(number):
                    raise ValueError
                converted.append(number)
        except (TypeError, ValueError):
            normalized.pop(key, None)
            continue
        normalized[key] = [converted[index] for index in selected]

    portfolios = payload.get("portfolios")
    if isinstance(portfolios, dict):
        normalized_portfolios: dict[str, list[float]] = {}
        for key, raw_series in portfolios.items():
            if not isinstance(raw_series, list) or len(raw_series) != row_count:
                continue
            converted: list[float] = []
            try:
                for value in raw_series:
                    number = float(value)
                    if not math.isfinite(number) or number <= 0:
                        raise ValueError
                    converted.append(number)
            except (TypeError, ValueError):
                continue
            normalized_portfolios[str(key)] = [converted[index] for index in selected]
        normalized["portfolios"] = normalized_portfolios
    elif portfolios is not None:
        normalized.pop("portfolios", None)

    return normalized


def _build_benchmark_curves(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = _normalize_net_value_payload(payload)
    if normalized is None:
        return {}
    dates = normalized.get("dates")
    net_value = normalized.get("net_value")
    if not isinstance(dates, list) or not isinstance(net_value, list):
        return {}
    if not dates or len(dates) != len(net_value):
        return {}

    try:
        import pandas as pd

        strategy_dates = pd.Series(pd.to_datetime(dates, errors="coerce")).dt.normalize()
        strategy_values = pd.to_numeric(pd.Series(net_value), errors="coerce")
    except Exception:
        return {}

    if strategy_dates.isna().any() or strategy_values.isna().any():
        return {}

    sorted_dates = strategy_dates.sort_values(kind="mergesort").reset_index(drop=True)
    start_date = sorted_dates.iloc[0].strftime("%Y%m%d")
    end_date = sorted_dates.iloc[-1].strftime("%Y%m%d")
    request_dates = sorted_dates.dt.strftime("%Y-%m-%d").tolist()

    benchmark_df = None
    benchmark_source_code = ""
    for source_code in _BENCHMARK_SOURCE_CODES:
        try:
            candidate = _read_benchmark_daily(
                source_code,
                request_dates,
                start_date=start_date,
                end_date=end_date,
            )
        except Exception:
            continue
        if candidate is None or candidate.empty:
            continue
        if "trade_date" not in candidate.columns or "close" not in candidate.columns:
            continue
        benchmark_df = candidate.copy()
        benchmark_source_code = source_code
        break

    if benchmark_df is None:
        return {}

    try:
        benchmark_df["trade_date"] = pd.to_datetime(
            benchmark_df["trade_date"],
            errors="coerce",
        ).dt.normalize()
        benchmark_df["close"] = pd.to_numeric(benchmark_df["close"], errors="coerce")
    except Exception:
        return {}

    benchmark_df = benchmark_df.dropna(subset=["trade_date", "close"])
    benchmark_df = benchmark_df.loc[benchmark_df["close"] > 0]
    benchmark_df = benchmark_df.sort_values("trade_date", kind="mergesort")
    benchmark_df = benchmark_df.drop_duplicates(subset=["trade_date"], keep="last")
    if benchmark_df.empty:
        return {}

    benchmark_close = benchmark_df.set_index("trade_date")["close"].reindex(strategy_dates).ffill()
    if benchmark_close.isna().any():
        return {}

    first_close = float(benchmark_close.iloc[0])
    if not math.isfinite(first_close) or first_close <= 0:
        return {}

    benchmark_net_value = benchmark_close / first_close
    excess_net_value = strategy_values / benchmark_net_value.to_numpy()

    try:
        return {
            "benchmark_name": _BENCHMARK_NAME,
            "benchmark_code": _BENCHMARK_DISPLAY_CODE,
            "benchmark_label": f"{_BENCHMARK_NAME} {_BENCHMARK_DISPLAY_CODE}",
            "benchmark_source_code": benchmark_source_code,
            "benchmark_net_value": _round_curve_values(benchmark_net_value),
            "excess_net_value": _round_curve_values(excess_net_value),
        }
    except Exception:
        return {}


def _load_strategy_module_for_timing(name: str, source_path: Path):
    import importlib.util

    try:
        stat = source_path.stat()
        signature = f"{stat.st_mtime_ns}_{stat.st_size}"
    except OSError:
        signature = str(time.time_ns())
    safe_name = re.sub(r"[^0-9A-Za-z_]+", "_", str(name or "strategy")).strip("_") or "strategy"
    module_name = f"_web_library_timing_{safe_name}_{signature}"
    spec = importlib.util.spec_from_file_location(module_name, source_path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        return None
    return module


def _coerce_timing_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if not math.isfinite(float(value)):
                return None
        except (TypeError, ValueError):
            return None
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return None


def _timing_payload_date_index(dates: Any):
    import pandas as pd

    if not isinstance(dates, list) or not dates:
        return None
    date_index = pd.DatetimeIndex(pd.to_datetime(pd.Series(dates), errors="coerce")).normalize()
    if date_index.isna().any():
        return None
    return date_index


def _call_build_time_ok_for_payload(build_time_ok: Any, date_index, strat_cfg: dict[str, str]):
    import pandas as pd

    first_ts = pd.Timestamp(date_index.min()).to_pydatetime()
    last_ts = pd.Timestamp(date_index.max()).to_pydatetime()
    offset_days = _parse_int_text(strat_cfg.get("backtest.offset_days")) or 0
    warmup_days = max(365, min(max(offset_days * 3, 0), 1200))
    pre_start = (first_ts - timedelta(days=warmup_days)).strftime("%Y%m%d")
    end_text = last_ts.strftime("%Y%m%d")
    timing_cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "backtest.start_time": pre_start,
            "backtest.end_time": end_text,
            "backtest.offset_days": 0,
        },
    )
    with session_config_scope(timing_cfg):
        return build_time_ok("")


def _normalize_timing_states(timing_df: Any, date_index) -> list[dict[str, Any]]:
    import pandas as pd

    if timing_df is None or not hasattr(timing_df, "empty") or timing_df.empty:
        return []
    if "trade_date" not in timing_df.columns or "time_ok" not in timing_df.columns:
        return []

    out = timing_df.loc[:, ["trade_date", "time_ok"]].copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce").dt.normalize()
    out["time_ok"] = out["time_ok"].map(_coerce_timing_bool)
    out = out.dropna(subset=["trade_date", "time_ok"])
    if out.empty:
        return []
    out = out.sort_values("trade_date", kind="mergesort")
    out = out.drop_duplicates(subset=["trade_date"], keep="last")

    timing_series = out.set_index("trade_date")["time_ok"]
    union_index = timing_series.index.union(date_index).sort_values()
    aligned = timing_series.reindex(union_index).ffill().reindex(date_index).fillna(False)
    return [
        {
            "date": pd.Timestamp(trade_date).strftime("%Y-%m-%d"),
            "time_ok": bool(value),
        }
        for trade_date, value in zip(date_index, aligned, strict=False)
    ]


def _build_timing_regions(states: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not states:
        return []
    regions: list[dict[str, Any]] = []
    start = str(states[0]["date"])
    current = bool(states[0]["time_ok"])
    for index in range(1, len(states)):
        state = bool(states[index]["time_ok"])
        if state == current:
            continue
        end = str(states[index - 1]["date"])
        regions.append({
            "start": start,
            "end": end,
            "time_ok": current,
            "label": "允许开仓" if current else "禁止开仓",
        })
        start = str(states[index]["date"])
        current = state
    regions.append({
        "start": start,
        "end": str(states[-1]["date"]),
        "time_ok": current,
        "label": "允许开仓" if current else "禁止开仓",
    })
    return regions


def _build_library_timing_payload(
    name: str,
    payload: dict[str, Any],
    *,
    snapshot: WebCacheSnapshot,
) -> dict[str, Any]:
    try:
        date_index = _timing_payload_date_index(payload.get("dates"))
        if date_index is None:
            return {}

        directory = LIBRARY_ROOT / name
        cfg_path = directory / "config.ini"
        strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
        module_ref = strat_cfg.get("strategy.module", "")
        source_path = (
            _resolve_library_strategy_file(directory, module_ref)
            if _is_local_strategy_module(module_ref)
            else _resolve_module_file(module_ref)
        )
        if source_path is None or not source_path.is_file():
            return {}

        cached_meta = _read_cached_meta(
            name,
            expected_module=module_ref,
            snapshot=snapshot,
        )
        strategy_meta = _pick_strategy_meta(cached_meta, _extract_strategy_meta(source_path))
        if not bool(strategy_meta.get("use_index_timing")):
            return {}

        module = _load_strategy_module_for_timing(name, source_path)
        build_time_ok = getattr(module, "build_time_ok", None) if module is not None else None
        if not callable(build_time_ok):
            return {}

        timing_df = _call_build_time_ok_for_payload(build_time_ok, date_index, strat_cfg)
        states = _normalize_timing_states(timing_df, date_index)
        if not states:
            return {}
        regions = _build_timing_regions(states)
        ok_days = sum(1 for state in states if bool(state.get("time_ok")))
        return {
            "enabled": True,
            "label": "指数择时",
            "source": _relative_source_path(source_path),
            "ok_label": "允许开仓",
            "blocked_label": "禁止开仓",
            "states": states,
            "regions": regions,
            "summary": {
                "ok_days": ok_days,
                "blocked_days": len(states) - ok_days,
                "total_days": len(states),
            },
        }
    except Exception:
        return {}


def get_library_net_value(
    name: str,
    *,
    include_timing: bool = False,
    snapshot: WebCacheSnapshot | None = None,
    include_benchmark: bool = True,
    normalize: bool = True,
) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_compatible_with_config(name, snapshot=snapshot):
        return None
    p = _snapshot_artifact_path(snapshot, "net_value.json")
    if p is None or not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if normalize:
        payload = _normalize_net_value_payload(payload)
        if payload is None:
            return None
    enriched = _build_benchmark_curves(payload) if include_benchmark else {}
    timing = (
        _build_library_timing_payload(name, payload, snapshot=snapshot)
        if include_timing
        else {}
    )
    if enriched or timing:
        payload = dict(payload)
        payload.update(enriched)
        if timing:
            payload["timing"] = timing
    return payload


def get_library_trades(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_compatible_with_config(name, snapshot=snapshot):
        return None
    p = _snapshot_artifact_path(snapshot, "trades.json")
    if p is None or not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def get_library_daily_holdings(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_compatible_with_config(name, snapshot=snapshot):
        return None
    p = _snapshot_artifact_path(snapshot, "daily_holdings.json")
    if p is None or not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if not isinstance(payload.get("dates"), list):
        return None
    if not isinstance(payload.get("holdings_by_date"), dict):
        return None
    if not isinstance(payload.get("summary_by_date"), dict):
        return None
    return payload


def get_library_position_changes(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> list[dict[str, Any]] | None:
    """获取策略的仓位变化事件记录。"""
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_compatible_with_config(name, snapshot=snapshot):
        return None
    p = _snapshot_artifact_path(snapshot, "position_changes.json")
    if p is None or not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    records = payload.get("records")
    if not isinstance(records, list):
        return None
    return [item for item in records if isinstance(item, dict)]


def get_library_market_state(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None or not _cache_compatible_with_config(name, snapshot=snapshot):
        return None
    p = _snapshot_artifact_path(snapshot, "market_state.json")
    if p is None or not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


# ---------------------------------------------------------------------------
# 回测执行 + 缓存
# ---------------------------------------------------------------------------
