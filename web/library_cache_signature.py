"""Pure cache-window helpers for the Web strategy library."""
from __future__ import annotations

from typing import Any

from web.library_metadata import (
    _WEB_BACKTEST_END,
    _WEB_BACKTEST_START,
    _normalize_yyyymmdd_text,
)


def _configured_backtest_window(strat_cfg: dict[str, Any]) -> dict[str, str]:
    start = (
        _normalize_yyyymmdd_text(
            strat_cfg.get("backtest.start_time") or _WEB_BACKTEST_START
        )
        or _WEB_BACKTEST_START
    )
    end = (
        _normalize_yyyymmdd_text(
            strat_cfg.get("backtest.end_time") or _WEB_BACKTEST_END
        )
        or _WEB_BACKTEST_END
    )
    return {
        "start_time": start,
        "end_time": end,
    }


def _date_overrides_change_config_window(
    strat_cfg: dict[str, Any],
    date_overrides: dict[str, Any] | None,
) -> bool:
    if not isinstance(date_overrides, dict):
        return False
    configured = _configured_backtest_window(strat_cfg)
    override_start = (
        _normalize_yyyymmdd_text(date_overrides.get("start_time"))
        or configured["start_time"]
    )
    override_end = (
        _normalize_yyyymmdd_text(date_overrides.get("end_time"))
        or configured["end_time"]
    )
    return (
        override_start != configured["start_time"]
        or override_end != configured["end_time"]
    )


def _cache_window_error(
    signature: dict[str, Any],
    strat_cfg: dict[str, Any],
) -> str:
    date_source = str(signature.get("date_source") or "")
    if date_source not in {"config", "latest_available", "override"}:
        return "缓存日期来源无效"
    configured_window = signature.get("configured_window")
    effective_window = signature.get("effective_window")
    if configured_window != _configured_backtest_window(strat_cfg):
        return "回测配置窗口不一致"
    if not isinstance(effective_window, dict):
        return "缓存缺少有效回测窗口"
    normalized_effective = {
        "start_time": _normalize_yyyymmdd_text(effective_window.get("start_time")),
        "end_time": _normalize_yyyymmdd_text(effective_window.get("end_time")),
    }
    if (
        normalized_effective != effective_window
        or not normalized_effective["start_time"]
        or not normalized_effective["end_time"]
    ):
        return "缓存有效回测窗口无效"
    if normalized_effective["start_time"] > normalized_effective["end_time"]:
        return "缓存有效回测窗口起始日晚于截止日"
    if date_source == "config" and effective_window != configured_window:
        return "缓存配置窗口与有效窗口不一致"
    if date_source == "latest_available":
        configured_start = str(configured_window.get("start_time") or "")
        if effective_window["start_time"] != configured_start:
            return "缓存最新可用窗口起始日不一致"
        if effective_window["end_time"] > configured_window["end_time"]:
            return "缓存最新可用窗口超出配置截止日"
    if date_source == "override" and configured_window == effective_window:
        return "缓存覆盖窗口未体现日期覆盖"
    return ""


def _cached_meta_window(cached_meta: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(cached_meta, dict):
        return {"start_time": "", "end_time": ""}

    # Prefer the recorded generation window while retaining legacy metadata.
    candidates: list[Any] = []
    evaluation = cached_meta.get("evaluation_identity")
    if isinstance(evaluation, dict):
        candidates.extend(
            evaluation.get(key)
            for key in ("effective_window", "configured_window")
        )
    signature = cached_meta.get("cache_config")
    if isinstance(signature, dict):
        candidates.extend(
            signature.get(key)
            for key in ("effective_window", "configured_window")
        )
    candidates.extend(
        cached_meta.get(key)
        for key in ("effective_window", "configured_window", "evaluation_window", "backtest")
    )

    start = ""
    end = ""
    for window in candidates:
        if not isinstance(window, dict):
            continue
        start = start or _normalize_yyyymmdd_text(
            window.get("start_time") or window.get("start")
        )
        end = end or _normalize_yyyymmdd_text(
            window.get("end_time") or window.get("end")
        )
        if start and end:
            break
    return {"start_time": start, "end_time": end}
