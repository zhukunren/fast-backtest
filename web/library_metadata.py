"""Strategy source metadata and configuration helpers for the web library."""
from __future__ import annotations

import ast
import configparser
import hashlib
import json
import os
import re
import shutil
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
    "codex_2024_now_ret400_win55_2x2": {
        "title": "广度脉冲区间扩张",
        "buy_logic": "成长板块全市场上涨广度和强势股占比同步确认后，筛选个股区间扩张、收盘承接良好、成交额放大且不过度上影的候选，并按承接质量横截面排序",
        "sell_logic": "持有短周期到期，或出现利润兑现、承接失败、均线破位等退出信号",
        "style_label": "广度脉冲型",
    },
    "codex_chase_dd_control_breakout": {
        "title": "回撤受控追涨突破",
        "buy_logic": "创业板指风险过滤下，结合强趋势回撤修复与 2026 年后的 20 日新高突破追涨入口，要求短均线强势、动量加速、收盘位置高且放量",
        "sell_logic": "持有满 5 天，或 3 日涨幅达到止盈阈值，或单日/3 日跌幅触发止损，或收盘跌破短期均线",
        "style_label": "回撤突破型",
    },
    "codex_chase_momentum_breakout": {
        "title": "动量追涨突破",
        "buy_logic": "创业板指宽松择时允许时，买入创 20 日新高、短均线多头、近 3 至 5 日连续加速、前一日已有上涨确认且实体收盘质量较好的放量突破",
        "sell_logic": "持有满 5 天后离场",
        "style_label": "动量突破型",
    },
    "codex_fresh_accel_chase_breakout": {
        "title": "新高加速追涨",
        "buy_logic": "创业板指强势择时下，筛选新近 20 日高点突破、近 1 至 5 日涨幅快速抬升、收盘接近日内高位且成交量确认的活跃追涨标的",
        "sell_logic": "持有满 5 天后离场",
        "style_label": "强势追涨型",
    },
    "codex_net_mf_amount_pulse": {
        "title": "主力净流入脉冲",
        "buy_logic": "创业板指风险过滤后，在中期趋势未明显破坏且个股不过度扩张时，筛选净流入金额、净流入率和短期资金流加速同步放大的候选",
        "sell_logic": "持有满 15 天，或资金流转弱并跌破短均线，或触发价格止盈/止损条件",
        "style_label": "资金流脉冲型",
    },
    "codex_post_burst_quiet_reclaim": {
        "title": "爆发后静默修复",
        "buy_logic": "在成长板块市场广度支持下，寻找近期爆发 K 后高位旗形消化并重新修复的标的，同时允许少量当日爆发修复入口，并通过横截面排名筛选质量",
        "sell_logic": "2 至 3 日利润检查、旗形失败止损、均线止损或短持有期到期后退出",
        "style_label": "爆发修复型",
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
_BENCHMARK_SOURCE_CODES: tuple[str, ...] = (_BENCHMARK_DISPLAY_CODE, "399006.SH")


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
    "codex_2024_now_ret400_win55_2x2": {
        "title": "广度脉冲区间扩张",
        "buy_logic": "成长板块全市场上涨广度和强势股占比同步确认后，筛选个股区间扩张、收盘承接良好、成交额放大且不过度上影的候选，并按承接质量横截面排序",
        "sell_logic": "持有短周期到期，或出现利润兑现、承接失败、均线破位等退出信号",
        "style_label": "广度脉冲型",
    },
    "codex_chase_dd_control_breakout": {
        "title": "回撤受控追涨突破",
        "buy_logic": "创业板指风险过滤下，结合强趋势回撤修复与 2026 年后的 20 日新高突破追涨入口，要求短均线强势、动量加速、收盘位置高且放量",
        "sell_logic": "持有满 5 天，或 3 日涨幅达到止盈阈值，或单日/3 日跌幅触发止损，或收盘跌破短期均线",
        "style_label": "回撤突破型",
    },
    "codex_chase_momentum_breakout": {
        "title": "动量追涨突破",
        "buy_logic": "创业板指宽松择时允许时，买入创 20 日新高、短均线多头、近 3 至 5 日连续加速、前一日已有上涨确认且实体收盘质量较好的放量突破",
        "sell_logic": "持有满 5 天后离场",
        "style_label": "动量突破型",
    },
    "codex_fresh_accel_chase_breakout": {
        "title": "新高加速追涨",
        "buy_logic": "创业板指强势择时下，筛选新近 20 日高点突破、近 1 至 5 日涨幅快速抬升、收盘接近日内高位且成交量确认的活跃追涨标的",
        "sell_logic": "持有满 5 天后离场",
        "style_label": "强势追涨型",
    },
    "codex_net_mf_amount_pulse": {
        "title": "主力净流入脉冲",
        "buy_logic": "创业板指风险过滤后，在中期趋势未明显破坏且个股不过度扩张时，筛选净流入金额、净流入率和短期资金流加速同步放大的候选",
        "sell_logic": "持有满 15 天，或资金流转弱并跌破短均线，或触发价格止盈/止损条件",
        "style_label": "资金流脉冲型",
    },
    "codex_post_burst_quiet_reclaim": {
        "title": "爆发后静默修复",
        "buy_logic": "在成长板块市场广度支持下，寻找近期爆发 K 后高位旗形消化并重新修复的标的，同时允许少量当日爆发修复入口，并通过横截面排名筛选质量",
        "sell_logic": "2 至 3 日利润检查、旗形失败止损、均线止损或短持有期到期后退出",
        "style_label": "爆发修复型",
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
