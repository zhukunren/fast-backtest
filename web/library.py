"""
策略库管理器。

策略库位于 web/strategy_library/，每个子目录为一个策略：
  strategy_name/
    config.ini    — 策略模块 + 回测参数覆盖
    cache/        — 回测缓存（meta.json, net_value.json, trades.json, daily_holdings.json）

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
import configparser
import json
import re
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

from app.backtest_session_service import BacktestSessionService
from backtest.artifacts import PortfolioArtifacts
from config import apply_config_overrides, get_config
from web.exporter import (
    build_daily_holdings_payload,
    build_net_value_payload,
    build_trades_payload,
    resolve_artifacts,
)
from web.run_config import build_library_run_overrides

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

LIBRARY_ROOT = Path(__file__).resolve().parent / "strategy_library"

_FAMILY_SPECS: tuple[tuple[str, str, str], ...] = (
    ("strategies.builtin", "builtin", "内置"),
    ("strategies.generated", "generated", "生成"),
    ("strategies.custom", "custom", "自定义"),
    ("strategies.qualified", "qualified", "候选"),
)

_STATUS_LABELS: dict[str, str] = {
    "completed": "已完成",
    "no_signal": "无信号",
    "config_failed": "配置失败",
    "failed": "失败",
    "running": "运行中",
    "cached": "已缓存",
    "idle": "待回测",
}

# ---------------------------------------------------------------------------
# 进度跟踪
# ---------------------------------------------------------------------------

_lock = threading.Lock()


def _empty_progress() -> dict[str, Any]:
    return {
        "running": False,
        "total": 0,
        "completed": 0,
        "current": "",
        "results": [],
        "elapsed_sec": 0.0,
        "start_time": 0.0,
    }


_progress: dict[str, Any] = _empty_progress()


def get_progress() -> dict[str, Any]:
    with _lock:
        p = dict(_progress)
        if p["running"]:
            p["elapsed_sec"] = round(time.time() - p["start_time"], 1)
        return p


def is_running() -> bool:
    with _lock:
        return _progress["running"]


# ---------------------------------------------------------------------------
# 策略库扫描
# ---------------------------------------------------------------------------

def _parse_strategy_config(cfg_path: Path) -> dict[str, str]:
    """解析策略目录下的 config.ini，返回扁平 key=value 字典。"""
    parser = configparser.ConfigParser(
        interpolation=None, inline_comment_prefixes=("#", ";")
    )
    parser.read(str(cfg_path), encoding="utf-8")
    flat: dict[str, str] = {}
    for sec in parser.sections():
        for key, val in parser.items(sec):
            flat[f"{sec}.{key}"] = val
    return flat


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


def _module_basename(module: str) -> str:
    return module.rsplit(".", 1)[-1] if "." in module else module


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


def _family_info(module: str) -> tuple[str, str]:
    for prefix, family, label in _FAMILY_SPECS:
        if module.startswith(prefix):
            return family, label
    return "unknown", "未知"


def _resolve_module_file(module: str) -> Path | None:
    module = str(module or "").strip()
    if not module:
        return None
    parts = module.split(".")
    path = _project_root.joinpath(*parts).with_suffix(".py")
    return path if path.is_file() else None


def _eval_dict_node(node: ast.AST) -> dict[str, Any]:
    try:
        value = ast.literal_eval(node)
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def _extract_strategy_meta(source_path: Path | None) -> dict[str, Any]:
    """静态解析策略文件中的 STRATEGY_META，避免导入执行。"""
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
                if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                    return _eval_dict_node(node.value)
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if not isinstance(item, ast.Assign):
                    continue
                for target in item.targets:
                    if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                        return _eval_dict_node(item.value)
    return {}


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


def _build_strategy_summary(
    family_label: str,
    spec: dict[str, Any],
    cfg: dict[str, str],
) -> str:
    parts = [f"{family_label}策略"]
    timing_parts: list[str] = []
    if spec.get("use_index_timing"):
        timing_parts.append("指数择时")
    if spec.get("use_board_timing"):
        timing_parts.append("板块择时")
    if timing_parts:
        parts.append(" + ".join(timing_parts))

    top_n = spec.get("top_n")
    if top_n not in (None, ""):
        parts.append(f"Top {top_n}")

    pj = spec.get("portfolio_num_j")
    pi = spec.get("portfolio_num_i")
    if pj not in (None, "") and pi not in (None, ""):
        parts.append(f"{pj}x{pi} 组合")

    universe = _split_csv_text(cfg.get("backtest.universe_prefixes"))
    if universe:
        parts.append("股票池 " + "/".join(universe))

    return "，".join(parts)


def _build_strategy_tags(
    family_label: str,
    spec: dict[str, Any],
    cfg: dict[str, str],
) -> list[str]:
    tags = [family_label]
    top_n = spec.get("top_n")
    if top_n not in (None, ""):
        tags.append(f"Top {top_n}")

    pj = spec.get("portfolio_num_j")
    pi = spec.get("portfolio_num_i")
    if pj not in (None, "") and pi not in (None, ""):
        tags.append(f"{pj}x{pi}")

    if spec.get("use_index_timing"):
        tags.append("指数择时")
    if spec.get("use_board_timing"):
        tags.append("板块择时")
    if spec.get("require_board_member"):
        tags.append("板块成分约束")

    universe = _split_csv_text(cfg.get("backtest.universe_prefixes"))
    if universe:
        tags.append("/".join(universe))

    return tags[:6]


def _cache_dir(name: str) -> Path:
    return LIBRARY_ROOT / name / "cache"


def _read_cached_meta(name: str) -> dict[str, Any] | None:
    p = _cache_dir(name) / "meta.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _build_library_entry(directory: Path) -> dict[str, Any]:
    cfg_path = directory / "config.ini"
    cfg = _parse_strategy_config(cfg_path)
    notes = _parse_strategy_notes(cfg_path)
    module = cfg.get("strategy.module", "").strip()
    family, family_label = _family_info(module)

    source_path = _resolve_module_file(module)
    source_snapshot = _sync_strategy_source_snapshot(directory, source_path)
    source_meta = _extract_strategy_meta(source_path)
    cached_meta = _read_cached_meta(directory.name)
    strategy_meta = _pick_strategy_meta(cached_meta, source_meta)

    raw_title = notes.get("title", "").strip()
    title = raw_title
    if not title or title.casefold() == directory.name.casefold():
        title = _pretty_name(directory.name)
    summary = notes.get("summary", "").strip() or _build_strategy_summary(
        family_label,
        strategy_meta,
        cfg,
    )

    start = cfg.get("backtest.start_time", "").strip()
    end = cfg.get("backtest.end_time", "").strip()
    offset_days = _parse_int_text(cfg.get("backtest.offset_days"))
    universe = _split_csv_text(cfg.get("backtest.universe_prefixes"))

    result = cached_meta.get("result", {}) if cached_meta is not None else {}
    status = "idle"
    if cached_meta is not None:
        status = str(cached_meta.get("extra", {}).get("status") or "cached")

    sparkline = None
    if cached_meta is not None and "sparkline" in cached_meta:
        sparkline = cached_meta["sparkline"]
    elif cached_meta is not None:
        nv_data = get_library_net_value(directory.name)
        if nv_data and "net_value" in nv_data:
            arr = nv_data["net_value"]
            step = max(1, len(arr) // 60)
            sparkline = arr[::step]

    top_n = strategy_meta.get("top_n")
    pj = strategy_meta.get("portfolio_num_j")
    pi = strategy_meta.get("portfolio_num_i")
    portfolio_label = f"{pj}x{pi}" if pj not in (None, "") and pi not in (None, "") else None

    return {
        "name": directory.name,
        "title": title,
        "summary": summary,
        "module": module,
        "module_short": _module_basename(module),
        "family": family,
        "family_label": family_label,
        "source_file": _relative_source_path(source_path),
        "local_source_file": source_snapshot,
        "status": status,
        "status_label": _STATUS_LABELS.get(status, status),
        "has_cache": cached_meta is not None,
        "run_id": cached_meta.get("run_id") if cached_meta else None,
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
    for _, family, label in _FAMILY_SPECS:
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
    meta = _read_cached_meta(name)
    if meta is None:
        return None
    detail = dict(meta)
    directory = LIBRARY_ROOT / name
    cfg_path = directory / "config.ini"
    if directory.is_dir() and cfg_path.is_file():
        detail["catalog_entry"] = _build_library_entry(directory)
    return detail


def get_library_net_value(name: str) -> dict[str, Any] | None:
    p = _cache_dir(name) / "net_value.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_library_trades(name: str) -> dict[str, Any] | None:
    p = _cache_dir(name) / "trades.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_library_daily_holdings(name: str) -> dict[str, Any] | None:
    p = _cache_dir(name) / "daily_holdings.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 回测执行 + 缓存
# ---------------------------------------------------------------------------

def _export_cache(artifacts: PortfolioArtifacts | None, meta: dict, cache_dir: Path) -> None:
    """将回测结果导出到策略缓存目录。"""
    import pandas as pd

    cache_dir.mkdir(parents=True, exist_ok=True)
    resolved_artifacts = resolve_artifacts(artifacts=artifacts)

    # meta.json（含 sparkline）
    nv_df = resolved_artifacts.merged_df
    sparkline = None
    if isinstance(nv_df, pd.DataFrame) and not nv_df.empty and "sum_net_value" in nv_df.columns:
        nv_series = pd.to_numeric(nv_df["sum_net_value"], errors="coerce").fillna(1.0)
        arr = [round(float(v), 6) for v in nv_series]
        step = max(1, len(arr) // 60)
        sparkline = arr[::step]
    meta["sparkline"] = sparkline
    (cache_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8"
    )

    # net_value.json
    nv_data = build_net_value_payload(resolved_artifacts)
    if isinstance(nv_data, dict):
        (cache_dir / "net_value.json").write_text(
            json.dumps(nv_data, ensure_ascii=False), encoding="utf-8"
        )

    # trades.json
    trades_data = build_trades_payload(resolved_artifacts)
    if isinstance(trades_data, dict):
        (cache_dir / "trades.json").write_text(
            json.dumps(trades_data, ensure_ascii=False),
            encoding="utf-8",
        )

    # daily_holdings.json — 核心：按日期索引的持仓数据（用于鼠标悬停）
    _export_daily_holdings(resolved_artifacts, cache_dir)


def _export_daily_holdings(artifacts: PortfolioArtifacts | None, cache_dir: Path) -> None:
    """
    将 return_date_with_returns_dict 转换为按日期索引的持仓快照（向量化）。

    输出格式:
    {
      "2024-01-02": [
        {"slot":"1-1","code":"688349.SH","dir":"buy","close":25.71,"nv":1.0},
        ...
      ],
      ...
    }
    只包含有持仓（stock_code 非空）的槽位。
    """
    resolved_artifacts = resolve_artifacts(artifacts=artifacts)
    by_date = build_daily_holdings_payload(resolved_artifacts)
    if isinstance(by_date, dict) and by_date:
        (cache_dir / "daily_holdings.json").write_text(
            json.dumps(by_date, ensure_ascii=False), encoding="utf-8"
        )


def _run_single(name: str) -> dict[str, Any]:
    """运行单个策略库中的策略并缓存结果。"""
    t0 = time.time()
    cfg_path = LIBRARY_ROOT / name / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    module = strat_cfg.get("strategy.module", "")

    result: dict[str, Any] = {
        "name": name,
        "module": module,
        "status": "failed",
        "duration_sec": 0.0,
        "error": None,
    }
    if not module:
        result["error"] = "config.ini missing strategy.module"
        return result

    # 每策略独立输出目录
    strat_out = _project_root / "output" / "library" / name
    strat_out.mkdir(parents=True, exist_ok=True)

    try:
        base_cfg = get_config(reload=True)
        cfg = apply_config_overrides(
            base_cfg,
            build_library_run_overrides(strat_cfg, output_root=strat_out),
        )
        session = BacktestSessionService()
        outcome = session.run(cfg, raw_print=lambda *args, **kwargs: None, print_summary=False)
        run_result = outcome.result
        meta = dict(outcome.ctx.meta or {})
        if run_result is None:
            reason = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            result["status"] = "config_failed" if reason.startswith("config_validation") else "failed"
            result["error"] = reason
            return result
        merged_df = run_result.data

        if merged_df is not None and not merged_df.empty and "sum_net_value" in merged_df.columns:
            final_nv = float(run_result.final_net_value or merged_df["sum_net_value"].iloc[-1])
            cum_ret = final_nv - 1.0
            max_dd = float(run_result.max_drawdown or 0.0)
            result.update({"status": "completed"})
        else:
            status = str((meta.get("extra") or {}).get("status") or "").strip().lower()
            if status == "failed":
                result["status"] = "failed"
                result["error"] = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            else:
                result["status"] = "no_signal"

        # 导出缓存
        _export_cache(run_result.artifacts, meta, _cache_dir(name))
    except Exception as e:
        result["error"] = str(e)
        result["status"] = "failed"
    finally:
        result["duration_sec"] = round(time.time() - t0, 2)

    return result


# ---------------------------------------------------------------------------
# 批量回测
# ---------------------------------------------------------------------------

def start_library_backtest(names: list[str] | None = None) -> bool:
    """在后台线程中顺序回测策略库中的策略。"""
    global _progress
    if names is None:
        entries = list_library()
        names = [e["name"] for e in entries]

    if not names:
        return False

    with _lock:
        if _progress["running"]:
            return False
        _progress = {
            "running": True,
            "total": len(names),
            "completed": 0,
            "current": "",
            "results": [],
            "elapsed_sec": 0.0,
            "start_time": time.time(),
        }

    def _worker():
        global _progress
        try:
            for name in names:
                with _lock:
                    _progress["current"] = name

                try:
                    res = _run_single(name)
                except Exception as e:
                    res = {
                        "name": name,
                        "status": "failed",
                        "error": str(e),
                        "duration_sec": 0.0,
                    }

                with _lock:
                    _progress["results"].append(res)
                    _progress["completed"] += 1
        finally:
            with _lock:
                _progress["running"] = False
                _progress["current"] = ""
                _progress["elapsed_sec"] = round(time.time() - _progress["start_time"], 1)

    thread = threading.Thread(target=_worker, daemon=True)
    try:
        thread.start()
    except Exception:
        with _lock:
            _progress = _empty_progress()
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

    dates = nv_data["dates"]
    nv_arr = nv_data["net_value"]
    dd_arr = nv_data.get("drawdown", [])

    result: dict[str, Any] = {}

    # --- 年化收益 & 夏普 ---
    n_days = len(nv_arr)
    if n_days > 1:
        final_nv = nv_arr[-1]
        cum_ret = final_nv - 1.0
        ann_factor = 250.0 / n_days
        ann_return = (final_nv ** ann_factor) - 1.0
        result["ann_return"] = round(ann_return, 6)

        # 日收益率序列
        daily_rets = []
        for i in range(1, len(nv_arr)):
            if nv_arr[i - 1] > 0:
                daily_rets.append(nv_arr[i] / nv_arr[i - 1] - 1.0)
        if daily_rets:
            import math
            mean_r = sum(daily_rets) / len(daily_rets)
            var_r = sum((r - mean_r) ** 2 for r in daily_rets) / len(daily_rets)
            std_r = math.sqrt(var_r) if var_r > 0 else 0.001
            sharpe = (mean_r / std_r) * math.sqrt(250) if std_r > 0 else 0.0
            result["sharpe"] = round(sharpe, 4)

        # Calmar = 年化收益 / 最大回撤
        max_dd = min(dd_arr) if dd_arr else 0.0
        if max_dd < 0:
            result["calmar"] = round(ann_return / abs(max_dd), 4)
        else:
            result["calmar"] = None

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
        prev_month = dates[0][:7]
        for i in range(1, len(dates)):
            cur_month = dates[i][:7]
            if cur_month != prev_month:
                year = prev_month[:4]
                month = prev_month[5:7]
                ret = (nv_arr[i - 1] / prev_nv - 1.0) if prev_nv > 0 else 0.0
                monthly.setdefault(year, {})[month] = round(ret, 6)
                prev_nv = nv_arr[i - 1]
                prev_month = cur_month
        # 最后一段
        year = prev_month[:4]
        month = prev_month[5:7]
        ret = (nv_arr[-1] / prev_nv - 1.0) if prev_nv > 0 else 0.0
        monthly.setdefault(year, {})[month] = round(ret, 6)
        result["monthly_returns"] = monthly

    # --- 交易盈亏分布 ---
    if trades_data and "records" in trades_data:
        pnl_values = []
        for rec in trades_data["records"]:
            for key in ("盈亏", "pnl", "return_pct", "profit_loss"):
                if key in rec and rec[key] is not None:
                    try:
                        pnl_values.append(float(rec[key]))
                    except (TypeError, ValueError):
                        pass
                    break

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
