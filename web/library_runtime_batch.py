"""Batch task lifecycle owner for Web strategy-library backtests.

The owner receives the single-strategy runner and preflight callbacks explicitly.
That keeps task state, stock-basic scope and failure publication independent from
the execution implementation while preserving the existing runtime seams.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from web.task_coordinator import TaskOwnershipError
from web.task_lease import task_lease_scope


def _run_library_backtest_batch_worker(
    *,
    names: list[str],
    date_overrides: dict[str, dict[str, Any]] | None,
    preflight_windows: dict[str, dict[str, str]],
    progress_task: Any,
    batch_stock_basic_scope_fn: Callable[[], Any],
    run_single_fn: Callable[..., dict[str, Any]],
    publish_failure_fn: Callable[..., str],
    log_event_fn: Callable[..., None],
) -> None:
    stock_basic_cache = None
    completed_count = 0
    try:
        with batch_stock_basic_scope_fn() as stock_basic_cache:
            for name in names:
                progress_task.checkpoint()
                progress_task.set_current(name)

                try:
                    per_strategy_dates = (
                        date_overrides.get(name)
                        if isinstance(date_overrides, dict)
                        else None
                    )
                    preflight_window = preflight_windows.get(name)
                    with task_lease_scope(progress_task):
                        if preflight_window is None:
                            result = run_single_fn(
                                name,
                                date_overrides=per_strategy_dates,
                            )
                        else:
                            result = run_single_fn(
                                name,
                                date_overrides=per_strategy_dates,
                                preflight_window=preflight_window,
                            )
                except TaskOwnershipError:
                    raise
                except Exception as exc:
                    per_strategy_dates = (
                        date_overrides.get(name)
                        if isinstance(date_overrides, dict)
                        else None
                    )
                    with task_lease_scope(progress_task):
                        failure_error = publish_failure_fn(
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
                    log_event_fn(
                        "ERROR",
                        "backtest_batch",
                        "Strategy backtest raised in worker",
                        name=name,
                        error=failure_error,
                        exception_type=type(exc).__name__,
                    )

                progress_task.checkpoint()
                progress_task.append_result(result, deep=True)
                completed_count += 1
    except TaskOwnershipError as exc:
        log_event_fn(
            "WARNING",
            "backtest_batch",
            "Library backtest worker stopped after task ownership loss",
            error=str(exc),
        )
    except Exception as exc:
        error = str(exc) or type(exc).__name__
        remaining_names = names[completed_count:]
        log_event_fn(
            "ERROR",
            "backtest_batch",
            "Batch setup failed; marking remaining strategies failed",
            error=error,
            exception_type=type(exc).__name__,
            remaining_count=len(remaining_names),
        )
        for name in remaining_names:
            try:
                progress_task.checkpoint()
                progress_task.set_current(name)
                per_strategy_dates = (
                    date_overrides.get(name)
                    if isinstance(date_overrides, dict)
                    else None
                )
                with task_lease_scope(progress_task):
                    failure_error = publish_failure_fn(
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
                log_event_fn(
                    "WARNING",
                    "backtest_batch",
                    "Library backtest worker stopped while recording setup failure",
                    error=str(ownership_error),
                )
                break
    finally:
        if stock_basic_cache is not None:
            stats = stock_basic_cache.stats().to_dict()
            log_event_fn(
                "WARNING" if stats["error"] else "INFO",
                "backtest_batch",
                "Batch stock_basic cache summary",
                **stats,
            )
        try:
            progress = progress_task.finish(deep=True)
        except TaskOwnershipError as exc:
            log_event_fn(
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
        log_event_fn(
            "ERROR" if failed_count else "INFO",
            "backtest_batch",
            "Library backtest batch finished",
            strategy_count=len(names),
            completed=completed,
            failed=failed_count,
            elapsed_sec=elapsed_sec,
        )


def start_library_backtest_batch(
    names: list[str] | None = None,
    *,
    date_overrides: dict[str, dict[str, Any]] | None = None,
    list_library_fn: Callable[[], list[dict[str, Any]]],
    preflight_fn: Callable[..., dict[str, dict[str, str]]],
    progress_state: Any,
    batch_stock_basic_scope_fn: Callable[[], Any],
    run_single_fn: Callable[..., dict[str, Any]],
    publish_failure_fn: Callable[..., str],
    log_event_fn: Callable[..., None],
) -> bool:
    """Start one sequential worker after fail-closed window preflight."""
    entries = list_library_fn()
    available_names = {str(entry.get("name") or "") for entry in entries}
    if names is None:
        names = [str(entry["name"]) for entry in entries]
    else:
        names = [name for name in names if name in available_names]

    if not names:
        return False

    preflight_windows = preflight_fn(names, date_overrides=date_overrides)
    progress_task = progress_state.start_task(total=len(names))
    if progress_task is None:
        return False
    log_event_fn(
        "INFO",
        "backtest_batch",
        "Library backtest batch started",
        strategy_count=len(names),
        names=names,
    )

    def _worker() -> None:
        _run_library_backtest_batch_worker(
            names=names,
            date_overrides=date_overrides,
            preflight_windows=preflight_windows,
            progress_task=progress_task,
            batch_stock_basic_scope_fn=batch_stock_basic_scope_fn,
            run_single_fn=run_single_fn,
            publish_failure_fn=publish_failure_fn,
            log_event_fn=log_event_fn,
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


__all__ = ["start_library_backtest_batch"]
