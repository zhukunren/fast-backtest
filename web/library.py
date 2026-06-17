"""
策略库管理器。

策略库位于 web 子系统本地的 strategy_library/ 下，每个子目录为一个策略：
  strategy_name/
    config.ini    — 策略模块 + 回测参数覆盖
    strategy.py   — 策略源码
    cache/        — 回测缓存（meta.json, net_value.json, market_state.json, trades.json, daily_holdings.json）

对外接口:
  list_library()              → 全部策略条目（供运行器 / 内部逻辑使用）
  get_library_catalog()       → 策略库目录页数据（overview + filters + items）
  get_library_detail(name)    → 单策略详情
  get_library_net_value(name) → 净值曲线 + daily_holdings
  get_library_trades(name)    → 交易记录
  run_library_backtest(name)  → 运行回测并缓存
"""
from __future__ import annotations

import ast
import copy
import configparser
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from backtest.results import PortfolioArtifacts, PortfolioStageResult
from backtest.reporting.market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from config import apply_config_overrides, config_cache_scope, get_config
from web.execution import execute_web_backtest
from web.exporter import (
    build_daily_holdings_payload,
    build_market_state_payload,
    build_net_value_payload,
    build_positions_payload,
    build_trades_payload,
)
from web.log_service import log_event
from web.progress_state import ProgressState
from web.run_config import build_library_run_overrides
from web.run_result_payloads import apply_duration, build_library_run_result

_project_root = Path(__file__).resolve().parent.parent
_web_root = Path(__file__).resolve().parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

# 策略文件和配置固定存放在 web 子系统，避免依赖主项目 output/ 运行产物目录。
LIBRARY_ROOT = _web_root / "strategy_library"
_WEB_BACKTEST_START = "20240101"
_WEB_BACKTEST_END = "20261231"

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

_STRATEGY_DISPLAY_OVERRIDES: dict[str, dict[str, str]] = {
    "ai_exhaustion_rsi_reversal": {
        "title": "超跌修复反转",
        "buy_logic": "当天下跌超过 3%、成交量比近阶段平均水平放大至少 30%、收盘重新站上短期均线、短期均线继续向上、当天高低波动超过 1%，并且下探回升幅度超过 1% 或 6 日强弱值低于 55",
        "sell_logic": "当天重新转涨，或 5 个交易日累计涨幅超过 4%，或收盘价跌回短期均线下方",
        "style_label": "超跌反转型",
    },
    "bulk_0212_rsi_reclaim": {
        "title": "RSI回踩修复-短持版",
        "buy_logic": "中期趋势未破、短周期 RSI 自低位上穿 32 且强于长周期 RSI，近 5 日回撤不过深，并出现下影修复或收阳确认，成交量不弱于近 14 日均量",
        "sell_logic": "持有满 4 天，或 RSI 升至 62 上方，或收盘跌破中期均线，或单日跌幅超过 5%",
        "style_label": "超跌修复型",
    },
    "bulk_0215_rsi_reclaim": {
        "title": "RSI回踩修复",
        "buy_logic": "中期趋势未破、短周期 RSI 自低位上穿 32 且强于长周期 RSI，近 5 日回撤不过深，并出现下影修复或收阳确认",
        "sell_logic": "持有满 7 天，或 RSI 升至高位，或收盘跌破中期均线，或单日跌幅超过 5%",
        "style_label": "超跌修复型",
    },
    "bulk_0312_rsi_reclaim": {
        "title": "RSI回踩修复-沪指突破择时",
        "buy_logic": "以上证指数突破近 28 日高点为择时前提，中期趋势未破、短周期 RSI 自低位上穿 37 且强于长周期 RSI，近 5 日回撤不过深，并出现下影修复或收阳确认，成交量不弱于近 19 日均量",
        "sell_logic": "持有满 4 天，或 RSI 升至 62 上方，或收盘跌破中期均线，或单日跌幅超过 5%",
        "style_label": "指数择时修复型",
    },
    "bulk_0315_rsi_reclaim": {
        "title": "RSI回踩修复-创业板择时",
        "buy_logic": "以创业板指数 7 日均线站上 52 日均线且指数位于长均线上方为择时前提，中期趋势未破、短周期 RSI 自低位上穿 37 且强于长周期 RSI，近 5 日回撤不过深，并出现下影修复或收阳确认，成交量不弱于近 19 日均量",
        "sell_logic": "持有满 7 天，或 RSI 升至高位，或收盘跌破中期均线，或单日跌幅超过 5%",
        "style_label": "指数择时修复型",
    },
    "bulk_0316_rsi_reclaim": {
        "title": "RSI回踩修复-双持仓快切",
        "buy_logic": "中期趋势未破、短周期 RSI 自低位上穿 37 且强于长周期 RSI，近 5 日回撤不过深，并出现下影修复或收阳确认，成交量不弱于近 19 日均量，采用 3x2 组合分散持仓",
        "sell_logic": "持有满 3 天，或 RSI 升至 59 上方，或收盘跌破中期均线，或单日跌幅超过 5%",
        "style_label": "超跌修复型",
    },
    "ai_iterative_momentum": {
        "title": "AI迭代动量",
        "buy_logic": "当天下跌超过 3%、成交量比近阶段平均水平放大至少 30%，并且收盘重新站上短期均线",
        "sell_logic": "当天重新转涨，或 5 个交易日累计涨幅超过 4%",
        "style_label": "动量回撤型",
    },
    "ai_volatility_confirmed_reversal": {
        "title": "波动确认反转",
        "buy_logic": "当天下跌超过 3%、成交量比近阶段平均水平放大至少 30%、收盘重新站上短期均线、短期均线继续向上，并且当天高低波动超过 1%",
        "sell_logic": "当天重新转涨，或 5 个交易日累计涨幅超过 4%，或收盘价跌回短期均线下方",
        "style_label": "波动反转型",
    },
    "breakout_20": {
        "title": "20日突破",
        "buy_logic": "收盘价上穿前 20 个交易日最高价",
        "sell_logic": "收盘价下破前 10 个交易日最低价",
        "style_label": "趋势突破型",
    },
    "codex_focus_medium_frontier_ge2": {
        "title": "中频回撤受控反转",
        "buy_logic": "短、中、长期趋势同时向上、近 60 个交易日累计涨幅超过 5%、当天下跌在 2.8% 到 4.6% 之间、当天高低波动超过 6%、收盘前形成的实体部分至少占当天波动的 28.5%、下探回升部分不超过当天波动的 20%、冲高回落部分不超过当天波动的 26%、收盘价至少高于当天最低点 2%，并且成交量比近阶段平均水平放大至少 62.5%",
        "sell_logic": "持有满 4 天，或当天涨幅达到 1.2%，或 3 个交易日累计涨幅达到 2.6%，或当天下跌达到 4.3%，或 3 个交易日累计跌幅达到 5.2%，或收盘价跌回短期均线下方",
        "style_label": "趋势反转型",
    },
    "codex_2024_2026_qualified_reclaim_chase": {
        "title": "双段追击修复",
        "buy_logic": "自 2024 年起启用突破追击，要求创 20 日新高、短均线强势、近 3 至 5 日加速、实体和收盘位置强，并通过创业板指择时过滤 2026 年后的过热段；2024-2025 年同时保留趋势回撤修复入口，要求多周期均线向上、单日回撤和日内结构符合修复形态并放量",
        "sell_logic": "持有满 5 天，或 3 个交易日累计涨幅达到 4%，或单日跌幅达到 4.3%，或 3 个交易日累计跌幅达到 5.2%，或收盘价跌回 20 日均线下方",
        "style_label": "择时追击型",
    },
    "gen_1004": {
        "title": "长下影确认反转",
        "buy_logic": "下探回升部分超过当天波动的 10%、实体部分不超过当天波动的 90%、当天下跌超过 3%、6 日强弱值低于 75、成交量比近阶段平均水平放大至少 30%、短期均线继续向上、收盘重新站上短期均线，并且当天高低波动超过 1%",
        "sell_logic": "当天重新转涨，或 5 个交易日累计涨幅超过 4%，或收盘价跌回短期均线下方",
        "style_label": "长下影反转型",
    },
}

_STATUS_LABELS: dict[str, str] = {
    "completed": "已回测",
    "no_signal": "无信号",
    "config_failed": "回测失败",
    "failed": "回测失败",
    "running": "运行中",
    "cached": "已回测",
    "idle": "待回测",
}

_BENCHMARK_NAME = "创业板指"
_BENCHMARK_DISPLAY_CODE = "399006.SZ"
_BENCHMARK_SOURCE_CODES: tuple[str, ...] = (
    _BENCHMARK_DISPLAY_CODE,
    "399006.SH",
)

# ---------------------------------------------------------------------------
# 进度跟踪
# ---------------------------------------------------------------------------

_progress_state = ProgressState(current_key="current", include_task_metadata=True)


def _empty_progress() -> dict[str, Any]:
    return _progress_state.empty()


def get_progress() -> dict[str, Any]:
    return _progress_state.snapshot(deep=True)


def is_running() -> bool:
    return _progress_state.is_running()


def reset_progress_state() -> dict[str, Any]:
    """Reset library backtest progress state and return the empty snapshot."""
    return _progress_state.reset(deep=True)


def cancel_progress_state(reason: str = "cancelled") -> dict[str, Any]:
    """Mark library backtest progress as cancelled and return a detached snapshot."""
    return _progress_state.cancel(reason=reason, deep=True)


# ---------------------------------------------------------------------------
# 策略库扫描
# ---------------------------------------------------------------------------

def _parse_strategy_config(cfg_path: Path) -> dict[str, str]:
    """解析策略目录下的 config.ini，返回扁平 key=value 字典。"""
    parser = configparser.ConfigParser(
        interpolation=None, inline_comment_prefixes=("#", ";")
    )
    try:
        parser.read(str(cfg_path), encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError):
        return {}
    flat: dict[str, str] = {}
    for sec in parser.sections():
        for key, val in parser.items(sec):
            flat[f"{sec}.{key}"] = val
    return flat


def _strategy_config_parse_error(cfg_path: Path) -> str:
    if not cfg_path.is_file():
        return ""
    parser = configparser.ConfigParser(
        interpolation=None, inline_comment_prefixes=("#", ";")
    )
    try:
        parser.read(str(cfg_path), encoding="utf-8")
    except (configparser.Error, OSError, UnicodeError) as exc:
        return str(exc).splitlines()[0] if str(exc).strip() else type(exc).__name__
    return ""


def _parse_strategy_notes(cfg_path: Path) -> dict[str, str]:
    """读取 config.ini 顶部注释中的标题 / 简介。"""
    title = ""
    summary = ""
    try:
        for raw_line in cfg_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("["):
                break
            if not line.startswith("#"):
                continue
            note = line.lstrip("#").strip().replace("：", ":")
            if note.startswith("策略:"):
                title = note.split(":", 1)[1].strip()
            elif note.startswith("说明:"):
                summary = note.split(":", 1)[1].strip()
    except Exception:
        return {"title": "", "summary": ""}
    return {"title": title, "summary": summary}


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


def _today_yyyymmdd() -> str:
    return datetime.now().strftime("%Y%m%d")


def _min_yyyymmdd_text(*values: Any) -> str:
    normalized: list[str] = []
    for value in values:
        text = _normalize_yyyymmdd_text(value)
        if text:
            normalized.append(text)
    return min(normalized) if normalized else ""


def _latest_trade_calendar_day(start_date: str, end_date: str) -> str:
    from data import get_trade_calendar

    try:
        cal = get_trade_calendar(start_date, end_date, cfg=None)
    except Exception:
        return ""

    if cal is None or cal.empty or "cal_date" not in cal.columns:
        return ""

    try:
        latest = cal["cal_date"].iloc[-1]
        return latest.strftime("%Y%m%d")
    except Exception:
        return ""


def _probe_latest_stock_data_date(start_date: str, end_date: str) -> str:
    try:
        from config import get_config
        from data import read_daily_from_mysql
    except Exception:
        return ""

    try:
        cfg = get_config(reload=True)
    except Exception:
        return ""

    symbol_code = str(getattr(cfg.backtest, "default_stock_code", "") or "").strip()
    if not symbol_code:
        return ""

    try:
        df = read_daily_from_mysql(
            symbol_code,
            start_date=start_date,
            end_date=end_date,
            columns=["trade_date", "close"],
            cfg=cfg,
        )
    except Exception:
        return ""

    if df is None or df.empty or "trade_date" not in df.columns:
        return ""

    try:
        latest = df["trade_date"].iloc[-1]
    except Exception:
        return ""

    if hasattr(latest, "strftime"):
        try:
            return latest.strftime("%Y%m%d")
        except Exception:
            pass
    return _normalize_yyyymmdd_text(latest)


def _latest_cached_strategy_date(start_date: Any = "", end_date: Any = "") -> str:
    start_text = _normalize_yyyymmdd_text(start_date)
    end_text = _normalize_yyyymmdd_text(end_date)
    latest = ""
    if not LIBRARY_ROOT.is_dir():
        return latest

    for directory in sorted(LIBRARY_ROOT.iterdir(), key=lambda p: p.name.casefold()):
        if not directory.is_dir():
            continue
        p = directory / "cache" / "net_value.json"
        if not p.is_file():
            continue
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        dates = payload.get("dates")
        if not isinstance(dates, list) or not dates:
            continue

        date_text = _normalize_yyyymmdd_text(dates[-1])
        if not date_text:
            continue
        if start_text and date_text < start_text:
            continue
        if end_text:
            date_text = _min_yyyymmdd_text(date_text, end_text)
        if date_text and (not latest or date_text > latest):
            latest = date_text

    return latest


def _resolve_latest_backtest_end_time(start_time: Any) -> str:
    start_date = _normalize_yyyymmdd_text(start_time)
    today = _today_yyyymmdd()
    if not start_date:
        return today

    trade_latest = _latest_trade_calendar_day(start_date, today) or today
    stock_latest = _probe_latest_stock_data_date(start_date, trade_latest)
    if stock_latest:
        return _min_yyyymmdd_text(trade_latest, stock_latest) or trade_latest

    cached_latest = _latest_cached_strategy_date(start_date, trade_latest)
    if cached_latest:
        return _min_yyyymmdd_text(trade_latest, cached_latest) or cached_latest

    return trade_latest


def _resolve_effective_backtest_window(
    strat_cfg: dict[str, Any] | None = None,
    date_overrides: dict[str, Any] | None = None,
) -> dict[str, str]:
    strat_cfg = strat_cfg or {}
    date_overrides = date_overrides or {}
    start_time = _normalize_yyyymmdd_text(
        date_overrides.get("start_time")
        or strat_cfg.get("backtest.start_time")
        or _WEB_BACKTEST_START
    )
    requested_end = _normalize_yyyymmdd_text(
        date_overrides.get("end_time")
        or strat_cfg.get("backtest.end_time")
        or _WEB_BACKTEST_END
    )
    latest_end = _resolve_latest_backtest_end_time(start_time)
    effective_end = _min_yyyymmdd_text(requested_end, latest_end) or requested_end or latest_end
    return {
        "start_time": start_time,
        "end_time": effective_end,
    }


def _save_env_override(saved: dict[str, str | None], key: str, value: str) -> None:
    if key not in saved:
        saved[key] = os.environ.get(key)
    os.environ[key] = value


def _apply_web_run_env_defaults(
    saved: dict[str, str | None],
    strat_cfg: dict[str, str],
) -> None:
    _save_env_override(saved, "RUN_QUIET", "1")
    _save_env_override(saved, "FAST_PIPELINE", strat_cfg.get("run.fast_pipeline", "1"))
    # Web panel already renders net value from exported JSON; do not pop a browser plot window.
    _save_env_override(saved, "PLOT_NET_VALUE", "0")


def _apply_web_backtest_window(
    saved: dict[str, str | None],
    strat_cfg: dict[str, str],
) -> tuple[str, str]:
    del strat_cfg
    start_time = _WEB_BACKTEST_START
    end_time = _WEB_BACKTEST_END
    _save_env_override(saved, "START_TIME", start_time)
    _save_env_override(saved, "TRADE_CAL_START", start_time)
    _save_env_override(saved, "END_TIME", end_time)
    _save_env_override(saved, "TRADE_CAL_END", end_time)
    return start_time, end_time


def _module_basename(module: str) -> str:
    return module.rsplit(".", 1)[-1] if "." in module else module


def _is_local_strategy_module(module: Any) -> bool:
    text = str(module or "").strip()
    if not text:
        return False
    return "/" in text or "\\" in text or text.lower().endswith(".py")


def _resolve_library_strategy_file(directory: Path, module: Any) -> Path | None:
    """Resolve a web-library strategy module to a file inside its own directory."""
    text = str(module or "").strip()
    if not _is_local_strategy_module(text):
        return None
    candidate = Path(text)
    if candidate.is_absolute():
        return None
    try:
        base = directory.resolve()
        resolved = (directory / candidate).resolve()
        resolved.relative_to(base)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def _library_strategy_source_issue(directory: Path, module: Any) -> str:
    text = str(module or "").strip()
    if not text:
        return "missing_strategy_module"
    if not _is_local_strategy_module(text):
        return "external_module_reference"
    if _resolve_library_strategy_file(directory, text) is None:
        return "strategy_file_not_found"
    return ""


def _local_source_file_name(directory: Path, source_path: Path | None) -> str | None:
    if source_path is None:
        return None
    try:
        return str(source_path.resolve().relative_to(directory.resolve())).replace("\\", "/")
    except (OSError, RuntimeError, ValueError):
        return source_path.name


def _source_file_signature(directory: Path, source_path: Path | None) -> dict[str, Any]:
    if source_path is None or not source_path.is_file():
        return {}
    try:
        data = source_path.read_bytes()
    except OSError:
        return {}
    return {
        "file": _local_source_file_name(directory, source_path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


def _stable_payload_hash(payload: Any) -> str:
    text = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _short_hash(value: Any, length: int = 12) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text[:length]


def _expected_source_signature(directory: Path | None, strat_cfg: dict[str, Any]) -> dict[str, Any]:
    if directory is None:
        return {}
    module = strat_cfg.get("strategy.module")
    if not _is_local_strategy_module(module):
        return {}
    return _source_file_signature(directory, _resolve_library_strategy_file(directory, module))


def _normalize_module_id(module: Any) -> str:
    text = str(module or "").strip().replace("\\", ".").replace("/", ".")
    return ".".join(part for part in text.split(".") if part)


def _pretty_name(value: str) -> str:
    tokens = re.split(r"[_\-\s]+", value.strip())
    out: list[str] = []
    for token in tokens:
        if not token:
            continue
        if token.isdigit():
            out.append(token)
        elif token.isupper():
            out.append(token)
        elif len(token) <= 3 and token.isalpha():
            out.append(token.upper())
        else:
            out.append(token.capitalize())
    return " ".join(out) or value


def _contains_cjk(value: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in str(value))


def _extract_note_display_title(raw_title: str) -> str:
    text = str(raw_title or "").strip()
    if not text:
        return ""
    for sep in ("—", "–", "-", "|"):
        if sep in text:
            _, right = text.split(sep, 1)
            candidate = right.strip()
            if candidate:
                text = candidate
                break
    return text


def _family_info(module: str) -> tuple[str, str]:
    if _is_local_strategy_module(module):
        return _LOCAL_FAMILY
    for prefix, family, label in _FAMILY_SPECS:
        if module.startswith(prefix):
            return family, label
    return "unknown", "未知"


def _resolve_module_file(module: str) -> Path | None:
    module = str(module or "").strip()
    if not module or ".." in module or "/" in module or "\\" in module:
        return None
    parts = module.split(".")
    if any(not part or part.startswith("_") or re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", part) is None for part in parts):
        return None
    project_root = _project_root.resolve()
    path = _project_root.joinpath(*parts).with_suffix(".py")
    try:
        resolved = path.resolve()
        resolved.relative_to(project_root)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def _eval_dict_node(node: ast.AST) -> dict[str, Any]:
    try:
        value = ast.literal_eval(node)
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def _extract_named_strategy_dict(source_path: Path | None, name: str) -> dict[str, Any]:
    """静态解析策略文件中的 dict 元信息，避免导入执行。"""
    if source_path is None or not source_path.is_file():
        return {}
    try:
        source = source_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(source_path))
    except Exception:
        return {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return _eval_dict_node(node.value)
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if not isinstance(item, ast.Assign):
                    continue
                for target in item.targets:
                    if isinstance(target, ast.Name) and target.id == name:
                        return _eval_dict_node(item.value)
    return {}


def _extract_strategy_meta(source_path: Path | None) -> dict[str, Any]:
    """静态解析策略文件中的 STRATEGY_META，避免导入执行。"""
    return _extract_named_strategy_dict(source_path, "STRATEGY_META")


def _extract_strategy_semantics(source_path: Path | None) -> dict[str, Any]:
    """静态解析策略文件中的 STRATEGY_SEMANTICS，避免导入执行。"""
    return _extract_named_strategy_dict(source_path, "STRATEGY_SEMANTICS")


def _extract_strategy_description(source_path: Path | None) -> dict[str, Any]:
    """静态解析策略文件中的 STRATEGY_DESCRIPTION，避免导入执行。"""
    return _extract_named_strategy_dict(source_path, "STRATEGY_DESCRIPTION")


def _extract_strategy_limits(source_path: Path | None) -> dict[str, Any]:
    """静态解析策略文件中的 STRATEGY_LIMITS，避免导入执行。"""
    return _extract_named_strategy_dict(source_path, "STRATEGY_LIMITS")


def _relative_source_path(source_path: Path | None) -> str | None:
    if source_path is None:
        return None
    try:
        return str(source_path.relative_to(_project_root)).replace("\\", "/")
    except ValueError:
        return str(source_path)


def _snapshot_source_path(directory: Path) -> Path:
    return directory / "strategy.py"


def _sync_strategy_source_snapshot(directory: Path, source_path: Path | None) -> str | None:
    if source_path is None or not source_path.is_file():
        return None
    target = _snapshot_source_path(directory)
    try:
        if target.resolve() == source_path.resolve():
            return target.name
    except OSError:
        pass
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            same_file = target.is_file() and target.read_text(encoding="utf-8") == source_path.read_text(encoding="utf-8")
        except Exception:
            same_file = False
        if not same_file:
            shutil.copyfile(source_path, target)
        return target.name
    except Exception:
        return None


def _pick_strategy_meta(
    cached_meta: dict[str, Any] | None,
    source_meta: dict[str, Any],
) -> dict[str, Any]:
    meta = dict(source_meta)
    if cached_meta is not None:
        cached_spec = cached_meta.get("strategy_meta")
        if isinstance(cached_spec, dict):
            meta.update(cached_spec)
    return meta


def _extract_condition_comment_profile(source_path: Path | None) -> dict[str, str]:
    if source_path is None or not source_path.is_file():
        return {}
    try:
        lines = source_path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return {}

    profile: dict[str, str] = {}
    patterns = (
        ("buy_logic", re.compile(r"#\s*=*\s*(?:入场|买入条件|买入)\s*[:：]\s*(.+?)\s*=*\s*$")),
        ("sell_logic", re.compile(r"#\s*=*\s*(?:出场|卖出条件|卖出)\s*[:：]\s*(.+?)\s*=*\s*$")),
    )
    for line in lines:
        text = line.strip()
        for key, pattern in patterns:
            if key in profile:
                continue
            match = pattern.search(text)
            if match:
                profile[key] = match.group(1).strip()
    return profile


def _infer_style_label(
    module: str,
    title: str,
    buy_logic: str,
    sell_logic: str,
) -> str:
    text = " ".join((module, title, buy_logic, sell_logic)).casefold()
    if "突破" in text or "breakout" in text:
        return "趋势突破型"
    if "volatility" in text or "波动" in text:
        return "波动反转型"
    if "momentum" in text or "动量" in text:
        return "动量回撤型"
    if any(token in text for token in ("reversal", "反转", "pullback", "回撤", "exhaustion", "rsi")):
        return "趋势反转型"
    return "综合选股型"


def _fallback_buy_logic(
    spec: dict[str, Any],
    cfg: dict[str, str],
) -> str:
    pj = _parse_int_text(spec.get("portfolio_num_j"))
    pi = _parse_int_text(spec.get("portfolio_num_i"))
    top_n = _parse_int_text(spec.get("top_n"))
    if top_n is None and pj is not None and pi is not None:
        top_n = pj * pi

    universe = _split_csv_text(cfg.get("backtest.universe_prefixes"))
    if top_n is not None:
        base = f"按策略评分排序后买入前 {top_n} 名候选股"
    elif universe:
        base = "从股票池中筛选符合条件的候选股"
    else:
        base = "从候选股票中筛选符合条件的标的"
    return base


def _fallback_sell_logic() -> str:
    return "出现策略卖出信号后调仓离场"


def _build_position_text(spec: dict[str, Any]) -> str | None:
    pj = _parse_int_text(spec.get("portfolio_num_j"))
    pi = _parse_int_text(spec.get("portfolio_num_i"))
    if pj is None or pi is None:
        return None
    return f"{pj}*{pi}"


def _build_strategy_profile(
    module: str,
    notes: dict[str, str],
    spec: dict[str, Any],
    cfg: dict[str, str],
    source_path: Path | None,
    fallback_title: str,
    display_key: str | None = None,
) -> dict[str, str]:
    override = {}
    for key in (display_key, _module_basename(module)):
        if not key:
            continue
        override = _STRATEGY_DISPLAY_OVERRIDES.get(str(key), {})
        if override:
            break
    comment_profile = _extract_condition_comment_profile(source_path)
    note_title = _extract_note_display_title(notes.get("title", ""))
    title = override.get("title") or (note_title if _contains_cjk(note_title) else "") or fallback_title

    buy_logic = (
        override.get("buy_logic")
        or comment_profile.get("buy_logic")
        or _fallback_buy_logic(spec, cfg)
    )
    sell_logic = (
        override.get("sell_logic")
        or comment_profile.get("sell_logic")
        or _fallback_sell_logic()
    )
    position_text = _build_position_text(spec) or "-"
    style_label = (
        override.get("style_label")
        or _infer_style_label(" ".join(part for part in (display_key or "", module) if part), title, buy_logic, sell_logic)
    )
    summary = (
        f"买入条件：{buy_logic}；"
        f"卖出条件：{sell_logic}；"
        f"仓位：{position_text}；"
        f"风格：{style_label}"
    )
    return {
        "title": title,
        "buy_logic": buy_logic,
        "sell_logic": sell_logic,
        "position_text": position_text,
        "style_label": style_label,
        "summary": summary,
    }


def _build_strategy_summary(
    family_label: str,
    spec: dict[str, Any],
    cfg: dict[str, str],
) -> str:
    return _fallback_buy_logic(spec, cfg)


def _build_strategy_tags(
    family_label: str,
    spec: dict[str, Any],
    cfg: dict[str, str],
) -> list[str]:
    _ = (family_label, spec, cfg)
    return []


def _cache_dir(name: str) -> Path:
    return LIBRARY_ROOT / name / "cache"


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
    return {
        "module": _normalize_module_id(strat_cfg.get("strategy.module")),
        "backtest": {
            "offset_days": _parse_int_text(strat_cfg.get("backtest.offset_days")),
            "universe_prefixes": _split_csv_text(strat_cfg.get("backtest.universe_prefixes")),
            "exclude_bj": _parse_bool_text(strat_cfg.get("backtest.exclude_bj")),
            "exclude_st": _parse_bool_text(strat_cfg.get("backtest.exclude_st")),
        },
        "run": {
            "fast_pipeline": _parse_bool_text(strat_cfg.get("run.fast_pipeline", "1")),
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
    if expected_end and expected_end <= _today_yyyymmdd() and cached_end and cached_end != expected_end:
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


def _read_cached_meta_raw(name: str) -> dict[str, Any] | None:
    p = _cache_dir(name) / "meta.json"
    if not p.is_file():
        return None
    try:
        meta = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(meta, dict):
        return None
    return meta


def _read_cached_meta(name: str, *, expected_module: Any = "") -> dict[str, Any] | None:
    meta = _read_cached_meta_raw(name)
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
    if expected_end and expected_end <= _today_yyyymmdd() and cached_end and cached_end != expected_end:
        return f"回测截止日不一致：缓存 {cached_end}，配置 {expected_end}"
    return "关键配置不一致"


def diagnose_library_cache(name: str) -> dict[str, Any]:
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    cache_dir = _cache_dir(name)
    base: dict[str, Any] = {
        "name": name,
        "cache_status": "missing",
        "cache_reason": "",
        "has_cache_dir": cache_dir.is_dir(),
        "cache_actual_start_time": "",
        "cache_actual_end_time": "",
        "cache_date_source": "",
    }
    if not cache_dir.is_dir():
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
    cached_meta = _read_cached_meta_raw(name)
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


def _cache_compatible_with_config(name: str) -> bool:
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    if not cfg_path.is_file():
        return True
    strat_cfg = _parse_strategy_config(cfg_path)
    expected_module = strat_cfg.get("strategy.module", "")
    if not expected_module:
        return True
    cached_meta = _read_cached_meta(name)
    if cached_meta is None:
        return False
    if not _cached_meta_config_compatible(cached_meta, strat_cfg, directory=directory):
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
    cache_diag = diagnose_library_cache(directory.name)
    raw_cached_meta = _read_cached_meta_raw(directory.name)
    cached_meta = None
    if cache_diag.get("cache_status") in {"valid", "failed"}:
        cached_meta = _read_cached_meta(directory.name, expected_module=module)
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
    status = "idle"
    if cached_meta is not None:
        status = _cached_status(cached_meta) or "cached"
    error = _cached_error(cached_meta)

    sparkline = None
    if cached_meta is not None and "sparkline" in cached_meta:
        sparkline = cached_meta["sparkline"]
    elif cached_meta is not None:
        nv_data = get_library_net_value(directory.name)
        if nv_data and "net_value" in nv_data:
            arr = nv_data["net_value"]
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
        "max_drawdown": result.get("max_drawdown"),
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
        if not directory.is_dir() or directory.name.startswith(("_", ".")):
            continue
        cfg_path = directory / "config.ini"
        if not cfg_path.is_file():
            continue
        entries.append(_build_library_entry(directory))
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
        } if best else None,
    }


def list_library() -> list[dict[str, Any]]:
    """扫描策略库，返回每个策略的概要信息。"""
    return _scan_library_entries()


def get_library_catalog() -> dict[str, Any]:
    entries = _scan_library_entries()
    return {
        "overview": _build_catalog_overview(entries),
        "filters": _build_catalog_filters(entries),
        "items": entries,
    }


# ---------------------------------------------------------------------------
# 单策略数据读取
# ---------------------------------------------------------------------------

def get_library_detail(name: str) -> dict[str, Any] | None:
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    expected_module = strat_cfg.get("strategy.module", "")
    meta = _read_cached_meta(name, expected_module=expected_module)
    if meta is None or (strat_cfg and not _cached_meta_config_compatible(meta, strat_cfg, directory=directory)):
        return None
    detail = dict(meta)
    if directory.is_dir() and cfg_path.is_file():
        detail["catalog_entry"] = _build_library_entry(directory)
    return detail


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

    pro = pro_api(token=token) if token else pro_api()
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


def _build_benchmark_curves(payload: dict[str, Any]) -> dict[str, Any]:
    dates = payload.get("dates")
    net_value = payload.get("net_value")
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
    with config_cache_scope(timing_cfg):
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


def _build_library_timing_payload(name: str, payload: dict[str, Any]) -> dict[str, Any]:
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

        cached_meta = _read_cached_meta(name, expected_module=module_ref)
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


def get_library_net_value(name: str, *, include_timing: bool = False) -> dict[str, Any] | None:
    if not _cache_compatible_with_config(name):
        return None
    p = _cache_dir(name) / "net_value.json"
    if not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    enriched = _build_benchmark_curves(payload)
    timing = _build_library_timing_payload(name, payload) if include_timing else {}
    if enriched or timing:
        payload = dict(payload)
        payload.update(enriched)
        if timing:
            payload["timing"] = timing
    return payload


def get_library_trades(name: str) -> dict[str, Any] | None:
    if not _cache_compatible_with_config(name):
        return None
    p = _cache_dir(name) / "trades.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_library_daily_holdings(name: str) -> dict[str, Any] | None:
    if not _cache_compatible_with_config(name):
        return None
    p = _cache_dir(name) / "daily_holdings.json"
    if not p.is_file():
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


def get_library_position_changes(name: str) -> list[dict[str, Any]] | None:
    """获取策略的仓位变化事件记录。"""
    if not _cache_compatible_with_config(name):
        return None
    p = _cache_dir(name) / "position_changes.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_library_market_state(name: str) -> dict[str, Any] | None:
    if not _cache_compatible_with_config(name):
        return None
    p = _cache_dir(name) / "market_state.json"
    if not p.is_file():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


# ---------------------------------------------------------------------------
# 回测执行 + 缓存
# ---------------------------------------------------------------------------

def _set_env_from_config(
    cfg: dict[str, str],
    saved: dict[str, str | None] | None = None,
) -> dict[str, str | None]:
    """根据 config.ini 设置环境变量覆盖，返回旧值用于恢复。"""
    env_map = {
        "strategy.module": "STRATEGY_MODULE",
        "backtest.start_time": "START_TIME",
        "backtest.end_time": "END_TIME",
        "backtest.offset_days": "OFFSET_DAYS",
        "backtest.universe_prefixes": "UNIVERSE_PREFIXES",
        "backtest.exclude_bj": "EXCLUDE_BJ",
        "backtest.exclude_st": "EXCLUDE_ST",
        "run.fast_pipeline": "FAST_PIPELINE",
        "run.compute_metrics": "COMPUTE_METRICS",
        "run.build_trade_segments": "BUILD_TRADE_SEGMENTS",
        "run.exec_buy_timing": "EXEC_BUY_TIMING",
        "run.exec_sell_timing": "EXEC_SELL_TIMING",
        "run.exec_shift_t1": "EXEC_SHIFT_T1",
        "transaction_cost.enable": "TC_ENABLE",
        "portfolio.engine": "PORTFOLIO_ENGINE",
        "portfolio.initial_capital": "PORTFOLIO_INITIAL_CAPITAL",
    }
    saved = {} if saved is None else saved
    for ini_key, env_key in env_map.items():
        val = cfg.get(ini_key)
        if val is not None:
            _save_env_override(saved, env_key, val)
    return saved


def _restore_env(saved: dict[str, str | None]) -> None:
    for key, old_val in saved.items():
        if old_val is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = old_val


def _write_json_atomic(path: Path, payload: Any, *, default: Any | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, default=default)
    tmp_path = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp"
    )
    try:
        tmp_path.write_text(text, encoding="utf-8")
        tmp_path.replace(path)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _remove_cache_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _write_json_or_remove(
    path: Path,
    payload: Any,
    *,
    default: Any | None = None,
) -> None:
    if payload is None:
        _remove_cache_file(path)
        return
    if isinstance(payload, (list, dict)) and not payload:
        _remove_cache_file(path)
        return
    _write_json_atomic(path, payload, default=default)


def _export_cache(artifacts: PortfolioArtifacts, meta: dict, cache_dir: Path) -> None:
    """将回测结果导出到策略缓存目录。"""
    import pandas as pd

    cache_dir.mkdir(parents=True, exist_ok=True)

    nv_df = artifacts.net_value_df_or_none()
    sparkline = None
    if isinstance(nv_df, pd.DataFrame):
        nv_series = pd.to_numeric(nv_df["sum_net_value"], errors="coerce").fillna(1.0)
        arr = [round(float(v), 6) for v in nv_series]
        step = max(1, len(arr) // 60)
        sparkline = arr[::step]
    meta["sparkline"] = sparkline
    _write_json_atomic(cache_dir / "meta.json", meta, default=str)

    nv_data = build_net_value_payload(artifacts)
    _write_json_or_remove(cache_dir / "net_value.json", nv_data)

    market_state_nv_data = dict(nv_data) if isinstance(nv_data, dict) else None
    if market_state_nv_data is not None:
        benchmark_data = _build_benchmark_curves(market_state_nv_data)
        if benchmark_data:
            market_state_nv_data.update(benchmark_data)
    market_state = (
        compute_market_state_from_net_value_payload(market_state_nv_data, name=cache_dir.parent.name)
        if isinstance(market_state_nv_data, dict)
        else None
    )
    _write_json_or_remove(cache_dir / "market_state.json", market_state)
    print(summarize_market_state_payload(market_state, name=cache_dir.parent.name))

    trades_data = build_trades_payload(artifacts)
    _write_json_or_remove(cache_dir / "trades.json", trades_data)

    initial_asset_hint = (
        meta.get("config", {})
        .get("portfolio", {})
        .get("initial_capital")
        if isinstance(meta, dict)
        else None
    )
    try:
        daily_holdings = build_daily_holdings_payload(artifacts, initial_asset_hint=initial_asset_hint)
    except TypeError:
        daily_holdings = build_daily_holdings_payload(artifacts)
    _write_json_or_remove(cache_dir / "daily_holdings.json", daily_holdings)

    positions_data = build_positions_payload(artifacts)
    _write_json_or_remove(cache_dir / "positions.json", positions_data)

    position_changes = _collect_position_changes_payload(artifacts)
    _write_json_or_remove(cache_dir / "position_changes.json", position_changes)


def _persist_library_outputs(artifacts: PortfolioArtifacts, cfg: Any | None) -> None:
    if not isinstance(artifacts, PortfolioArtifacts) or cfg is None:
        return
    try:
        from backtest.reporting.artifact_outputs import write_portfolio_artifact_outputs

        output_cfg = SimpleNamespace(
            run=SimpleNamespace(
                fast_pipeline=False,
                topn_candidate_factor=float(getattr(getattr(cfg, "run", None), "topn_candidate_factor", 1.0) or 1.0),
            ),
            portfolio=SimpleNamespace(
                engine=str(getattr(getattr(cfg, "portfolio", None), "engine", "legacy")),
            ),
            paths=SimpleNamespace(
                signal_data=Path(getattr(getattr(cfg, "paths", None), "signal_data")),
                return_date=Path(getattr(getattr(cfg, "paths", None), "return_date")),
                return_date_with_returns=Path(getattr(getattr(cfg, "paths", None), "return_date_with_returns")),
                net_value_unique_date=Path(getattr(getattr(cfg, "paths", None), "net_value_unique_date")),
            ),
        )
        write_portfolio_artifact_outputs(cfg=output_cfg, artifacts=artifacts)
    except Exception:
        return


def _export_daily_holdings(runtime_obj, cache_dir: Path) -> None:
    rwr = getattr(runtime_obj.portfolio, "return_date_with_returns_dict", None)
    if not isinstance(rwr, dict) or not rwr:
        return
    merged_df = getattr(runtime_obj.portfolio, "merged_df", None)
    initial_asset_hint = getattr(getattr(getattr(runtime_obj, "cfg", None), "portfolio", None), "initial_capital", None)
    artifacts = PortfolioArtifacts(
        merged_df=merged_df if hasattr(merged_df, "columns") else None,
        stage=PortfolioStageResult(return_date_with_returns_dict=rwr),
    )
    payload = build_daily_holdings_payload(artifacts, initial_asset_hint=initial_asset_hint)
    if isinstance(payload, dict) and payload:
        _write_json_atomic(cache_dir / "daily_holdings.json", payload)


def _collect_position_changes_payload(artifacts: PortfolioArtifacts) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    for portfolio_name, df in artifacts.sorted_return_date_with_returns_items():
        position_changes = df.attrs.get("position_changes", []) if hasattr(df, "attrs") else []
        for change in position_changes:
            if not isinstance(change, dict):
                continue
            item = dict(change)
            item["portfolio"] = portfolio_name
            changes.append(item)
    changes.sort(key=lambda item: (str(item.get("date", "")), str(item.get("portfolio", ""))))
    return changes


def _enrich_meta_with_run_result(
    meta: dict[str, Any],
    run_result,
    *,
    status: str,
) -> dict[str, Any]:
    if not isinstance(meta, dict):
        meta = {}
    extra = meta.get("extra")
    if not isinstance(extra, dict):
        extra = {}
        meta["extra"] = extra
    extra["status"] = status

    if run_result is None:
        return meta

    result = meta.get("result")
    if not isinstance(result, dict):
        result = {}
        meta["result"] = result

    if getattr(run_result, "final_net_value", None) is not None:
        result["final_net_value"] = float(run_result.final_net_value)
        result["cum_return"] = float(run_result.final_net_value) - 1.0
    if getattr(run_result, "max_drawdown", None) is not None:
        result["max_drawdown"] = float(run_result.max_drawdown)

    result["actual_segment_trade_count"] = int(getattr(run_result, "actual_segment_trade_count", 0) or 0)
    result["actual_segment_avg_trade_return"] = float(getattr(run_result, "actual_segment_avg_trade_return", 0.0) or 0.0)
    result["actual_segment_win_rate"] = float(getattr(run_result, "actual_segment_win_rate", 0.0) or 0.0)

    if meta.get("duration_sec") in (None, "") and getattr(run_result, "duration_sec", None) is not None:
        meta["duration_sec"] = float(run_result.duration_sec)

    return meta


def _write_failure_cache(
    name: str,
    *,
    module: str,
    status: str,
    error: str | None,
    meta: dict[str, Any] | None = None,
) -> None:
    cache_dir = _cache_dir(name)
    failure_meta = dict(meta or {})
    failure_meta.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
    if module:
        failure_meta["strategy_module"] = module
    extra = failure_meta.get("extra")
    if not isinstance(extra, dict):
        extra = {}
        failure_meta["extra"] = extra
    extra["status"] = status
    if error:
        extra["error"] = str(error)
        failure_meta["error"] = str(error)
    _write_json_atomic(cache_dir / "meta.json", failure_meta, default=str)
    for filename in (
        "net_value.json",
        "trades.json",
        "daily_holdings.json",
        "positions.json",
        "position_changes.json",
        "market_state.json",
    ):
        _remove_cache_file(cache_dir / filename)


def _normalize_library_cache_meta(
    meta: dict[str, Any],
    *,
    name: str,
    module: str,
    source_path: Path | None,
) -> dict[str, Any]:
    meta["strategy_module"] = module
    meta["library_strategy"] = {
        "name": name,
        "module": module,
        "source_file": _local_source_file_name(LIBRARY_ROOT / name, source_path),
    }
    config = meta.get("config")
    if isinstance(config, dict):
        strategy_config = config.get("strategy")
        if isinstance(strategy_config, dict):
            strategy_config["module"] = module
    return meta


def _run_single(name: str, date_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """运行单个策略库中的策略并缓存结果。"""
    t0 = time.time()
    strategy_dir = LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    module = strat_cfg.get("strategy.module", "")

    result = build_library_run_result(name, module=module)
    log_event(
        "INFO",
        "backtest_strategy",
        "Strategy backtest started",
        name=name,
        module=module,
        date_overrides=date_overrides or {},
    )
    if not module:
        result["status"] = "failed"
        result["error"] = "config.ini missing strategy.module"
        _write_failure_cache(
            name,
            module="",
            status="failed",
            error=result["error"],
            meta={"strategy_module": "", "extra": {}},
        )
        log_event(
            "ERROR",
            "backtest_strategy",
            "Strategy backtest failed",
            name=name,
            module=module,
            status=result["status"],
            duration_sec=result.get("duration_sec"),
            error=result["error"],
        )
        return result

    source_path = _resolve_library_strategy_file(strategy_dir, module) if _is_local_strategy_module(module) else None
    if _is_local_strategy_module(module) and source_path is None:
        result["status"] = "config_failed"
        result["error"] = "config.ini strategy.module must point to a local strategy.py"
        _write_failure_cache(
            name,
            module=module,
            status="config_failed",
            error=result["error"],
            meta={"strategy_module": module, "extra": {}},
        )
        apply_duration(result, started_at=t0)
        log_event(
            "ERROR",
            "backtest_strategy",
            "Strategy backtest failed",
            name=name,
            module=module,
            status=result["status"],
            duration_sec=result["duration_sec"],
            error=result["error"],
        )
        return result

    strat_out = strategy_dir
    strat_out.mkdir(parents=True, exist_ok=True)

    try:
        base_cfg = get_config(reload=True)
        effective_window = _resolve_effective_backtest_window(
            strat_cfg,
            date_overrides=date_overrides,
        )
        runtime_cfg = dict(strat_cfg)
        runtime_cfg["strategy.module"] = str(source_path) if source_path is not None else module
        if date_overrides is None:
            overrides = build_library_run_overrides(
                runtime_cfg,
                output_root=strat_out,
            )
        else:
            overrides = build_library_run_overrides(
                runtime_cfg,
                output_root=strat_out,
                date_overrides=effective_window,
            )
        execution = execute_web_backtest(
            base_cfg=base_cfg,
            overrides=overrides,
        )
        if execution.status in {"config_failed", "failed"}:
            result["status"] = execution.status
            result["error"] = execution.error
            failure_meta = dict(execution.meta or {})
            failure_meta = _normalize_library_cache_meta(
                failure_meta,
                name=name,
                module=module,
                source_path=source_path,
            )
            failure_meta["cache_config"] = _build_cache_config_signature(
                strat_cfg,
                effective_window=effective_window,
                date_overrides=date_overrides,
                strategy_dir=strategy_dir,
                source_path=source_path,
            )
            _write_failure_cache(
                name,
                module=module,
                status=execution.status,
                error=execution.error,
                meta=failure_meta,
            )
            return result
        if execution.status == "completed":
            result["status"] = "completed"
        else:
            result["status"] = "no_signal"

        if execution.artifacts is not None:
            meta = _enrich_meta_with_run_result(
                dict(execution.meta or {}),
                execution.run_result,
                status=result["status"],
            )
            meta = _normalize_library_cache_meta(
                meta,
                name=name,
                module=module,
                source_path=source_path,
            )
            meta["cache_config"] = _build_cache_config_signature(
                strat_cfg,
                effective_window=effective_window,
                date_overrides=date_overrides,
                strategy_dir=strategy_dir,
                source_path=source_path,
            )
            _export_cache(execution.artifacts, meta, _cache_dir(name))
            output_cfg = getattr(getattr(execution, "outcome", None), "ctx", None)
            _persist_library_outputs(
                execution.artifacts,
                getattr(output_cfg, "cfg", None),
            )
    except Exception as exc:
        result["error"] = str(exc)
        result["status"] = "failed"
        try:
            _write_failure_cache(
                name,
                module=module,
                status="failed",
                error=result["error"],
            )
        except Exception:
            pass
    finally:
        apply_duration(result, started_at=t0)
        status = str(result.get("status") or "")
        log_event(
            "ERROR" if status in {"failed", "config_failed"} else "INFO",
            "backtest_strategy",
            "Strategy backtest finished",
            name=name,
            module=module,
            status=status,
            duration_sec=result.get("duration_sec"),
            error=result.get("error"),
        )

    return result


# ---------------------------------------------------------------------------
# 批量回测
# ---------------------------------------------------------------------------

def start_library_backtest(
    names: list[str] | None = None,
    *,
    date_overrides: dict[str, dict[str, Any]] | None = None,
) -> bool:
    """在后台线程中顺序回测策略库中的策略。"""
    entries = list_library()
    available_names = {str(e.get("name") or "") for e in entries}
    if names is None:
        names = [e["name"] for e in entries]
    else:
        names = [name for name in names if name in available_names]

    if not names:
        return False

    if not _progress_state.start(total=len(names)):
        return False
    log_event(
        "INFO",
        "backtest_batch",
        "Library backtest batch started",
        strategy_count=len(names),
        names=names,
    )

    def _worker():
        try:
            for name in names:
                _progress_state.set_current(name)

                try:
                    per_strategy_dates = None
                    if isinstance(date_overrides, dict):
                        per_strategy_dates = date_overrides.get(name)
                    res = _run_single(name, date_overrides=per_strategy_dates)
                except Exception as e:
                    res = {
                        "name": name,
                        "status": "failed",
                        "error": str(e),
                        "duration_sec": 0.0,
                    }
                    log_event(
                        "ERROR",
                        "backtest_batch",
                        "Strategy backtest raised in worker",
                        name=name,
                        error=str(e),
                        exception_type=type(e).__name__,
                    )

                _progress_state.append_result(res, deep=True)
        finally:
            progress = _progress_state.finish(deep=True)
            completed = progress["completed"]
            elapsed_sec = progress["elapsed_sec"]
            results = progress["results"]
            failed_count = sum(
                1
                for item in results
                if str(item.get("status") or "") in {"failed", "config_failed"}
            )
            log_event(
                "ERROR" if failed_count else "INFO",
                "backtest_batch",
                "Library backtest batch finished",
                strategy_count=len(names),
                completed=completed,
                failed=failed_count,
                elapsed_sec=elapsed_sec,
            )

    thread = threading.Thread(target=_worker, daemon=True)
    try:
        thread.start()
    except Exception:
        _progress_state.reset(deep=True)
        raise
    return True


# ---------------------------------------------------------------------------
# 清除缓存
# ---------------------------------------------------------------------------

def clear_library_cache(name: str) -> bool:
    """删除指定策略的缓存目录。"""
    import shutil
    cache = _cache_dir(name)
    if cache.is_dir():
        shutil.rmtree(cache, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------------------
# 衍生指标
# ---------------------------------------------------------------------------

def compute_derived_metrics(name: str) -> dict[str, Any] | None:
    """
    从缓存的 net_value.json 和 trades.json 计算衍生指标:
    - 年化收益, 夏普比率, Calmar比率
    - 月度收益矩阵
    - 交易盈亏分布
    """
    nv_data = get_library_net_value(name)
    trades_data = get_library_trades(name)
    if not nv_data or "net_value" not in nv_data:
        return None

    points = _extract_net_value_points(nv_data)
    if len(points) < 2:
        return None
    dates = [str(point["date_key"]) for point in points]
    nv_arr = [float(point["net_value"]) for point in points]
    dd_arr = _drawdown_series_from_values(nv_arr)

    result: dict[str, Any] = {}
    trade_profile = _build_trade_profile(trades_data)
    if trade_profile:
        result["total_trades"] = trade_profile.get("record_count")
        result["win_rate"] = trade_profile.get("win_rate")
        result["profit_factor"] = trade_profile.get("profit_factor")
        result["avg_trade_return"] = trade_profile.get("avg_pnl")

    pnl_values = _extract_trade_pnl_values(trades_data)
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    if wins and losses:
        avg_win = sum(wins) / len(wins)
        avg_loss = abs(sum(losses) / len(losses))
        if avg_loss > 1e-12:
            result["profit_loss_ratio"] = round(avg_win / avg_loss, 6)

    holding_days = _extract_trade_holding_days(trades_data)
    if holding_days:
        result["avg_holding_days"] = round(sum(holding_days) / len(holding_days), 4)
        result["median_holding_days"] = round(_median([float(day) for day in holding_days]) or 0.0, 4)

    # --- 年化收益 & 夏普 ---
    n_days = len(nv_arr)
    interval_count = n_days - 1
    if interval_count > 0 and nv_arr[0] > 0:
        total_return_ratio = nv_arr[-1] / nv_arr[0]
        result["cum_return"] = round(total_return_ratio - 1.0, 6)
        ann_factor = 250.0 / interval_count
        ann_return = (total_return_ratio ** ann_factor) - 1.0
        result["ann_return"] = round(ann_return, 6)

        # 日收益率序列
        daily_rets = _daily_returns_from_points(points)
        if daily_rets:
            mean_r = sum(daily_rets) / len(daily_rets)
            var_r = sum((r - mean_r) ** 2 for r in daily_rets) / len(daily_rets)
            std_r = math.sqrt(var_r) if var_r > 0 else 0.0
            if std_r > 1e-12:
                sharpe = (mean_r / std_r) * math.sqrt(250)
                result["sharpe"] = round(sharpe, 4)
            else:
                result["sharpe"] = 0.0 if abs(mean_r) <= 1e-12 else None

        # Calmar = 年化收益 / 最大回撤
        max_dd = min(dd_arr) if dd_arr else 0.0
        result["max_drawdown"] = round(max_dd, 6)
        if max_dd < 0:
            result["calmar"] = round(ann_return / abs(max_dd), 4)
        else:
            result["calmar"] = None

        if dd_arr:
            max_dd_index = min(range(len(dd_arr)), key=lambda index: dd_arr[index])
            peak_index = 0
            peak_value = nv_arr[0]
            for index in range(0, max_dd_index + 1):
                if nv_arr[index] >= peak_value:
                    peak_index = index
                    peak_value = nv_arr[index]

            result["max_drawdown_start_date"] = _display_yyyymmdd(dates[peak_index])
            result["max_drawdown_end_date"] = _display_yyyymmdd(dates[max_dd_index])
            recovery_days: int | None = None
            recovery_date = ""
            for index in range(max_dd_index + 1, len(nv_arr)):
                if nv_arr[index] >= peak_value:
                    recovery_days = index - max_dd_index
                    recovery_date = _display_yyyymmdd(dates[index])
                    break
            result["max_dd_recovery_days"] = recovery_days
            result["max_dd_recovery_date"] = recovery_date

        # 最大回撤持续天数
        if dd_arr:
            max_dd_days = 0
            cur_dd_days = 0
            for d in dd_arr:
                if d < 0:
                    cur_dd_days += 1
                    max_dd_days = max(max_dd_days, cur_dd_days)
                else:
                    cur_dd_days = 0
            result["max_dd_days"] = max_dd_days

    # --- 月度收益矩阵 ---
    if n_days > 20:
        monthly: dict[str, dict[str, float]] = {}
        prev_nv = nv_arr[0]
        prev_month = dates[0][:6]
        for i in range(1, len(dates)):
            cur_month = dates[i][:6]
            if cur_month != prev_month:
                year = prev_month[:4]
                month = prev_month[4:6]
                ret = (nv_arr[i - 1] / prev_nv - 1.0) if prev_nv > 0 else 0.0
                monthly.setdefault(year, {})[month] = round(ret, 6)
                prev_nv = nv_arr[i - 1]
                prev_month = cur_month
        # 最后一段
        year = prev_month[:4]
        month = prev_month[4:6]
        ret = (nv_arr[-1] / prev_nv - 1.0) if prev_nv > 0 else 0.0
        monthly.setdefault(year, {})[month] = round(ret, 6)
        result["monthly_returns"] = monthly
        monthly_trend = [
            {"period": f"{year}-{month}", "return": value}
            for year, month_map in sorted(monthly.items(), key=lambda item: item[0])
            for month, value in sorted(month_map.items(), key=lambda item: item[0])
        ]
        result["monthly_trend"] = monthly_trend[-12:]

    # --- 交易盈亏分布 ---
    if pnl_values:
        # 分桶: [-inf,-10%,-5%,-2%,0,2%,5%,10%,inf]
        edges = [-1e9, -0.10, -0.05, -0.02, 0.0, 0.02, 0.05, 0.10, 1e9]
        labels = ["<-10%", "-10~-5%", "-5~-2%", "-2~0%", "0~2%", "2~5%", "5~10%", ">10%"]
        counts = [0] * len(labels)
        for v in pnl_values:
            for j in range(len(edges) - 1):
                if edges[j] <= v < edges[j + 1]:
                    counts[j] += 1
                    break
        result["pnl_distribution"] = {"labels": labels, "counts": counts}

        # 连续盈亏统计
        max_win_streak = max_loss_streak = 0
        cur_win = cur_loss = 0
        for v in pnl_values:
            if v > 0:
                cur_win += 1
                cur_loss = 0
            elif v < 0:
                cur_loss += 1
                cur_win = 0
            else:
                cur_win = cur_loss = 0
            max_win_streak = max(max_win_streak, cur_win)
            max_loss_streak = max(max_loss_streak, cur_loss)
        result["max_win_streak"] = max_win_streak
        result["max_loss_streak"] = max_loss_streak

    return result


# ---------------------------------------------------------------------------
# 研究分析 / 导出 / 治理
# ---------------------------------------------------------------------------

def _coerce_finite_float(value: Any) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _display_yyyymmdd(date_key: str) -> str:
    text = _normalize_yyyymmdd_text(date_key)
    if len(text) >= 8:
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return str(date_key or "")


def _extract_net_value_points(nv_data: dict[str, Any]) -> list[dict[str, Any]]:
    dates = nv_data.get("dates")
    values = nv_data.get("net_value")
    if not isinstance(dates, list) or not isinstance(values, list):
        return []

    by_date: dict[str, dict[str, Any]] = {}
    for raw_date, raw_value in zip(dates, values):
        date_key = _normalize_yyyymmdd_text(raw_date)
        value = _coerce_finite_float(raw_value)
        if not date_key or value is None or value <= 0:
            continue
        by_date[date_key] = {
            "date_key": date_key,
            "date": _display_yyyymmdd(date_key),
            "net_value": value,
        }
    return [by_date[key] for key in sorted(by_date, key=str.casefold)]


def _curve_max_drawdown(values: list[float]) -> float:
    if not values:
        return 0.0
    peak = values[0]
    max_drawdown = 0.0
    for value in values:
        if value > peak:
            peak = value
        if peak > 0:
            max_drawdown = min(max_drawdown, value / peak - 1.0)
    return max_drawdown


def _drawdown_series_from_values(values: list[float]) -> list[float]:
    if not values:
        return []
    drawdowns: list[float] = []
    peak = values[0]
    for value in values:
        if value > peak:
            peak = value
        if peak > 0:
            drawdowns.append(value / peak - 1.0)
        else:
            drawdowns.append(0.0)
    return drawdowns


def _daily_returns_from_points(points: list[dict[str, Any]]) -> list[float]:
    returns: list[float] = []
    for index in range(1, len(points)):
        prev = _coerce_finite_float(points[index - 1].get("net_value"))
        cur = _coerce_finite_float(points[index].get("net_value"))
        if prev is None or cur is None or prev <= 0:
            continue
        returns.append(cur / prev - 1.0)
    return returns


def _period_key(date_key: str, period: str) -> str:
    year = date_key[:4]
    month = int(date_key[4:6] or "1")
    if period == "year":
        return year
    if period == "quarter":
        quarter = (month - 1) // 3 + 1
        return f"{year}Q{quarter}"
    return f"{year}-{month:02d}"


def _build_period_stats(
    points: list[dict[str, Any]],
    *,
    period: str,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for point in points:
        date_key = str(point.get("date_key") or "")
        if len(date_key) < 8:
            continue
        buckets.setdefault(_period_key(date_key, period), []).append(point)

    stats: list[dict[str, Any]] = []
    for key in sorted(buckets, key=str.casefold):
        rows = buckets[key]
        if not rows:
            continue
        values = [
            value
            for value in (_coerce_finite_float(row.get("net_value")) for row in rows)
            if value is not None
        ]
        if not values:
            continue
        start_value = values[0]
        end_value = values[-1]
        period_return = end_value / start_value - 1.0 if start_value > 0 else 0.0
        daily_returns = _daily_returns_from_points(rows)
        positive_days = sum(1 for value in daily_returns if value > 0)
        negative_days = sum(1 for value in daily_returns if value < 0)
        stats.append({
            "period": key,
            "start_date": rows[0]["date"],
            "end_date": rows[-1]["date"],
            "day_count": len(rows),
            "return": round(period_return, 6),
            "max_drawdown": round(_curve_max_drawdown(values), 6),
            "positive_days": positive_days,
            "negative_days": negative_days,
        })

    if limit is not None and limit > 0:
        return stats[-limit:]
    return stats


def _extract_trade_pnl_values(trades_data: dict[str, Any] | None) -> list[float]:
    if not isinstance(trades_data, dict):
        return []
    records = trades_data.get("records")
    if not isinstance(records, list):
        return []

    values: list[float] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        for key in ("盈亏", "pnl", "return_pct", "profit_loss", "收益率", "return"):
            if key not in record:
                continue
            value = _coerce_finite_float(record.get(key))
            if value is not None:
                values.append(value)
                break
    return values


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _build_trade_profile(trades_data: dict[str, Any] | None) -> dict[str, Any]:
    records = trades_data.get("records") if isinstance(trades_data, dict) else []
    record_count = len(records) if isinstance(records, list) else 0
    pnl_values = _extract_trade_pnl_values(trades_data)
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_concentration = None
    if gross_profit > 0 and wins:
        top_count = max(1, math.ceil(len(wins) * 0.2))
        profit_concentration = sum(sorted(wins, reverse=True)[:top_count]) / gross_profit

    return {
        "record_count": record_count,
        "pnl_sample_count": len(pnl_values),
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate": round(len(wins) / len(pnl_values), 6) if pnl_values else None,
        "avg_pnl": round(sum(pnl_values) / len(pnl_values), 6) if pnl_values else None,
        "median_pnl": round(_median(pnl_values), 6) if pnl_values else None,
        "best_pnl": round(max(pnl_values), 6) if pnl_values else None,
        "worst_pnl": round(min(pnl_values), 6) if pnl_values else None,
        "profit_factor": round(gross_profit / gross_loss, 6) if gross_loss > 0 else None,
        "profit_concentration": round(profit_concentration, 6) if profit_concentration is not None else None,
    }


def _trade_date_key(record: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        if key not in record:
            continue
        date_key = _normalize_yyyymmdd_text(record.get(key))
        if date_key:
            return date_key
    return ""


def _trade_holding_days(record: dict[str, Any]) -> int | None:
    explicit = _record_number(record, ("holding_days", "hold_days", "持仓天数", "持仓日"))
    if explicit is not None and explicit >= 0:
        return int(round(explicit))

    buy_date = _trade_date_key(record, ("buy_date", "entry_date", "买入日", "买入日期", "入场日", "入场日期"))
    sell_date = _trade_date_key(record, ("sell_date", "exit_date", "卖出日", "卖出日期", "出场日", "出场日期"))
    if not buy_date or not sell_date:
        return None
    try:
        start = datetime.strptime(buy_date, "%Y%m%d")
        end = datetime.strptime(sell_date, "%Y%m%d")
    except ValueError:
        return None
    return max(0, (end - start).days)


def _extract_trade_holding_days(trades_data: dict[str, Any] | None) -> list[int]:
    if not isinstance(trades_data, dict):
        return []
    records = trades_data.get("records")
    if not isinstance(records, list):
        return []

    values: list[int] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        days = _trade_holding_days(record)
        if days is not None:
            values.append(days)
    return values


def _analysis_warning(code: str, label: str) -> dict[str, str]:
    return {"code": code, "label": label}


def _analysis_diagnostic(code: str, label: str, severity: str, detail: str) -> dict[str, str]:
    return {
        "code": code,
        "label": label,
        "severity": severity,
        "detail": detail,
    }


def _score_grade(score: float) -> str:
    if score >= 80:
        return "A"
    if score >= 65:
        return "B"
    if score >= 50:
        return "C"
    return "D"


def _clamp_score(value: float) -> float:
    return max(0.0, min(100.0, value))


def _round_optional(value: Any, digits: int = 6) -> float | None:
    num = _coerce_finite_float(value)
    return round(num, digits) if num is not None else None


def _stddev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return math.sqrt(variance) if variance > 0 else 0.0


def _compound_return(returns: list[float]) -> float:
    value = 1.0
    for item in returns:
        value *= 1.0 + item
    return value - 1.0


def _stats_from_returns(
    returns: list[float],
    *,
    benchmark_returns: list[float] | None = None,
) -> dict[str, Any]:
    clean_returns = [value for value in returns if math.isfinite(value)]
    if not clean_returns:
        return {
            "day_count": 0,
            "return": None,
            "benchmark_return": None,
            "excess_return": None,
            "ann_return": None,
            "max_drawdown": None,
            "positive_day_ratio": None,
            "avg_daily_return": None,
            "volatility": None,
        }
    curve = [1.0]
    for value in clean_returns:
        curve.append(curve[-1] * (1.0 + value))
    total_return = curve[-1] - 1.0
    benchmark_return = None
    if benchmark_returns is not None:
        clean_benchmark = [value for value in benchmark_returns if math.isfinite(value)]
        if clean_benchmark:
            benchmark_return = _compound_return(clean_benchmark)
    ann_return = (1.0 + total_return) ** (250.0 / len(clean_returns)) - 1.0 if total_return > -1.0 else None
    volatility = _stddev(clean_returns) * math.sqrt(250.0)
    return {
        "day_count": len(clean_returns),
        "return": round(total_return, 6),
        "benchmark_return": round(benchmark_return, 6) if benchmark_return is not None else None,
        "excess_return": round(total_return - benchmark_return, 6) if benchmark_return is not None else None,
        "ann_return": round(ann_return, 6) if ann_return is not None else None,
        "max_drawdown": round(_curve_max_drawdown(curve), 6),
        "positive_day_ratio": round(sum(1 for value in clean_returns if value > 0) / len(clean_returns), 6),
        "avg_daily_return": round(sum(clean_returns) / len(clean_returns), 6),
        "volatility": round(volatility, 6),
    }


def _benchmark_values_for_market_state(nv_data: dict[str, Any], strategy_values: list[float]) -> tuple[list[float], str, str]:
    raw_benchmark = nv_data.get("benchmark_net_value")
    if isinstance(raw_benchmark, list) and len(raw_benchmark) == len(strategy_values):
        values = [_coerce_finite_float(item) for item in raw_benchmark]
        if all(value is not None and value > 0 for value in values):
            return [float(value) for value in values if value is not None], "benchmark", str(
                nv_data.get("benchmark_label") or "benchmark"
            )
    return list(strategy_values), "strategy_fallback", "策略净值代用"


def _market_state_bucket(
    observations: list[dict[str, Any]],
    *,
    key: str,
    value: str,
    label: str,
) -> dict[str, Any]:
    rows = [item for item in observations if item.get(key) == value]
    stats = _stats_from_returns(
        [float(item["strategy_return"]) for item in rows],
        benchmark_returns=[float(item["benchmark_return"]) for item in rows],
    )
    return {
        "state": value,
        "label": label,
        **stats,
    }


def _compute_market_state_from_nv_data(nv_data: dict[str, Any], *, name: str) -> dict[str, Any] | None:
    return compute_market_state_from_net_value_payload(nv_data, name=name)


def _build_strategy_score(
    *,
    cum_return: float,
    max_drawdown: float,
    ann_return: float | None,
    sharpe: float | None,
    calmar: float | None,
    win_rate: float | None,
    concentration: float | None,
    positive_day_ratio: float | None,
    positive_month_ratio: float | None,
    date_count: int,
    trade_count: int,
    holding_coverage: float,
    market_state: dict[str, Any] | None,
) -> dict[str, Any]:
    return_quality = _clamp_score(50.0 + cum_return * 80.0 + (ann_return or 0.0) * 25.0)
    risk_control = _clamp_score(100.0 - abs(max_drawdown) * 180.0 + (calmar or 0.0) * 5.0)
    stability_inputs = [
        (positive_day_ratio or 0.0) * 100.0,
        (positive_month_ratio or 0.0) * 100.0 if positive_month_ratio is not None else 50.0,
        _clamp_score(50.0 + (sharpe or 0.0) * 12.0),
    ]
    stability = sum(stability_inputs) / len(stability_inputs)
    if win_rate is None and trade_count == 0:
        trade_quality = 45.0
    else:
        trade_quality = _clamp_score(35.0 + (win_rate or 0.0) * 70.0)
        if concentration is not None and concentration > 0.7:
            trade_quality -= min(25.0, (concentration - 0.7) * 80.0)
    sample_quality = _clamp_score(
        min(1.0, date_count / 250.0) * 55.0
        + min(1.0, trade_count / 50.0) * 25.0
        + min(1.0, holding_coverage) * 20.0
    )

    regime_robustness = 50.0
    trend_states = []
    if isinstance(market_state, dict):
        states = market_state.get("states")
        if isinstance(states, dict) and isinstance(states.get("trend"), list):
            trend_states = [
                item for item in states["trend"]
                if isinstance(item, dict) and (item.get("day_count") or 0) > 0
            ]
    if trend_states:
        positive_state_ratio = sum(1 for item in trend_states if (item.get("return") or 0) > 0) / len(trend_states)
        bear_state = next((item for item in trend_states if item.get("state") == "bear"), None)
        bear_return = _coerce_finite_float(bear_state.get("return")) if isinstance(bear_state, dict) else None
        regime_robustness = 45.0 + positive_state_ratio * 45.0
        if bear_return is not None:
            regime_robustness += max(-20.0, min(10.0, bear_return * 100.0))
        regime_robustness = _clamp_score(regime_robustness)

    components = {
        "return_quality": round(return_quality, 1),
        "risk_control": round(risk_control, 1),
        "stability": round(stability, 1),
        "trade_quality": round(_clamp_score(trade_quality), 1),
        "sample_quality": round(sample_quality, 1),
        "regime_robustness": round(regime_robustness, 1),
    }
    weights = {
        "return_quality": 0.22,
        "risk_control": 0.22,
        "stability": 0.18,
        "trade_quality": 0.14,
        "sample_quality": 0.12,
        "regime_robustness": 0.12,
    }
    score = round(sum(components[key] * weights[key] for key in weights), 1)
    score = max(0.0, min(100.0, score))
    return {
        "value": score,
        "grade": _score_grade(score),
        "components": components,
        "weights": weights,
    }


def compute_library_strategy_analysis(name: str) -> dict[str, Any] | None:
    """基于本地缓存生成可复现的策略研究诊断，不依赖数据库。"""
    nv_data = get_library_net_value(name)
    if not isinstance(nv_data, dict):
        return None
    points = _extract_net_value_points(nv_data)
    if len(points) < 2:
        return None

    values = [float(point["net_value"]) for point in points]
    daily_returns = _daily_returns_from_points(points)
    cum_return = values[-1] / values[0] - 1.0 if values[0] > 0 else 0.0
    max_drawdown = _curve_max_drawdown(values)
    metrics = compute_derived_metrics(name) or {}
    trades_data = get_library_trades(name)
    holdings_data = get_library_daily_holdings(name)
    trade_profile = _build_trade_profile(trades_data)

    holding_dates = holdings_data.get("dates") if isinstance(holdings_data, dict) else []
    holding_date_count = len(holding_dates) if isinstance(holding_dates, list) else 0
    coverage_ratio = holding_date_count / len(points) if points else 0.0

    warnings: list[dict[str, str]] = []
    if len(points) < 60:
        warnings.append(_analysis_warning("sample_less_60_days", "净值样本少于 60 个交易日"))
    if trade_profile["record_count"] < 10:
        warnings.append(_analysis_warning("trade_count_less_10", "交易记录少于 10 条"))
    if trade_profile["record_count"] > 0 and trade_profile["pnl_sample_count"] == 0:
        warnings.append(_analysis_warning("missing_trade_pnl", "交易记录缺少可识别盈亏字段"))
    if holding_date_count == 0:
        warnings.append(_analysis_warning("missing_daily_holdings", "缺少每日持仓缓存"))
    elif coverage_ratio < 0.8:
        warnings.append(_analysis_warning("low_holding_coverage", "每日持仓覆盖率低于 80%"))

    monthly_stats = _build_period_stats(points, period="month", limit=24)
    yearly_stats = _build_period_stats(points, period="year")
    quarterly_stats = _build_period_stats(points, period="quarter", limit=12)
    positive_months = sum(1 for item in monthly_stats if (item.get("return") or 0) > 0)
    positive_month_ratio = positive_months / len(monthly_stats) if monthly_stats else None
    positive_day_ratio = (
        sum(1 for value in daily_returns if value > 0) / len(daily_returns)
        if daily_returns else None
    )
    market_state = get_library_market_state(name) or _compute_market_state_from_nv_data(nv_data, name=name)

    ann_return = _coerce_finite_float(metrics.get("ann_return"))
    sharpe = _coerce_finite_float(metrics.get("sharpe"))
    calmar = _coerce_finite_float(metrics.get("calmar"))
    win_rate = _coerce_finite_float(trade_profile.get("win_rate"))
    concentration = _coerce_finite_float(trade_profile.get("profit_concentration"))

    diagnostics: list[dict[str, str]] = []
    if warnings:
        diagnostics.append(_analysis_diagnostic(
            "small_sample",
            "样本偏少",
            "warning",
            "研究结论应以扩大回测区间或增加交易样本后再确认。",
        ))
    if cum_return < 0:
        diagnostics.append(_analysis_diagnostic(
            "negative_return",
            "累计收益为负",
            "danger",
            "当前有效缓存区间内策略净值低于起始水平。",
        ))
    if abs(max_drawdown) >= 0.25:
        diagnostics.append(_analysis_diagnostic(
            "high_drawdown",
            "回撤偏高",
            "danger",
            "最大回撤超过 25%，需要复核仓位、止损或择时约束。",
        ))
    if sharpe is not None and sharpe < 0.5:
        diagnostics.append(_analysis_diagnostic(
            "low_sharpe",
            "风险调整收益偏弱",
            "warning",
            "夏普比率低于 0.5，净值波动质量不足。",
        ))
    if win_rate is not None and win_rate < 0.45:
        diagnostics.append(_analysis_diagnostic(
            "low_win_rate",
            "胜率偏低",
            "warning",
            "可识别盈亏样本胜率低于 45%，建议复核买卖点与过滤条件。",
        ))
    if concentration is not None and concentration >= 0.8 and trade_profile["pnl_sample_count"] >= 5:
        diagnostics.append(_analysis_diagnostic(
            "profit_concentration",
            "盈利集中",
            "warning",
            "前 20% 盈利交易贡献超过 80%，需要验证收益是否依赖少数样本。",
        ))
    if positive_month_ratio is not None and positive_month_ratio < 0.45 and len(monthly_stats) >= 4:
        diagnostics.append(_analysis_diagnostic(
            "low_positive_month_ratio",
            "月度稳定性不足",
            "warning",
            "最近月度样本中正收益月份占比低于 45%。",
        ))
    if market_state:
        trend_states = market_state.get("states", {}).get("trend", [])
        bear_state = next((item for item in trend_states if isinstance(item, dict) and item.get("state") == "bear"), None)
        if isinstance(bear_state, dict) and (bear_state.get("day_count") or 0) >= 10 and (bear_state.get("return") or 0) < -0.08:
            diagnostics.append(_analysis_diagnostic(
                "bear_market_weakness",
                "下跌市承压",
                "warning",
                "市场状态切片显示下跌市样本收益低于 -8%，需复核防守条件。",
            ))

    score = _build_strategy_score(
        cum_return=cum_return,
        max_drawdown=max_drawdown,
        ann_return=ann_return,
        sharpe=sharpe,
        calmar=calmar,
        win_rate=win_rate,
        concentration=concentration,
        positive_day_ratio=positive_day_ratio,
        positive_month_ratio=positive_month_ratio,
        date_count=len(points),
        trade_count=trade_profile["record_count"],
        holding_coverage=coverage_ratio,
        market_state=market_state,
    )

    return {
        "name": name,
        "score": score,
        "sample_quality": {
            "start_date": points[0]["date"],
            "end_date": points[-1]["date"],
            "date_count": len(points),
            "daily_return_count": len(daily_returns),
            "trade_count": trade_profile["record_count"],
            "trade_pnl_sample_count": trade_profile["pnl_sample_count"],
            "holding_date_count": holding_date_count,
            "holding_coverage": round(coverage_ratio, 6),
            "warnings": warnings,
        },
        "return_profile": {
            "cum_return": round(cum_return, 6),
            "ann_return": round(ann_return, 6) if ann_return is not None else None,
            "max_drawdown": round(max_drawdown, 6),
            "sharpe": round(sharpe, 4) if sharpe is not None else None,
            "calmar": round(calmar, 4) if calmar is not None else None,
            "positive_day_ratio": round(positive_day_ratio, 6) if positive_day_ratio is not None else None,
            "positive_month_ratio": round(positive_month_ratio, 6) if positive_month_ratio is not None else None,
        },
        "trade_profile": trade_profile,
        "period_stats": {
            "yearly": yearly_stats,
            "quarterly": quarterly_stats,
            "monthly": monthly_stats,
        },
        "market_state": market_state,
        "diagnostics": diagnostics,
    }


def compute_library_market_state_analysis(name: str) -> dict[str, Any] | None:
    cached = get_library_market_state(name)
    if isinstance(cached, dict):
        return cached
    nv_data = get_library_net_value(name)
    if not isinstance(nv_data, dict):
        return None
    return _compute_market_state_from_nv_data(nv_data, name=name)


def _record_text(record: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = record.get(key)
        text = str(value or "").strip()
        if text:
            return text
    return ""


def _record_number(record: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        if key not in record:
            continue
        value = _coerce_finite_float(record.get(key))
        if value is not None:
            return value
    return None


def _record_date_key(record: dict[str, Any]) -> str:
    for key in ("trade_date", "date", "日期", "成交日期", "买入日期", "卖出日期"):
        value = record.get(key)
        date_key = _normalize_yyyymmdd_text(value)
        if date_key:
            return date_key
    return ""


def compute_library_holding_trade_review(name: str) -> dict[str, Any] | None:
    holdings_data = get_library_daily_holdings(name)
    trades_data = get_library_trades(name)
    if not isinstance(holdings_data, dict) and not isinstance(trades_data, dict):
        return None

    holdings_by_date = holdings_data.get("holdings_by_date") if isinstance(holdings_data, dict) else {}
    summary_by_date = holdings_data.get("summary_by_date") if isinstance(holdings_data, dict) else {}
    dates = holdings_data.get("dates") if isinstance(holdings_data, dict) else []
    safe_dates = [str(item) for item in dates] if isinstance(dates, list) else []
    stock_map: dict[str, dict[str, Any]] = {}
    daily_holding_counts: list[int] = []
    daily_position_ratios: list[float] = []

    if isinstance(holdings_by_date, dict):
        for date_key in sorted(holdings_by_date, key=str.casefold):
            rows = holdings_by_date.get(date_key)
            if not isinstance(rows, list):
                continue
            daily_holding_counts.append(len(rows))
            summary = summary_by_date.get(date_key) if isinstance(summary_by_date, dict) else None
            if isinstance(summary, dict):
                asset = _coerce_finite_float(summary.get("asset"))
                position_value = _coerce_finite_float(summary.get("position_value"))
                if asset is not None and asset > 0 and position_value is not None:
                    daily_position_ratios.append(position_value / asset)
            for row in rows:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("code") or row.get("stock_code") or "").strip()
                if not code:
                    continue
                item = stock_map.setdefault(
                    code,
                    {
                        "code": code,
                        "name": "",
                        "holding_days": 0,
                        "first_date": "",
                        "last_date": "",
                        "max_holding_value": 0.0,
                        "latest_holding_value": None,
                        "latest_unrealized_pnl": None,
                        "avg_position_ratio_sum": 0.0,
                        "avg_position_ratio_count": 0,
                        "realized_pnl": 0.0,
                        "trade_count": 0,
                    },
                )
                if not item["name"]:
                    item["name"] = str(row.get("name") or row.get("stock_name") or "").strip()
                item["holding_days"] += 1
                item["first_date"] = item["first_date"] or _display_yyyymmdd(date_key)
                item["last_date"] = _display_yyyymmdd(date_key)
                holding_value = _coerce_finite_float(row.get("holding_value"))
                if holding_value is not None:
                    item["max_holding_value"] = max(float(item["max_holding_value"]), holding_value)
                    item["latest_holding_value"] = holding_value
                unrealized = _coerce_finite_float(row.get("unrealized_pnl"))
                if unrealized is not None:
                    item["latest_unrealized_pnl"] = unrealized
                ratio = _coerce_finite_float(row.get("effective_position_ratio") if row.get("effective_position_ratio") is not None else row.get("utilization_rate"))
                if ratio is not None:
                    item["avg_position_ratio_sum"] += ratio
                    item["avg_position_ratio_count"] += 1

    trade_records = trades_data.get("records") if isinstance(trades_data, dict) else []
    execution_records = trades_data.get("execution_records") if isinstance(trades_data, dict) else []
    trade_records = trade_records if isinstance(trade_records, list) else []
    execution_records = execution_records if isinstance(execution_records, list) else []
    daily_trade_map: dict[str, dict[str, Any]] = {}
    risk_event_count = 0
    top_trade_candidates: list[dict[str, Any]] = []

    for record in trade_records + execution_records:
        if not isinstance(record, dict):
            continue
        code = _record_text(record, ("code", "stock_code", "股票代码", "证券代码", "代码"))
        side = _record_text(record, ("side", "方向", "买卖", "操作", "action")).lower()
        source = _record_text(record, ("source", "来源", "reason", "原因", "note", "备注"))
        if "risk" in source.lower() or "风控" in source:
            risk_event_count += 1
        date_key = _record_date_key(record)
        if date_key:
            daily = daily_trade_map.setdefault(
                date_key,
                {"date": _display_yyyymmdd(date_key), "trade_count": 0, "buy_count": 0, "sell_count": 0, "risk_count": 0},
            )
            daily["trade_count"] += 1
            if "buy" in side or "买" in side:
                daily["buy_count"] += 1
            if "sell" in side or "卖" in side:
                daily["sell_count"] += 1
            if "risk" in source.lower() or "风控" in source:
                daily["risk_count"] += 1
        pnl = _record_number(record, ("pnl", "盈亏", "profit_loss", "收益", "return_pct", "收益率"))
        if code:
            item = stock_map.setdefault(
                code,
                {
                    "code": code,
                    "name": "",
                    "holding_days": 0,
                    "first_date": "",
                    "last_date": "",
                    "max_holding_value": 0.0,
                    "latest_holding_value": None,
                    "latest_unrealized_pnl": None,
                    "avg_position_ratio_sum": 0.0,
                    "avg_position_ratio_count": 0,
                    "realized_pnl": 0.0,
                    "trade_count": 0,
                },
            )
            name_text = _record_text(record, ("name", "stock_name", "股票名称", "证券名称", "名称"))
            if name_text and not item["name"]:
                item["name"] = name_text
            item["trade_count"] += 1
            if pnl is not None:
                item["realized_pnl"] += pnl
        if pnl is not None:
            top_trade_candidates.append({
                "date": _display_yyyymmdd(date_key) if date_key else "",
                "code": code,
                "name": _record_text(record, ("name", "stock_name", "股票名称", "证券名称", "名称")),
                "side": side,
                "pnl": round(pnl, 6),
            })

    stocks: list[dict[str, Any]] = []
    for item in stock_map.values():
        avg_ratio = (
            item["avg_position_ratio_sum"] / item["avg_position_ratio_count"]
            if item["avg_position_ratio_count"] else None
        )
        total_pnl = float(item["realized_pnl"]) + float(item["latest_unrealized_pnl"] or 0.0)
        stocks.append({
            "code": item["code"],
            "name": item["name"],
            "holding_days": item["holding_days"],
            "first_date": item["first_date"],
            "last_date": item["last_date"],
            "max_holding_value": round(float(item["max_holding_value"]), 2),
            "latest_holding_value": _round_optional(item["latest_holding_value"], 2),
            "latest_unrealized_pnl": _round_optional(item["latest_unrealized_pnl"], 2),
            "realized_pnl": round(float(item["realized_pnl"]), 6),
            "total_pnl": round(total_pnl, 6),
            "trade_count": item["trade_count"],
            "avg_position_ratio": round(avg_ratio, 6) if avg_ratio is not None else None,
        })
    stocks.sort(key=lambda item: (-abs(float(item.get("total_pnl") or 0.0)), str(item.get("code") or "").casefold()))

    daily_trade_rows = [daily_trade_map[key] for key in sorted(daily_trade_map, key=str.casefold)]
    top_trade_candidates.sort(key=lambda item: abs(float(item.get("pnl") or 0.0)), reverse=True)
    position_changes = get_library_position_changes(name) or []
    return {
        "name": name,
        "overview": {
            "holding_date_count": len(safe_dates) or len(daily_holding_counts),
            "unique_stock_count": len(stock_map),
            "avg_holding_count": round(sum(daily_holding_counts) / len(daily_holding_counts), 4) if daily_holding_counts else None,
            "max_holding_count": max(daily_holding_counts) if daily_holding_counts else None,
            "avg_position_ratio": round(sum(daily_position_ratios) / len(daily_position_ratios), 6) if daily_position_ratios else None,
            "max_position_ratio": round(max(daily_position_ratios), 6) if daily_position_ratios else None,
            "trade_record_count": len(trade_records),
            "execution_record_count": len(execution_records),
            "risk_event_count": risk_event_count,
            "position_change_count": len(position_changes) if isinstance(position_changes, list) else 0,
        },
        "stocks": stocks[:200],
        "top_trades": top_trade_candidates[:50],
        "daily_trades": daily_trade_rows[-120:],
        "position_changes": position_changes[:200] if isinstance(position_changes, list) else [],
    }


def _correlation(left: list[float], right: list[float]) -> float | None:
    pairs = [(a, b) for a, b in zip(left, right) if math.isfinite(a) and math.isfinite(b)]
    if len(pairs) < 2:
        return None
    left_values = [item[0] for item in pairs]
    right_values = [item[1] for item in pairs]
    left_mean = sum(left_values) / len(left_values)
    right_mean = sum(right_values) / len(right_values)
    numerator = sum((a - left_mean) * (b - right_mean) for a, b in pairs)
    left_denom = math.sqrt(sum((a - left_mean) ** 2 for a in left_values))
    right_denom = math.sqrt(sum((b - right_mean) ** 2 for b in right_values))
    denom = left_denom * right_denom
    return round(numerator / denom, 6) if denom > 1e-12 else None


def compute_enhanced_compare(names: list[str]) -> dict[str, Any] | None:
    normalized: list[str] = []
    for raw in names:
        name = str(raw or "").strip()
        if name and name not in normalized:
            normalized.append(name)
    if len(normalized) < 2:
        return None

    catalog_items = {str(item.get("name")): item for item in get_library_catalog().get("items", []) if isinstance(item, dict)}
    return_maps: dict[str, dict[str, float]] = {}
    strategies: list[dict[str, Any]] = []
    for name in normalized:
        nv_data = get_library_net_value(name)
        if not isinstance(nv_data, dict):
            continue
        points = _extract_net_value_points(nv_data)
        if len(points) < 2:
            continue
        returns_by_date: dict[str, float] = {}
        for index in range(1, len(points)):
            prev = float(points[index - 1]["net_value"])
            cur = float(points[index]["net_value"])
            if prev > 0:
                returns_by_date[str(points[index]["date_key"])] = cur / prev - 1.0
        analysis = compute_library_strategy_analysis(name) or {}
        score = analysis.get("score") if isinstance(analysis, dict) else {}
        return_profile = analysis.get("return_profile") if isinstance(analysis, dict) else {}
        trade_profile = analysis.get("trade_profile") if isinstance(analysis, dict) else {}
        market_state = analysis.get("market_state") if isinstance(analysis, dict) else None
        trend_states = market_state.get("states", {}).get("trend", []) if isinstance(market_state, dict) else []
        item = catalog_items.get(name, {})
        row = {
            "name": name,
            "title": item.get("title") or name,
            "score": score.get("value") if isinstance(score, dict) else None,
            "grade": score.get("grade") if isinstance(score, dict) else "",
            "cum_return": return_profile.get("cum_return") if isinstance(return_profile, dict) else item.get("cum_return"),
            "ann_return": return_profile.get("ann_return") if isinstance(return_profile, dict) else None,
            "max_drawdown": return_profile.get("max_drawdown") if isinstance(return_profile, dict) else item.get("max_drawdown"),
            "sharpe": return_profile.get("sharpe") if isinstance(return_profile, dict) else None,
            "calmar": return_profile.get("calmar") if isinstance(return_profile, dict) else None,
            "positive_month_ratio": return_profile.get("positive_month_ratio") if isinstance(return_profile, dict) else None,
            "win_rate": trade_profile.get("win_rate") if isinstance(trade_profile, dict) else item.get("win_rate"),
            "trade_count": trade_profile.get("record_count") if isinstance(trade_profile, dict) else item.get("trade_count"),
            "market_states": trend_states,
        }
        strategies.append(row)
        return_maps[name] = returns_by_date

    if len(strategies) < 2:
        return None

    matrix: list[list[float | None]] = []
    for left in strategies:
        row: list[float | None] = []
        for right in strategies:
            left_map = return_maps.get(str(left["name"]), {})
            right_map = return_maps.get(str(right["name"]), {})
            common_dates = sorted(set(left_map) & set(right_map), key=str.casefold)
            corr = _correlation(
                [left_map[date] for date in common_dates],
                [right_map[date] for date in common_dates],
            )
            row.append(corr)
        matrix.append(row)

    common_dates = sorted(set.intersection(*(set(return_maps[name]) for name in return_maps)), key=str.casefold) if return_maps else []
    equal_weight_values = [1.0]
    for date in common_dates:
        day_returns = [return_maps[name][date] for name in return_maps if date in return_maps[name]]
        if day_returns:
            equal_weight_values.append(equal_weight_values[-1] * (1.0 + sum(day_returns) / len(day_returns)))
    rankings = sorted(
        strategies,
        key=lambda item: (
            -float(item.get("score") if item.get("score") is not None else -1.0),
            -float(item.get("cum_return") if item.get("cum_return") is not None else -999.0),
            str(item.get("name") or "").casefold(),
        ),
    )
    return {
        "names": [item["name"] for item in strategies],
        "strategies": strategies,
        "rankings": rankings,
        "correlation_matrix": {
            "names": [item["name"] for item in strategies],
            "values": matrix,
        },
        "equal_weight": {
            "dates": [_display_yyyymmdd(date) for date in common_dates],
            "net_value": [round(value, 6) for value in equal_weight_values[1:]],
        },
        "best": {
            "score": rankings[0] if rankings else None,
            "return": max(strategies, key=lambda item: float(item.get("cum_return") or -999.0)),
            "drawdown": min(strategies, key=lambda item: abs(float(item.get("max_drawdown") or 999.0))),
        },
    }


def get_library_health() -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    if not LIBRARY_ROOT.is_dir():
        return {
            "overview": {
                "total": 0,
                "ok": 0,
                "warning": 0,
                "error": 0,
                "valid_cache": 0,
                "invalid_cache": 0,
                "failed_cache": 0,
                "missing_cache": 0,
            },
            "items": entries,
        }

    for directory in sorted(LIBRARY_ROOT.iterdir(), key=lambda path: path.name.casefold()):
        if not directory.is_dir() or directory.name.startswith(("_", ".")):
            continue
        cfg_path = directory / "config.ini"
        issues: list[str] = []
        cfg = {}
        config_error = _strategy_config_parse_error(cfg_path) if cfg_path.is_file() else ""
        if not config_error and cfg_path.is_file():
            cfg = _parse_strategy_config(cfg_path)
        module = str(cfg.get("strategy.module") or "").strip()
        if not cfg_path.is_file():
            issues.append("missing_config")
        elif config_error:
            issues.append("invalid_config")
        else:
            source_issue = _library_strategy_source_issue(directory, module)
            if source_issue:
                issues.append(source_issue)

        diag = diagnose_library_cache(directory.name)
        cache_status = str(diag.get("cache_status") or "missing")
        cache_reason = str(diag.get("cache_reason") or "")
        if cache_status == "invalid":
            issues.append("invalid_cache")
        elif cache_status == "failed":
            issues.append("failed_cache")
        elif cache_status == "valid":
            for filename, issue in (
                ("net_value.json", "missing_net_value"),
                ("trades.json", "missing_trades"),
                ("daily_holdings.json", "missing_daily_holdings"),
            ):
                if not (_cache_dir(directory.name) / filename).is_file():
                    issues.append(issue)

        error_issues = {
            "missing_config",
            "missing_strategy_module",
            "invalid_config",
            "external_module_reference",
            "strategy_file_not_found",
        }
        status = "ok"
        if any(issue in error_issues for issue in issues):
            status = "error"
        elif issues:
            status = "warning"

        entries.append({
            "name": directory.name,
            "status": status,
            "module": module,
            **_build_strategy_version_summary(
                directory,
                cfg,
                source_path=_resolve_library_strategy_file(directory, module),
                cached_meta=_read_cached_meta_raw(directory.name),
                cache_status=cache_status,
            ),
            "cache_status": cache_status,
            "cache_reason": cache_reason,
            "issues": issues,
            "cache_actual_start_time": diag.get("cache_actual_start_time") or "",
            "cache_actual_end_time": diag.get("cache_actual_end_time") or "",
            "cache_date_source": diag.get("cache_date_source") or "",
        })

    overview = {
        "total": len(entries),
        "ok": sum(1 for item in entries if item["status"] == "ok"),
        "warning": sum(1 for item in entries if item["status"] == "warning"),
        "error": sum(1 for item in entries if item["status"] == "error"),
        "valid_cache": sum(1 for item in entries if item["cache_status"] == "valid"),
        "invalid_cache": sum(1 for item in entries if item["cache_status"] == "invalid"),
        "failed_cache": sum(1 for item in entries if item["cache_status"] == "failed"),
        "missing_cache": sum(1 for item in entries if item["cache_status"] == "missing"),
    }
    return {"overview": overview, "items": entries}


def build_library_export_payload() -> dict[str, Any]:
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "catalog": get_library_catalog(),
        "health": get_library_health(),
    }


def build_library_catalog_csv() -> str:
    columns = [
        "name",
        "title",
        "status",
        "status_label",
        "family",
        "module",
        "strategy_version",
        "version_status",
        "source_hash",
        "config_hash",
        "run_source_hash",
        "run_config_hash",
        "run_id",
        "start_time",
        "end_time",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "trade_count",
        "rank",
        "cache_status",
        "cache_reason",
        "timestamp",
    ]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for item in get_library_catalog().get("items", []):
        if isinstance(item, dict):
            writer.writerow({key: item.get(key) for key in columns})
    return "\ufeff" + output.getvalue()


def _report_pct(value: Any, *, drawdown: bool = False) -> str:
    num = _coerce_finite_float(value)
    if num is None:
        return "-"
    sign = "-" if drawdown else ""
    return f"{sign}{abs(num) * 100:.2f}%" if drawdown else f"{num * 100:.2f}%"


def _report_number(value: Any, digits: int = 4) -> str:
    num = _coerce_finite_float(value)
    return "-" if num is None else f"{num:.{digits}f}"


def _find_catalog_entry(name: str) -> dict[str, Any] | None:
    catalog = get_library_catalog()
    for item in catalog.get("items", []):
        if isinstance(item, dict) and item.get("name") == name:
            return item
    return None


def build_strategy_markdown_report(name: str) -> str | None:
    entry = _find_catalog_entry(name)
    detail = get_library_detail(name)
    if entry is None and detail is None:
        return None

    entry = entry or {}
    result = detail.get("result", {}) if isinstance(detail, dict) else {}
    metrics = compute_derived_metrics(name) or {}
    analysis = compute_library_strategy_analysis(name)

    title = str(entry.get("title") or name)
    lines = [
        f"# {title}",
        "",
        f"- 策略名称：`{name}`",
        f"- 状态：{entry.get('status_label') or entry.get('status') or '-'}",
        f"- 模块：`{entry.get('module') or '-'}`",
        f"- 回测区间：{entry.get('start_time') or '-'} 至 {entry.get('end_time') or '-'}",
        f"- 生成时间：{datetime.now().isoformat(timespec='seconds')}",
        "",
        "## 绩效摘要",
        "",
        "| 指标 | 数值 |",
        "| --- | ---: |",
        f"| 累计收益 | {_report_pct(entry.get('cum_return') if entry.get('cum_return') is not None else result.get('cum_return'))} |",
        f"| 年化收益 | {_report_pct(metrics.get('ann_return'))} |",
        f"| 最大回撤 | {_report_pct(entry.get('max_drawdown') if entry.get('max_drawdown') is not None else result.get('max_drawdown'), drawdown=True)} |",
        f"| 夏普比率 | {_report_number(metrics.get('sharpe'))} |",
        f"| Calmar | {_report_number(metrics.get('calmar'))} |",
        f"| 胜率 | {_report_pct(entry.get('win_rate') if entry.get('win_rate') is not None else result.get('actual_segment_win_rate'))} |",
        f"| 交易笔数 | {entry.get('trade_count') if entry.get('trade_count') is not None else result.get('actual_segment_trade_count', '-')} |",
        "",
    ]

    if analysis:
        score = analysis.get("score", {})
        quality = analysis.get("sample_quality", {})
        return_profile = analysis.get("return_profile", {})
        diagnostics = analysis.get("diagnostics", [])
        lines.extend([
            "## 研究诊断",
            "",
            f"- 研究评分：{_report_number(score.get('value'), 1)} / 100（{score.get('grade') or '-'}）",
            f"- 样本区间：{quality.get('start_date') or '-'} 至 {quality.get('end_date') or '-'}，共 {quality.get('date_count') or 0} 个净值点",
            f"- 每日持仓覆盖率：{_report_pct(quality.get('holding_coverage'))}",
            f"- 正收益交易日占比：{_report_pct(return_profile.get('positive_day_ratio'))}",
            "",
        ])
        if diagnostics:
            lines.extend(["### 诊断标签", ""])
            for item in diagnostics:
                if isinstance(item, dict):
                    lines.append(f"- {item.get('label') or item.get('code')}: {item.get('detail') or ''}")
            lines.append("")
        yearly = analysis.get("period_stats", {}).get("yearly", []) if isinstance(analysis.get("period_stats"), dict) else []
        if yearly:
            lines.extend([
                "### 年度表现",
                "",
                "| 年度 | 收益 | 最大回撤 | 交易日 |",
                "| --- | ---: | ---: | ---: |",
            ])
            for item in yearly:
                if isinstance(item, dict):
                    lines.append(
                        f"| {item.get('period') or '-'} | "
                        f"{_report_pct(item.get('return'))} | "
                        f"{_report_pct(item.get('max_drawdown'), drawdown=True)} | "
                        f"{item.get('day_count') or 0} |"
                    )
            lines.append("")
    else:
        lines.extend([
            "## 研究诊断",
            "",
            "- 暂无有效净值缓存，无法生成研究诊断。",
            "",
        ])

    lines.extend([
        "## 缓存治理",
        "",
        f"- 缓存状态：{entry.get('cache_status') or '-'}",
        f"- 缓存原因：{entry.get('cache_reason') or '-'}",
        f"- 缓存区间：{entry.get('cache_actual_start_time') or '-'} 至 {entry.get('cache_actual_end_time') or '-'}",
    ])
    return "\n".join(lines).rstrip() + "\n"
