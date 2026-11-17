"""Backend operations and lifecycle policy shared by research controllers."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from web.strategy_execution_plan import CodexWorkerSettings


class CodexRequestError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class Cancelled(RuntimeError):
    pass


def pending_strategy_save(task, request):
    needs_save = (
        task.get("research_mode") == "native_tools"
        and task.get("status") == "qualified"
        and request.get("run_mode") == "curve"
    )
    saved = task.get("save_status") == "saved" and task.get("saved_strategy") and task.get("saved_revision")
    return bool(needs_save and not saved)


@dataclass(frozen=True, slots=True)
class CodexRuntimePort:
    root: Path
    wait_for_memory: Callable[..., None]
    state: Callable[..., Any]
    get_run: Callable[..., dict]
    paths: Callable[..., Any]
    checkpoint: Callable[..., None]
    finish: Callable[..., None]
    execution_settings: Callable[..., Any]
    backtest: Callable[..., dict]
    cleanup: Callable[..., None]
    execute_run: Callable[..., None]
    account_operation: Callable[..., dict]
    worker_settings: "CodexWorkerSettings | None" = None
