"""
Background backtest runner for the web dashboard.

Runs strategies sequentially in a background thread, caching results in run_meta.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any

from config import get_config

from .execution import execute_web_backtest
from .progress_state import ProgressState
from .run_config import build_batch_run_overrides
from .run_result_payloads import apply_duration, build_batch_strategy_result

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


def _empty_progress() -> dict[str, Any]:
    return _progress_state.empty()


_progress_state = ProgressState(
    current_key="current_module",
    include_error=True,
    include_task_metadata=True,
)


def get_progress() -> dict[str, Any]:
    return _progress_state.snapshot()


def is_running() -> bool:
    return _progress_state.is_running()


def reset_progress_state() -> dict[str, Any]:
    """Reset dashboard batch progress state and return the empty snapshot."""
    return _progress_state.reset()


def cancel_progress_state(reason: str = "cancelled") -> dict[str, Any]:
    """Mark dashboard batch progress as cancelled and return a detached snapshot."""
    return _progress_state.cancel(reason=reason)


def discover_strategies() -> list[dict[str, str]]:
    """Discover all strategy files from builtin + generated + custom + validated."""
    strategies = []
    dirs = [
        ("strategies.builtin", _project_root / "strategies" / "builtin"),
        ("strategies.generated", _project_root / "strategies" / "generated"),
        ("strategies.custom", _project_root / "strategies" / "custom"),
        ("strategies.validated", _project_root / "strategies" / "validated"),
    ]
    for prefix, directory in dirs:
        if not directory.is_dir():
            continue
        for py_file in sorted(directory.glob("*.py"), key=lambda p: p.name.casefold()):
            stem = py_file.stem
            if stem.startswith("_") or stem in ("__init__", "common"):
                continue
            # Skip non-strategy files
            if stem in ("offline_smoke", "guardrails"):
                continue
            module = f"{prefix}.{stem}"
            strategies.append({
                "module": module,
                "short_name": stem,
                "file": str(py_file),
                "group": prefix.split(".")[-1] if "." in prefix else prefix,
            })
    return strategies


def _run_single_strategy(module: str, output_root: Path) -> dict[str, Any]:
    """Run a single strategy backtest and return result dict."""
    t0 = time.time()
    slug = module.split(".")[-1]

    # Use per-strategy output dirs to avoid collisions
    strat_out = output_root / "multi_strategy" / slug
    strat_out.mkdir(parents=True, exist_ok=True)

    result = build_batch_strategy_result(module)

    try:
        base_cfg = get_config(reload=True)
        execution = execute_web_backtest(
            base_cfg=base_cfg,
            overrides=build_batch_run_overrides(
                module,
                output_root=strat_out,
                fast_pipeline=bool(base_cfg.run.fast_pipeline),
            ),
        )
        run_result = execution.run_result
        if execution.status in {"config_failed", "failed"}:
            result["status"] = execution.status
            result["error"] = execution.error
            return result
        merged_df = execution.merged_df
        if execution.status == "completed" and run_result is not None and merged_df is not None:
            final_nv = float(run_result.final_net_value or merged_df["sum_net_value"].iloc[-1])
            cum_ret = final_nv - 1.0
            max_dd = float(run_result.max_drawdown or 0.0)
            result.update({
                "status": "completed",
                "cum_return": cum_ret,
                "max_drawdown": max_dd,
                "final_net_value": final_nv,
                "trade_count": int(run_result.actual_segment_trade_count),
                "win_rate": float(run_result.actual_segment_win_rate),
            })
        else:
            result["status"] = "no_signal"
    except Exception as e:
        result["error"] = str(e)
        result["status"] = "failed"
    finally:
        apply_duration(result, started_at=t0)

    return result


def start_backtest(modules: list[str] | None = None) -> bool:
    """
    Start a batch backtest in a background thread.
    Returns False if already running.
    """
    if modules is None:
        all_strats = discover_strategies()
        modules = [s["module"] for s in all_strats]

    if not modules:
        return False

    if not _progress_state.start(total=len(modules)):
        return False

    def _worker():
        output_root = _project_root / "output"
        try:
            for module in modules:
                _progress_state.set_current(module)

                try:
                    res = _run_single_strategy(module, output_root)
                except Exception as e:
                    res = build_batch_strategy_result(module, error=str(e))

                _progress_state.append_result(res)
        finally:
            _progress_state.finish()

    thread = threading.Thread(target=_worker, daemon=True)
    try:
        thread.start()
    except Exception:
        _progress_state.reset()
        raise
    return True
