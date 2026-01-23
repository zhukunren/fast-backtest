from __future__ import annotations

import json
import os
import platform
import sys
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


_SENSITIVE_ENV_KEYS = {
    "MYSQL_PASSWORD",
    "QWEN_API_KEY",
    "TUSHARE_TOKEN",
    "TS_TOKEN",
    "AI_API_KEY",
    "OPENAI_API_KEY",
}


def create_run_id() -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{ts}_{os.getpid()}"


def _safe_env_snapshot(keys: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in keys:
        if key not in os.environ:
            continue
        if key in _SENSITIVE_ENV_KEYS:
            out[key] = "<set>"
        else:
            out[key] = os.environ.get(key, "")
    return out


def _config_snapshot(cfg) -> dict[str, Any]:
    paths = {
        "repo_root": str(cfg.paths.repo_root),
        "data_root": str(cfg.paths.data_root),
        "signal_data": str(cfg.paths.signal_data),
        "stock_data": str(cfg.paths.stock_data),
        "trade_data": str(cfg.paths.trade_data),
        "return_date": str(cfg.paths.return_date),
        "return_date_with_returns": str(cfg.paths.return_date_with_returns),
        "net_value_unique_date": str(cfg.paths.net_value_unique_date),
    }
    backtest = {
        "default_stock_code": cfg.backtest.default_stock_code,
        "start_time": cfg.backtest.start_time,
        "end_time": cfg.backtest.end_time,
        "lookback_days": cfg.backtest.lookback_days,
        "universe_prefixes": list(cfg.backtest.universe_prefixes),
        "exclude_bj": cfg.backtest.exclude_bj,
        "exclude_st": cfg.backtest.exclude_st,
    }
    run = {
        "clear_outputs": cfg.run.clear_outputs,
        "clear_all_tables": cfg.run.clear_all_tables,
        "run_backtest": cfg.run.run_backtest,
        "plot_net_value": cfg.run.plot_net_value,
        "compute_metrics": cfg.run.compute_metrics,
        "fast_pipeline": cfg.run.fast_pipeline,
        "build_trade_segments": cfg.run.build_trade_segments,
        "profile_timing": getattr(cfg.run, "profile_timing", False),
    }
    joblib_cfg = {
        "n_jobs": cfg.joblib.n_jobs,
        "batch_size": cfg.joblib.batch_size,
    }
    performance = {
        "price_cache_size": cfg.performance.price_cache_size,
        "use_stock_list_cache": cfg.performance.use_stock_list_cache,
        "refresh_stock_list_cache": cfg.performance.refresh_stock_list_cache,
        "debug_stock_list": cfg.performance.debug_stock_list,
        "state_machine_jit": getattr(cfg.performance, "state_machine_jit", None),
        "net_value_jit": getattr(cfg.performance, "net_value_jit", None),
        "use_ohlcv_cache": getattr(cfg.performance, "use_ohlcv_cache", None),
        "ohlcv_cache_format": getattr(cfg.performance, "ohlcv_cache_format", None),
        "ohlcv_cache_dir": getattr(cfg.performance, "ohlcv_cache_dir", None),
        "ohlcv_cache_force_refresh": getattr(cfg.performance, "ohlcv_cache_force_refresh", None),
    }
    strategy = {"module": cfg.strategy.module}
    mysql = {
        "host": cfg.mysql.host,
        "port": cfg.mysql.port,
        "charset": cfg.mysql.charset,
        "stock_db": cfg.mysql.stock_db,
        "index_db": cfg.mysql.index_db,
        "driver": getattr(cfg.mysql, "driver", None),
    }
    ai = {
        "provider": cfg.ai.provider,
        "model": cfg.ai.model,
        "base_url": cfg.ai.base_url,
        "temperature": cfg.ai.temperature,
        "max_tokens": cfg.ai.max_tokens,
        "timeout_sec": cfg.ai.timeout_sec,
        "max_iters": cfg.ai.max_iters,
        "output_dir": cfg.ai.output_dir,
        "promote_on_success": cfg.ai.promote_on_success,
    }
    return {
        "paths": paths,
        "backtest": backtest,
        "run": run,
        "joblib": joblib_cfg,
        "performance": performance,
        "strategy": strategy,
        "mysql": mysql,
        "ai": ai,
    }


def _version_snapshot() -> dict[str, Any]:
    versions = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }
    try:
        import numpy as np

        versions["numpy"] = np.__version__
    except Exception:
        pass
    try:
        import pandas as pd

        versions["pandas"] = pd.__version__
    except Exception:
        pass
    try:
        import joblib

        versions["joblib"] = joblib.__version__
    except Exception:
        pass
    return versions


def build_run_metadata(
    cfg,
    *,
    run_id: str,
    start_time: str | None = None,
    end_time: str | None = None,
    fast_pipeline: bool | None = None,
    strategy_module: str | None = None,
    strategy_meta: Any | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    env_keys = [
        "STRATEGY_MODULE",
        "FAST_PIPELINE",
        "CLEAR_OUTPUTS",
        "CLEAR_ALL_TABLES",
        "COMPUTE_METRICS",
        "PROFILE_TIMING",
        "PRICE_CACHE_SIZE",
        "STATE_MACHINE_JIT",
        "AI_OUTPUT_DIR",
        "AI_MODEL",
        "AI_TEMPERATURE",
        "AI_MAX_TOKENS",
        "AI_MAX_ITERS",
        "AI_TIMEOUT_SEC",
        "TUSHARE_TOKEN",
        "TS_TOKEN",
        "QWEN_API_KEY",
    ]

    meta = {
        "run_id": run_id,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "strategy_module": strategy_module,
        "strategy_meta": asdict(strategy_meta) if is_dataclass(strategy_meta) else strategy_meta,
        "backtest": {
            "start_time": start_time,
            "end_time": end_time,
            "fast_pipeline": fast_pipeline,
        },
        "config": _config_snapshot(cfg),
        "env_overrides": _safe_env_snapshot(env_keys),
        "versions": _version_snapshot(),
    }
    if extra:
        meta["extra"] = extra
    return meta


def write_run_metadata(output_dir: Path, metadata: dict[str, Any], *, filename: str = "run_meta.json") -> Path:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    payload = json.dumps(metadata, ensure_ascii=True, indent=2)
    path.write_text(payload, encoding="utf-8")
    return path
