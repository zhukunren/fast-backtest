from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
import pandas as pd
from tests_support import temporary_env

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import get_config
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies.base import BaseStrategy
from backtest.allocation.allocator import build_trade_segments
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.broker.runner import run_broker_portfolio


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
            "direction": ["buy"],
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


def _build_env_overrides(engine: str) -> dict[str, str]:
    return {
        "FAST_PIPELINE": "1",
        "RUN_QUIET": "1",
        "COMPUTE_METRICS": "0",
        "PLOT_NET_VALUE": "0",
        "N_JOBS": "1",
        "STATE_MACHINE_JIT": "0",
        "NET_VALUE_JIT": "0",
        "CLEAR_OUTPUTS": "0",
        "PORTFOLIO_ENGINE": engine,
        "PORTFOLIO_POSITION_SIZE_METHOD": "equal",
        "PORTFOLIO_MAX_POSITIONS": "1",
        "PORTFOLIO_CASH_BUFFER_PCT": "0",
        "PORTFOLIO_LOT_SIZE": "1",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT": "1",
        "TC_ENABLE": "0",
        "TC_NO_TRADE_DAY": "0",
        "TC_LIMIT_ENABLE": "0",
        "TC_VOLUME_LIMIT": "0",
        "TC_REQUIRE_NEXT_BAR": "0",
        "EXEC_BUY_TIMING": "next_open",
        "EXEC_SELL_TIMING": "signal_close",
        "EXEC_SHIFT_T1": "0",
        "EXEC_ALLOW_INTRADAY": "0",
    }


@contextmanager
def _with_env(engine: str):
    with temporary_env(_build_env_overrides(engine)):
        yield


def _run_once(engine: str) -> pd.DataFrame:
    with _with_env(engine):
        price_frames: dict[str, pd.DataFrame] = {}
        strategy = DummyStrategy()
        cfg = get_config()
        spec = get_strategy_spec(module=strategy)
        policy = get_execution_policy(cfg)
        risk_cfg = get_strategy_risk_config(module=strategy)

        signal_df, trade_days, price_df = _build_inputs()
        price_frames["000001.SZ"] = price_df

        if engine == "broker":
            result = run_broker_portfolio(
                signal_df=signal_df,
                trade_days=list(trade_days),
                price_frames=price_frames,
                cfg=cfg,
                spec=spec,
                execution_policy=policy,
            )
            return result.merged_df

        trading_dfs = build_trade_segments(
            signal_df=signal_df,
            trade_days=list(trade_days),
            trade_func=strategy.trade_function,
            price_frames=price_frames,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )
        merged = merge_net_value_result_from_trading_dfs(
            trading_dfs.trading_dfs,
            accounting_mode="cash" if engine in {"slot", "slot_broker"} else "close",
            collect_ledger_artifacts=engine == "slot_broker",
            trade_days=list(trade_days),
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        ).merged_df
        return merged


def test_legacy_slot_preserve_full_trade_window_dates():
    _signal_df, trade_days, _price_df = _build_inputs()
    expected_dates = list(pd.to_datetime(trade_days))

    legacy = _run_once("legacy")
    slot = _run_once("slot")

    assert pd.to_datetime(legacy["trade_date"]).tolist() == expected_dates
    assert pd.to_datetime(slot["trade_date"]).tolist() == expected_dates


def test_cross_engine_final_net_value_consistency():
    legacy = _run_once("legacy")
    slot = _run_once("slot")
    broker = _run_once("broker")

    lv = float(legacy["sum_net_value"].iloc[-1])
    sv = float(slot["sum_net_value"].iloc[-1])
    bv = float(broker["sum_net_value"].iloc[-1])
    assert abs(lv - sv) <= 1e-6
    assert bv + 1e-6 >= lv


def main() -> int:
    results = {}
    for engine in ["legacy", "slot", "broker"]:
        a = _run_once(engine)
        b = _run_once(engine)
        if "sum_net_value" not in a.columns:
            print(f"[FAIL] {engine} sum_net_value missing")
            return 1
        if not a.equals(b):
            print(f"[FAIL] {engine} merged_net_value is not deterministic")
            return 1
        results[engine] = a

    print("[OK] end-to-end consistency (legacy/slot/broker)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

