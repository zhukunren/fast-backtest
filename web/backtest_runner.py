"""
Background backtest runner for the web dashboard.

Runs strategies sequentially in a background thread, caching results in run_meta.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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


def _save_env_override(saved: dict[str, str | None], key: str, value: str) -> None:
    if key not in saved:
        saved[key] = os.environ.get(key)
    os.environ[key] = value


def _apply_web_run_env_defaults(saved: dict[str, str | None]) -> None:
    _save_env_override(saved, "RUN_QUIET", "1")
    _save_env_override(saved, "FAST_PIPELINE", os.environ.get("FAST_PIPELINE", "1"))
    _save_env_override(saved, "PLOT_NET_VALUE", "0")


def get_progress() -> dict[str, Any]:
    with _lock:
        return _progress.to_dict()


def is_running() -> bool:
    with _lock:
        return _progress.running


def discover_strategies() -> list[dict[str, str]]:
    """Discover all strategy files from builtin + generated + custom + qualified_functions."""
    strategies = []
    dirs = [
        ("strategies.builtin", _project_root / "strategies" / "builtin"),
        ("strategies.generated", _project_root / "strategies" / "generated"),
        ("strategies.custom", _project_root / "strategies" / "custom"),
        ("qualified_functions", _project_root / "qualified_functions"),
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
    from config import get_config
    from core.config_validator import validate_config
    from core.execution_policy import get_execution_policy
    from core.global_store import clear_memory_outputs, create_store
    from core.run_logger import get_run_logger
    from core.run_metadata import (
        build_run_metadata,
        create_run_id,
        write_run_metadata,
    )
    from core.strategy_runtime import clear_loaded_strategy_cache
    from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
    from backtest import run_portfolio_backtest
    from backtest.metrics import compute_max_drawdown
    from strategies import load_strategy
    from strategies.strategy_utils import clear_timing_cache

    t0 = time.time()
    slug = module.split(".")[-1]

    # Set env for this strategy
    saved_env: dict[str, str | None] = {}
    _save_env_override(saved_env, "STRATEGY_MODULE", module)
    _apply_web_run_env_defaults(saved_env)

    # Use per-strategy output dirs to avoid collisions
    strat_out = output_root / "multi_strategy" / slug
    strat_out.mkdir(parents=True, exist_ok=True)
    _save_env_override(saved_env, "SIGNAL_DATA_DIR", str(strat_out / "signal_data"))
    _save_env_override(saved_env, "RETURN_DATE_DIR", str(strat_out / "return_date"))
    _save_env_override(
        saved_env,
        "RETURN_DATE_WITH_RETURNS_DIR",
        str(strat_out / "return_date_with_returns"),
    )
    _save_env_override(
        saved_env,
        "NET_VALUE_UNIQUE_DATE_DIR",
        str(strat_out / "net_value_unique_date"),
    )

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
        clear_loaded_strategy_cache()
        clear_timing_cache()

        cfg = get_config(reload=True)
        run_id = create_run_id()
        store = create_store()
        cfg_output_root = Path(cfg.paths.signal_data).parent
        run_meta_dir = cfg_output_root / "run_meta"
        logger = get_run_logger(run_id, cfg_output_root / "logs")

        policy = None
        try:
            policy = get_execution_policy(cfg)
        except Exception:
            pass

        errors, _ = validate_config(cfg)
        if errors:
            result["error"] = "; ".join(errors)
            result["status"] = "config_failed"
            return result

        strategy = load_strategy(module)
        spec = get_strategy_spec(module=strategy)
        risk_cfg = get_strategy_risk_config(module=strategy)

        meta = build_run_metadata(
            cfg,
            run_id=run_id,
            start_time=cfg.backtest.start_time,
            end_time=cfg.backtest.end_time,
            fast_pipeline=cfg.run.fast_pipeline,
            strategy_module=module,
            strategy_meta=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
            extra={"status": "running"},
        )
        write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")

        merged_df = run_portfolio_backtest(
            cfg.backtest.start_time,
            cfg.backtest.end_time,
            trade_func=strategy.trade_function,
            logger=logger,
            run_id=run_id,
            store=store,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
            risk_cfg=risk_cfg,
            strategy=strategy,
        )

        if merged_df is not None and not merged_df.empty and "sum_net_value" in merged_df.columns:
            final_nv = float(merged_df["sum_net_value"].iloc[-1])
            cum_ret = final_nv - 1
            max_dd = float(compute_max_drawdown(merged_df["sum_net_value"]))
            result.update({
                "status": "completed",
                "cum_return": cum_ret,
                "max_drawdown": max_dd,
                "final_net_value": final_nv,
            })
            meta["result"] = {
                "final_net_value": final_nv,
                "cum_return": cum_ret,
                "max_drawdown": max_dd,
            }
        else:
            result["status"] = "no_signal"

        meta["duration_sec"] = float(time.time() - t0)
        meta["extra"]["status"] = result["status"]
        write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")

        # Export web data
        try:
            from web.exporter import export_run
            export_run(store, run_id)
        except Exception:
            pass

        clear_memory_outputs(store=store)

    except Exception as e:
        result["error"] = str(e)
        result["status"] = "failed"
    finally:
        result["duration_sec"] = round(time.time() - t0, 2)
        for key, old_val in saved_env.items():
            if old_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_val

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
