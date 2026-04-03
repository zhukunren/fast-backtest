"""
Background backtest runner for the web dashboard.

Runs strategies sequentially in a background thread, caching results in run_meta.
"""
from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.session_overrides import run_backtest_session_with_overrides
from config import get_config
from backtest.results import PortfolioArtifacts, PortfolioRunResult

from .exporter import export_run
from .run_config import build_batch_run_overrides

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))


@dataclass
class RunProgress:
    """Tracks the progress of a batch backtest run."""

    running: bool = False
    total: int = 0
    completed: int = 0
    current_module: str = ""
    results: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    start_time: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        elapsed = time.time() - self.start_time if self.running else 0.0
        return {
            "running": self.running,
            "total": self.total,
            "completed": self.completed,
            "current_module": self.current_module,
            "results": self.results,
            "error": self.error,
            "elapsed_sec": round(elapsed, 1),
        }


_progress = RunProgress()
_lock = threading.Lock()


def _require_artifacts(run_result) -> PortfolioArtifacts:
    if isinstance(run_result, PortfolioRunResult):
        try:
            return run_result.require_artifacts()
        except ValueError as exc:
            raise ValueError("web batch backtest 需要显式 PortfolioArtifacts。") from exc
    artifacts = getattr(run_result, "artifacts", None)
    if isinstance(artifacts, PortfolioArtifacts):
        return artifacts
    raise ValueError("web batch backtest 需要显式 PortfolioArtifacts。")


def get_progress() -> dict[str, Any]:
    with _lock:
        return _progress.to_dict()


def is_running() -> bool:
    with _lock:
        return _progress.running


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

    result = {
        "module": module,
        "short_name": slug,
        "status": "failed",
        "duration_sec": 0.0,
        "cum_return": None,
        "max_drawdown": None,
        "final_net_value": None,
        "trade_count": None,
        "win_rate": None,
        "error": None,
    }

    try:
        base_cfg = get_config(reload=True)
        outcome = run_backtest_session_with_overrides(
            base_cfg,
            build_batch_run_overrides(
                module,
                output_root=strat_out,
                fast_pipeline=bool(base_cfg.run.fast_pipeline),
            ),
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
        run_result = outcome.result
        meta = dict(outcome.ctx.meta or {})
        if run_result is None:
            result["status"] = "config_failed" if str((meta.get("extra") or {}).get("reason") or "").startswith("config_validation") else "failed"
            result["error"] = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            return result
        artifacts = _require_artifacts(run_result)
        try:
            export_run(outcome.ctx.run_id, run_result=run_result)
        except Exception:
            pass
        merged_df = run_result.data

        if merged_df is not None and not merged_df.empty and "sum_net_value" in merged_df.columns:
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
            status = str((meta.get("extra") or {}).get("status") or "").strip().lower()
            if status == "failed":
                result["status"] = "failed"
                result["error"] = str((meta.get("extra") or {}).get("reason") or "backtest_failed")
            else:
                result["status"] = "no_signal"
    except Exception as e:
        result["error"] = str(e)
        result["status"] = "failed"
    finally:
        result["duration_sec"] = round(time.time() - t0, 2)

    return result


def start_backtest(modules: list[str] | None = None) -> bool:
    """
    Start a batch backtest in a background thread.
    Returns False if already running.
    """
    global _progress
    if modules is None:
        all_strats = discover_strategies()
        modules = [s["module"] for s in all_strats]

    if not modules:
        return False

    with _lock:
        if _progress.running:
            return False
        _progress.running = True
        _progress.total = len(modules)
        _progress.completed = 0
        _progress.current_module = ""
        _progress.results = []
        _progress.error = ""
        _progress.start_time = time.time()

    def _worker():
        global _progress
        output_root = _project_root / "output"
        try:
            for module in modules:
                with _lock:
                    _progress.current_module = module

                try:
                    res = _run_single_strategy(module, output_root)
                except Exception as e:
                    res = {
                        "module": module,
                        "short_name": module.split(".")[-1],
                        "status": "failed",
                        "error": str(e),
                        "duration_sec": 0.0,
                        "cum_return": None,
                        "max_drawdown": None,
                        "final_net_value": None,
                    }

                with _lock:
                    _progress.results.append(res)
                    _progress.completed += 1
        finally:
            with _lock:
                _progress.running = False
                _progress.current_module = ""

    thread = threading.Thread(target=_worker, daemon=True)
    try:
        thread.start()
    except Exception:
        with _lock:
            _progress = RunProgress()
        raise
    return True
