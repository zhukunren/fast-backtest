from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config
from core import create_store, set_strategy_module
from strategies.base import BaseStrategy
from backtest.trading_processor import save_paper_trading_data
from backtest.net_value_processor import merge_net_value_from_trading_dfs


class DummyStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }

    def trade_function(self, df):
        return df


def _build_inputs():
    trade_days = pd.date_range("2024-01-02", periods=3, freq="D")
    signal_df = pd.DataFrame(
        {
            "trade_date": [trade_days[0]],
            "stock_code": ["000001.SZ"],
            "score": [1.0],
        }
    )
    price_df = pd.DataFrame(
        {
            "trade_date": trade_days,
            "stock_code": ["000001.SZ"] * len(trade_days),
            "open": [10.0, 11.0, 12.0],
            "close": [11.0, 12.0, 13.0],
            "high": [11.5, 12.5, 13.5],
            "low": [9.5, 10.5, 11.5],
            "direction": ["buy", "sell", ""],
        }
    )
    return signal_df, trade_days, price_df


def _run_once() -> pd.DataFrame:
    os.environ["FAST_PIPELINE"] = "1"
    get_config(reload=True)

    store = create_store()
    strategy = DummyStrategy()
    set_strategy_module(strategy)

    signal_df, trade_days, price_df = _build_inputs()
    store.stock_data_dict["000001.SZ"] = price_df

    trading_dfs = save_paper_trading_data(
        clear_outputs=True,
        write_files=False,
        signal_df=signal_df,
        trade_days=list(trade_days),
        trade_func=strategy.trade_function,
        store=store,
    )
    merged = merge_net_value_from_trading_dfs(trading_dfs, write_file=False, store=store)
    return merged


def main() -> int:
    a = _run_once()
    b = _run_once()

    if not a.equals(b):
        print("[FAIL] merged_net_value is not deterministic")
        return 1
    if "sum_net_value" not in a.columns:
        print("[FAIL] sum_net_value missing")
        return 1

    print("[OK] end-to-end consistency")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
