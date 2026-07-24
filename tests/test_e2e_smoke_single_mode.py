from __future__ import annotations

import shutil
import sys
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from tests_support import build_price_frame, temporary_env, write_local_market_dataset

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = [pytest.mark.e2e, pytest.mark.slow]


def _prepare_sample_data(sample_dir: Path) -> None:
    trade_days = pd.bdate_range("2025-01-02", "2025-01-31")
    x = np.arange(len(trade_days), dtype=float)

    stock_code = "300001.SZ"
    close = 12.0 + 0.1 * x + 0.5 * np.sin(x / 2.0)
    open_ = close * (1.0 + 0.001 * np.cos(x / 3.0))
    high = np.maximum(open_, close) * 1.01
    low = np.minimum(open_, close) * 0.99
    volume = 1_000_000 + (x.astype(int) % 10) * 10_000

    price_df = build_price_frame(
        trade_days,
        stock_code=stock_code,
        open_=open_.round(4),
        high=high.round(4),
        low=low.round(4),
        close=close.round(4),
        volume=volume.astype(int),
    )
    write_local_market_dataset(
        sample_dir,
        price_frames={stock_code: price_df},
        stock_rows=[{"stock_code": stock_code, "stock_name": "SMOKE_SINGLE"}],
        trade_days=trade_days,
    )


@contextmanager
def _with_env(sample_dir: Path):
    output_root = (sample_dir / "output").resolve()
    with temporary_env(
        {
            "LOCAL_DATA_DIR": str(sample_dir.resolve()),
            "SIGNAL_DATA_DIR": str(output_root / "signal_data"),
            "STOCK_DATA_DIR": str(output_root / "stock_data"),
            "TRADE_DATA_DIR": str(output_root / "trade_data"),
            "RETURN_DATE_DIR": str(output_root / "return_date"),
            "RETURN_DATE_WITH_RETURNS_DIR": str(output_root / "return_date_with_returns"),
            "NET_VALUE_UNIQUE_DATE_DIR": str(output_root / "net_value_unique_date"),
            "STRATEGY_MODULE": "strategy_library.builtin.offline_smoke",
            "RUN_MODE": "single",
            "DEFAULT_STOCK_CODE": "300001.SZ",
            "FAST_PIPELINE": "0",
            "COMPUTE_METRICS": "1",
            "PLOT_NET_VALUE": "0",
            "CLEAR_OUTPUTS": "0",
            "CLEAR_ALL_TABLES": "0",
            "STATE_MACHINE_JIT": "0",
            "NET_VALUE_JIT": "0",
            "N_JOBS": "1",
            "OFFSET_DAYS": "0",
            "CHECK_TRADE_CALENDAR": "0",
            "PORTFOLIO_ENGINE": "legacy",
            "RUN_QUIET": "1",
        }
    ):
        yield


def test_e2e_smoke_single_mode_runs_full_pipeline(tmp_path: Path):
    sample_dir = tmp_path / "e2e_single_sample"
    if sample_dir.exists():
        shutil.rmtree(sample_dir, ignore_errors=True)
    try:
        _prepare_sample_data(sample_dir)

        with _with_env(sample_dir):
            from backtest.orchestration import run_backtest
            from backtest.artifacts import resolve_current_generation
            from backtest.result import SinglePayload
            from config import apply_config_overrides, get_config
            from core.execution_policy import get_execution_policy
            from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
            from strategies import load_strategy

            cfg = apply_config_overrides(
                get_config(reload=True),
                {"mysql.daily_fields": ()},
            )
            strategy = load_strategy(cfg.strategy.module)
            spec = get_strategy_spec(module=strategy)
            execution_policy = get_execution_policy(cfg)
            risk_cfg = get_strategy_risk_config(module=strategy)

            result = run_backtest(
                "20250102",
                "20250131",
                trade_func=strategy.trade_function,
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                strategy=strategy,
            )
            payload = result.payload
            merged_df = payload.frame if isinstance(payload, SinglePayload) else None

            assert isinstance(merged_df, pd.DataFrame)
            assert not merged_df.empty
            assert "sum_net_value" in merged_df.columns
            assert "trade_date" in merged_df.columns
            generation = resolve_current_generation(Path(cfg.paths.signal_data).parent)
            assert generation.generation_id == result.identity.run_id
            assert generation.paths_for_catalog("single_signal")
            assert generation.paths_for_catalog("single_price")
            assert generation.paths_for_catalog("single_trades")
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)
