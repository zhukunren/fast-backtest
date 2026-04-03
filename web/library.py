"""
策略库管理门面。

对外保留稳定入口:
- list_library
- get_library_catalog / detail / net_value / trades / daily_holdings
- start_library_backtest / get_progress / clear_library_cache
- compute_derived_metrics
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

from app.session_overrides import run_backtest_session_with_overrides
from backtest.results import PortfolioArtifacts, PortfolioRunResult
from config import get_config
from core.runtime_layout import get_strategy_library_root
from web import library_catalog, library_metrics
from web.exporter import (
    build_daily_holdings_payload,
    build_net_value_payload,
    build_trades_payload,
    export_run,
)
from web.run_config import build_library_run_overrides

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

LIBRARY_ROOT = get_strategy_library_root(repo_root=_project_root)

_FAMILY_SPECS: tuple[tuple[str, str, str], ...] = (
    ("strategies.builtin", "builtin", "内置"),
    ("strategies.generated", "generated", "生成"),
    ("strategies.custom", "custom", "自定义"),
    ("strategies.validated", "validated", "已验证"),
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
        progress = dict(_progress)
        if progress["running"]:
            progress["elapsed_sec"] = round(time.time() - progress["start_time"], 1)
        return progress


def is_running() -> bool:
    with _lock:
        return _progress["running"]


def list_library() -> list[dict[str, Any]]:
    return library_catalog.list_library(
        project_root=_project_root,
        library_root=LIBRARY_ROOT,
        family_specs=_FAMILY_SPECS,
        status_labels=_STATUS_LABELS,
    )


def get_library_catalog() -> dict[str, Any]:
    return library_catalog.get_library_catalog(
        project_root=_project_root,
        library_root=LIBRARY_ROOT,
        family_specs=_FAMILY_SPECS,
        status_labels=_STATUS_LABELS,
    )


def get_library_detail(name: str) -> dict[str, Any] | None:
    return library_catalog.get_library_detail(
        name,
        project_root=_project_root,
        library_root=LIBRARY_ROOT,
        family_specs=_FAMILY_SPECS,
        status_labels=_STATUS_LABELS,
    )


def get_library_net_value(name: str) -> dict[str, Any] | None:
    return library_catalog.read_json_cache(LIBRARY_ROOT, name, "net_value.json")


def get_library_trades(name: str) -> dict[str, Any] | None:
    return library_catalog.read_json_cache(LIBRARY_ROOT, name, "trades.json")


def get_library_daily_holdings(name: str) -> dict[str, Any] | None:
    return library_catalog.read_json_cache(LIBRARY_ROOT, name, "daily_holdings.json")


def _cache_dir(name: str) -> Path:
    return library_catalog.cache_dir(LIBRARY_ROOT, name)


def _parse_strategy_config(cfg_path: Path) -> dict[str, str]:
    return library_catalog.parse_strategy_config(cfg_path)


def _read_cached_meta(name: str) -> dict[str, Any] | None:
    return library_catalog.read_cached_meta(LIBRARY_ROOT, name)


def _sort_library_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return library_catalog.sort_library_entries(entries)


def _require_artifacts(
    artifacts: PortfolioArtifacts | None = None,
    *,
    run_result: PortfolioRunResult | None = None,
) -> PortfolioArtifacts:
    if isinstance(artifacts, PortfolioArtifacts):
        return artifacts
    if isinstance(run_result, PortfolioRunResult):
        try:
            return run_result.require_artifacts()
        except ValueError as exc:
            raise ValueError("library cache/export 需要显式 PortfolioArtifacts。") from exc
    raise ValueError("library cache/export 需要显式 PortfolioArtifacts。")


def _export_daily_holdings(artifacts: PortfolioArtifacts, cache_dir: Path) -> None:
    by_date = build_daily_holdings_payload(artifacts)
    if isinstance(by_date, dict) and by_date:
        (cache_dir / "daily_holdings.json").write_text(
            json.dumps(by_date, ensure_ascii=False),
            encoding="utf-8",
        )


def _export_cache(artifacts: PortfolioArtifacts, meta: dict, cache_dir: Path) -> None:
    import pandas as pd

    cache_dir.mkdir(parents=True, exist_ok=True)

    nv_df = artifacts.merged_df
    sparkline = None
    if isinstance(nv_df, pd.DataFrame) and not nv_df.empty and "sum_net_value" in nv_df.columns:
        nv_series = pd.to_numeric(nv_df["sum_net_value"], errors="coerce").fillna(1.0)
        arr = [round(float(v), 6) for v in nv_series]
        step = max(1, len(arr) // 60)
        sparkline = arr[::step]
    meta["sparkline"] = sparkline
    (cache_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    nv_data = build_net_value_payload(artifacts)
    if isinstance(nv_data, dict):
        (cache_dir / "net_value.json").write_text(
            json.dumps(nv_data, ensure_ascii=False),
            encoding="utf-8",
        )

    trades_data = build_trades_payload(artifacts)
    if isinstance(trades_data, dict):
        (cache_dir / "trades.json").write_text(
            json.dumps(trades_data, ensure_ascii=False),
            encoding="utf-8",
        )

    _export_daily_holdings(artifacts, cache_dir)


def _run_single(name: str) -> dict[str, Any]:
    t0 = time.time()
    cfg_path = LIBRARY_ROOT / name / "config.ini"
    strat_cfg = library_catalog.parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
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

    strat_out = LIBRARY_ROOT / name
    strat_out.mkdir(parents=True, exist_ok=True)

    try:
        base_cfg = get_config(reload=True)
        outcome = run_backtest_session_with_overrides(
            base_cfg,
            build_library_run_overrides(strat_cfg, output_root=strat_out),
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
        run_result = outcome.result
        meta = dict(outcome.ctx.meta or {})
        if run_result is None:
            reason = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            result["status"] = (
                "config_failed" if reason.startswith("config_validation") else "failed"
            )
            result["error"] = reason
            return result
        artifacts = _require_artifacts(run_result=run_result)
        try:
            export_run(outcome.ctx.run_id, run_result=run_result)
        except Exception:
            pass
        merged_df = run_result.data

        if merged_df is not None and not merged_df.empty and "sum_net_value" in merged_df.columns:
            result["status"] = "completed"
        else:
            status = str((meta.get("extra") or {}).get("status") or "").strip().lower()
            if status == "failed":
                result["status"] = "failed"
                result["error"] = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            else:
                result["status"] = "no_signal"

        _export_cache(artifacts, meta, _cache_dir(name))
    except Exception as exc:
        result["error"] = str(exc)
        result["status"] = "failed"
    finally:
        result["duration_sec"] = round(time.time() - t0, 2)

    return result


def start_library_backtest(names: list[str] | None = None) -> bool:
    global _progress
    if names is None:
        names = [entry["name"] for entry in list_library()]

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

    def _worker() -> None:
        global _progress
        try:
            for name in names:
                with _lock:
                    _progress["current"] = name

                try:
                    run_result = _run_single(name)
                except Exception as exc:
                    run_result = {
                        "name": name,
                        "status": "failed",
                        "error": str(exc),
                        "duration_sec": 0.0,
                    }

                with _lock:
                    _progress["results"].append(run_result)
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


def clear_library_cache(name: str) -> bool:
    import shutil

    cache = _cache_dir(name)
    if cache.is_dir():
        shutil.rmtree(cache, ignore_errors=True)
        return True
    return False


def compute_derived_metrics(name: str) -> dict[str, Any] | None:
    nv_data = get_library_net_value(name)
    trades_data = get_library_trades(name)
    return library_metrics.compute_derived_metrics(nv_data, trades_data)
