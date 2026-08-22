"""Execution orchestration for Web strategy library backtests."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from config import get_config
from web import library_cache_publication, library_evaluation_identity
from web.batch_stock_basic import batch_stock_basic_scope
from web.cache_generation import clear_web_cache_generations
from web.execution import execute_web_backtest
from web.library_cache_identity import _build_cache_config_signature
from web.library_catalog import invalidate_library_catalog_cache, list_library
from web.library_metadata import (
    BacktestWindowError,
    LIBRARY_ROOT,
    _is_local_strategy_module,
    _normalize_yyyymmdd_text,
    _parse_strategy_config,
    _strategy_config_parse_error,
    _resolve_effective_backtest_window,
    _resolve_library_strategy_file,
    validate_backtest_window,
)
from web.log_service import log_event
from web.run_config import build_library_run_overrides
from web.run_result_payloads import apply_duration, build_library_run_result
from web.task_coordinator import TaskOwnershipError
from web.task_states import BACKTEST_PROGRESS


_progress_state = BACKTEST_PROGRESS


def _start_progress_task(*, total: int):
    """Return a task-bound progress handle, retaining local-test compatibility."""
    start_task = getattr(_progress_state, "start_task", None)
    if callable(start_task):
        return start_task(total=total)
    if _progress_state.start(total=total):
        return _progress_state
    return None


def _checkpoint_progress_task(progress_task: Any) -> None:
    checkpoint = getattr(progress_task, "checkpoint", None)
    if callable(checkpoint):
        checkpoint()


def _build_failure_cache_meta(
    name: str,
    *,
    module: str,
    strat_cfg: dict[str, Any],
    effective_window: dict[str, Any],
    date_overrides: dict[str, Any] | None,
    strategy_dir: Path,
    source_path: Path | None,
    initial_meta: dict[str, Any] | None = None,
    resolved_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    failure_meta = library_cache_publication._normalize_library_cache_meta(
        dict(initial_meta or {}),
        name=name,
        module=module,
        source_path=source_path,
    )
    cache_config = _build_cache_config_signature(
        strat_cfg,
        effective_window=effective_window,
        date_overrides=date_overrides,
        strategy_dir=strategy_dir,
        source_path=source_path,
    )
    return library_evaluation_identity._attach_evaluation_identity(
        failure_meta,
        name=name,
        module=module,
        cache_config=cache_config,
        resolved_config=resolved_config or {},
        effective_window=effective_window,
        date_overrides=date_overrides,
    )


def _publish_failure_state(
    name: str,
    *,
    error: str,
    date_overrides: dict[str, Any] | None = None,
    preflight_window: dict[str, Any] | None = None,
) -> str:
    """Publish a failed Web state even when batch setup aborts before _run_single."""
    strategy_dir = LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    module = str(strat_cfg.get("strategy.module") or "")
    source_path = _resolve_library_strategy_file(strategy_dir, module) if module else None
    effective_window = dict(preflight_window or {
        "start_time": strat_cfg.get("backtest.start_time", ""),
        "end_time": strat_cfg.get("backtest.end_time", ""),
    })
    message = str(error or "回测失败")
    try:
        failure_meta = _build_failure_cache_meta(
            name,
            module=module,
            strat_cfg=strat_cfg,
            effective_window=effective_window,
            date_overrides=date_overrides,
            strategy_dir=strategy_dir,
            source_path=source_path,
        )
        library_cache_publication._write_failure_cache(
            name,
            module=module,
            status="failed",
            error=message,
            meta=failure_meta,
        )
    except Exception as cache_exc:
        log_event(
            "ERROR",
            "backtest_strategy",
            "Failed to publish batch failure state",
            name=name,
            module=module,
            error=str(cache_exc),
            exception_type=type(cache_exc).__name__,
        )
        try:
            clear_web_cache_generations(strategy_dir)
        except Exception as clear_exc:
            log_event(
                "ERROR",
                "backtest_strategy",
                "Failed to clear stale Web cache after batch failure publication error",
                name=name,
                module=module,
                error=str(clear_exc),
                exception_type=type(clear_exc).__name__,
            )
        message = f"{message}; 失败状态发布失败: {cache_exc}"
    return message


def _preflight_library_backtest_windows(
    names: list[str],
    *,
    date_overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, str]]:
    """Validate all configured windows before claiming a background task."""
    validated: set[tuple[str, str]] = set()
    requested_validated: set[tuple[str, str]] = set()
    effective_windows: dict[tuple[str, str, str], dict[str, str]] = {}
    preflight_windows: dict[str, dict[str, str]] = {}

    for name in names:
        strategy_dir = LIBRARY_ROOT / name
        cfg_path = strategy_dir / "config.ini"
        if not cfg_path.is_file():
            # _run_single owns the config/file error for malformed catalog
            # entries; there is no date window to validate here.
            continue

        strat_cfg = _parse_strategy_config(cfg_path)
        if _strategy_config_parse_error(cfg_path) or not strat_cfg.get("strategy.module"):
            # Malformed/incomplete catalog entries are reported by _run_single;
            # they must not prevent valid strategies from reaching the worker.
            continue
        per_strategy_dates = (
            date_overrides.get(name)
            if isinstance(date_overrides, dict)
            else None
        )
        per_strategy_dates = per_strategy_dates if isinstance(per_strategy_dates, dict) else {}

        requested_start = _normalize_yyyymmdd_text(
            per_strategy_dates.get("start_time")
            or strat_cfg.get("backtest.start_time")
        )
        requested_end = _normalize_yyyymmdd_text(
            per_strategy_dates.get("end_time")
            or strat_cfg.get("backtest.end_time")
        )
        if requested_start and requested_end:
            requested_key = (requested_start, requested_end)
            if requested_key not in requested_validated:
                validate_backtest_window(*requested_key)
                requested_validated.add(requested_key)

        requested_cache_key = (name, requested_start, requested_end)
        effective_window = effective_windows.get(requested_cache_key)
        if effective_window is None:
            effective_window = _resolve_effective_backtest_window(
                strat_cfg,
                date_overrides=per_strategy_dates,
            )
            effective_windows[requested_cache_key] = dict(effective_window)
        effective_key = (
            str(effective_window.get("start_time") or ""),
            str(effective_window.get("end_time") or ""),
        )
        if not all(effective_key):
            raise BacktestWindowError(
                f"策略 {name} 未解析出完整回测日期: "
                f"start_date={effective_key[0]!r} end_date={effective_key[1]!r}"
            )
        if effective_key not in validated:
            validate_backtest_window(*effective_key)
            validated.add(effective_key)
        preflight_windows[name] = dict(effective_window)

    return preflight_windows


def _run_single(
    name: str,
    date_overrides: dict[str, Any] | None = None,
    *,
    clear_outputs: bool = False,
    preflight_window: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run and publish one strategy from the Web strategy library."""
    started_at = time.time()
    strategy_dir = LIBRARY_ROOT / name
    cfg_path = strategy_dir / "config.ini"
    strat_cfg = _parse_strategy_config(cfg_path) if cfg_path.is_file() else {}
    module = strat_cfg.get("strategy.module", "")
    source_path: Path | None = None
    effective_window: dict[str, Any] = dict(preflight_window or {
        "start_time": strat_cfg.get("backtest.start_time", ""),
        "end_time": strat_cfg.get("backtest.end_time", ""),
    })
    resolved_config: dict[str, Any] = {}

    def _failure_meta_base(initial: dict[str, Any] | None = None) -> dict[str, Any]:
        return _build_failure_cache_meta(
            name,
            module=module,
            strat_cfg=strat_cfg,
            effective_window=effective_window,
            date_overrides=date_overrides,
            strategy_dir=strategy_dir,
            source_path=source_path,
            initial_meta=initial,
            resolved_config=resolved_config,
        )

    def _record_failure(
        *,
        status: str,
        error: str | None,
        initial_meta: dict[str, Any] | None = None,
    ) -> str:
        message = str(error or "回测失败")
        try:
            library_cache_publication._write_failure_cache(
                name,
                module=module,
                status=status,
                error=message,
                meta=_failure_meta_base(initial_meta),
            )
        except Exception as cache_exc:
            log_event(
                "ERROR",
                "backtest_strategy",
                "Failed to publish failure state",
                name=name,
                module=module,
                error=str(cache_exc),
                exception_type=type(cache_exc).__name__,
            )
            try:
                clear_web_cache_generations(strategy_dir)
            except Exception as clear_exc:
                log_event(
                    "ERROR",
                    "backtest_strategy",
                    "Failed to clear stale Web cache after failure publication error",
                    name=name,
                    module=module,
                    error=str(clear_exc),
                    exception_type=type(clear_exc).__name__,
                )
            message = f"{message}; 失败状态发布失败: {cache_exc}"
        return message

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
        result["error"] = _record_failure(
            status="failed",
            error="config.ini missing strategy.module",
        )
        apply_duration(result, started_at=started_at)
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

    source_path = _resolve_library_strategy_file(strategy_dir, module)
    if source_path is None:
        result["status"] = "config_failed"
        result["error"] = _record_failure(
            status="config_failed",
            error=(
                "config.ini strategy.module must point to a local strategy file or "
                "a repository strategy_library.* module"
            ),
        )
        apply_duration(result, started_at=started_at)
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

    strategy_dir.mkdir(parents=True, exist_ok=True)

    try:
        base_cfg = get_config(reload=True)
        if preflight_window is None:
            effective_window = _resolve_effective_backtest_window(
                strat_cfg,
                date_overrides=date_overrides,
            )
        runtime_cfg = dict(strat_cfg)
        # Uploaded Web-only strategies are loaded by path.  Managed strategies
        # retain their dotted canonical module so execution, cache metadata,
        # and source identity all refer to the same repository owner.
        runtime_cfg["strategy.module"] = (
            str(source_path) if _is_local_strategy_module(module) else module
        )
        # Execute the exact window validated during preflight.  Without this
        # explicit override a clipped configured end date was only recorded in
        # metadata while the engine still ran the original window.
        overrides = build_library_run_overrides(
            runtime_cfg,
            output_root=strategy_dir,
            date_overrides=effective_window,
        )
        if clear_outputs:
            overrides["run.clear_outputs"] = True
        resolved_config = library_evaluation_identity._resolved_execution_config(
            base_cfg,
            overrides,
        )
        execution = execute_web_backtest(
            base_cfg=base_cfg,
            overrides=overrides,
        )
        if execution.status in {"config_failed", "failed", "error"}:
            result["status"] = execution.status
            result["error"] = _record_failure(
                status=execution.status,
                error=execution.error,
                initial_meta=dict(execution.meta or {}),
            )
            return result
        if execution.status == "completed":
            result["status"] = "completed"
        else:
            result["status"] = "no_signal"

        if execution.run_result is not None:
            meta = library_cache_publication._enrich_meta_with_run_result(
                dict(execution.meta or {}),
                execution.run_result,
                status=result["status"],
            )
            meta = library_cache_publication._normalize_library_cache_meta(
                meta,
                name=name,
                module=module,
                source_path=source_path,
            )
            cache_config = _build_cache_config_signature(
                strat_cfg,
                effective_window=effective_window,
                date_overrides=date_overrides,
                strategy_dir=strategy_dir,
                source_path=source_path,
            )
            meta = library_evaluation_identity._attach_evaluation_identity(
                meta,
                name=name,
                module=module,
                cache_config=cache_config,
                resolved_config=resolved_config,
                effective_window=effective_window,
                date_overrides=date_overrides,
                run_result=execution.run_result,
            )
            library_cache_publication._publish_cache(
                execution.run_result,
                meta,
                strategy_dir,
            )
            outcome_context = getattr(
                getattr(execution, "outcome", None),
                "ctx",
                None,
            )
            library_cache_publication._persist_library_outputs(
                execution.run_result,
                getattr(outcome_context, "cfg", None),
            )
    except Exception as exc:
        result["status"] = "failed"
        result["error"] = _record_failure(status="failed", error=str(exc))
    finally:
        apply_duration(result, started_at=started_at)
        status = str(result.get("status") or "")
        log_event(
            "ERROR" if status in {"failed", "config_failed", "error"} else "INFO",
            "backtest_strategy",
            "Strategy backtest finished",
            name=name,
            module=module,
            status=status,
            duration_sec=result.get("duration_sec"),
            error=result.get("error"),
        )

    return result


def start_library_backtest(
    names: list[str] | None = None,
    *,
    date_overrides: dict[str, dict[str, Any]] | None = None,
) -> bool:
    """Run selected library strategies sequentially in a background thread."""
    entries = list_library()
    available_names = {str(entry.get("name") or "") for entry in entries}
    if names is None:
        names = [entry["name"] for entry in entries]
    else:
        names = [name for name in names if name in available_names]

    if not names:
        return False

    preflight_windows = _preflight_library_backtest_windows(
        names,
        date_overrides=date_overrides,
    )

    progress_task = _start_progress_task(total=len(names))
    if progress_task is None:
        return False
    log_event(
        "INFO",
        "backtest_batch",
        "Library backtest batch started",
        strategy_count=len(names),
        names=names,
    )

    def _worker() -> None:
        stock_basic_cache = None
        completed_count = 0
        try:
            with batch_stock_basic_scope() as stock_basic_cache:
                for name in names:
                    _checkpoint_progress_task(progress_task)
                    progress_task.set_current(name)

                    try:
                        per_strategy_dates = None
                        if isinstance(date_overrides, dict):
                            per_strategy_dates = date_overrides.get(name)
                        preflight_window = preflight_windows.get(name)
                        if preflight_window is None:
                            result = _run_single(
                                name,
                                date_overrides=per_strategy_dates,
                            )
                        else:
                            result = _run_single(
                                name,
                                date_overrides=per_strategy_dates,
                                preflight_window=preflight_window,
                            )
                    except Exception as exc:
                        per_strategy_dates = None
                        if isinstance(date_overrides, dict):
                            per_strategy_dates = date_overrides.get(name)
                        failure_error = _publish_failure_state(
                            name,
                            error=str(exc),
                            date_overrides=per_strategy_dates,
                            preflight_window=preflight_windows.get(name),
                        )
                        result = {
                            "name": name,
                            "status": "failed",
                            "error": failure_error,
                            "duration_sec": 0.0,
                        }
                        log_event(
                            "ERROR",
                            "backtest_batch",
                            "Strategy backtest raised in worker",
                            name=name,
                            error=failure_error,
                            exception_type=type(exc).__name__,
                        )

                    _checkpoint_progress_task(progress_task)
                    progress_task.append_result(result, deep=True)
                    completed_count += 1
        except TaskOwnershipError as exc:
            log_event(
                "WARNING",
                "backtest_batch",
                "Library backtest worker stopped after task ownership loss",
                error=str(exc),
            )
        except Exception as exc:
            error = str(exc) or type(exc).__name__
            remaining_names = names[completed_count:]
            log_event(
                "ERROR",
                "backtest_batch",
                "Batch setup failed; marking remaining strategies failed",
                error=error,
                exception_type=type(exc).__name__,
                remaining_count=len(remaining_names),
            )
            for name in remaining_names:
                try:
                    _checkpoint_progress_task(progress_task)
                    progress_task.set_current(name)
                    per_strategy_dates = None
                    if isinstance(date_overrides, dict):
                        per_strategy_dates = date_overrides.get(name)
                    failure_error = _publish_failure_state(
                        name,
                        error=error,
                        date_overrides=per_strategy_dates,
                        preflight_window=preflight_windows.get(name),
                    )
                    progress_task.append_result(
                        {
                            "name": name,
                            "status": "failed",
                            "error": failure_error,
                            "duration_sec": 0.0,
                        },
                        deep=True,
                    )
                except TaskOwnershipError as ownership_error:
                    log_event(
                        "WARNING",
                        "backtest_batch",
                        "Library backtest worker stopped while recording setup failure",
                        error=str(ownership_error),
                    )
                    break
        finally:
            if stock_basic_cache is not None:
                stats = stock_basic_cache.stats().to_dict()
                log_event(
                    "WARNING" if stats["error"] else "INFO",
                    "backtest_batch",
                    "Batch stock_basic cache summary",
                    **stats,
                )
            try:
                progress = progress_task.finish(deep=True)
            except TaskOwnershipError as exc:
                log_event(
                    "WARNING",
                    "backtest_batch",
                    "Library backtest worker did not finish after task ownership loss",
                    error=str(exc),
                )
                return
            completed = progress["completed"]
            elapsed_sec = progress["elapsed_sec"]
            results = progress["results"]
            failed_count = sum(
                1
                for item in results
                if isinstance(item, dict)
                and (
                    str(item.get("status") or "").strip().lower()
                    in {"failed", "config_failed", "error"}
                    or bool(str(item.get("error") or "").strip())
                )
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
        try:
            progress_task.reset(deep=True)
        except TaskOwnershipError:
            pass
        raise
    return True


def clear_library_cache(name: str) -> bool:
    """Delete all current-generation Web cache artifacts for one strategy."""
    strategy_dir = LIBRARY_ROOT / name
    removed = clear_web_cache_generations(strategy_dir)
    if removed:
        invalidate_library_catalog_cache()
    return removed
