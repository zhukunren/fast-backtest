"""Configuration, identity, and authored-description readers for the Web library.

Strategy meaning is authored outside the Web subsystem.  This module only
validates and exposes ``strategy_description.json``; it never parses strategy
source code to infer metadata or execution semantics.
"""
from __future__ import annotations

import configparser
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


_project_root = Path(__file__).resolve().parent.parent
_web_root = Path(__file__).resolve().parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

LIBRARY_ROOT = _web_root / "strategy_library"
_WEB_BACKTEST_START = "20240101"
_WEB_BACKTEST_END = "20261231"
_STRATEGY_DESCRIPTION_MANIFEST_NAME = "strategy_description.json"
_STRATEGY_DESCRIPTION_SCHEMA_VERSION = 2
_CANONICAL_STRATEGY_MODULE_PREFIX = "strategy_library."
_DESCRIPTION_PROFILE_FIELDS = (
    "title",
    "summary",
    "buy_logic",
    "sell_logic",
    "position_text",
    "style_label",
)

_FAMILY_SPECS: tuple[tuple[str, str, str], ...] = (
    ("strategy_library.builtin", "builtin", "内置"),
    ("strategy_library.generated", "generated", "生成"),
    ("strategy_library.custom", "custom", "自定义"),
    ("strategy_library.validated", "validated", "已验证"),
)
_LOCAL_FAMILY = ("library", "策略库")
_FAMILY_FILTER_ORDER: tuple[tuple[str, str], ...] = (
    _LOCAL_FAMILY,
    ("builtin", "内置"),
    ("generated", "生成"),
    ("custom", "自定义"),
    ("validated", "已验证"),
    ("unknown", "未知"),
)

_STATUS_LABELS: dict[str, str] = {
    "completed": "已回测",
    "no_signal": "无信号",
    "config_failed": "回测失败",
    "failed": "回测失败",
    "error": "回测失败",
    "running": "运行中",
    "cached": "已回测",
    "idle": "待回测",
    "stale": "缓存不可用",
}

_DESCRIPTION_STATUS_TEXT = {
    "missing": "策略描述文件缺失",
    "invalid": "策略描述文件无效",
    "stale": "策略描述与当前源码不一致",
    "unavailable": "策略描述无法校验",
}

_BENCHMARK_NAME = "创业板指"
_BENCHMARK_DISPLAY_CODE = "399006.SZ"
_BENCHMARK_SOURCE_CODES: tuple[str, ...] = (_BENCHMARK_DISPLAY_CODE, "399006.SH")

from . import library_metadata_contract as _metadata_contract

_module_basename = _metadata_contract.module_basename
_is_local_strategy_module = _metadata_contract.is_local_strategy_module
_is_canonical_strategy_module = _metadata_contract.is_canonical_strategy_module
_resolve_library_strategy_file = _metadata_contract.resolve_library_strategy_file
_library_strategy_source_issue = _metadata_contract.library_strategy_source_issue
_local_source_file_name = _metadata_contract.local_source_file_name
_source_file_signature = _metadata_contract.source_file_signature
_stable_payload_hash = _metadata_contract.stable_payload_hash
_short_hash = _metadata_contract.short_hash
_expected_source_signature = _metadata_contract.expected_source_signature
_normalize_module_id = _metadata_contract.normalize_module_id
_pretty_name = _metadata_contract.pretty_name
_family_info = _metadata_contract.family_info
_read_strategy_description_manifest = _metadata_contract.read_strategy_description_manifest


class BacktestWindowError(ValueError):
    """Raised when a Web backtest window cannot be validated safely."""

    status_code = 400


def _parse_strategy_config(cfg_path: Path) -> dict[str, str]:
    """Parse a strategy-local config into flattened ``section.key`` values."""
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    try:
        parser.read(str(cfg_path), encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        return {}
    flat: dict[str, str] = {}
    for section in parser.sections():
        for key, value in parser.items(section):
            flat[f"{section}.{key}"] = value
    return flat


def _strategy_config_parse_error(cfg_path: Path) -> str:
    if not cfg_path.is_file():
        return ""
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    try:
        parser.read(str(cfg_path), encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError) as exc:
        return str(exc).splitlines()[0] if str(exc).strip() else type(exc).__name__
    return ""


def _parse_strategy_notes(cfg_path: Path) -> dict[str, str]:
    """Read only the explicit administrator display label from ``config.ini``."""
    display_title = ""
    try:
        lines = cfg_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return {"display_title": ""}

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("["):
            break
        if not line.startswith("#"):
            continue
        note = line.lstrip("#").strip().replace("：", ":")
        if note.startswith("显示标题:"):
            display_title = note.split(":", 1)[1].strip()
    return {"display_title": display_title}


def _split_csv_text(value: str | None) -> list[str]:
    if value is None:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def _parse_bool_text(value: Any) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _parse_int_text(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _normalize_yyyymmdd_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y%m%d")
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text).strftime("%Y%m%d")
    except ValueError:
        return text.replace("-", "")


def _require_valid_yyyymmdd(value: Any, *, field: str) -> str:
    normalized = _normalize_yyyymmdd_text(value)
    try:
        if len(normalized) != 8:
            raise ValueError
        return datetime.strptime(normalized, "%Y%m%d").strftime("%Y%m%d")
    except (TypeError, ValueError):
        raise BacktestWindowError(
            f"回测日期格式无效: {field}={value!r}"
        ) from None


def _today_yyyymmdd() -> str:
    return datetime.now().strftime("%Y%m%d")


def _min_yyyymmdd_text(*values: Any) -> str:
    normalized = [
        text
        for value in values
        if (text := _normalize_yyyymmdd_text(value))
    ]
    return min(normalized) if normalized else ""


def _latest_trade_calendar_day(start_date: str, end_date: str) -> str:
    from config import get_config
    from data import get_trade_calendar

    try:
        cfg = get_config(reload=True)
    except Exception as exc:
        raise BacktestWindowError(f"无法读取回测配置以校验交易日历: {exc}") from exc
    exchange = str(getattr(getattr(cfg, "tushare", None), "exchange", "") or "")

    try:
        calendar = get_trade_calendar(start_date, end_date, cfg=cfg)
    except Exception as exc:
        raise BacktestWindowError(f"交易日历获取失败: {exc}") from exc
    if calendar is None or calendar.empty or "cal_date" not in calendar.columns:
        raise BacktestWindowError(
            "trade_cal 为空: "
            f"exchange={exchange!r} start_date={start_date!r} end_date={end_date!r}"
        )
    try:
        normalized = []
        for value in calendar["cal_date"].tolist():
            candidate = _normalize_yyyymmdd_text(value)
            try:
                candidate = datetime.strptime(candidate, "%Y%m%d").strftime("%Y%m%d")
            except (TypeError, ValueError):
                continue
            if start_date <= candidate <= end_date:
                normalized.append(candidate)
        normalized.sort()
    except (AttributeError, IndexError, TypeError, ValueError):
        raise BacktestWindowError(
            "trade_cal 无有效 cal_date: "
            f"start_date={start_date!r} end_date={end_date!r}"
        ) from None
    if not normalized or normalized[-1] < start_date:
        raise BacktestWindowError(
            "trade_cal 在请求区间内没有交易日: "
            f"exchange={exchange!r} start_date={start_date!r} end_date={end_date!r}"
        )
    return normalized[-1]


def _probe_latest_panel_data_date(start_date: str, end_date: str) -> str:
    try:
        from config import get_config
        from data.market_panel import latest_panel_trade_date
    except ImportError as exc:
        raise BacktestWindowError(f"无法读取 panel manifest: {exc}") from exc

    try:
        cfg = get_config(reload=True)
        panel_latest = latest_panel_trade_date(cfg=cfg)
    except BacktestWindowError:
        raise
    except Exception as exc:
        raise BacktestWindowError(f"panel manifest 最新日期读取失败: {exc}") from exc

    candidate = _normalize_yyyymmdd_text(panel_latest)
    try:
        candidate = datetime.strptime(candidate, "%Y%m%d").strftime("%Y%m%d")
    except (TypeError, ValueError):
        raise BacktestWindowError(
            f"panel manifest max_trade_date 无效: {panel_latest!r}"
        ) from None
    if candidate < start_date:
        raise BacktestWindowError(
            "panel manifest 最新日期早于回测起始日: "
            f"max_trade_date={candidate!r} start_date={start_date!r}"
        )
    return candidate


def _resolve_latest_backtest_end_time(start_time: Any) -> str:
    start_date = _require_valid_yyyymmdd(start_time, field="start_date")
    today = _require_valid_yyyymmdd(_today_yyyymmdd(), field="today")
    trade_latest = _latest_trade_calendar_day(start_date, today)
    panel_latest = _probe_latest_panel_data_date(start_date, trade_latest)
    return _min_yyyymmdd_text(trade_latest, panel_latest) or trade_latest


def validate_backtest_window(start_time: Any, end_time: Any) -> None:
    """Fail closed unless the requested interval contains an open trade day."""
    start_date = _require_valid_yyyymmdd(start_time, field="start_date")
    end_date = _require_valid_yyyymmdd(end_time, field="end_date")
    if start_date > end_date:
        raise BacktestWindowError(
            f"回测日期范围无效: start_date={start_date!r} end_date={end_date!r}"
        )
    _latest_trade_calendar_day(start_date, end_date)


def _resolve_effective_backtest_window(
    strat_cfg: dict[str, Any] | None = None,
    date_overrides: dict[str, Any] | None = None,
) -> dict[str, str]:
    strat_cfg = strat_cfg or {}
    date_overrides = date_overrides or {}
    start_time = _require_valid_yyyymmdd(
        date_overrides.get("start_time")
        or strat_cfg.get("backtest.start_time")
        or _WEB_BACKTEST_START,
        field="start_date",
    )
    requested_end = _require_valid_yyyymmdd(
        date_overrides.get("end_time")
        or strat_cfg.get("backtest.end_time")
        or _WEB_BACKTEST_END,
        field="end_date",
    )
    latest_end = _resolve_latest_backtest_end_time(start_time)
    effective_end = _min_yyyymmdd_text(requested_end, latest_end) or requested_end or latest_end
    if start_time and effective_end and start_time > effective_end:
        raise BacktestWindowError(
            f"回测有效日期范围无效: start_date={start_time!r} end_date={effective_end!r}"
        )
    return {"start_time": start_time, "end_time": effective_end}


def _resolve_module_file(module: str) -> Path | None:
    module = str(module or "").strip()
    if (
        not module
        or not module.startswith(_CANONICAL_STRATEGY_MODULE_PREFIX)
        or ".." in module
        or "/" in module
        or "\\" in module
    ):
        return None
    parts = module.split(".")
    if any(
        not part
        or part.startswith("_")
        or re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", part) is None
        for part in parts
    ):
        return None
    project_root = _project_root.resolve()
    path = _project_root.joinpath(*parts).with_suffix(".py")
    try:
        resolved = path.resolve()
        resolved.relative_to(project_root)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def _relative_source_path(source_path: Path | None) -> str | None:
    if source_path is None:
        return None
    try:
        return source_path.resolve().relative_to(_project_root.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return str(source_path)


def _read_strategy_description_manifest(
    directory: Path,
    source_path: Path | None,
) -> dict[str, Any]:
    return _metadata_contract.read_strategy_description_manifest(directory, source_path)


def _build_strategy_profile(
    *,
    directory: Path,
    notes: dict[str, str],
    source_path: Path | None,
    fallback_title: str,
) -> dict[str, Any]:
    description = _read_strategy_description_manifest(directory, source_path)
    status = str(description["status"])
    manifest = description.get("manifest")
    display_title = str(notes.get("display_title") or "").strip()

    if isinstance(manifest, dict):
        profile = manifest["profile"]
        return {
            "title": str(profile["title"]).strip(),
            "display_title": display_title,
            "summary": str(profile["summary"]).strip(),
            "buy_logic": str(profile["buy_logic"]).strip(),
            "sell_logic": str(profile["sell_logic"]).strip(),
            "position_text": str(profile["position_text"]).strip(),
            "style_label": str(profile["style_label"]).strip(),
            "description_status": status,
            "description_diagnostics": [],
            "strategy_description": manifest,
        }

    status_text = _DESCRIPTION_STATUS_TEXT.get(status, "策略描述不可用")
    return {
        "title": fallback_title,
        "display_title": display_title,
        "summary": status_text,
        "buy_logic": "",
        "sell_logic": "",
        "position_text": "-",
        "style_label": "未声明",
        "description_status": status,
        "description_diagnostics": list(description.get("diagnostics") or []),
        "strategy_description": None,
    }
