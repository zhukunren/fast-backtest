from __future__ import annotations

import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _set_env():
    sample_dir = ROOT / "data" / "sample"
    os.environ["LOCAL_DATA_DIR"] = str(sample_dir)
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


def main() -> int:
    _set_env()

    from config import get_config
    from strategies import load_strategy
    from core import set_strategy_module, create_store
    from backtest import run_portfolio_backtest

    cfg = get_config(reload=True)
    strategy = load_strategy(cfg.strategy.module)
    set_strategy_module(strategy)

    merged = run_portfolio_backtest(
        "20250102",
        "20250331",
        trade_func=strategy.trade_function,
        fast_pipeline=True,
        store=create_store(),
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
