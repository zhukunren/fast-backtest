import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config
from core.global_store import create_store
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_spec, set_strategy_module
from strategies.base import BaseStrategy
from backtest.broker.runner import run_broker_portfolio


class DummyStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "top_n": 1,
    }

    def trade_function(self, df):
        return df


def _set_env() -> None:
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["COMPUTE_METRICS"] = "0"
    os.environ["PLOT_NET_VALUE"] = "0"
    os.environ["N_JOBS"] = "1"
    os.environ["STATE_MACHINE_JIT"] = "0"
    os.environ["NET_VALUE_JIT"] = "0"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = "broker"
    os.environ["PORTFOLIO_POSITION_SIZE_METHOD"] = "equal_weight"
    os.environ["PORTFOLIO_MAX_POSITIONS"] = "1"
    os.environ["PORTFOLIO_CASH_BUFFER_PCT"] = "0"
    os.environ["PORTFOLIO_INITIAL_CAPITAL"] = "1000"
    os.environ["PORTFOLIO_MAX_SINGLE_POSITION_PCT"] = "1"
    os.environ["PORTFOLIO_MAX_GROSS_EXPOSURE"] = "1"
    os.environ["PORTFOLIO_ALLOW_PARTIAL_FILL"] = "1"
    os.environ["PORTFOLIO_LOT_SIZE"] = "1"
    os.environ["TC_ENABLE"] = "0"
    os.environ["TC_NO_TRADE_DAY"] = "0"
    os.environ["TC_LIMIT_ENABLE"] = "0"
    os.environ["TC_VOLUME_LIMIT"] = "0"
    os.environ["TC_REQUIRE_NEXT_BAR"] = "0"
    os.environ["EXEC_BUY_TIMING"] = "next_open"
    os.environ["EXEC_SELL_TIMING"] = "next_open"
    os.environ["EXEC_SHIFT_T1"] = "0"
    os.environ["EXEC_ALLOW_INTRADAY"] = "0"


@contextmanager
def _with_env():
    keys = [
        "FAST_PIPELINE",
        "RUN_QUIET",
        "COMPUTE_METRICS",
        "PLOT_NET_VALUE",
        "N_JOBS",
        "STATE_MACHINE_JIT",
        "NET_VALUE_JIT",
        "CLEAR_OUTPUTS",
        "PORTFOLIO_ENGINE",
        "PORTFOLIO_POSITION_SIZE_METHOD",
        "PORTFOLIO_MAX_POSITIONS",
        "PORTFOLIO_CASH_BUFFER_PCT",
        "PORTFOLIO_INITIAL_CAPITAL",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT",
        "PORTFOLIO_MAX_GROSS_EXPOSURE",
        "PORTFOLIO_ALLOW_PARTIAL_FILL",
        "PORTFOLIO_LOT_SIZE",
        "TC_ENABLE",
        "TC_NO_TRADE_DAY",
        "TC_LIMIT_ENABLE",
        "TC_VOLUME_LIMIT",
        "TC_REQUIRE_NEXT_BAR",
        "EXEC_BUY_TIMING",
        "EXEC_SELL_TIMING",
        "EXEC_SHIFT_T1",
        "EXEC_ALLOW_INTRADAY",
    ]
    old_env = {k: os.environ.get(k) for k in keys}
    _set_env()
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


def test_broker_rebuy_after_sell_same_day() -> None:
    with _with_env():
        store = create_store()
        set_strategy_module(DummyStrategy())

        d0 = pd.Timestamp("2024-01-02")
        d1 = pd.Timestamp("2024-01-03")
        d2 = pd.Timestamp("2024-01-04")
        trade_days = [d0, d1, d2]

        signal_df = pd.DataFrame(
            {
                "trade_date": [d0, d1],
                "stock_code": ["000001.SZ", "000002.SZ"],
                "score": [1.0, 1.0],
                "direction": ["buy", "buy"],
            }
        )

        price_a = pd.DataFrame(
            {
                "trade_date": [d0, d1, d2],
                "stock_code": ["000001.SZ"] * 3,
                "open": [100.0, 100.0, 100.0],
                "close": [100.0, 100.0, 100.0],
                "high": [100.0, 100.0, 100.0],
                "low": [100.0, 100.0, 100.0],
                "direction": ["buy", "sell", ""],
            }
        )
        price_b = pd.DataFrame(
            {
                "trade_date": [d0, d1, d2],
                "stock_code": ["000002.SZ"] * 3,
                "open": [100.0, 100.0, 100.0],
                "close": [100.0, 100.0, 100.0],
                "high": [100.0, 100.0, 100.0],
                "low": [100.0, 100.0, 100.0],
                "direction": ["", "buy", "sell"],
            }
        )

        store.prices.stock_data_dict["000001.SZ"] = price_a
        store.prices.stock_data_dict["000002.SZ"] = price_b
        cfg = get_config()
        spec = get_strategy_spec()
        policy = get_execution_policy(cfg)

        run_broker_portfolio(
            signal_df,
            trade_days,
            store=store,
            logger=None,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
        )

        fills = store.portfolio.portfolio_fills_df
        assert fills is not None and not fills.empty, "expected broker fills"
        buys = fills.loc[fills["side"] == "buy", "stock_code"].astype(str).tolist()
        assert "000002.SZ" in buys, "expected rebuy after same-day sell"


def main() -> int:
    try:
        test_broker_rebuy_after_sell_same_day()
        print("[OK] broker same-day rebuy")
        return 0
    except AssertionError as exc:
        print(f"[FAIL] broker same-day rebuy: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

