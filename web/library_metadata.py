"""Strategy source metadata and configuration helpers for the web library."""
from __future__ import annotations

import ast
import configparser
import hashlib
import json
import re
import sys
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any



_project_root = Path(__file__).resolve().parent.parent
_web_root = Path(__file__).resolve().parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

LIBRARY_ROOT = _web_root / "strategy_library"
_WEB_BACKTEST_START = "20240101"
_WEB_BACKTEST_END = "20261231"
_EXECUTION_RULES_MANIFEST_NAME = "execution_rules.json"
_EXECUTION_RULE_MANIFEST_FIELDS = (
    "buy",
    "sell",
    "timing",
    "risk",
    "ranking",
    "universe",
    "data",
    "dependencies",
    "diagnostics",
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


@lru_cache(maxsize=256)
def _parse_strategy_source_cached(
    path_text: str,
    modified_ns: int,
    size: int,
) -> tuple[str, ast.Module] | None:
    """Read and parse a strategy source once per source-file version.

    Catalog generation used to parse the same source once for every metadata
    dictionary.  Keeping the AST cache here also gives the execution-rule
    analyzer and the metadata readers one consistent view of the file.
    """
    _ = (modified_ns, size)
    try:
        source = Path(path_text).read_text(encoding="utf-8")
        return source, ast.parse(source, filename=path_text)
    except (OSError, SyntaxError, UnicodeError):
        return None


def _load_strategy_source(source_path: Path | None) -> tuple[str, ast.Module] | None:
    if source_path is None:
        return None
    try:
        stat = source_path.stat()
    except OSError:
        return None
    return _parse_strategy_source_cached(
        str(source_path),
        int(getattr(stat, "st_mtime_ns", 0)),
        int(getattr(stat, "st_size", 0)),
    )


def _iter_named_assignment_nodes(tree: ast.AST, name: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = (node.target,)
            value = node.value
        else:
            continue
        if value is None:
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            yield node, value


def _extract_named_strategy_dict(source_path: Path | None, name: str) -> dict[str, Any]:
    """静态解析策略文件中的 dict 元信息，避免导入执行。"""
    parsed = _load_strategy_source(source_path)
    if parsed is None:
        return {}
    _source, tree = parsed
    for _node, value in sorted(
        _iter_named_assignment_nodes(tree, name),
        key=lambda item: (getattr(item[0], "lineno", 0), getattr(item[0], "col_offset", 0)),
    ):
        result = _eval_dict_node(value)
        if result:
            return result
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


def _manifest_rule_items(value: Any) -> list[str]:
    """Normalize a manifest condition group without executing strategy code."""
    if isinstance(value, str):
        text = re.sub(r"\s+", " ", value).strip()
        return [text] if text else []
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            result.extend(_manifest_rule_items(item))
        return list(dict.fromkeys(result))
    if not isinstance(value, dict):
        return []

    if isinstance(value.get("text"), str):
        return _manifest_rule_items(value["text"])

    result: list[str] = []
    all_items = _manifest_rule_items(value.get("all"))
    any_items = _manifest_rule_items(value.get("any"))
    none_items = _manifest_rule_items(value.get("none"))
    if all_items:
        result.append("同时满足：" + "；".join(all_items))
    if any_items:
        result.append("任一满足：" + "；".join(any_items))
    if none_items:
        result.append("均不满足：" + "；".join(none_items))
    return result


def _manifest_investor_explanation(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None

    explanation: dict[str, Any] = {}
    for section_name in ("buy", "sell"):
        raw_section = value.get(section_name)
        if not isinstance(raw_section, dict):
            continue

        groups: list[dict[str, Any]] = []
        raw_groups = raw_section.get("groups")
        if isinstance(raw_groups, list):
            for raw_group in raw_groups:
                if not isinstance(raw_group, dict):
                    continue
                title = str(raw_group.get("title") or "").strip()
                raw_items = raw_group.get("items")
                if not title or not isinstance(raw_items, list):
                    continue

                items: list[dict[str, str]] = []
                for raw_item in raw_items:
                    if not isinstance(raw_item, dict):
                        continue
                    description = str(raw_item.get("description") or "").strip()
                    if not description:
                        continue
                    item = {"description": description}
                    for field in ("title", "example"):
                        text = str(raw_item.get(field) or "").strip()
                        if text:
                            item[field] = text
                    items.append(item)
                if not items:
                    continue

                group: dict[str, Any] = {"title": title, "items": items}
                logic = str(raw_group.get("logic") or "").strip()
                if logic:
                    group["logic"] = logic
                groups.append(group)

        if not groups:
            continue
        section: dict[str, Any] = {"groups": groups}
        summary = str(raw_section.get("summary") or "").strip()
        if summary:
            section["summary"] = summary
        explanation[section_name] = section

    return explanation or None


def _execution_manifest_path(source_path: Path | None) -> Path | None:
    if source_path is None:
        return None
    try:
        candidate = source_path.parent / _EXECUTION_RULES_MANIFEST_NAME
        return candidate if candidate.is_file() else None
    except OSError:
        return None


def _load_execution_rules_manifest(
    source_path: Path | None,
) -> tuple[dict[str, Any] | None, str]:
    """Load a per-strategy execution manifest and validate its source binding."""
    manifest_path = _execution_manifest_path(source_path)
    if manifest_path is None:
        return None, ""

    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        return None, f"无法读取 {_EXECUTION_RULES_MANIFEST_NAME}：{exc}"
    except json.JSONDecodeError as exc:
        return None, f"{_EXECUTION_RULES_MANIFEST_NAME} JSON 格式无效：第 {exc.lineno} 行"
    if not isinstance(raw, dict):
        return None, f"{_EXECUTION_RULES_MANIFEST_NAME} 顶层必须是对象"

    schema_version = raw.get("schema_version", 1)
    if schema_version != 1:
        return None, f"{_EXECUTION_RULES_MANIFEST_NAME} schema_version={schema_version} 暂不支持"
    if source_path is None:
        return None, "规则 manifest 缺少对应源码文件"

    source_info = raw.get("source") if isinstance(raw.get("source"), dict) else {}
    declared_file = str(
        source_info.get("file")
        or raw.get("source_file")
        or source_path.name
    ).strip().replace("\\", "/")
    declared_sha256 = str(
        source_info.get("sha256")
        or raw.get("source_sha256")
        or ""
    ).strip().casefold()
    source_status = "unverified"
    source_diagnostics: list[str] = []
    actual_sha256 = ""
    try:
        actual_sha256 = hashlib.sha256(source_path.read_bytes()).hexdigest().casefold()
    except (OSError, PermissionError):
        source_status = "unavailable"
        source_diagnostics.append("无法读取策略源码，未能验证 execution_rules.json 的源码指纹。")
    else:
        if declared_file != source_path.name:
            source_status = "stale"
            source_diagnostics.append(
                f"规则文件声明的源码文件为 {declared_file}，实际策略文件为 {source_path.name}。"
            )
        if declared_sha256:
            if declared_sha256 != actual_sha256:
                source_status = "stale"
                source_diagnostics.append("execution_rules.json 与当前 strategy.py 的源码指纹不一致，请更新规则文件。")
            else:
                source_status = "verified" if source_status != "stale" else source_status
        else:
            source_diagnostics.append("execution_rules.json 未提供源码 sha256，无法自动确认规则与代码同步。")

    rules: dict[str, Any] = {
        "source": "manifest",
        "source_file": declared_file,
        "source_sha256": declared_sha256,
        "manifest_file": _EXECUTION_RULES_MANIFEST_NAME,
        "source_status": source_status,
    }
    for field in _EXECUTION_RULE_MANIFEST_FIELDS:
        values = _manifest_rule_items(raw.get(field))
        if values:
            rules[field] = values
    indicators = raw.get("indicators")
    if isinstance(indicators, list):
        valid_indicators = [
            item
            for item in indicators
            if isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and item["name"].strip()
            and (
                isinstance(item.get("formula"), str)
                or (
                    isinstance(item.get("formula"), list)
                    and any(isinstance(line, str) and line.strip() for line in item["formula"])
                )
            )
        ]
        if valid_indicators:
            # Indicator explanations are authored facts from the strategy manifest.
            # Preserve their structure so the detail page never has to infer formulas.
            rules["indicators"] = valid_indicators
    investor_explanation = _manifest_investor_explanation(raw.get("investor_explanation"))
    if investor_explanation:
        rules["investor_explanation"] = investor_explanation
    source_lines = raw.get("source_lines")
    if isinstance(source_lines, dict):
        rules["source_lines"] = source_lines
    diagnostics = _manifest_rule_items(raw.get("diagnostics"))
    diagnostics.extend(source_diagnostics)
    if diagnostics:
        rules["diagnostics"] = list(dict.fromkeys(diagnostics))
    return rules, ""


_EXECUTION_PERCENT_FEATURES = {
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "r1",
    "r5",
    "ls",
    "gap_pct",
    "intraday_ret",
    "range_pct",
    "close_pos",
    "body_pct",
    "body_pct_abs",
    "upper_shadow_pct",
    "lower_shadow_pct",
    "ma20_slope5",
    "shock_ret",
    "shock_range",
    "shock_low_dev",
    "floor_probe",
    "floor_reclaim",
    "breakout_distance",
    "range_width20",
    "realized_vol10",
    "pullback20",
    "pullback60",
    "dev_ma5",
    "dev_ma10",
    "dev_ma20",
    "market_pos_ratio",
    "market_strong_ratio",
    "market_limit_ratio",
    "market_median_gap",
    "market_median_volume_ratio",
    "market_median_intraday_ret",
    "market_median_ret_5",
    "market_median_ret_20",
    "market_median_close_pos",
    "market_ret_1_std",
    "median_close_pos",
    "median_gap",
    "median_intraday",
    "median_20",
    "median_ret_5",
    "median_ret_20",
    "limit_ma20_prior",
    "ret20_ma20_prior",
    "volatility_ma5_prior",
    "ret20_ma3_prior",
    "close_pos_ma10_prior",
    "gap_ma20_prior",
    "pos_ratio",
    "strong_ratio",
    "limit_ratio",
    "median_ret_5",
    "median_ret_20",
}

_EXECUTION_RATIO_FEATURES = {
    "volume_ratio",
    "vol_ratio",
    "vol_ratio20",
    "amount_ratio",
    "amount_ratio_5_20",
    "quiet_ratio",
    "flag_quality",
    "seed_close_pos",
    "seed_vol_ratio",
    "vr",
    "market_median_volume_ratio",
    "median_volume",
}

_EXECUTION_FEATURE_LABELS = {
    "stock_code": "股票代码",
    "trade_date": "交易日期",
    "close": "收盘价",
    "open": "开盘价",
    "high": "最高价",
    "low": "最低价",
    "ret_1": "单日收益",
    "ret_2": "2日收益",
    "ret_3": "3日收益",
    "ret_5": "5日收益",
    "ret_10": "10日收益",
    "ret_20": "20日收益",
    "ret_60": "60日收益",
    "prev_ret_1": "前一日收益",
    "r1": "单日收益",
    "r5": "5日收益",
    "em": "EMA(32)",
    "es": "EMA(52)",
    "ef": "5日EMA",
    "rf": "RSI(4)",
    "rs": "RSI(24)",
    "ls": "下影线/收盘价",
    "vr": "成交量/14日均量",
    "gap_pct": "开盘缺口",
    "intraday_ret": "日内收益",
    "range_pct": "日内振幅",
    "close_pos": "收盘位置",
    "body_pct": "实体占日内波动",
    "body_pct_abs": "实体绝对值占日内波动",
    "upper_shadow_pct": "上影线占日内波动",
    "lower_shadow_pct": "下影线占日内波动",
    "ma5": "5日均线",
    "ma10": "10日均线",
    "ma20": "20日均线",
    "ma60": "60日均线",
    "ma120": "120日均线",
    "ma_fast": "快均线（通常为20日）",
    "ma_mid": "中均线（通常为60日）",
    "ma_slow": "慢均线（通常为120日）",
    "ma20_slope5": "20日均线5日斜率",
    "high_20_prior": "前20日最高价",
    "high20_prev": "前20日最高价",
    "high60_prev": "前60日最高价",
    "volume_ratio": "成交量/均量",
    "vol_ratio": "成交量/均量",
    "vol_ratio20": "成交量/20日均量",
    "amount_ratio": "成交额/20日均额",
    "amount_ratio_5_20": "近5日与20日成交额比",
    "amount_base_20": "20日平均成交额基准（源码单位）",
    "amount_ma20": "20日平均成交额（源码单位）",
    "market_pos_ratio": "全市场上涨比例",
    "market_strong_ratio": "全市场强势股比例",
    "market_limit_ratio": "全市场涨停样比例",
    "market_median_gap": "市场中位开盘缺口",
    "market_median_volume_ratio": "市场中位成交量比",
    "market_median_intraday_ret": "市场中位日内收益",
    "market_median_ret_5": "市场中位5日收益",
    "market_median_ret_20": "市场中位20日收益",
    "market_median_close_pos": "市场中位收盘位置",
    "market_ret_1_std": "市场单日收益波动（标准差）",
    "median_volume": "市场中位成交量比",
    "median_close_pos": "市场中位收盘位置",
    "median_gap": "市场中位开盘缺口",
    "median_intraday": "市场中位日内收益",
    "median_20": "市场中位20日收益",
    "median_ret_5": "市场中位5日收益",
    "median_ret_20": "市场中位20日收益",
    "limit_ma20_prior": "涨停样比例前20日均值",
    "ret20_ma20_prior": "市场中位20日收益前20日均值",
    "volatility_ma5_prior": "市场收益波动前5日均值",
    "ret20_ma3_prior": "市场中位20日收益前3日均值",
    "close_pos_ma10_prior": "市场中位收盘位置前10日均值",
    "gap_ma20_prior": "市场中位缺口前20日均值",
    "pos_ratio": "全市场上涨比例",
    "strong_ratio": "全市场强势股比例",
    "limit_ratio": "全市场涨停样比例",
    "median_ret_5": "市场中位5日收益",
    "median_ret_20": "市场中位20日收益",
    "accept_rank": "承接质量横截面排名",
    "pbqr_rank": "旗形修复横截面排名",
    "burst_rank": "爆发修复横截面排名",
    "candidate_priority": "候选优先级",
    "shock_ret": "冲击日收益",
    "shock_range": "冲击日振幅",
    "shock_vol": "冲击日成交量比",
    "shock_low_dev": "冲击日最低价偏离",
    "shock_high": "冲击日最高价",
    "shock_low": "冲击日最低价",
    "floor_probe": "相对前5日低点探底幅度",
    "floor_reclaim": "相对前5日低点收复幅度",
    "breakout_distance": "相对前20日高点距离",
    "range_width20": "前20日区间宽度",
    "realized_vol10": "前10日实现波动",
    "seed_lookback": "近期爆发K回看标记",
    "seed_ret_1": "爆发K单日收益",
    "seed_ret_3": "爆发K后3日收益",
    "seed_ret_5": "爆发K后5日收益",
    "seed_close_pos": "爆发K收盘位置",
    "seed_vol_ratio": "爆发K成交量比",
    "is_2026": "日期位于2026年起",
    "REPEAT_FAILURE_CODES": "重复失败标的名单",
}

_EXECUTION_CONDITION_LABELS = {
    "growth_board": "股票池",
    "stock_quality_ok": "股票质量",
    "breadth_ok": "市场广度",
    "trend_ok": "趋势",
    "acceptance_day": "个股接受度",
    "moderate_leader": "温和领涨形态",
    "controlled_breakout": "受控突破形态",
    "reclaim_bar": "假跌破收复形态",
    "gap_rejection": "缺口拒绝形态",
    "deep_reversal": "深度缺口反转形态",
    "dual_restart": "双周期重启形态",
    "pull_trend": "回撤入口趋势",
    "pull_drop": "回撤入口跌幅",
    "pull_shape": "回撤入口K线",
    "pull_buy": "回撤修复入口",
    "chase_breakout": "追涨突破入口",
    "chase_trend": "追涨入口趋势",
    "chase_accel": "追涨动量加速",
    "chase_candle": "追涨K线质量",
    "chase_raw": "追涨原始信号",
    "chase_buy": "追涨入口",
    "high_flag": "高位旗形消化入口",
    "burst_reclaim": "当日爆发修复入口",
    "prior_shock": "前一日冲击条件",
    "reclaim_ok": "冲击修复确认",
    "candle_ok": "K线确认",
    "volume_ok": "成交量确认",
    "extension_ok": "涨幅不过度",
    "time_exit": "持仓到期",
    "take_profit": "止盈",
    "stop_loss": "止损",
    "fail_reclaim": "修复失败",
    "pull_exit": "回撤入口到期",
    "chase_exit": "追涨入口到期",
    "recent_buy": "重复信号冷却",
    "chase_recent": "追涨信号冷却",
    "is_chase_window": "追涨启用日期",
    "is_pull_disabled_window": "回撤入口禁用日期",
}


def _execution_number(value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value == 0:
            return "0"
        text = f"{value:.8f}".rstrip("0").rstrip(".")
        return text
    return str(value)


def _execution_percent(value: Any) -> str:
    try:
        number = float(value) * 100.0
    except (TypeError, ValueError):
        return _execution_number(value)
    return f"{number:.6f}".rstrip("0").rstrip(".") + "%"


def _execution_slice_value(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    # ast.Index is kept for compatibility with older Python parsers.
    index_type = getattr(ast, "Index", ())
    if index_type and isinstance(node, index_type):
        return _execution_slice_value(node.value)
    return None


class _StrategySourceUnit:
    def __init__(self, path: Path, source: str, tree: ast.Module):
        self.path = path
        self.source = source
        self.tree = tree
        self.functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
        self.function_assignments: dict[str, dict[str, list[tuple[int, ast.AST]]]] = {}
        self.function_subscript_assignments: dict[str, dict[str, list[tuple[int, ast.AST]]]] = {}
        self.module_assignments: dict[str, list[tuple[int, ast.AST]]] = {}
        self.imports: dict[str, str] = {}
        self.feature_labels: dict[str, str] = {}
        self._collect()

    def _collect(self) -> None:
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions.setdefault(node.name, node)

        for node in self.tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local_name = alias.asname or alias.name.split(".", 1)[0]
                    self.imports[local_name] = alias.name
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    local_name = alias.asname or alias.name
                    self.imports[local_name] = f"{base}.{alias.name}".strip(".")

        for node in self.tree.body:
            value: ast.AST | None = None
            targets: tuple[ast.AST, ...] = ()
            if isinstance(node, ast.Assign):
                value = node.value
                targets = tuple(node.targets)
            elif isinstance(node, ast.AnnAssign):
                value = node.value
                targets = (node.target,)
            if value is None:
                continue
            for target in targets:
                if isinstance(target, ast.Name):
                    self.module_assignments.setdefault(target.id, []).append(
                        (getattr(node, "lineno", 0), value)
                    )

        for function_name, function in self.functions.items():
            assignments: dict[str, list[tuple[int, ast.AST]]] = {}
            subscript_assignments: dict[str, list[tuple[int, ast.AST]]] = {}
            for node in ast.walk(function):
                value: ast.AST | None = None
                targets: tuple[ast.AST, ...] = ()
                if isinstance(node, ast.Assign):
                    value = node.value
                    targets = tuple(node.targets)
                elif isinstance(node, ast.AnnAssign):
                    value = node.value
                    targets = (node.target,)
                if value is None:
                    continue
                for target in targets:
                    if isinstance(target, ast.Name):
                        assignments.setdefault(target.id, []).append(
                            (getattr(node, "lineno", 0), value)
                        )
                    elif isinstance(target, ast.Subscript):
                        key = _execution_slice_value(target.slice)
                        if isinstance(key, str):
                            subscript_assignments.setdefault(key, []).append(
                                (getattr(node, "lineno", 0), value)
                            )
            for values in assignments.values():
                values.sort(key=lambda item: item[0])
            for values in subscript_assignments.values():
                values.sort(key=lambda item: item[0])
            self.function_assignments[function_name] = assignments
            self.function_subscript_assignments[function_name] = subscript_assignments

        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if not isinstance(target, ast.Subscript):
                    continue
                if not isinstance(target.value, ast.Name):
                    continue
                key = _execution_slice_value(target.slice)
                if not isinstance(key, str):
                    continue
                label = self._feature_label_from_expression(key, node.value)
                if label:
                    self.feature_labels[key] = label

    def _feature_label_from_expression(self, key: str, node: ast.AST) -> str:
        function_name = _execution_call_name(node.func) if isinstance(node, ast.Call) else _execution_call_name(node)
        if function_name in {"rsi", "ema"} and isinstance(node, ast.Call):
            args = node.args
            if len(args) >= 2:
                period = _execution_literal(args[1])
                if period is not None:
                    indicator = "RSI" if function_name == "rsi" else "EMA"
                    return f"{indicator}({_execution_number(period)})"
        if function_name == "pct_change" and isinstance(node, ast.Call):
            period = _execution_literal(node.args[0]) if node.args else 1
            if period is not None:
                return f"{_execution_number(period)}日收益"
        return _EXECUTION_FEATURE_LABELS.get(key, "")


def _execution_call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _execution_call_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _execution_literal(node: ast.AST | None) -> Any:
    if node is None:
        return None
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _execution_literal(node.operand)
        if isinstance(value, (int, float)):
            return -value if isinstance(node.op, ast.USub) else value
    return None


class _StrategyExecutionAnalyzer:
    def __init__(self, source_path: Path):
        self.units: dict[str, _StrategySourceUnit] = {}
        self.unresolved: list[str] = []
        self.expanded_helpers: list[str] = []
        self.dynamic_parameters = False
        self.main_unit = self._load_unit(source_path)

    def _load_unit(self, path: Path | None) -> _StrategySourceUnit | None:
        if path is None:
            return None
        try:
            key = str(path.resolve())
        except (OSError, RuntimeError):
            key = str(path)
        if key in self.units:
            return self.units[key]
        parsed = _load_strategy_source(path)
        if parsed is None:
            return None
        source, tree = parsed
        unit = _StrategySourceUnit(path, source, tree)
        self.units[key] = unit
        return unit

    def _find_module_path(self, module_name: str) -> Path | None:
        parts = [part for part in str(module_name or "").split(".") if part]
        if not parts or any(part == ".." for part in parts):
            return None
        candidate = _project_root.joinpath(*parts).with_suffix(".py")
        try:
            resolved = candidate.resolve()
            resolved.relative_to(_project_root.resolve())
        except (OSError, RuntimeError, ValueError):
            return None
        return resolved if resolved.is_file() else None

    def _resolve_function(
        self,
        unit: _StrategySourceUnit,
        node: ast.Call,
    ) -> tuple[_StrategySourceUnit, str] | None:
        call_name = _execution_call_name(node.func)
        if not call_name:
            return None
        if call_name in unit.functions:
            return unit, call_name

        first, *rest = call_name.split(".")
        imported = unit.imports.get(first)
        if imported is None:
            return None
        if rest:
            module_name = imported
            function_name = ".".join(rest)
        else:
            module_name, _, function_name = imported.rpartition(".")
            if not module_name:
                return None
        path = self._find_module_path(module_name)
        target_unit = self._load_unit(path)
        if target_unit is None or function_name not in target_unit.functions:
            return None
        return target_unit, function_name

    def _static_value(
        self,
        unit: _StrategySourceUnit,
        node: ast.AST | None,
        stack: tuple[str, ...] = (),
    ) -> tuple[bool, Any, bool]:
        if node is None:
            return False, None, False
        value = _execution_literal(node)
        if value is not None or isinstance(node, ast.Constant):
            return True, value, False
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            values = []
            dynamic = False
            for item in node.elts:
                ok, item_value, item_dynamic = self._static_value(unit, item, stack)
                if not ok:
                    return False, None, dynamic
                values.append(item_value)
                dynamic = dynamic or item_dynamic
            if isinstance(node, ast.Tuple):
                values = tuple(values)
            elif isinstance(node, ast.Set):
                values = set(values)
            return True, values, dynamic
        if isinstance(node, ast.Dict):
            result: dict[Any, Any] = {}
            dynamic = False
            for key_node, value_node in zip(node.keys, node.values):
                ok_key, key, key_dynamic = self._static_value(unit, key_node, stack)
                ok_value, item, item_dynamic = self._static_value(unit, value_node, stack)
                if not ok_key or not ok_value:
                    return False, None, dynamic
                result[key] = item
                dynamic = dynamic or key_dynamic or item_dynamic
            return True, result, dynamic
        if isinstance(node, ast.Name):
            if node.id in stack:
                return False, None, False
            values = unit.module_assignments.get(node.id, [])
            if values:
                return self._static_value(unit, values[-1][1], (*stack, node.id))
            return False, None, False
        if isinstance(node, ast.Subscript):
            ok_base, base, dynamic_base = self._static_value(unit, node.value, stack)
            ok_key, key, dynamic_key = self._static_value(unit, node.slice, stack)
            if ok_base and ok_key:
                try:
                    return True, base[key], dynamic_base or dynamic_key
                except (KeyError, IndexError, TypeError):
                    return False, None, dynamic_base or dynamic_key
            return False, None, dynamic_base or dynamic_key
        if isinstance(node, ast.Call):
            call_name = _execution_call_name(node.func)
            if call_name in {"_env_float", "_env_int", "_env_bool"} and len(node.args) >= 2:
                ok, default, _dynamic = self._static_value(unit, node.args[1], stack)
                if ok:
                    return True, default, True
            return False, None, False
        if isinstance(node, ast.BinOp):
            ok_left, left, dynamic_left = self._static_value(unit, node.left, stack)
            ok_right, right, dynamic_right = self._static_value(unit, node.right, stack)
            if not ok_left or not ok_right:
                return False, None, dynamic_left or dynamic_right
            try:
                if isinstance(node.op, ast.Add):
                    value = left + right
                elif isinstance(node.op, ast.Sub):
                    value = left - right
                elif isinstance(node.op, ast.Mult):
                    value = left * right
                elif isinstance(node.op, ast.Div):
                    value = left / right
                else:
                    return False, None, dynamic_left or dynamic_right
            except (TypeError, ZeroDivisionError):
                return False, None, dynamic_left or dynamic_right
            return True, value, dynamic_left or dynamic_right
        return False, None, False

    def _function_assignments(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        name: str,
        before_line: int | None,
    ) -> tuple[int, ast.AST] | None:
        values = unit.function_assignments.get(function_name, {}).get(name, [])
        eligible = [item for item in values if before_line is None or item[0] < before_line]
        if eligible:
            return eligible[-1]
        module_values = unit.module_assignments.get(name, [])
        if module_values:
            return module_values[-1]
        return None

    def _resolve_name(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        name: str,
        before_line: int | None,
        stack: tuple[str, ...],
    ) -> tuple[int, ast.AST] | None:
        return self._function_assignments(unit, function_name, name, before_line)

    def _display_feature(self, unit: _StrategySourceUnit, name: str) -> str:
        if name in unit.feature_labels:
            return unit.feature_labels[name]
        return _EXECUTION_FEATURE_LABELS.get(name, name)

    def _field_name(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Subscript):
            if not isinstance(node.value, ast.Name) or node.value.id not in {
                "df",
                "out",
                "panel",
                "dates",
                "index_df",
                "data",
            }:
                return None
            key = _execution_slice_value(node.slice)
            if isinstance(key, str):
                return key
        return None

    def _groupby_source_name(self, node: ast.AST) -> str:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "groupby":
            return _execution_call_name(node.func.value)
        return _execution_call_name(node)

    def _render_number(self, value: Any, feature_name: str | None = None) -> str:
        if feature_name in _EXECUTION_PERCENT_FEATURES:
            return _execution_percent(value)
        if feature_name in _EXECUTION_RATIO_FEATURES:
            return _execution_number(value) + "倍"
        if isinstance(value, float) and abs(value) >= 1000:
            return f"{value:,.2f}".rstrip("0").rstrip(".")
        return _execution_number(value)

    def _render_operand(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        node: ast.AST,
        before_line: int | None,
        stack: tuple[str, ...],
    ) -> str:
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            return self._render_expr(unit, function_name, node, before_line, stack)
        if isinstance(node, ast.Subscript):
            key = self._field_name(node)
            if key is not None:
                return self._display_feature(unit, key)

        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                return node.value
            return _execution_number(node.value)

        if isinstance(node, ast.Name):
            static_ok, static_value, dynamic = self._static_value(unit, node)
            self.dynamic_parameters = self.dynamic_parameters or dynamic
            if static_ok and not isinstance(static_value, (dict, list, tuple, set)):
                return _execution_number(static_value)
            resolved = self._resolve_name(unit, function_name, node.id, before_line, stack)
            if resolved is not None:
                line, expression = resolved
                field_label = self._display_feature(unit, node.id)
                if node.id in _EXECUTION_FEATURE_LABELS or node.id in unit.feature_labels:
                    return field_label
                if isinstance(expression, (ast.BoolOp, ast.Compare, ast.UnaryOp)):
                    return self._render_expr(
                        unit,
                        function_name,
                        expression,
                        line,
                        (*stack, node.id),
                    )
                return self._render_operand(
                    unit,
                    function_name,
                    expression,
                    line,
                    (*stack, node.id),
                )
            return self._display_feature(unit, node.id)

        if isinstance(node, ast.UnaryOp):
            operand = self._render_operand(unit, function_name, node.operand, before_line, stack)
            if isinstance(node.op, ast.USub):
                return "-" + operand
            if isinstance(node.op, ast.UAdd):
                return "+" + operand
            if isinstance(node.op, ast.Invert):
                return f"不满足（{operand}）"
            return operand

        if isinstance(node, ast.Attribute):
            return self._render_operand(unit, function_name, node.value, before_line, stack)

        if isinstance(node, ast.BinOp):
            left = self._render_operand(unit, function_name, node.left, before_line, stack)
            right = self._render_operand(unit, function_name, node.right, before_line, stack)
            if isinstance(node.op, ast.Mult):
                if isinstance(node.right, (ast.Constant, ast.UnaryOp)):
                    value = _execution_literal(node.right)
                    if value is not None:
                        right = _execution_percent(value) if 0 < abs(float(value)) <= 1.0 else _execution_number(value)
                return f"{left} × {right}"
            if isinstance(node.op, ast.Div):
                return f"（{left}）/（{right}）"
            if isinstance(node.op, ast.Add):
                return f"（{left} + {right}）"
            if isinstance(node.op, ast.Sub):
                return f"（{left} - {right}）"
            return f"{left} {type(node.op).__name__} {right}"

        if isinstance(node, ast.Call):
            call_name = _execution_call_name(node.func)
            if isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                receiver = node.func.value
                if attr in {"fillna", "astype", "to_numpy", "copy", "replace", "clip", "abs"}:
                    return self._render_operand(unit, function_name, receiver, before_line, stack)
                if attr in {"str", "upper", "lower"}:
                    return self._render_operand(unit, function_name, receiver, before_line, stack)
                if attr == "shift":
                    if node.args:
                        ok_shift, shift_value, dynamic_shift = self._static_value(unit, node.args[0])
                        self.dynamic_parameters = self.dynamic_parameters or dynamic_shift
                        if not ok_shift:
                            shift_value = _execution_literal(node.args[0])
                    else:
                        shift_value = 1
                    receiver_name = self._groupby_source_name(receiver)
                    receiver_text = self._render_operand(unit, function_name, receiver, before_line, stack)
                    if receiver_name in {"buy_cond", "buy_bool", "raw_buy", "pull_buy", "chase_buy"}:
                        days = _execution_number(shift_value)
                        return f"买入信号后 {days} 个交易日到期"
                    if shift_value == 1:
                        return f"前一交易日的{receiver_text}"
                    return f"前{_execution_number(shift_value)}个交易日的{receiver_text}"
                if attr == "rolling":
                    window = None
                    if node.args:
                        ok_window, window_value, dynamic_window = self._static_value(unit, node.args[0])
                        self.dynamic_parameters = self.dynamic_parameters or dynamic_window
                        window = window_value if ok_window else _execution_literal(node.args[0])
                    receiver_text = self._render_operand(unit, function_name, receiver, before_line, stack)
                    if window is not None:
                        return f"{receiver_text}的前{_execution_number(window)}日滚动均值"
                    return f"{receiver_text}的滚动均值"
                if attr == "groupby":
                    return self._render_operand(unit, function_name, receiver, before_line, stack)
                if attr == "map" and node.args:
                    return self._render_expr(unit, function_name, node.args[0], before_line, stack)
                if attr == "between" and len(node.args) >= 2:
                    field_name = self._field_name(receiver)
                    field_text = self._render_operand(unit, function_name, receiver, before_line, stack)
                    low = self._render_operand(unit, function_name, node.args[0], before_line, stack)
                    high = self._render_operand(unit, function_name, node.args[1], before_line, stack)
                    if field_name:
                        low_ok, low_value, low_dynamic = self._static_value(unit, node.args[0])
                        high_ok, high_value, high_dynamic = self._static_value(unit, node.args[1])
                        self.dynamic_parameters = self.dynamic_parameters or low_dynamic or high_dynamic
                        if low_ok and not isinstance(low_value, (dict, list, tuple, set)):
                            low = self._render_number(low_value, field_name)
                        if high_ok and not isinstance(high_value, (dict, list, tuple, set)):
                            high = self._render_number(high_value, field_name)
                    return f"{field_text} 在 {low} 至 {high} 之间（含边界）"
                if attr == "startswith" and node.args:
                    field_text = self._render_operand(unit, function_name, receiver, before_line, stack)
                    ok, values, _dynamic = self._static_value(unit, node.args[0])
                    if ok and isinstance(values, (tuple, list, set)):
                        return f"{field_text}前缀为 " + "、".join(str(value) for value in values)
                    if ok:
                        return f"{field_text}前缀为 {values}"
                    return f"{field_text}满足股票代码前缀过滤"
                if attr == "isin" and node.args:
                    field_text = self._render_operand(unit, function_name, receiver, before_line, stack)
                    argument = node.args[0]
                    if isinstance(argument, ast.Name):
                        values_text = self._display_feature(unit, argument.id)
                    else:
                        ok, values, _dynamic = self._static_value(unit, argument)
                        values_text = "、".join(str(value) for value in values) if ok and isinstance(values, (tuple, list, set)) else str(values) if ok else "指定名单"
                    return f"{field_text}属于{values_text}"
                if attr in {"pct_change", "mean", "sum", "min", "max", "std"}:
                    receiver_text = self._render_operand(unit, function_name, receiver, before_line, stack)
                    if attr == "pct_change":
                        period = _execution_literal(node.args[0]) if node.args else 1
                        return f"{_execution_number(period)}日收益"
                    return receiver_text

            if call_name in {"_market_series", "_market_series"} and len(node.args) >= 2:
                name = _execution_literal(node.args[1])
                if isinstance(name, str):
                    return self._display_feature(unit, name)
            if call_name.startswith("pd.Timestamp") and node.args:
                date = _execution_literal(node.args[0])
                return str(date) if date is not None else "指定日期"
            if call_name in {"pd.to_numeric", "pd.Series"} and node.args:
                return self._render_operand(unit, function_name, node.args[0], before_line, stack)

            function_ref = self._resolve_function(unit, node)
            if function_ref is not None:
                target_unit, target_function = function_ref
                target = target_unit.functions.get(target_function)
                if target is not None:
                    returns = [item for item in ast.walk(target) if isinstance(item, ast.Return) and item.value is not None]
                    if returns:
                        if target_unit is not unit:
                            helper_name = f"{target_unit.path.stem}.{target_function}"
                            if helper_name not in self.expanded_helpers:
                                self.expanded_helpers.append(helper_name)
                        return self._render_expr(
                            target_unit,
                            target_function,
                            returns[-1].value,
                            getattr(returns[-1], "lineno", None),
                            stack,
                        )
                return f"{call_name}()"

            if call_name and call_name not in {"pd.to_numeric", "np.minimum", "np.maximum"}:
                if call_name not in self.unresolved:
                    self.unresolved.append(call_name)
                return f"共享条件 {call_name}（当前源码未展开）"
            return call_name or "函数条件"

        static_ok, value, dynamic = self._static_value(unit, node)
        self.dynamic_parameters = self.dynamic_parameters or dynamic
        if static_ok:
            return self._render_number(value)
        return ast.unparse(node) if hasattr(ast, "unparse") else "源码表达式"

    def _render_compare(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        node: ast.Compare,
        before_line: int | None,
        stack: tuple[str, ...],
    ) -> str:
        left_node = node.left
        while isinstance(left_node, ast.Call) and isinstance(left_node.func, ast.Attribute) and left_node.func.attr == "fillna":
            left_node = left_node.func.value
        if isinstance(left_node, ast.Name) and left_node.id in {"recent_buy", "chase_recent"}:
            resolved = self._resolve_name(unit, function_name, left_node.id, before_line, stack)
            if resolved is not None:
                _line, expression = resolved
                rolling = self._find_rolling_window(unit, expression)
                if rolling is not None:
                    return f"同一标的最近 {_execution_number(rolling)} 个交易日内未重复触发"
        field_name = self._field_name(node.left)
        left = self._render_operand(unit, function_name, node.left, before_line, stack)
        parts: list[str] = []
        previous = node.left
        for operator, comparator in zip(node.ops, node.comparators):
            previous_field = self._field_name(previous) or field_name
            if previous_field is None and isinstance(previous, ast.Name):
                previous_field = previous.id
            left_text = left if previous is node.left else self._render_operand(unit, function_name, previous, before_line, stack)
            right = self._render_operand(unit, function_name, comparator, before_line, stack)
            if isinstance(comparator, (ast.Constant, ast.UnaryOp, ast.Name, ast.Subscript)):
                static_ok, static_value, dynamic = self._static_value(unit, comparator)
                self.dynamic_parameters = self.dynamic_parameters or dynamic
                if static_ok and not isinstance(static_value, (dict, list, tuple, set)):
                    right = self._render_number(static_value, previous_field)
            op_text = {
                ast.Gt: ">",
                ast.GtE: "≥",
                ast.Lt: "<",
                ast.LtE: "≤",
                ast.Eq: "=",
                ast.NotEq: "≠",
                ast.In: "属于",
                ast.NotIn: "不属于",
            }.get(type(operator), type(operator).__name__)
            parts.append(f"{left_text} {op_text} {right}")
            previous = comparator
        return " 且 ".join(parts)

    def _render_expr(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        node: ast.AST,
        before_line: int | None,
        stack: tuple[str, ...] = (),
    ) -> str:
        if isinstance(node, ast.BoolOp):
            values = [self._render_expr(unit, function_name, item, before_line, stack) for item in node.values]
            if isinstance(node.op, ast.And):
                return "；".join(values)
            return "（" + " 或 ".join(values) + "）"
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            values = [
                self._render_expr(unit, function_name, item, before_line, stack)
                for item in (node.left, node.right)
            ]
            if isinstance(node.op, ast.BitAnd):
                return "；".join(values)
            return "（" + " 或 ".join(values) + "）"
        if isinstance(node, ast.Compare):
            return self._render_compare(unit, function_name, node, before_line, stack)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return f"不满足（{self._render_expr(unit, function_name, node.operand, before_line, stack)}）"
        if isinstance(node, ast.Name):
            if node.id in {"True", "False"}:
                return "始终允许" if node.id == "True" else "始终禁止"
            if node.id in {"recent_buy", "chase_recent"}:
                resolved = self._resolve_name(unit, function_name, node.id, before_line, stack)
                if resolved is not None:
                    line, expression = resolved
                    rolling = self._find_rolling_window(unit, expression)
                    if rolling is not None:
                        return f"同一标的最近 {_execution_number(rolling)} 个交易日内未重复触发"
            resolved = self._resolve_name(unit, function_name, node.id, before_line, stack)
            if resolved is not None:
                line, expression = resolved
                rendered = self._render_expr(unit, function_name, expression, line, (*stack, node.id))
                label = _EXECUTION_CONDITION_LABELS.get(node.id)
                if label and rendered:
                    prefix = f"{label}："
                    if rendered == label or rendered.startswith(prefix):
                        return rendered
                    return f"{label}：{rendered}"
                return rendered
            return self._display_feature(unit, node.id)
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr in {
                "fillna",
                "astype",
                "copy",
            }:
                return self._render_expr(unit, function_name, node.func.value, before_line, stack)
            return self._render_operand(unit, function_name, node, before_line, stack)
        if isinstance(node, ast.Constant):
            return _execution_number(node.value)
        return self._render_operand(unit, function_name, node, before_line, stack)

    def _condition_tree(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        node: ast.AST,
        before_line: int | None,
        stack: tuple[str, ...] = (),
    ) -> dict[str, Any] | None:
        """Render a boolean expression without losing its logical grouping."""
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {
            "fillna",
            "astype",
            "copy",
        }:
            return self._condition_tree(unit, function_name, node.func.value, before_line, stack)

        if isinstance(node, ast.BoolOp):
            operator = "and" if isinstance(node.op, ast.And) else "or"
            children = [
                child
                for item in node.values
                if (child := self._condition_tree(unit, function_name, item, before_line, stack)) is not None
            ]
            return {"operator": operator, "children": children} if children else None

        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            operator = "and" if isinstance(node.op, ast.BitAnd) else "or"
            children = [
                child
                for item in (node.left, node.right)
                if (child := self._condition_tree(unit, function_name, item, before_line, stack)) is not None
            ]
            return {"operator": operator, "children": children} if children else None

        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.Invert)):
            child = self._condition_tree(unit, function_name, node.operand, before_line, stack)
            return {"operator": "not", "children": [child]} if child is not None else None

        if isinstance(node, ast.Name):
            if node.id in {"recent_buy", "chase_recent"}:
                return {"text": self._render_expr(unit, function_name, node, before_line, stack)}
            resolved = self._resolve_name(unit, function_name, node.id, before_line, stack)
            if resolved is not None:
                line, expression = resolved
                resolution_key = f"{node.id}:{line}"
                if resolution_key in stack:
                    return {"text": self._render_expr(unit, function_name, node, before_line, stack)}
                child = self._condition_tree(
                    unit,
                    function_name,
                    expression,
                    line,
                    (*stack, resolution_key),
                )
                label = _EXECUTION_CONDITION_LABELS.get(node.id)
                if child is not None:
                    if label:
                        child = {**child, "label": label}
                    return child
            return {"text": self._render_expr(unit, function_name, node, before_line, stack)}

        if isinstance(node, ast.Compare):
            return {"text": self._render_compare(unit, function_name, node, before_line, stack)}

        rendered = self._render_expr(unit, function_name, node, before_line, stack).strip()
        return {"text": rendered} if rendered else None

    def _find_rolling_window(self, unit: _StrategySourceUnit, node: ast.AST) -> Any:
        for child in ast.walk(node):
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) and child.func.attr == "rolling":
                if child.args:
                    ok, value, dynamic = self._static_value(unit, child.args[0])
                    self.dynamic_parameters = self.dynamic_parameters or dynamic
                    if ok:
                        return value
        return None

    def _condition_parts(
        self,
        unit: _StrategySourceUnit,
        function_name: str,
        node: ast.AST,
        before_line: int | None,
        stack: tuple[str, ...] = (),
    ) -> list[str]:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {
            "fillna",
            "astype",
            "copy",
        }:
            return self._condition_parts(unit, function_name, node.func.value, before_line, stack)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            parts: list[str] = []
            for item in node.values:
                if isinstance(item, ast.Name) and item.id in _EXECUTION_CONDITION_LABELS:
                    parts.append(self._render_expr(unit, function_name, item, before_line, stack))
                else:
                    parts.extend(self._condition_parts(unit, function_name, item, before_line, stack))
            return [part for part in parts if part]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd):
            parts: list[str] = []
            for item in (node.left, node.right):
                if isinstance(item, ast.Name) and item.id in _EXECUTION_CONDITION_LABELS:
                    parts.append(self._render_expr(unit, function_name, item, before_line, stack))
                else:
                    parts.extend(self._condition_parts(unit, function_name, item, before_line, stack))
            return [part for part in parts if part]
        rendered = self._render_expr(unit, function_name, node, before_line, stack).strip()
        return [rendered] if rendered else []

    def _find_signal_assignment(
        self,
        unit: _StrategySourceUnit,
        signal: str,
    ) -> tuple[str, int, ast.AST] | None:
        target_names = ("buy_cond", "buy_bool", "raw_buy") if signal == "buy" else ("sell_cond", "sell_bool", "raw_sell")
        function_priority = {
            "_build_raw_signal_conditions": 40,
            "_build_panel_frame": 38,
            "_compute_panel_signals": 30,
        }
        candidates: list[tuple[int, int, str, ast.AST]] = []
        for function_name, assignments in unit.function_assignments.items():
            priority = function_priority.get(function_name, 10 if "signal" in function_name else 0)
            for target_name in target_names:
                for line, expression in assignments.get(target_name, []):
                    candidates.append((priority + (3 if target_name == target_names[0] else 0), line, function_name, expression))
        if not candidates:
            return None
        _priority, line, function_name, expression = max(candidates, key=lambda item: (item[0], item[1]))
        return function_name, line, expression

    def _find_timing_expression(self, unit: _StrategySourceUnit) -> tuple[ast.AST, int] | None:
        function = unit.functions.get("build_time_ok")
        if function is None:
            return None
        assignments = unit.function_assignments.get("build_time_ok", {})
        for name in ("idx_signal", "time_ok"):
            values = assignments.get(name, [])
            if values:
                line, expression = values[-1]
                return expression, line
        subscript_values = unit.function_subscript_assignments.get("build_time_ok", {}).get("time_ok", [])
        if subscript_values:
            line, expression = subscript_values[0]
            return expression, line
        returns = [item for item in ast.walk(function) if isinstance(item, ast.Return) and item.value is not None]
        if returns:
            item = returns[-1]
            return item.value, item.lineno
        return None

    def _find_timing_rule(self, unit: _StrategySourceUnit) -> tuple[list[str], int | None]:
        found = self._find_timing_expression(unit)
        if found is None:
            return [], None
        expression, line = found
        return self._condition_parts(unit, "build_time_ok", expression, line), line

    def _find_sort_rules(self, spec: dict[str, Any], top_n: int | None) -> list[str]:
        raw = spec.get("sort_spec")
        if isinstance(raw, str):
            values: list[Any] = _split_csv_text(raw)
        elif isinstance(raw, (list, tuple)):
            values = list(raw)
        else:
            values = []
        fields: list[str] = []
        for value in values:
            if isinstance(value, (list, tuple)) and len(value) >= 2:
                name = str(value[0])
                descending = not bool(value[1])
            else:
                name = str(value)
                descending = name.startswith("-")
                name = name.lstrip("+-")
            direction = "降序" if descending else "升序"
            fields.append(f"{name} {direction}")
        if not fields:
            return []
        result = ["候选按" + "、".join(fields) + "排序"]
        if top_n is not None:
            result.append(f"每轮最多取排序前 {top_n} 名进入组合")
        return result

    def analyze(
        self,
        spec: dict[str, Any],
        cfg: dict[str, str],
        description: dict[str, Any],
        top_n: int | None,
    ) -> dict[str, Any]:
        unit = self.main_unit
        if unit is None:
            return {}

        rules: dict[str, Any] = {
            "source": "static_ast",
            "buy": [],
            "sell": [],
            "timing": [],
            "condition_tree": {},
            "ranking": self._find_sort_rules(spec, top_n),
            "universe": [],
            "dependencies": [],
            "source_lines": {},
        }
        for signal in ("buy", "sell"):
            found = self._find_signal_assignment(unit, signal)
            if found is None:
                continue
            function_name, line, expression = found
            parts = self._condition_parts(unit, function_name, expression, line)
            rules[signal] = list(dict.fromkeys(parts))
            rules["source_lines"][signal] = [line]
            tree = self._condition_tree(unit, function_name, expression, line)
            if tree is not None:
                rules["condition_tree"][signal] = tree

        timing: list[str] = []
        timing_line: int | None = None
        if bool(spec.get("use_index_timing")) or bool(spec.get("use_board_timing")):
            timing, timing_line = self._find_timing_rule(unit)
        if timing:
            rules["timing"] = list(dict.fromkeys(timing))
            if timing_line is not None:
                rules["source_lines"]["timing"] = [timing_line]
                timing_expression = self._find_timing_expression(unit)
                if timing_expression is not None:
                    expression, expression_line = timing_expression
                    tree = self._condition_tree(unit, "build_time_ok", expression, expression_line)
                    if tree is not None:
                        rules["condition_tree"]["timing"] = tree

        prefixes = _split_csv_text(cfg.get("backtest.universe_prefixes"))
        if prefixes:
            rules["universe"].append("股票代码前缀：" + "、".join(prefixes))
        if _parse_bool_text(cfg.get("backtest.exclude_bj")):
            rules["universe"].append("排除北交所标的")
        if _parse_bool_text(cfg.get("backtest.exclude_st")):
            rules["universe"].append("排除 ST 标的")
        if spec.get("require_board_member"):
            rules["universe"].append("仅保留指定板块成员")

        if isinstance(description.get("ranking"), str) and description["ranking"].strip():
            rules["ranking"].append("源码说明：" + description["ranking"].strip())
        data_text = description.get("data")
        if isinstance(data_text, str) and data_text.strip():
            rules["data"] = [data_text.strip()]

        if self.expanded_helpers:
            rules["dependencies"].extend(
                f"已静态展开共享函数：{item}" for item in self.expanded_helpers
            )
        if self.unresolved:
            rules["dependencies"].extend(
                f"依赖共享条件 {item}，当前文件未重复定义其阈值" for item in self.unresolved
            )
        if self.dynamic_parameters:
            rules["diagnostics"] = [
                "部分 PARAMS 使用环境变量覆盖；当前展示按源码默认值解析，实际运行环境变量优先。"
            ]

        for key in list(rules):
            if isinstance(rules[key], list):
                rules[key] = list(dict.fromkeys(item for item in rules[key] if str(item).strip()))
            if rules.get(key) == []:
                rules.pop(key, None)
        if rules.get("condition_tree") == {}:
            rules.pop("condition_tree", None)
        if not rules.get("buy") and not rules.get("sell") and not rules.get("timing"):
            return {}
        return rules


def _extract_strategy_execution_rules(
    source_path: Path | None,
    spec: dict[str, Any],
    cfg: dict[str, str],
    description: dict[str, Any],
    top_n: int | None = None,
) -> dict[str, Any]:
    if source_path is None:
        return {}
    try:
        manifest_rules, manifest_issue = _load_execution_rules_manifest(source_path)
        if manifest_rules is not None:
            return manifest_rules
        analyzer = _StrategyExecutionAnalyzer(source_path)
        rules = analyzer.analyze(spec, cfg, description, top_n)
        if manifest_issue:
            if not rules:
                rules = {"source": "static_ast"}
            rules.setdefault("diagnostics", []).append(
                f"{manifest_issue} 已回退到源码静态解析。"
            )
        return rules
    except Exception:
        # A malformed or permission-restricted strategy must not make the
        # catalog unavailable; existing metadata fallbacks remain usable.
        return {}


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
) -> dict[str, Any]:
    override = {}
    for key in (display_key, _module_basename(module)):
        if not key:
            continue
        override = _STRATEGY_DISPLAY_OVERRIDES.get(str(key), {})
        if override:
            break
    comment_profile = _extract_condition_comment_profile(source_path)
    source_description = _extract_strategy_description(source_path)
    source_top_n = _parse_int_text(spec.get("top_n"))
    if source_top_n is None:
        pj = _parse_int_text(spec.get("portfolio_num_j"))
        pi = _parse_int_text(spec.get("portfolio_num_i"))
        if pj is not None and pi is not None:
            source_top_n = pj * pi
    execution_rules = _extract_strategy_execution_rules(
        source_path,
        spec,
        cfg,
        source_description,
        source_top_n,
    )
    note_title = _extract_note_display_title(notes.get("title", ""))
    title = override.get("title") or (note_title if _contains_cjk(note_title) else "") or fallback_title

    buy_base = (
        override.get("buy_logic")
        or comment_profile.get("buy_logic")
        or _fallback_buy_logic(spec, cfg)
    )
    sell_base = (
        override.get("sell_logic")
        or comment_profile.get("sell_logic")
        or _fallback_sell_logic()
    )
    buy_detail = execution_rules.get("buy", [])
    sell_detail = execution_rules.get("sell", [])
    buy_logic = buy_base
    sell_logic = sell_base
    if buy_detail:
        detail_text = "；".join(str(item) for item in buy_detail)
        if override.get("buy_logic") or comment_profile.get("buy_logic"):
            buy_logic = f"{buy_base}；源码阈值：{detail_text}"
        else:
            buy_logic = f"源码条件：{detail_text}"
    if sell_detail:
        detail_text = "；".join(str(item) for item in sell_detail)
        if override.get("sell_logic") or comment_profile.get("sell_logic"):
            sell_logic = f"{sell_base}；源码阈值：{detail_text}"
        else:
            sell_logic = f"源码条件：{detail_text}"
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
        "execution_rules": execution_rules,
    }


def _build_strategy_tags(
    family_label: str,
    spec: dict[str, Any],
    cfg: dict[str, str],
) -> list[str]:
    _ = (family_label, spec, cfg)
    return []
