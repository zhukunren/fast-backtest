"""Cache compatibility and catalog assembly for the web strategy library."""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path
from typing import Any

from backtest.artifacts import ArtifactGenerationError
from web.cache_generation import (
    WebCacheSnapshot,
    resolve_current_web_cache,
    web_cache_current_pointer_path,
)
from web.library_analysis import _curve_max_drawdown, _extract_net_value_points
from web.library_metadata import (
    LIBRARY_ROOT,
    _FAMILY_FILTER_ORDER,
    _STATUS_LABELS,
    _WEB_BACKTEST_END,
    _WEB_BACKTEST_START,
    _build_strategy_profile,
    _build_strategy_tags,
    _expected_source_signature,
    _extract_strategy_description,
    _extract_strategy_limits,
    _extract_strategy_meta,
    _extract_strategy_semantics,
    _family_info,
    _local_source_file_name,
    _module_basename,
    _normalize_module_id,
    _normalize_yyyymmdd_text,
    _parse_bool_text,
    _parse_int_text,
    _parse_strategy_config,
    _parse_strategy_notes,
    _pick_strategy_meta,
    _pretty_name,
    _relative_source_path,
    _resolve_library_strategy_file,
    _short_hash,
    _source_file_signature,
    _split_csv_text,
    _stable_payload_hash,
    _strategy_config_parse_error,
    _today_yyyymmdd,
)

get_library_net_value: Any = None

_LIBRARY_CATALOG_CACHE_TTL_SEC = 2.0
_library_catalog_cache_lock = threading.Lock()
_library_catalog_cache: tuple[float, tuple[Any, ...], dict[str, Any]] | None = None


def _catalog_path_signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _library_catalog_source_signature() -> tuple[Any, ...]:
    """Track changes that can make a cached catalog entry stale."""
    try:
        root_key = str(LIBRARY_ROOT.resolve())
        directories = sorted(LIBRARY_ROOT.iterdir(), key=lambda p: p.name.casefold())
    except OSError:
        return (root_key if "root_key" in locals() else str(LIBRARY_ROOT), None)

    children: list[tuple[Any, ...]] = []
    for directory in directories:
        try:
            if not directory.is_dir() or directory.name.startswith(("_", ".")):
                continue
            children.append(
                (
                    directory.name,
                    _catalog_path_signature(directory),
                    _catalog_path_signature(directory / "config.ini"),
                    _catalog_path_signature(directory / "strategy.py"),
                    _catalog_path_signature(directory / "execution_rules.json"),
                    _catalog_path_signature(web_cache_current_pointer_path(directory)),
                )
            )
        except OSError:
            children.append((directory.name, "unreadable"))
    return root_key, tuple(children)


def invalidate_library_catalog_cache() -> None:
    """Drop the short-lived catalog snapshot after cache mutations."""
    global _library_catalog_cache
    with _library_catalog_cache_lock:
        _library_catalog_cache = None


def _normalize_drawdown_metric(value: Any) -> Any:
    """Expose scalar drawdown metrics as positive magnitudes at the API boundary."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return abs(number) if math.isfinite(number) else value


def _derive_curve_metrics(nv_data: Any) -> dict[str, float]:
    if not isinstance(nv_data, dict):
        return {}
    points = _extract_net_value_points(nv_data)
    if not points:
        return {}
    values = [float(point["net_value"]) for point in points]
    derived = {
        "final_net_value": round(values[-1], 6),
        "cum_return": round(values[-1] - 1.0, 6),
    }
    if len(values) >= 2:
        derived["max_drawdown"] = round(_curve_max_drawdown([1.0, *values]), 6)
    return derived


def _resolve_library_cache_context(
    name: str,
) -> tuple[WebCacheSnapshot | None, dict[str, Any]]:
    strategy_dir = LIBRARY_ROOT / name
    try:
        snapshot = resolve_current_web_cache(strategy_dir)
    except ArtifactGenerationError as exc:
        return None, {
            "ok": False,
            "has_pointer": web_cache_current_pointer_path(strategy_dir).is_file(),
            "generation_id": "",
            "cache_dir": "",
            "artifact_count": 0,
            "size_bytes": 0,
            "error": str(exc),
        }
    summary = snapshot.manifest.get("summary")
    summary = summary if isinstance(summary, dict) else {}
    return snapshot, {
        "ok": True,
        "has_pointer": True,
        "generation_id": snapshot.generation_id,
        "cache_dir": str(snapshot.cache_dir),
        "artifact_count": int(summary.get("artifact_count") or 0),
        "size_bytes": int(summary.get("size_bytes") or 0),
        "error": "",
    }


def _resolve_library_cache_snapshot(name: str) -> WebCacheSnapshot | None:
    snapshot, _ = _resolve_library_cache_context(name)
    return snapshot


def _snapshot_artifact_path(
    snapshot: WebCacheSnapshot,
    filename: str,
) -> Path | None:
    try:
        return snapshot.artifact_path(filename)
    except (ArtifactGenerationError, KeyError):
        return None


def _cached_meta_matches_module(cached_meta: dict[str, Any], expected_module: Any) -> bool:
    expected = _normalize_module_id(expected_module)
    actual = _normalize_module_id(cached_meta.get("strategy_module"))
    if expected and not actual:
        return False
    if not expected:
        return True
    return actual == expected


def _cached_status(cached_meta: dict[str, Any] | None) -> str:
    if not isinstance(cached_meta, dict):
        return ""
    extra = cached_meta.get("extra")
    if isinstance(extra, dict):
        status = str(extra.get("status") or "").strip()
        if status:
            return status
    return str(cached_meta.get("status") or "").strip()


def _cached_error(cached_meta: dict[str, Any] | None) -> str:
    if not isinstance(cached_meta, dict):
        return ""
    for key in ("error", "reason", "message"):
        text = str(cached_meta.get(key) or "").strip()
        if text:
            return text
    extra = cached_meta.get("extra")
    if isinstance(extra, dict):
        for key in ("error", "reason", "message"):
            text = str(extra.get(key) or "").strip()
            if text:
                return text
    return ""


def _configured_backtest_window(strat_cfg: dict[str, Any]) -> dict[str, str]:
    start = _normalize_yyyymmdd_text(strat_cfg.get("backtest.start_time") or _WEB_BACKTEST_START) or _WEB_BACKTEST_START
    end = _normalize_yyyymmdd_text(strat_cfg.get("backtest.end_time") or _WEB_BACKTEST_END) or _WEB_BACKTEST_END
    return {
        "start_time": start,
        "end_time": end,
    }


def _cache_static_signature(strat_cfg: dict[str, Any]) -> dict[str, Any]:
    segment_flag = (
        strat_cfg.get("run.build_topn_trade_segments_report")
        if strat_cfg.get("run.build_topn_trade_segments_report") is not None
        else strat_cfg.get("run.build_trade_segments")
    )
    static = {
        "module": _normalize_module_id(strat_cfg.get("strategy.module")),
        "backtest": {
            "offset_days": _parse_int_text(strat_cfg.get("backtest.offset_days")),
            "universe_prefixes": _split_csv_text(strat_cfg.get("backtest.universe_prefixes")),
            "exclude_bj": _parse_bool_text(strat_cfg.get("backtest.exclude_bj")),
            "exclude_st": _parse_bool_text(strat_cfg.get("backtest.exclude_st")),
        },
        "run": {
            "compute_metrics": _parse_bool_text(strat_cfg.get("run.compute_metrics")),
            "build_topn_trade_segments_report": _parse_bool_text(segment_flag),
            "exec_buy_timing": str(strat_cfg.get("run.exec_buy_timing") or "").strip(),
            "exec_sell_timing": str(strat_cfg.get("run.exec_sell_timing") or "").strip(),
            "exec_shift_t1": _parse_bool_text(strat_cfg.get("run.exec_shift_t1")),
        },
        "portfolio": {
            "engine": str(strat_cfg.get("portfolio.engine") or "").strip(),
            "initial_capital": str(strat_cfg.get("portfolio.initial_capital") or "").strip(),
        },
        "transaction_cost": {
            "enable": _parse_bool_text(strat_cfg.get("transaction_cost.enable")),
        },
    }
    if "panel.source" in strat_cfg:
        static["panel"] = {
            "source": str(strat_cfg.get("panel.source") or "").strip(),
        }
    if "mysql.daily_fields" in strat_cfg:
        static.setdefault("mysql", {})["daily_fields"] = _split_csv_text(
            strat_cfg.get("mysql.daily_fields")
        )
    if "mysql.etf_db" in strat_cfg:
        static.setdefault("mysql", {})["etf_db"] = str(
            strat_cfg.get("mysql.etf_db") or ""
        ).strip()

    fixed_rebalance_keys = (
        "target_weights",
        "symbol_type",
        "rebalance_frequency",
        "rebalance_dates",
        "buy_price_col",
        "sell_price_col",
        "mark_price_col",
        "normalize_weights",
    )
    fixed_rebalance: dict[str, Any] = {}
    for key in fixed_rebalance_keys:
        config_key = f"fixed_rebalance.{key}"
        if config_key not in strat_cfg:
            continue
        value: Any = str(strat_cfg.get(config_key) or "").strip()
        if key == "rebalance_dates":
            value = _split_csv_text(value)
        elif key == "normalize_weights":
            value = _parse_bool_text(value)
        fixed_rebalance[key] = value
    if fixed_rebalance:
        static["fixed_rebalance"] = fixed_rebalance
    return static


def _build_strategy_version_summary(
    directory: Path,
    strat_cfg: dict[str, Any],
    *,
    source_path: Path | None,
    cached_meta: dict[str, Any] | None,
    cache_status: Any = "",
) -> dict[str, Any]:
    source_signature = _source_file_signature(directory, source_path)
    static_signature = _cache_static_signature(strat_cfg)
    config_hash = _stable_payload_hash({
        "static": static_signature,
        "configured_window": _configured_backtest_window(strat_cfg),
    })
    version_hash = _stable_payload_hash({
        "source": source_signature,
        "config_hash": config_hash,
    })

    cached_signature = {}
    if isinstance(cached_meta, dict):
        signature = cached_meta.get("cache_config")
        if isinstance(signature, dict):
            cached_signature = signature

    cached_source = cached_signature.get("source") if isinstance(cached_signature, dict) else {}
    cached_static = cached_signature.get("static") if isinstance(cached_signature, dict) else {}
    cached_window = cached_signature.get("configured_window") if isinstance(cached_signature, dict) else {}
    cached_config_hash = ""
    if cached_static or cached_window:
        cached_config_hash = _stable_payload_hash({
            "static": cached_static,
            "configured_window": cached_window,
        })

    status = "untracked"
    status_label = "待回测"
    if source_signature:
        status = "current"
        status_label = "当前版本"
    if str(cache_status or "").strip().lower() in {"valid", "failed"} and cached_meta is not None:
        status = "verified" if str(cache_status).strip().lower() == "valid" else "failed"
        status_label = "已验证" if status == "verified" else "运行失败"
    elif cached_signature or cached_meta is not None:
        status = "changed"
        status_label = "已变更"

    return {
        "strategy_version": f"v-{_short_hash(version_hash, 8)}" if version_hash else "",
        "version_status": status,
        "version_status_label": status_label,
        "version_hash": version_hash,
        "source_sha256": source_signature.get("sha256") if source_signature else "",
        "source_hash": _short_hash(source_signature.get("sha256") if source_signature else ""),
        "source_size": source_signature.get("size") if source_signature else None,
        "config_hash": _short_hash(config_hash),
        "full_config_hash": config_hash,
        "run_source_hash": _short_hash(cached_source.get("sha256") if isinstance(cached_source, dict) else ""),
        "run_config_hash": _short_hash(cached_config_hash),
        "run_id": cached_meta.get("run_id") if isinstance(cached_meta, dict) else None,
        "git_commit": (
            cached_meta.get("git", {}).get("commit")
            if isinstance(cached_meta, dict) and isinstance(cached_meta.get("git"), dict)
            else ""
        ),
        "git_describe": (
            cached_meta.get("git", {}).get("describe")
            if isinstance(cached_meta, dict) and isinstance(cached_meta.get("git"), dict)
            else ""
        ),
        "git_dirty": (
            cached_meta.get("git", {}).get("dirty")
            if isinstance(cached_meta, dict) and isinstance(cached_meta.get("git"), dict)
            else None
        ),
    }


def _date_overrides_change_config_window(
    strat_cfg: dict[str, Any],
    date_overrides: dict[str, Any] | None,
) -> bool:
    if not isinstance(date_overrides, dict):
        return False
    configured = _configured_backtest_window(strat_cfg)
    override_start = _normalize_yyyymmdd_text(date_overrides.get("start_time")) or configured["start_time"]
    override_end = _normalize_yyyymmdd_text(date_overrides.get("end_time")) or configured["end_time"]
    return override_start != configured["start_time"] or override_end != configured["end_time"]


def _build_cache_config_signature(
    strat_cfg: dict[str, Any],
    *,
    effective_window: dict[str, Any],
    date_overrides: dict[str, Any] | None = None,
    strategy_dir: Path | None = None,
    source_path: Path | None = None,
) -> dict[str, Any]:
    configured = _configured_backtest_window(strat_cfg)
    effective = {
        "start_time": _normalize_yyyymmdd_text(effective_window.get("start_time")) or configured["start_time"],
        "end_time": _normalize_yyyymmdd_text(effective_window.get("end_time")) or configured["end_time"],
    }
    source_signature = (
        _source_file_signature(strategy_dir, source_path)
        if strategy_dir is not None and source_path is not None
        else _expected_source_signature(strategy_dir, strat_cfg)
    )
    return {
        "schema": 2,
        "static": _cache_static_signature(strat_cfg),
        "source": source_signature,
        "configured_window": configured,
        "effective_window": effective,
        "date_source": "override" if _date_overrides_change_config_window(strat_cfg, date_overrides) else "config",
    }


def _legacy_nested_config(cached_meta: dict[str, Any], section: str) -> dict[str, Any]:
    config = cached_meta.get("config")
    if isinstance(config, dict):
        section_value = config.get(section)
        if isinstance(section_value, dict):
            return section_value
    section_value = cached_meta.get(section)
    return section_value if isinstance(section_value, dict) else {}


def _legacy_cache_config_compatible(cached_meta: dict[str, Any], strat_cfg: dict[str, Any]) -> bool:
    backtest = _legacy_nested_config(cached_meta, "backtest")
    expected_window = _configured_backtest_window(strat_cfg)
    cached_start = _normalize_yyyymmdd_text(backtest.get("start_time"))
    if not cached_start or cached_start != expected_window["start_time"]:
        return False

    cached_end = _normalize_yyyymmdd_text(backtest.get("end_time"))
    expected_end = expected_window["end_time"]
    if expected_end and expected_end <= _today_yyyymmdd():
        if not cached_end or cached_end != expected_end:
            return False

    expected_offset = _parse_int_text(strat_cfg.get("backtest.offset_days"))
    cached_offset = _parse_int_text(backtest.get("offset_days"))
    if expected_offset is not None and cached_offset is not None and cached_offset != expected_offset:
        return False

    expected_universe = _split_csv_text(strat_cfg.get("backtest.universe_prefixes"))
    cached_universe = backtest.get("universe_prefixes")
    if expected_universe and isinstance(cached_universe, list):
        if [str(item).strip() for item in cached_universe if str(item).strip()] != expected_universe:
            return False

    for key in ("exclude_bj", "exclude_st"):
        cfg_key = f"backtest.{key}"
        if cfg_key in strat_cfg and key in backtest:
            if _parse_bool_text(backtest.get(key)) != _parse_bool_text(strat_cfg.get(cfg_key)):
                return False

    portfolio = _legacy_nested_config(cached_meta, "portfolio")
    if "portfolio.engine" in strat_cfg and portfolio.get("engine") is not None:
        if str(portfolio.get("engine") or "").strip() != str(strat_cfg.get("portfolio.engine") or "").strip():
            return False

    transaction_cost = _legacy_nested_config(cached_meta, "transaction_cost")
    if "transaction_cost.enable" in strat_cfg and "enable" in transaction_cost:
        if _parse_bool_text(transaction_cost.get("enable")) != _parse_bool_text(strat_cfg.get("transaction_cost.enable")):
            return False

    return True


def _cached_meta_config_compatible(
    cached_meta: dict[str, Any],
    strat_cfg: dict[str, Any],
    *,
    directory: Path | None = None,
) -> bool:
    expected_module = strat_cfg.get("strategy.module", "")
    if not expected_module:
        return True
    if expected_module and not _cached_meta_matches_module(cached_meta, expected_module):
        return False

    signature = cached_meta.get("cache_config")
    if isinstance(signature, dict) and signature.get("schema") in {1, 2}:
        if signature.get("static") != _cache_static_signature(strat_cfg):
            return False
        expected_source = _expected_source_signature(directory, strat_cfg)
        if expected_source:
            if signature.get("schema") == 1:
                return False
            if signature.get("source") != expected_source:
                return False
        if str(signature.get("date_source") or "config") != "override":
            return signature.get("configured_window") == _configured_backtest_window(strat_cfg)
        return True

    return _legacy_cache_config_compatible(cached_meta, strat_cfg)


def _read_cached_meta_raw(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    p = _snapshot_artifact_path(snapshot, "meta.json")
    if p is None or not p.is_file():
        return None
    try:
        meta = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(meta, dict):
        return None
    return meta


def _read_cached_meta(
    name: str,
    *,
    expected_module: Any = "",
    snapshot: WebCacheSnapshot | None = None,
) -> dict[str, Any] | None:
    meta = _read_cached_meta_raw(name, snapshot=snapshot)
    if meta is None:
        return None
    if not _cached_meta_matches_module(meta, expected_module):
        return None
    return meta


def _cached_meta_window(cached_meta: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(cached_meta, dict):
        return {"start_time": "", "end_time": ""}

    signature = cached_meta.get("cache_config")
    if isinstance(signature, dict):
        for key in ("effective_window", "configured_window"):
            window = signature.get(key)
            if isinstance(window, dict):
                start = _normalize_yyyymmdd_text(window.get("start_time"))
                end = _normalize_yyyymmdd_text(window.get("end_time"))
                if start or end:
                    return {"start_time": start, "end_time": end}

    backtest = _legacy_nested_config(cached_meta, "backtest")
    return {
        "start_time": _normalize_yyyymmdd_text(backtest.get("start_time")),
        "end_time": _normalize_yyyymmdd_text(backtest.get("end_time")),
    }


def _cache_incompatibility_reason(
    cached_meta: dict[str, Any] | None,
    strat_cfg: dict[str, Any],
    *,
    directory: Path | None = None,
) -> str:
    if not isinstance(cached_meta, dict):
        return "缺少 meta.json"
    expected_module = _normalize_module_id(strat_cfg.get("strategy.module"))
    actual_module = _normalize_module_id(cached_meta.get("strategy_module"))
    if expected_module and not actual_module:
        return "缓存缺少策略模块信息"
    if expected_module and actual_module and expected_module != actual_module:
        return f"策略模块不一致：缓存 {actual_module}，配置 {expected_module}"

    signature = cached_meta.get("cache_config")
    if isinstance(signature, dict) and signature.get("schema") in {1, 2}:
        if signature.get("static") != _cache_static_signature(strat_cfg):
            return "关键配置不一致"
        expected_source = _expected_source_signature(directory, strat_cfg)
        if expected_source:
            if signature.get("schema") == 1:
                return "缓存缺少源码指纹"
            cached_source = signature.get("source")
            if cached_source != expected_source:
                return "策略源码不一致"
        if str(signature.get("date_source") or "config") != "override":
            expected_window = _configured_backtest_window(strat_cfg)
            cached_window = signature.get("configured_window")
            if cached_window != expected_window:
                return (
                    "回测区间不一致："
                    f"缓存 {cached_window or '-'}，配置 {expected_window}"
                )
        return ""

    backtest = _legacy_nested_config(cached_meta, "backtest")
    expected_window = _configured_backtest_window(strat_cfg)
    cached_start = _normalize_yyyymmdd_text(backtest.get("start_time"))
    cached_end = _normalize_yyyymmdd_text(backtest.get("end_time"))
    if not cached_start:
        return "旧缓存缺少回测区间"
    if cached_start != expected_window["start_time"]:
        return (
            "回测起始日不一致："
            f"缓存 {cached_start}，配置 {expected_window['start_time']}"
        )
    expected_end = expected_window["end_time"]
    if expected_end and expected_end <= _today_yyyymmdd() and not cached_end:
        return "旧缓存缺少回测截止日"
    if expected_end and expected_end <= _today_yyyymmdd() and cached_end != expected_end:
        return f"回测截止日不一致：缓存 {cached_end}，配置 {expected_end}"
    return "关键配置不一致"


def _diagnose_library_cache(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None,
    generation_diag: dict[str, Any],
) -> dict[str, Any]:
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    base: dict[str, Any] = {
        "name": name,
        "cache_status": "missing",
        "cache_reason": "",
        "has_cache_dir": bool(generation_diag.get("ok")),
        "cache_generation_id": str(generation_diag.get("generation_id") or ""),
        "cache_artifact_count": int(generation_diag.get("artifact_count") or 0),
        "cache_size_bytes": int(generation_diag.get("size_bytes") or 0),
        "cache_actual_start_time": "",
        "cache_actual_end_time": "",
        "cache_date_source": "",
    }
    if not bool(generation_diag.get("ok")):
        if bool(generation_diag.get("has_pointer")):
            base.update({
                "cache_status": "invalid",
                "cache_reason": str(generation_diag.get("error") or "Web cache generation 校验失败"),
            })
        else:
            base["cache_reason"] = "缺少 schema-v2 Web cache current generation"
        return base
    if not cfg_path.is_file():
        base.update({
            "cache_status": "invalid",
            "cache_reason": "缺少 config.ini",
        })
        return base

    config_error = _strategy_config_parse_error(cfg_path)
    if config_error:
        base.update({
            "cache_status": "invalid",
            "cache_reason": f"config.ini 解析失败：{config_error}",
        })
        return base

    strat_cfg = _parse_strategy_config(cfg_path)
    cached_meta = _read_cached_meta_raw(name, snapshot=snapshot)
    window = _cached_meta_window(cached_meta)
    base["cache_actual_start_time"] = window["start_time"]
    base["cache_actual_end_time"] = window["end_time"]
    if isinstance(cached_meta, dict):
        signature = cached_meta.get("cache_config")
        if isinstance(signature, dict):
            base["cache_date_source"] = str(signature.get("date_source") or "")
    if cached_meta is None:
        base.update({
            "cache_status": "invalid",
            "cache_reason": "缺少 meta.json",
        })
        return base

    if not _cached_meta_config_compatible(cached_meta, strat_cfg, directory=directory):
        base.update({
            "cache_status": "invalid",
            "cache_reason": _cache_incompatibility_reason(cached_meta, strat_cfg, directory=directory),
        })
        return base

    status = _cached_status(cached_meta)
    if status in {"failed", "config_failed"}:
        base.update({
            "cache_status": "failed",
            "cache_reason": _cached_error(cached_meta),
        })
        return base

    base["cache_status"] = "valid"
    return base


def diagnose_library_cache(name: str) -> dict[str, Any]:
    snapshot, generation_diag = _resolve_library_cache_context(name)
    return _diagnose_library_cache(
        name,
        snapshot=snapshot,
        generation_diag=generation_diag,
    )


def _cache_compatible_with_config(
    name: str,
    *,
    snapshot: WebCacheSnapshot | None = None,
) -> bool:
    directory = LIBRARY_ROOT / name
    snapshot = snapshot or _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return False
    cfg_path = directory / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    expected_module = strat_cfg.get("strategy.module", "")
    cached_meta = _read_cached_meta(
        name,
        expected_module=expected_module,
        snapshot=snapshot,
    )
    if cached_meta is None:
        return False
    if strat_cfg and not _cached_meta_config_compatible(cached_meta, strat_cfg, directory=directory):
        return False
    return _cached_status(cached_meta) not in {"failed", "config_failed"}


def _build_library_entry(directory: Path) -> dict[str, Any]:
    cfg_path = directory / "config.ini"
    cfg = _parse_strategy_config(cfg_path)
    notes = _parse_strategy_notes(cfg_path)
    module = cfg.get("strategy.module", "").strip()
    family, family_label = _family_info(module)

    source_path = _resolve_library_strategy_file(directory, module)
    source_snapshot = _local_source_file_name(directory, source_path)
    source_meta = _extract_strategy_meta(source_path)
    source_semantics = _extract_strategy_semantics(source_path)
    source_description = _extract_strategy_description(source_path)
    source_limits = _extract_strategy_limits(source_path)
    snapshot, generation_diag = _resolve_library_cache_context(directory.name)
    cache_diag = _diagnose_library_cache(
        directory.name,
        snapshot=snapshot,
        generation_diag=generation_diag,
    )
    raw_cached_meta = (
        _read_cached_meta_raw(directory.name, snapshot=snapshot)
        if snapshot is not None
        else None
    )
    cached_meta = None
    if snapshot is not None and cache_diag.get("cache_status") in {"valid", "failed"}:
        cached_meta = _read_cached_meta(
            directory.name,
            expected_module=module,
            snapshot=snapshot,
        )
    strategy_meta = _pick_strategy_meta(cached_meta, source_meta)

    raw_title = notes.get("title", "").strip()
    title = raw_title
    if not title or title.casefold() == directory.name.casefold():
        title = _pretty_name(directory.name)
    profile = _build_strategy_profile(
        module=module,
        notes=notes,
        spec=strategy_meta,
        cfg=cfg,
        source_path=source_path,
        fallback_title=title,
        display_key=directory.name,
    )
    title = profile["title"]
    summary = profile["summary"]

    start = _normalize_yyyymmdd_text(cfg.get("backtest.start_time") or _WEB_BACKTEST_START) or _WEB_BACKTEST_START
    end = _normalize_yyyymmdd_text(cfg.get("backtest.end_time") or _WEB_BACKTEST_END) or _WEB_BACKTEST_END
    offset_days = _parse_int_text(cfg.get("backtest.offset_days"))
    universe = _split_csv_text(cfg.get("backtest.universe_prefixes"))

    result = cached_meta.get("result", {}) if cached_meta is not None else {}
    if not isinstance(result, dict):
        result = {}
    cached_sparkline_present = (
        isinstance(cached_meta, dict) and "sparkline" in cached_meta
    )
    curve_metrics_complete = all(
        result.get(key) is not None
        for key in ("cum_return", "max_drawdown", "final_net_value")
    )
    cached_nv_data = None
    # New cache generations persist both the curve summary and sparkline.  Do
    # not reopen a potentially large net_value artifact for those catalog rows;
    # legacy or incomplete metadata still takes the curve-correction path.
    if (
        cached_meta is not None
        and callable(get_library_net_value)
        and not (cached_sparkline_present and curve_metrics_complete)
    ):
        cached_nv_data = get_library_net_value(
            directory.name,
            snapshot=snapshot,
            include_benchmark=False,
            normalize=False,
        )
        result = {**result, **_derive_curve_metrics(cached_nv_data)}
    status = "idle"
    if cached_meta is not None:
        status = _cached_status(cached_meta) or "cached"
    error = _cached_error(cached_meta)

    sparkline = None
    if cached_sparkline_present:
        sparkline = cached_meta["sparkline"]
    elif cached_meta is not None and cached_nv_data is not None:
        nv_data = cached_nv_data
        points = _extract_net_value_points(nv_data)
        if points:
            arr = [point["net_value"] for point in points]
            step = max(1, len(arr) // 60)
            sparkline = arr[::step]

    top_n = _parse_int_text(strategy_meta.get("top_n"))
    pj = _parse_int_text(strategy_meta.get("portfolio_num_j"))
    pi = _parse_int_text(strategy_meta.get("portfolio_num_i"))
    if top_n is None and pj is not None and pi is not None:
        top_n = pj * pi
    portfolio_label = f"{pj}x{pi}" if pj not in (None, "") and pi not in (None, "") else None
    version_summary = _build_strategy_version_summary(
        directory,
        cfg,
        source_path=source_path,
        cached_meta=raw_cached_meta,
        cache_status=cache_diag.get("cache_status"),
    )

    return {
        "name": directory.name,
        "title": title,
        "summary": summary,
        "buy_logic": profile["buy_logic"],
        "sell_logic": profile["sell_logic"],
        "position_text": profile["position_text"],
        "style_label": profile["style_label"],
        "execution_rules": profile.get("execution_rules") or None,
        "module": module,
        "module_short": _module_basename(module),
        "family": family,
        "family_label": family_label,
        "source_file": _relative_source_path(source_path),
        "local_source_file": source_snapshot,
        **version_summary,
        "status": status,
        "status_label": _STATUS_LABELS.get(status, status),
        "error": error,
        "has_cache": cached_meta is not None,
        "cache_status": cache_diag.get("cache_status"),
        "cache_reason": cache_diag.get("cache_reason"),
        "cache_generation_id": cache_diag.get("cache_generation_id"),
        "cache_artifact_count": cache_diag.get("cache_artifact_count"),
        "cache_size_bytes": cache_diag.get("cache_size_bytes"),
        "cache_actual_start_time": cache_diag.get("cache_actual_start_time"),
        "cache_actual_end_time": cache_diag.get("cache_actual_end_time"),
        "cache_date_source": cache_diag.get("cache_date_source"),
        "timestamp": cached_meta.get("timestamp") if cached_meta else None,
        "duration_sec": cached_meta.get("duration_sec") if cached_meta else None,
        "start_time": start,
        "end_time": end,
        "offset_days": offset_days,
        "universe_prefixes": universe,
        "exclude_bj": _parse_bool_text(cfg.get("backtest.exclude_bj")),
        "exclude_st": _parse_bool_text(cfg.get("backtest.exclude_st")),
        "top_n": top_n,
        "portfolio_label": portfolio_label,
        "portfolio_num_j": pj,
        "portfolio_num_i": pi,
        "sort_spec": strategy_meta.get("sort_spec"),
        "strategy_semantics": source_semantics,
        "strategy_description": source_description,
        "strategy_limits": source_limits,
        # Keep the portfolio-level guardrails available to the detail view.  The
        # front end uses this only for explaining configured risk actions; the
        # backtest engine remains the source of truth for execution.
        "risk_control": (
            strategy_meta.get("risk_control")
            if isinstance(strategy_meta.get("risk_control"), dict)
            else None
        ),
        "strategy_type": source_semantics.get("strategy_type"),
        "holding_period": source_semantics.get("holding_period"),
        "market": source_semantics.get("market"),
        "timeframe": source_semantics.get("timeframe"),
        "entry": source_description.get("entry"),
        "exit": source_description.get("exit"),
        "ranking": source_description.get("ranking"),
        "use_index_timing": bool(strategy_meta.get("use_index_timing", False)),
        "use_board_timing": bool(strategy_meta.get("use_board_timing", False)),
        "require_board_member": bool(strategy_meta.get("require_board_member", False)),
        "cum_return": result.get("cum_return"),
        "max_drawdown": _normalize_drawdown_metric(result.get("max_drawdown")),
        "final_net_value": result.get("final_net_value"),
        "trade_count": result.get("actual_segment_trade_count"),
        "avg_trade_return": result.get("actual_segment_avg_trade_return"),
        "win_rate": result.get("actual_segment_win_rate"),
        "sparkline": sparkline,
        "tags": _build_strategy_tags(family_label, strategy_meta, cfg),
    }


def _sort_library_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def _sort_metric(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return float("-inf")

    status_order = {
        "completed": 0,
        "no_signal": 1,
        "cached": 2,
        "config_failed": 3,
        "failed": 4,
        "idle": 5,
    }
    entries.sort(key=lambda item: (
        status_order.get(str(item.get("status")), 9),
        -_sort_metric(item.get("cum_return")),
        str(item.get("family", "")).casefold(),
        str(item.get("name", "")).casefold(),
    ))

    rank = 0
    for item in entries:
        if item.get("status") == "completed" and item.get("cum_return") is not None:
            rank += 1
            item["rank"] = rank
        else:
            item["rank"] = None
    return entries


def _scan_library_entries() -> list[dict[str, Any]]:
    if not LIBRARY_ROOT.is_dir():
        return []

    entries: list[dict[str, Any]] = []
    for directory in sorted(LIBRARY_ROOT.iterdir(), key=lambda p: p.name.casefold()):
        try:
            if not directory.is_dir() or directory.name.startswith(("_", ".")):
                continue
            cfg_path = directory / "config.ini"
            if not cfg_path.is_file():
                continue
            entries.append(_build_library_entry(directory))
        except OSError:
            # A single unreadable strategy directory must not block the catalog.
            continue
    return _sort_library_entries(entries)


def _build_catalog_filters(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    families = [{"value": "all", "label": "全部来源", "count": len(entries)}]
    for family, label in _FAMILY_FILTER_ORDER:
        count = sum(1 for item in entries if item.get("family") == family)
        if count > 0:
            families.append({"value": family, "label": label, "count": count})

    status_order = ("completed", "no_signal", "config_failed", "failed", "idle")
    statuses = [{"value": "all", "label": "全部状态", "count": len(entries)}]
    for status in status_order:
        count = sum(1 for item in entries if item.get("status") == status)
        if count > 0:
            statuses.append({
                "value": status,
                "label": _STATUS_LABELS.get(status, status),
                "count": count,
            })

    return {"families": families, "statuses": statuses}


def _build_catalog_overview(entries: list[dict[str, Any]]) -> dict[str, Any]:
    completed = [
        item for item in entries
        if item.get("status") == "completed" and item.get("cum_return") is not None
    ]
    cached = [item for item in entries if item.get("has_cache")]
    positive = [item for item in completed if (item.get("cum_return") or 0) > 0]
    high_risk = [
        item for item in completed
        if abs(item.get("max_drawdown") or 0) >= 0.25
    ]
    best = completed[0] if completed else None
    avg_return = None
    if completed:
        avg_return = round(
            sum(float(item["cum_return"]) for item in completed if item["cum_return"] is not None)
            / len(completed),
            6,
        )
    latest_ts = max(
        (str(item["timestamp"]) for item in cached if item.get("timestamp")),
        default=None,
    )

    return {
        "total": len(entries),
        "cached": len(cached),
        "completed": len(completed),
        "waiting": sum(1 for item in entries if item.get("status") == "idle"),
        "positive": len(positive),
        "high_risk": len(high_risk),
        "completion_rate": round(len(cached) / len(entries), 4) if entries else 0.0,
        "avg_return": avg_return,
        "latest_timestamp": latest_ts,
        "best": {
            "name": best.get("name"),
            "title": best.get("title"),
            "cum_return": best.get("cum_return"),
            "max_drawdown": best.get("max_drawdown"),
            "timestamp": best.get("timestamp"),
        } if best else None,
    }


def list_library() -> list[dict[str, Any]]:
    """扫描策略库，返回每个策略的概要信息。"""
    return _scan_library_entries()


def get_library_catalog() -> dict[str, Any]:
    global _library_catalog_cache
    now = time.monotonic()
    source_signature = _library_catalog_source_signature()
    with _library_catalog_cache_lock:
        cached = _library_catalog_cache
        if (
            cached is not None
            and now - cached[0] < _LIBRARY_CATALOG_CACHE_TTL_SEC
            and cached[1] == source_signature
        ):
            return json.loads(json.dumps(cached[2], ensure_ascii=False))

        entries = _scan_library_entries()
        catalog = {
            "overview": _build_catalog_overview(entries),
            "filters": _build_catalog_filters(entries),
            "items": entries,
        }
        _library_catalog_cache = (time.monotonic(), source_signature, catalog)
        return json.loads(json.dumps(catalog, ensure_ascii=False))


# ---------------------------------------------------------------------------
# 单策略数据读取
# ---------------------------------------------------------------------------

def get_library_detail(name: str) -> dict[str, Any] | None:
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    expected_module = strat_cfg.get("strategy.module", "")
    snapshot = _resolve_library_cache_snapshot(name)
    if snapshot is None:
        return None
    meta = _read_cached_meta(
        name,
        expected_module=expected_module,
        snapshot=snapshot,
    )
    if meta is None or (strat_cfg and not _cached_meta_config_compatible(meta, strat_cfg, directory=directory)):
        return None
    detail = dict(meta)
    curve_metrics = {}
    if callable(get_library_net_value):
        curve_metrics = _derive_curve_metrics(
            get_library_net_value(name, snapshot=snapshot)
        )
        if curve_metrics:
            detail.update(curve_metrics)
    if "max_drawdown" in detail:
        detail["max_drawdown"] = _normalize_drawdown_metric(detail.get("max_drawdown"))
    result = detail.get("result")
    if isinstance(result, dict):
        normalized_result = dict(result)
        if "max_drawdown" in normalized_result:
            normalized_result["max_drawdown"] = _normalize_drawdown_metric(
                normalized_result.get("max_drawdown")
            )
        if curve_metrics:
            normalized_result.update(curve_metrics)
        detail["result"] = normalized_result
    if directory.is_dir() and cfg_path.is_file():
        # Keep execution rules at the detail root as well as in the catalog
        # entry.  Detail consumers should not need to know which storage layer
        # assembled the strategy profile.
        catalog_entry = _build_library_entry(directory)
        detail["catalog_entry"] = catalog_entry
        detail["execution_rules"] = catalog_entry.get("execution_rules")
    return detail
