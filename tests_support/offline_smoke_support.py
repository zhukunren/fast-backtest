from __future__ import annotations

import os
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, slots=True)
class OfflineSmokeRun:
    result: object


def prepare_sample_data(sample_dir: Path) -> None:
    prices_dir = sample_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)

    trade_days = pd.bdate_range("2025-01-02", "2025-03-31")
    x = np.arange(len(trade_days), dtype=float)

    stock_code = "300001.SZ"
    close = 12.0 + 0.06 * x + 0.8 * np.sin(x / 2.5)
    open_ = close * (1.0 + 0.0015 * np.cos(x / 3.0))
    high = np.maximum(open_, close) * 1.01
    low = np.minimum(open_, close) * 0.99
    volume = 1_000_000 + (x.astype(int) % 12) * 12_000

    price_df = pd.DataFrame(
        {
            "trade_date": trade_days.strftime("%Y%m%d"),
            "stock_code": stock_code,
            "open": open_.round(4),
            "high": high.round(4),
            "low": low.round(4),
            "close": close.round(4),
            "volume": volume.astype(int),
        }
    )
    price_df.to_csv(prices_dir / f"{stock_code}.csv", index=False)

    stock_basic_df = pd.DataFrame(
        {
            "stock_code": [stock_code],
            "stock_name": ["OFFLINE_SMOKE"],
        }
    )
    stock_basic_df.to_csv(sample_dir / "stock_basic.csv", index=False)

    trade_cal_df = pd.DataFrame(
        {
            "cal_date": trade_days.strftime("%Y%m%d"),
        }
    )
    trade_cal_df.to_csv(sample_dir / "trade_calendar.csv", index=False)


def _set_env(sample_dir: Path, *, profile_timing: bool = False) -> None:
    os.environ["LOCAL_DATA_DIR"] = str(sample_dir.resolve())
    os.environ["STRATEGY_MODULE"] = "strategies.builtin.offline_smoke"
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["COMPUTE_METRICS"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["PROFILE_TIMING"] = "1" if profile_timing else "0"
    os.environ["PLOT_NET_VALUE"] = "0"
    os.environ["CLEAR_OUTPUTS"] = "1"
    os.environ["CLEAR_ALL_TABLES"] = "0"
    os.environ["STATE_MACHINE_JIT"] = "0"
    os.environ["NET_VALUE_JIT"] = "0"
    os.environ["N_JOBS"] = "1"
    os.environ["OFFSET_DAYS"] = "0"
    os.environ["CHECK_TRADE_CALENDAR"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = "legacy"
    os.environ["PYDANTIC_VALIDATE"] = "1"
    os.environ["PYDANTIC_VALIDATE_SAMPLE"] = "50"


def resolve_tmp_root() -> Path:
    override = str(os.environ.get("OFFLINE_SMOKE_TMP_ROOT") or "").strip()
    tmp_root = Path(override) if override else ROOT / "_pytest_tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    return tmp_root


@contextmanager
def with_test_env(sample_dir: Path, *, profile_timing: bool = False):
    keys = [
        "LOCAL_DATA_DIR",
        "STRATEGY_MODULE",
        "FAST_PIPELINE",
        "COMPUTE_METRICS",
        "RUN_QUIET",
        "PROFILE_TIMING",
        "PLOT_NET_VALUE",
        "CLEAR_OUTPUTS",
        "CLEAR_ALL_TABLES",
        "STATE_MACHINE_JIT",
        "NET_VALUE_JIT",
        "N_JOBS",
        "OFFSET_DAYS",
        "CHECK_TRADE_CALENDAR",
        "PORTFOLIO_ENGINE",
        "PYDANTIC_VALIDATE",
        "PYDANTIC_VALIDATE_SAMPLE",
    ]
    old_env = {k: os.environ.get(k) for k in keys}
    _set_env(sample_dir, profile_timing=profile_timing)

    from config import get_config

    get_config(reload=True)
    try:
        yield
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_config(reload=True)


def run_offline_smoke_backtest(*, profile_timing: bool = False) -> OfflineSmokeRun:
    sample_dir = resolve_tmp_root() / f"offline_smoke_{uuid4().hex}"
    sample_dir.mkdir(parents=True, exist_ok=False)
    try:
        prepare_sample_data(sample_dir)
        with with_test_env(sample_dir, profile_timing=profile_timing):
            from backtest.portfolio_runner import run_portfolio_backtest_result
            from config import get_config
            from core.execution_policy import get_execution_policy
            from core.runtime_reset import reset_runtime_state
            from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
            from strategies import load_strategy

            cfg = get_config(reload=True)
            reset_runtime_state(clear_strategy_cache=True)
            strategy = load_strategy(cfg.strategy.module)
            spec = get_strategy_spec(module=strategy)
            execution_policy = get_execution_policy(cfg)
            risk_cfg = get_strategy_risk_config(module=strategy)
            result = run_portfolio_backtest_result(
                "20250102",
                "20250331",
                trade_func=strategy.trade_function,
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                strategy=strategy,
            )
            return OfflineSmokeRun(result=result)
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)
