import sys
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import pytest
from tests_support import temporary_env

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_spec
from strategies.base import BaseStrategy
from backtest.broker.runner import run_broker_portfolio


pytestmark = pytest.mark.integration


class DummyStrategy(BaseStrategy):
    STRATEGY_META = {
        "sort_spec": ["-score"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
        "top_n": 1,
    }

    def trade_function(self, df):
        return df


def _build_env_overrides() -> dict[str, str]:
    return {
        "FAST_PIPELINE": "1",
        "RUN_QUIET": "1",
        "COMPUTE_METRICS": "0",
        "PLOT_NET_VALUE": "0",
        "N_JOBS": "1",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_ENGINE": "broker",
        "PORTFOLIO_POSITION_SIZE_METHOD": "equal_weight",
        "PORTFOLIO_MAX_POSITIONS": "1",
        "PORTFOLIO_CASH_BUFFER_PCT": "0",
        "PORTFOLIO_INITIAL_CAPITAL": "1000",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "PORTFOLIO_MAX_GROSS_EXPOSURE": "1",
        "PORTFOLIO_ALLOW_PARTIAL_FILL": "1",
        "PORTFOLIO_LOT_SIZE": "1",
        "TC_ENABLE": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "TC_REQUIRE_NEXT_BAR": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "next_open",
        "EXEC_SHIFT_T1": "0",
        "EXEC_ALLOW_INTRADAY": "0",
    }


@contextmanager
def _with_env():
    with temporary_env(_build_env_overrides()):
        yield


def test_broker_rebuy_after_sell_same_day() -> None:
    with _with_env():
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = DummyStrategy()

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

        price_frames["000001.SZ"] = price_a
        price_frames["000002.SZ"] = price_b
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)

        result = run_broker_portfolio(
            signal_df,
            trade_days,
            price_frames=price_frames,
            logger=None,
            cfg=cfg,
            spec=spec,
            execution_policy=policy,
        )

        fills = result.fills_df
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

