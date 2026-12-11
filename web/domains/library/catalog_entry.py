"""Read strategy directories and build ordered catalog entries."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path, PureWindowsPath
from typing import Any

from web.cache.contracts import meta_error, meta_status
from web.library import cache as library_cache
from web.library import cache_identity as library_cache_identity
from web.library.analysis import _coerce_finite_float as parse_metric
from web.library.analysis import derive_comparable_metrics, normalize_drawdown_metric
from web.library.cache_identity import CacheEnvironmentSignature
from web.library.evaluation_identity import public_evaluation_identity
from web.library.metadata import (
    _STATUS_LABELS,
    _WEB_BACKTEST_END,
    _WEB_BACKTEST_START,
    LIBRARY_ROOT,
    StrategyConfigSnapshot,
    _build_strategy_profile,
    _family_info,
    _is_local_strategy_module,
    _local_source_file_name,
    _module_basename,
    _normalize_yyyymmdd_text,
    _parse_bool_text,
    _parse_int_text,
    _pretty_name,
    _read_strategy_config_snapshot,
    _relative_source_path,
    _resolve_library_strategy_file,
    _split_csv_text,
)


def build_library_entry(
    directory: Path,
    *,
    configuration: StrategyConfigSnapshot | None = None,
    environment: CacheEnvironmentSignature | None = None,
    cache: library_cache.LibraryCacheContext | None = None,
) -> dict[str, Any]:
    """Project one strategy directory into the catalog/detail entry shape."""
    configuration = configuration or _read_strategy_config_snapshot(directory / "config.ini")
    cfg = configuration.values
    notes = configuration.notes
    module = cfg.get("strategy.module", "").strip()
    family, family_label = _family_info(module)

    source_path = _resolve_library_strategy_file(directory, module)
    source_snapshot = _local_source_file_name(directory, source_path) if _is_local_strategy_module(module) else None
    cache = cache or library_cache._resolve_library_cache_context(directory.name)
    raw_cached_meta = cache.meta
    cache_diag = library_cache._diagnose_library_cache(directory.name, cache, config_error=configuration.error)
    cached_meta = raw_cached_meta if cache_diag.get("cache_status") in {"valid", "failed"} else None
    # A published generation is the historical result shown by the Web
    # library. Source/config changes do not turn that result into an expired
    # one; generation integrity and the recorded run status remain authoritative.
    metric_meta = cached_meta
    if metric_meta is None and isinstance(raw_cached_meta, dict) and cache_diag.get("cache_status") == "invalid":
        metric_meta = raw_cached_meta
    # Meaningful strategy prose comes only from the verified authored manifest.
    # A config comment may provide an explicit administrator display label.
    fallback_title = _pretty_name(directory.name)
    profile = _build_strategy_profile(
        directory=directory, notes=notes, source_path=source_path, fallback_title=fallback_title
    )
    title = profile.get("display_title") or profile["title"]
    summary = profile["summary"]

    start = _normalize_yyyymmdd_text(cfg.get("backtest.start_time") or _WEB_BACKTEST_START) or _WEB_BACKTEST_START
    end = _normalize_yyyymmdd_text(cfg.get("backtest.end_time") or _WEB_BACKTEST_END) or _WEB_BACKTEST_END
    offset_days = _parse_int_text(cfg.get("backtest.offset_days"))
    universe = _split_csv_text(cfg.get("backtest.universe_prefixes"))

    result = metric_meta.get("result", {}) if metric_meta is not None else {}
    if cache_diag.get("cache_status") == "failed":
        # A failed attempt is the current state. Never expose metrics or a
        # curve left in a legacy failure metadata file as a usable result.
        result = {}
    if not isinstance(result, dict):
        result = {}
    status = "idle"
    if cached_meta is not None:
        status = meta_status(cached_meta) or "cached"
    elif cache_diag.get("cache_status") == "invalid" and raw_cached_meta is not None:
        status = "stale"
    elif cache_diag.get("latest_attempt_status") in {"failed", "config_failed", "error"}:
        status = str(cache_diag.get("latest_attempt_status"))
    error = meta_error(cached_meta) or (
        str(cache_diag.get("latest_attempt_error") or "") if status in {"failed", "config_failed", "error"} else ""
    )

    sparkline = None
    if cache_diag.get("cache_status") != "failed" and isinstance(metric_meta, dict) and "sparkline" in metric_meta:
        sparkline = metric_meta["sparkline"]

    description_manifest = profile.get("strategy_description")
    description_runtime = description_manifest.get("runtime", {}) if isinstance(description_manifest, dict) else {}
    top_n = _parse_int_text(description_runtime.get("top_n"))
    portfolio_num_j = _parse_int_text(description_runtime.get("portfolio_num_j"))
    portfolio_num_i = _parse_int_text(description_runtime.get("portfolio_num_i"))
    portfolio_engine = str(cfg.get("portfolio.engine") or "").strip().casefold()
    from backtest.engines.contracts import ENGINE_DEFINITIONS

    definition = ENGINE_DEFINITIONS.get(portfolio_engine)
    is_dynamic_target_weight = definition is not None and definition.uses_strategy_weights
    if not is_dynamic_target_weight and top_n is None and portfolio_num_j is not None and portfolio_num_i is not None:
        top_n = portfolio_num_j * portfolio_num_i
    if is_dynamic_target_weight:
        top_n = None
        portfolio_num_j = None
        portfolio_num_i = None
        portfolio_label = "动态目标权重"
    else:
        portfolio_label = (
            f"{portfolio_num_j}x{portfolio_num_i}"
            if portfolio_num_j not in (None, "") and portfolio_num_i not in (None, "")
            else None
        )
    version_summary = library_cache_identity._build_strategy_version_summary(
        directory,
        cfg,
        source_path=source_path,
        cached_meta=raw_cached_meta,
        cache_status=cache_diag.get("cache_status"),
        environment=environment,
    )

    evaluation_identity = (
        metric_meta.get("evaluation_identity")
        if isinstance(metric_meta, dict) and isinstance(metric_meta.get("evaluation_identity"), dict)
        else None
    )
    if isinstance(evaluation_identity, dict):
        evaluation_identity = dict(evaluation_identity)
        if not evaluation_identity.get("execution_config_hash"):
            evaluation_identity["execution_config_hash"] = evaluation_identity.get("resolved_config_hash") or None
    evaluation_id = str((evaluation_identity or {}).get("id") or "")
    evaluation_context_id = str((evaluation_identity or {}).get("context_id") or "")
    evaluation_default_eligible = (
        bool(evaluation_identity.get("default_eligible")) if isinstance(evaluation_identity, dict) else None
    )
    metric_window = library_cache_identity._cached_meta_window(metric_meta)
    if not metric_window["start_time"]:
        metric_window["start_time"] = str(cache_diag.get("cache_actual_start_time") or start)
    if not metric_window["end_time"]:
        metric_window["end_time"] = str(cache_diag.get("cache_actual_end_time") or end)
    annualized_return = cache.snapshot.annualized_return if cache.snapshot is not None else None
    comparable_metrics = derive_comparable_metrics(result, annualized_return)
    evaluation_window_label = (
        f"{metric_window['start_time']} 至 {metric_window['end_time']}"
        if metric_window["start_time"] or metric_window["end_time"]
        else ""
    )
    evaluation_comparable = (
        True
        if cache_diag.get("cache_status") == "valid"
        and status in {"completed", "no_signal", "cached"}
        and bool(metric_window.get("start_time"))
        and bool(metric_window.get("end_time"))
        else None
    )

    display_source = _relative_source_path(source_path)
    if display_source and (Path(display_source).is_absolute() or PureWindowsPath(display_source).is_absolute()):
        display_source = None
    display_module = module
    if Path(module).is_absolute() or PureWindowsPath(module).is_absolute():
        display_module = PureWindowsPath(module).name
    return {
        "name": directory.name,
        "title": title,
        "summary": summary,
        "buy_logic": profile["buy_logic"],
        "sell_logic": profile["sell_logic"],
        "position_text": profile["position_text"],
        "style_label": profile["style_label"],
        "description_status": profile["description_status"],
        "description_diagnostics": profile["description_diagnostics"],
        "strategy_description": description_manifest,
        "module": display_module,
        "module_short": _module_basename(module),
        "family": family,
        "family_label": family_label,
        "source_file": display_source,
        "local_source_file": source_snapshot,
        **{
            key: value
            for key, value in version_summary.items()
            if key not in {"git_commit", "git_describe", "git_dirty"}
        },
        "status": status,
        "status_label": _STATUS_LABELS.get(status, status),
        "error": "回测失败，详细原因见运行日志" if error else "",
        "has_cache": cache_diag.get("cache_status") == "valid" and cached_meta is not None,
        "cache_status": cache_diag.get("cache_status"),
        "cache_reason": "缓存校验未通过" if cache_diag.get("cache_reason") else "",
        "cache_generation_id": cache_diag.get("cache_generation_id"),
        "cache_artifact_count": cache_diag.get("cache_artifact_count"),
        "cache_size_bytes": cache_diag.get("cache_size_bytes"),
        "cache_actual_start_time": cache_diag.get("cache_actual_start_time"),
        "cache_actual_end_time": cache_diag.get("cache_actual_end_time"),
        "cache_date_source": cache_diag.get("cache_date_source"),
        "latest_attempt_generation_id": cache_diag.get("latest_attempt_generation_id"),
        "latest_attempt_status": cache_diag.get("latest_attempt_status"),
        "latest_attempt_error": "近期回测失败，详细原因见运行日志" if cache_diag.get("latest_attempt_error") else "",
        "latest_attempt_activated": cache_diag.get("latest_attempt_activated"),
        "latest_attempt_evaluation_id": cache_diag.get("latest_attempt_evaluation_id"),
        "latest_attempt_evaluation_context_id": cache_diag.get("latest_attempt_evaluation_context_id"),
        "latest_attempt_run_kind": cache_diag.get("latest_attempt_run_kind"),
        "evaluation_identity": public_evaluation_identity(evaluation_identity)
        if evaluation_identity is not None
        else None,
        "evaluation_id": evaluation_id or None,
        "evaluation_context_id": evaluation_context_id or None,
        "evaluation_default_eligible": evaluation_default_eligible,
        "evaluation_status": "valid" if cache_diag.get("cache_status") == "valid" else status,
        "evaluation_status_label": "评估有效"
        if cache_diag.get("cache_status") == "valid"
        else _STATUS_LABELS.get(status, status),
        "evaluation_comparable": evaluation_comparable,
        "evaluation_window": metric_window,
        "evaluation_window_label": evaluation_window_label,
        "style": profile["style_label"],
        "portfolio": "target_weight" if is_dynamic_target_weight else portfolio_label,
        "portfolio_engine": portfolio_engine or None,
        "portfolio_mode": "target_weight" if is_dynamic_target_weight else None,
        "is_dynamic_target_weight": is_dynamic_target_weight,
        "timestamp": metric_meta.get("timestamp") if metric_meta else None,
        "duration_sec": metric_meta.get("duration_sec") if metric_meta else None,
        "start_time": start,
        "end_time": end,
        "offset_days": offset_days,
        "universe_prefixes": universe,
        "exclude_bj": _parse_bool_text(cfg.get("backtest.exclude_bj")),
        "exclude_st": _parse_bool_text(cfg.get("backtest.exclude_st")),
        "top_n": top_n,
        "portfolio_label": portfolio_label,
        "portfolio_num_j": portfolio_num_j,
        "portfolio_num_i": portfolio_num_i,
        "cum_return": result.get("cum_return"),
        "ann_return": comparable_metrics["ann_return"],
        "sharpe": comparable_metrics["sharpe"],
        "calmar": comparable_metrics["calmar"],
        "max_drawdown": normalize_drawdown_metric(result.get("max_drawdown")),
        "final_net_value": result.get("final_net_value"),
        "trade_count": result.get("actual_segment_trade_count"),
        "avg_trade_return": result.get("actual_segment_avg_trade_return"),
        "win_rate": result.get("actual_segment_win_rate"),
        "sparkline": sparkline,
        "tags": [],
    }


def sort_library_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    status_order = {
        "completed": 0,
        "no_signal": 1,
        "cached": 1,
        "stale": 2,
        "config_failed": 3,
        "failed": 4,
        "error": 4,
        "idle": 5,
    }

    def risk_score(item: dict[str, Any]) -> float:
        for key in ("sharpe", "calmar", "ann_return", "cum_return"):
            value = parse_metric(item.get(key))
            if value is not None:
                return float(value)
        return float("-inf")

    entries.sort(
        key=lambda item: (
            status_order.get(str(item.get("status")), 9),
            -risk_score(item),
            str(item.get("family", "")).casefold(),
            str(item.get("name", "")).casefold(),
        )
    )

    rank = 0
    for item in entries:
        if item.get("status") in {"completed", "no_signal", "cached"} and item.get("cum_return") is not None:
            rank += 1
            item["rank"] = rank
            item["rank_scope"] = "backtest_window"
        else:
            item["rank"] = None
            item["rank_scope"] = None
    return entries


def scan_library_entries(
    library_root: Path = LIBRARY_ROOT, *, configurations: Mapping[Path, StrategyConfigSnapshot] | None = None
) -> list[dict[str, Any]]:
    if not library_root.is_dir():
        return []

    entries: list[dict[str, Any]] = []
    environment = None
    from core.strategy_catalog import publication_directories

    for directory in publication_directories(library_root):
        try:
            cfg_path = directory / "config.ini"
            if environment is None:
                environment = library_cache_identity._read_cache_environment_signature()
            configuration = configurations.get(cfg_path) if configurations is not None else None
            entries.append(build_library_entry(directory, configuration=configuration, environment=environment))
        except OSError:
            # A single unreadable strategy directory must not block the catalog.
            continue
    return sort_library_entries(entries)


__all__ = ["build_library_entry", "scan_library_entries", "sort_library_entries"]
