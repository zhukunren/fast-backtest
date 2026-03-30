from __future__ import annotations

import ast
import configparser
import json
import re
import shutil
from pathlib import Path
from typing import Any

from strategies.layout import get_module_file


def parse_strategy_config(cfg_path: Path) -> dict[str, str]:
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    parser.read(str(cfg_path), encoding="utf-8")
    flat: dict[str, str] = {}
    for sec in parser.sections():
        for key, val in parser.items(sec):
            flat[f"{sec}.{key}"] = val
    return flat


def parse_strategy_notes(cfg_path: Path) -> dict[str, str]:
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


def split_csv_text(value: str | None) -> list[str]:
    if value is None:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def parse_bool_text(value: Any) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def parse_int_text(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def module_basename(module: str) -> str:
    return module.rsplit(".", 1)[-1] if "." in module else module


def pretty_name(value: str) -> str:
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


def family_info(
    module: str,
    *,
    family_specs: tuple[tuple[str, str, str], ...],
) -> tuple[str, str]:
    for prefix, family, label in family_specs:
        if module.startswith(prefix):
            return family, label
    return "unknown", "未知"


def resolve_module_file(module: str, *, project_root: Path) -> Path | None:
    return get_module_file(module, repo_root=project_root)


def eval_dict_node(node: ast.AST) -> dict[str, Any]:
    try:
        value = ast.literal_eval(node)
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def extract_strategy_meta(source_path: Path | None) -> dict[str, Any]:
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
                    return eval_dict_node(node.value)
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if not isinstance(item, ast.Assign):
                    continue
                for target in item.targets:
                    if isinstance(target, ast.Name) and target.id == "STRATEGY_META":
                        return eval_dict_node(item.value)
    return {}


def relative_source_path(source_path: Path | None, *, project_root: Path) -> str | None:
    if source_path is None:
        return None
    try:
        return str(source_path.relative_to(project_root)).replace("\\", "/")
    except ValueError:
        return str(source_path)


def snapshot_source_path(directory: Path) -> Path:
    return directory / "strategy.py"


def sync_strategy_source_snapshot(directory: Path, source_path: Path | None) -> str | None:
    if source_path is None or not source_path.is_file():
        return None
    target = snapshot_source_path(directory)
    try:
        if target.resolve() == source_path.resolve():
            return target.name
    except OSError:
        pass
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            same_file = target.is_file() and (
                target.read_text(encoding="utf-8") == source_path.read_text(encoding="utf-8")
            )
        except Exception:
            same_file = False
        if not same_file:
            shutil.copyfile(source_path, target)
        return target.name
    except Exception:
        return None


def pick_strategy_meta(
    cached_meta: dict[str, Any] | None,
    source_meta: dict[str, Any],
) -> dict[str, Any]:
    meta = dict(source_meta)
    if cached_meta is not None:
        cached_spec = cached_meta.get("strategy_meta")
        if isinstance(cached_spec, dict):
            meta.update(cached_spec)
    return meta


def build_strategy_summary(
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

    universe = split_csv_text(cfg.get("backtest.universe_prefixes"))
    if universe:
        parts.append("股票池 " + "/".join(universe))

    return "，".join(parts)


def build_strategy_tags(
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

    universe = split_csv_text(cfg.get("backtest.universe_prefixes"))
    if universe:
        tags.append("/".join(universe))

    return tags[:6]


def cache_dir(library_root: Path, name: str) -> Path:
    return library_root / name / "cache"


def read_cached_meta(library_root: Path, name: str) -> dict[str, Any] | None:
    p = cache_dir(library_root, name) / "meta.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def read_json_cache(library_root: Path, name: str, filename: str) -> dict[str, Any] | None:
    p = cache_dir(library_root, name) / filename
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def build_library_entry(
    directory: Path,
    *,
    project_root: Path,
    library_root: Path,
    family_specs: tuple[tuple[str, str, str], ...],
    status_labels: dict[str, str],
) -> dict[str, Any]:
    cfg_path = directory / "config.ini"
    cfg = parse_strategy_config(cfg_path)
    notes = parse_strategy_notes(cfg_path)
    module = cfg.get("strategy.module", "").strip()
    family, family_label = family_info(module, family_specs=family_specs)

    source_path = resolve_module_file(module, project_root=project_root)
    source_snapshot = sync_strategy_source_snapshot(directory, source_path)
    source_meta = extract_strategy_meta(source_path)
    cached_meta = read_cached_meta(library_root, directory.name)
    strategy_meta = pick_strategy_meta(cached_meta, source_meta)

    raw_title = notes.get("title", "").strip()
    title = raw_title
    if not title or title.casefold() == directory.name.casefold():
        title = pretty_name(directory.name)
    summary = notes.get("summary", "").strip() or build_strategy_summary(
        family_label,
        strategy_meta,
        cfg,
    )

    start = cfg.get("backtest.start_time", "").strip()
    end = cfg.get("backtest.end_time", "").strip()
    offset_days = parse_int_text(cfg.get("backtest.offset_days"))
    universe = split_csv_text(cfg.get("backtest.universe_prefixes"))

    result = cached_meta.get("result", {}) if cached_meta is not None else {}
    status = "idle"
    if cached_meta is not None:
        status = str(cached_meta.get("extra", {}).get("status") or "cached")

    sparkline = None
    if cached_meta is not None and "sparkline" in cached_meta:
        sparkline = cached_meta["sparkline"]
    elif cached_meta is not None:
        nv_data = read_json_cache(library_root, directory.name, "net_value.json")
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
        "module_short": module_basename(module),
        "family": family,
        "family_label": family_label,
        "source_file": relative_source_path(source_path, project_root=project_root),
        "local_source_file": source_snapshot,
        "status": status,
        "status_label": status_labels.get(status, status),
        "has_cache": cached_meta is not None,
        "run_id": cached_meta.get("run_id") if cached_meta else None,
        "timestamp": cached_meta.get("timestamp") if cached_meta else None,
        "duration_sec": cached_meta.get("duration_sec") if cached_meta else None,
        "start_time": start,
        "end_time": end,
        "offset_days": offset_days,
        "universe_prefixes": universe,
        "exclude_bj": parse_bool_text(cfg.get("backtest.exclude_bj")),
        "exclude_st": parse_bool_text(cfg.get("backtest.exclude_st")),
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
        "tags": build_strategy_tags(family_label, strategy_meta, cfg),
    }


def sort_library_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def sort_metric(value: Any) -> float:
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
    entries.sort(
        key=lambda item: (
            status_order.get(str(item.get("status")), 9),
            -sort_metric(item.get("cum_return")),
            str(item.get("family", "")).casefold(),
            str(item.get("name", "")).casefold(),
        )
    )

    rank = 0
    for item in entries:
        if item.get("status") == "completed" and item.get("cum_return") is not None:
            rank += 1
            item["rank"] = rank
        else:
            item["rank"] = None
    return entries


def scan_library_entries(
    *,
    project_root: Path,
    library_root: Path,
    family_specs: tuple[tuple[str, str, str], ...],
    status_labels: dict[str, str],
) -> list[dict[str, Any]]:
    if not library_root.is_dir():
        return []

    entries: list[dict[str, Any]] = []
    for directory in sorted(library_root.iterdir(), key=lambda p: p.name.casefold()):
        if not directory.is_dir() or directory.name.startswith(("_", ".")):
            continue
        cfg_path = directory / "config.ini"
        if not cfg_path.is_file():
            continue
        entries.append(
            build_library_entry(
                directory,
                project_root=project_root,
                library_root=library_root,
                family_specs=family_specs,
                status_labels=status_labels,
            )
        )
    return sort_library_entries(entries)


def build_catalog_filters(
    entries: list[dict[str, Any]],
    *,
    family_specs: tuple[tuple[str, str, str], ...],
    status_labels: dict[str, str],
) -> dict[str, list[dict[str, Any]]]:
    families = [{"value": "all", "label": "全部来源", "count": len(entries)}]
    for _, family, label in family_specs:
        count = sum(1 for item in entries if item.get("family") == family)
        if count > 0:
            families.append({"value": family, "label": label, "count": count})

    status_order = ("completed", "no_signal", "config_failed", "failed", "idle")
    statuses = [{"value": "all", "label": "全部状态", "count": len(entries)}]
    for status in status_order:
        count = sum(1 for item in entries if item.get("status") == status)
        if count > 0:
            statuses.append(
                {
                    "value": status,
                    "label": status_labels.get(status, status),
                    "count": count,
                }
            )

    return {"families": families, "statuses": statuses}


def build_catalog_overview(entries: list[dict[str, Any]]) -> dict[str, Any]:
    completed = [
        item
        for item in entries
        if item.get("status") == "completed" and item.get("cum_return") is not None
    ]
    cached = [item for item in entries if item.get("has_cache")]
    positive = [item for item in completed if (item.get("cum_return") or 0) > 0]
    high_risk = [item for item in completed if abs(item.get("max_drawdown") or 0) >= 0.25]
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
        }
        if best
        else None,
    }


def list_library(
    *,
    project_root: Path,
    library_root: Path,
    family_specs: tuple[tuple[str, str, str], ...],
    status_labels: dict[str, str],
) -> list[dict[str, Any]]:
    return scan_library_entries(
        project_root=project_root,
        library_root=library_root,
        family_specs=family_specs,
        status_labels=status_labels,
    )


def get_library_catalog(
    *,
    project_root: Path,
    library_root: Path,
    family_specs: tuple[tuple[str, str, str], ...],
    status_labels: dict[str, str],
) -> dict[str, Any]:
    entries = list_library(
        project_root=project_root,
        library_root=library_root,
        family_specs=family_specs,
        status_labels=status_labels,
    )
    return {
        "overview": build_catalog_overview(entries),
        "filters": build_catalog_filters(
            entries,
            family_specs=family_specs,
            status_labels=status_labels,
        ),
        "items": entries,
    }


def get_library_detail(
    name: str,
    *,
    project_root: Path,
    library_root: Path,
    family_specs: tuple[tuple[str, str, str], ...],
    status_labels: dict[str, str],
) -> dict[str, Any] | None:
    meta = read_cached_meta(library_root, name)
    if meta is None:
        return None
    detail = dict(meta)
    directory = library_root / name
    cfg_path = directory / "config.ini"
    if directory.is_dir() and cfg_path.is_file():
        detail["catalog_entry"] = build_library_entry(
            directory,
            project_root=project_root,
            library_root=library_root,
            family_specs=family_specs,
            status_labels=status_labels,
        )
    return detail
