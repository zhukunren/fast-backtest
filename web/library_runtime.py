"""Backtest execution and cache persistence for the web strategy library."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from backtest.reporting.market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from backtest.result import CurvePayload, RunResult
from config import get_config
from core.artifact_schema import (
    MARKET_STATE_SCHEMA_VERSION,
    RUN_METADATA_SCHEMA_VERSION,
    artifact_schema_fields,
)
from web.cache_generation import (
    clear_web_cache_generations,
    publish_web_cache_generation,
    resolve_current_web_cache,
)
from web.execution import execute_web_backtest
from web.exporter import (
    build_daily_holdings_payload,
    build_net_value_payload,
    build_position_changes_payload,
    build_positions_cache_payload,
    build_trades_payload,
)
from web.log_service import log_event
from web.progress_state import ProgressState
from web.run_config import build_library_run_overrides
from web.run_result_payloads import apply_duration, build_library_run_result
from web.library_catalog import _build_cache_config_signature, list_library
from web.library_curves import _build_benchmark_curves
from web.library_metadata import (
    LIBRARY_ROOT,
    _is_local_strategy_module,
    _local_source_file_name,
    _parse_strategy_config,
    _resolve_effective_backtest_window,
    _resolve_library_strategy_file,
    _save_env_override,
)

_progress_state = ProgressState(current_key="current", include_task_metadata=True)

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


def _export_cache(
    run_result: RunResult,
    meta: dict,
    cache_dir: Path,
    *,
    strategy_name: str = "",
) -> None:
    """将回测结果导出到策略缓存目录。"""
    import pandas as pd

    cache_dir.mkdir(parents=True, exist_ok=True)

    payload = run_result.payload
    nv_df = payload.equity_curve if isinstance(payload, CurvePayload) else None
    sparkline = None
    if isinstance(nv_df, pd.DataFrame):
        nv_series = pd.to_numeric(nv_df["sum_net_value"], errors="coerce").fillna(1.0)
        arr = [round(float(v), 6) for v in nv_series]
        step = max(1, len(arr) // 60)
        sparkline = arr[::step]
    meta = {
        **meta,
        **artifact_schema_fields("run_metadata", RUN_METADATA_SCHEMA_VERSION),
    }
    meta["sparkline"] = sparkline
    _write_json_atomic(cache_dir / "meta.json", meta, default=str)

    nv_data = build_net_value_payload(run_result)
    _write_json_or_remove(cache_dir / "net_value.json", nv_data)

    market_state_nv_data = dict(nv_data) if isinstance(nv_data, dict) else None
    if market_state_nv_data is not None:
        benchmark_data = _build_benchmark_curves(market_state_nv_data)
        if benchmark_data:
            market_state_nv_data.update(benchmark_data)
    market_state = (
        compute_market_state_from_net_value_payload(
            market_state_nv_data,
            name=strategy_name or cache_dir.parent.name,
        )
        if isinstance(market_state_nv_data, dict)
        else None
    )
    if isinstance(market_state, dict):
        market_state = {
            **market_state,
            **artifact_schema_fields("market_state", MARKET_STATE_SCHEMA_VERSION),
        }
    _write_json_or_remove(cache_dir / "market_state.json", market_state)
    print(summarize_market_state_payload(market_state, name=strategy_name or cache_dir.parent.name))

    trades_data = build_trades_payload(run_result)
    _write_json_or_remove(cache_dir / "trades.json", trades_data)

    initial_asset_hint = (
        meta.get("config", {})
        .get("portfolio", {})
        .get("initial_capital")
        if isinstance(meta, dict)
        else None
    )
    daily_holdings = build_daily_holdings_payload(
        run_result,
        initial_asset_hint=initial_asset_hint,
    )
    _write_json_or_remove(cache_dir / "daily_holdings.json", daily_holdings)

    positions_data = build_positions_cache_payload(run_result)
    _write_json_or_remove(cache_dir / "positions.json", positions_data)
    position_changes = build_position_changes_payload(run_result)
    _write_json_or_remove(cache_dir / "position_changes.json", position_changes)


def _cache_generation_id(meta: dict[str, Any], run_result: RunResult | None = None) -> str:
    run_id = str(meta.get("run_id") or "").strip()
    if not run_id and isinstance(run_result, RunResult):
        run_id = str(run_result.identity.run_id or "").strip()
    if run_id:
        return run_id
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return f"web_{stamp}_{uuid4().hex[:8]}"


def _publish_cache(run_result: RunResult, meta: dict[str, Any], strategy_dir: Path) -> None:
    strategy_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".web-cache-", dir=str(strategy_dir)) as temp_dir:
        materialized = Path(temp_dir)
        _export_cache(
            run_result,
            meta,
            materialized,
            strategy_name=strategy_dir.name,
        )
        publish_web_cache_generation(
            strategy_dir,
            _cache_generation_id(meta, run_result),
            materialized,
        )


def _persist_library_outputs(run_result: RunResult, cfg: Any | None) -> None:
    if not isinstance(run_result, RunResult) or cfg is None:
        return
    try:
        from backtest.reporting.artifact_outputs import write_run_result_outputs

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
        write_run_result_outputs(cfg=output_cfg, result=run_result)
    except Exception:
        return


def _enrich_meta_with_run_result(
    meta: dict[str, Any],
    run_result: RunResult,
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

    if not isinstance(run_result, RunResult):
        raise TypeError("_enrich_meta_with_run_result requires RunResult")

    result = meta.get("result")
    if not isinstance(result, dict):
        result = {}
        meta["result"] = result

    payload = run_result.payload
    metrics = payload.metrics if isinstance(payload, CurvePayload) else None
    if metrics is not None:
        result["final_net_value"] = float(metrics.final_net_value)
        result["cum_return"] = float(metrics.final_net_value) - 1.0
        result["max_drawdown"] = float(metrics.max_drawdown)
        result["actual_segment_trade_count"] = int(metrics.actual_segment_trade_count)
        result["actual_segment_avg_trade_return"] = float(metrics.actual_segment_avg_trade_return)
        result["actual_segment_win_rate"] = float(metrics.actual_segment_win_rate)

    if meta.get("duration_sec") in (None, "") and run_result.duration_sec is not None:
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
    strategy_dir = LIBRARY_ROOT / name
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
    failure_meta.update(artifact_schema_fields("run_metadata", RUN_METADATA_SCHEMA_VERSION))
    strategy_dir.mkdir(parents=True, exist_ok=True)
    if _current_success_cache_matches_failure_meta(strategy_dir, failure_meta):
        return
    with tempfile.TemporaryDirectory(prefix=".web-cache-", dir=str(strategy_dir)) as temp_dir:
        materialized = Path(temp_dir)
        _write_json_atomic(materialized / "meta.json", failure_meta, default=str)
        publish_web_cache_generation(
            strategy_dir,
            _cache_generation_id(failure_meta),
            materialized,
        )


def _cached_generation_status(meta: dict[str, Any]) -> str:
    extra = meta.get("extra")
    if isinstance(extra, dict):
        status = str(extra.get("status") or "").strip()
        if status:
            return status
    return str(meta.get("status") or "").strip()


def _current_success_cache_matches_failure_meta(
    strategy_dir: Path,
    failure_meta: dict[str, Any],
) -> bool:
    expected_cache_config = failure_meta.get("cache_config")
    if not isinstance(expected_cache_config, dict):
        return False
    try:
        snapshot = resolve_current_web_cache(strategy_dir)
        meta_path = snapshot.artifact_path("meta.json")
        current_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if not isinstance(current_meta, dict):
        return False
    if _cached_generation_status(current_meta) not in {"completed", "no_signal"}:
        return False
    return current_meta.get("cache_config") == expected_cache_config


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


def _run_single(
    name: str,
    date_overrides: dict[str, Any] | None = None,
    *,
    clear_outputs: bool = False,
) -> dict[str, Any]:
    """运行单个策略库中的策略并缓存结果。"""
    t0 = time.time()
    strategy_dir = LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    module = strat_cfg.get("strategy.module", "")
    source_path: Path | None = None
    effective_window: dict[str, Any] = {
        "start_time": strat_cfg.get("backtest.start_time", ""),
        "end_time": strat_cfg.get("backtest.end_time", ""),
    }

    def _failure_meta_base(initial: dict[str, Any] | None = None) -> dict[str, Any]:
        failure_meta = _normalize_library_cache_meta(
            dict(initial or {}),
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
        return failure_meta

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
            meta=_failure_meta_base(),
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
            meta=_failure_meta_base(),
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
        if clear_outputs:
            overrides["run.clear_outputs"] = True
        execution = execute_web_backtest(
            base_cfg=base_cfg,
            overrides=overrides,
        )
        if execution.status in {"config_failed", "failed"}:
            result["status"] = execution.status
            result["error"] = execution.error
            failure_meta = _failure_meta_base(dict(execution.meta or {}))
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

        if execution.run_result is not None:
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
            _publish_cache(execution.run_result, meta, strategy_dir)
            output_cfg = getattr(getattr(execution, "outcome", None), "ctx", None)
            _persist_library_outputs(
                execution.run_result,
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
                meta=_failure_meta_base(),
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
    """Delete all schema-v2 generations and any archived flat cache for one strategy."""
    strategy_dir = LIBRARY_ROOT / name
    removed = clear_web_cache_generations(strategy_dir)
    legacy_cache = strategy_dir / "cache"
    if legacy_cache.is_dir():
        shutil.rmtree(legacy_cache, ignore_errors=True)
        removed = True
    return removed


# ---------------------------------------------------------------------------
# 衍生指标
# ---------------------------------------------------------------------------
