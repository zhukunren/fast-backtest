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


def _set_env(sample_dir: Path) -> None:
    os.environ["LOCAL_DATA_DIR"] = str(sample_dir.resolve())
    os.environ["STRATEGY_MODULE"] = "strategies.builtin.offline_smoke"
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["COMPUTE_METRICS"] = "1"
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


@contextmanager
def _with_test_env(sample_dir: Path):
    keys = [
        "LOCAL_DATA_DIR",
        "STRATEGY_MODULE",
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
        "PYDANTIC_VALIDATE",
        "PYDANTIC_VALIDATE_SAMPLE",
    ]
    old_env = {k: os.environ.get(k) for k in keys}
    _set_env(sample_dir)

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


def main() -> int:
    tmp_root = ROOT / "output" / "_tmp_tests"
    tmp_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="offline_smoke_", dir=str(tmp_root)) as tmp_dir:
        sample_dir = Path(tmp_dir)
        _prepare_sample_data(sample_dir)
        with _with_test_env(sample_dir):
            from config import get_config
            from strategies import load_strategy
            from core.global_store import create_store
            from core.execution_policy import get_execution_policy
            from core.strategy_spec import get_strategy_risk_config, get_strategy_spec, set_strategy_module
            from backtest import run_portfolio_backtest

            cfg = get_config(reload=True)
            strategy = load_strategy(cfg.strategy.module)
            set_strategy_module(strategy)
            spec = get_strategy_spec(reload=True)
            execution_policy = get_execution_policy(cfg)
            risk_cfg = get_strategy_risk_config()

            merged = run_portfolio_backtest(
                "20250102",
                "20250331",
                trade_func=strategy.trade_function,
                store=create_store(),
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
            )

            if merged is None or merged.empty:
                print("[FAIL] offline smoke: merged_df empty")
                return 1
            if "sum_net_value" not in merged.columns:
                print("[FAIL] offline smoke: sum_net_value missing")
                return 1

            print("[OK] offline smoke passed")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
