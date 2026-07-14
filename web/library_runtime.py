"""Backtest execution and cache persistence for the web strategy library."""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from backtest.reporting.market_state import compute_market_state_from_net_value_payload, summarize_market_state_payload
from backtest.results import PortfolioArtifacts, PortfolioStageResult
from config import get_config
from web.execution import execute_web_backtest
from web.exporter import build_daily_holdings_payload, build_net_value_payload, build_positions_payload, build_trades_payload
from web.log_service import log_event
from web.progress_state import ProgressState
from web.run_config import build_library_run_overrides
from web.run_result_payloads import apply_duration, build_library_run_result
from web.library_catalog import _build_cache_config_signature, _cache_dir, list_library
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
    cache = _cache_dir(name)
    if cache.is_dir():
        shutil.rmtree(cache, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------------------
# 衍生指标
# ---------------------------------------------------------------------------
