from __future__ import annotations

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
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec, set_strategy_module
from strategies.base import BaseStrategy
from backtest.allocation.allocator import build_trade_segments
from backtest.netvalue.merge import merge_net_value_from_trading_dfs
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


def _set_env(engine: str) -> None:
    os.environ["FAST_PIPELINE"] = "1"
    os.environ["RUN_QUIET"] = "1"
    os.environ["COMPUTE_METRICS"] = "0"
    os.environ["PLOT_NET_VALUE"] = "0"
    os.environ["N_JOBS"] = "1"
    os.environ["STATE_MACHINE_JIT"] = "0"
    os.environ["NET_VALUE_JIT"] = "0"
    os.environ["CLEAR_OUTPUTS"] = "0"
    os.environ["PORTFOLIO_ENGINE"] = engine
    os.environ["PORTFOLIO_POSITION_SIZE_METHOD"] = "equal"
    os.environ["PORTFOLIO_MAX_POSITIONS"] = "1"
    os.environ["PORTFOLIO_CASH_BUFFER_PCT"] = "0"
    os.environ["PORTFOLIO_LOT_SIZE"] = "1"
    os.environ["PORTFOLIO_MAX_SINGLE_POSITION_PCT"] = "1"
    os.environ["TC_ENABLE"] = "0"
    os.environ["TC_NO_TRADE_DAY"] = "0"
    os.environ["TC_LIMIT_ENABLE"] = "0"
    os.environ["TC_VOLUME_LIMIT"] = "0"
    os.environ["TC_REQUIRE_NEXT_BAR"] = "0"
    os.environ["EXEC_BUY_TIMING"] = "next_open"
    os.environ["EXEC_SELL_TIMING"] = "signal_close"
    os.environ["EXEC_SHIFT_T1"] = "0"
    os.environ["EXEC_ALLOW_INTRADAY"] = "0"


@contextmanager
def _with_env(engine: str):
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
        "PORTFOLIO_LOT_SIZE",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT",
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
    _set_env(engine)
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


def _run_once(engine: str) -> pd.DataFrame:
    with _with_env(engine):
        store = create_store()
        strategy = DummyStrategy()
        set_strategy_module(strategy)
        cfg = get_config()
        spec = get_strategy_spec()
        policy = get_execution_policy(cfg)
        risk_cfg = get_strategy_risk_config()

        signal_df, trade_days, price_df = _build_inputs()
        store.prices.stock_data_dict["000001.SZ"] = price_df

        if engine == "broker":
            merged = run_broker_portfolio(
                signal_df=signal_df,
                trade_days=list(trade_days),
                store=store,
                cfg=cfg,
                spec=spec,
                execution_policy=policy,
            )
            return merged

        trading_dfs = build_trade_segments(
            clear_outputs=True,
            signal_df=signal_df,
            trade_days=list(trade_days),
            trade_func=strategy.trade_function,
            store=store,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
        )
        merged = merge_net_value_from_trading_dfs(
            trading_dfs,
            store=store,
            trade_days=list(trade_days),
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )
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

