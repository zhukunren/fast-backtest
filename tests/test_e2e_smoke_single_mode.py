from __future__ import annotations

import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _prepare_sample_data(sample_dir: Path) -> None:
    prices_dir = sample_dir / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)

    trade_days = pd.bdate_range("2025-01-02", "2025-01-31")
    x = np.arange(len(trade_days), dtype=float)

    stock_code = "300001.SZ"
    close = 12.0 + 0.1 * x + 0.5 * np.sin(x / 2.0)
    open_ = close * (1.0 + 0.001 * np.cos(x / 3.0))
    high = np.maximum(open_, close) * 1.01
    low = np.minimum(open_, close) * 0.99
    volume = 1_000_000 + (x.astype(int) % 10) * 10_000

    pd.DataFrame(
        {
            "trade_date": trade_days.strftime("%Y%m%d"),
            "stock_code": stock_code,
            "open": open_.round(4),
            "high": high.round(4),
            "low": low.round(4),
            "close": close.round(4),
            "volume": volume.astype(int),
        }
    ).to_csv(prices_dir / f"{stock_code}.csv", index=False)

    pd.DataFrame({"stock_code": [stock_code], "stock_name": ["SMOKE_SINGLE"]}).to_csv(
        sample_dir / "stock_basic.csv",
        index=False,
    )
    pd.DataFrame({"cal_date": trade_days.strftime("%Y%m%d")}).to_csv(
        sample_dir / "trade_calendar.csv",
        index=False,
    )


@contextmanager
def _with_env(sample_dir: Path):
    keys = [
        "LOCAL_DATA_DIR",
        "STRATEGY_MODULE",
        "RUN_MODE",
        "DEFAULT_STOCK_CODE",
        "FAST_PIPELINE",
        "COMPUTE_METRICS",
        "PLOT_NET_VALUE",
        "CLEAR_OUTPUTS",
        "CLEAR_ALL_TABLES",
        "STATE_MACHINE_JIT",
        "NET_VALUE_JIT",
        "N_JOBS",
        "OFFSET_DAYS",
        "CHECK_TRADE_CALENDAR",
        "PORTFOLIO_ENGINE",
        "RUN_QUIET",
    ]
    old_env = {k: os.environ.get(k) for k in keys}
    os.environ["LOCAL_DATA_DIR"] = str(sample_dir.resolve())
    os.environ["STRATEGY_MODULE"] = "strategies.builtin.offline_smoke"
    os.environ["RUN_MODE"] = "single"
    os.environ["DEFAULT_STOCK_CODE"] = "300001.SZ"
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["COMPUTE_METRICS"] = "1"
    os.environ["PLOT_NET_VALUE"] = "0"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["CLEAR_ALL_TABLES"] = "0"
    os.environ["STATE_MACHINE_JIT"] = "0"
    os.environ["NET_VALUE_JIT"] = "0"
    os.environ["N_JOBS"] = "1"
    os.environ["OFFSET_DAYS"] = "0"
    os.environ["CHECK_TRADE_CALENDAR"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = "legacy"
    os.environ["RUN_QUIET"] = "1"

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


def test_e2e_smoke_single_mode_runs_full_pipeline():
    tmp_root = ROOT / "output" / "_tmp_tests"
    tmp_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="e2e_single_", dir=str(tmp_root)) as tmp_dir:
        sample_dir = Path(tmp_dir)
        _prepare_sample_data(sample_dir)

        with _with_env(sample_dir):
            from backtest import run_portfolio_backtest
            from config import get_config
            from core.execution_policy import get_execution_policy
            from core.global_store import create_store
            from core.strategy_spec import get_strategy_risk_config, get_strategy_spec, set_strategy_module
            from strategies import load_strategy

            cfg = get_config(reload=True)
            strategy = load_strategy(cfg.strategy.module)
            set_strategy_module(strategy)
            spec = get_strategy_spec(reload=True)
            execution_policy = get_execution_policy(cfg)
            risk_cfg = get_strategy_risk_config()

            merged_df = run_portfolio_backtest(
                "20250102",
                "20250131",
                trade_func=strategy.trade_function,
                store=create_store(),
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
            )

            assert isinstance(merged_df, pd.DataFrame)
            assert not merged_df.empty
            assert "sum_net_value" in merged_df.columns
            assert "trade_date" in merged_df.columns
