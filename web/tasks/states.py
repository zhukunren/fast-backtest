"""Process-local handles for the shared Web task coordinator."""

from web.tasks.backtest_queue import WebBacktestQueue
from web.tasks.coordinator import create_web_progress_state

MAINTENANCE_PROGRESS = create_web_progress_state(state_key="maintenance", current_key="current", include_error=True)
BACKTEST_QUEUE = WebBacktestQueue(MAINTENANCE_PROGRESS.task_store)

__all__ = ["BACKTEST_QUEUE", "MAINTENANCE_PROGRESS"]
