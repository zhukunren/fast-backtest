"""Process-local handles for the shared Web task coordinator."""
from web.task_coordinator import create_web_progress_state


BACKTEST_PROGRESS = create_web_progress_state(
    state_key="backtest",
    current_key="current",
    include_task_metadata=True,
)
MAINTENANCE_PROGRESS = create_web_progress_state(
    state_key="maintenance",
    current_key="current",
    include_error=True,
    include_task_metadata=True,
)


__all__ = ["BACKTEST_PROGRESS", "MAINTENANCE_PROGRESS"]
