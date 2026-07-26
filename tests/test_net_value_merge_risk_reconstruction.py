from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.result import PositionAccountingResult
from config import get_config
from core.execution_policy import ExecutionPolicy, get_execution_policy
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from tests_support.net_value_merge import (
    make_trading_df as _make_trading_df,
    merge_options as _merge_options,
)


pytestmark = pytest.mark.integration


def test_merge_actual_trade_segment_summary_uses_pre_risk_trade_details():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    policy = get_execution_policy(cfg)
    risk_cfg_base = get_strategy_risk_config(module=strategy)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=getattr(risk_cfg_base, "enable_nv", False),
        enable_dd=getattr(risk_cfg_base, "enable_dd", False),
        warn_dd=getattr(risk_cfg_base, "warn_dd", -0.10),
        danger_dd=getattr(risk_cfg_base, "danger_dd", -0.20),
        lock_dd=getattr(risk_cfg_base, "lock_dd", -0.30),
        nv_warn=getattr(risk_cfg_base, "nv_warn", 0.9),
        nv_danger=getattr(risk_cfg_base, "nv_danger", 0.8),
        nv_clear=getattr(risk_cfg_base, "nv_clear", 0.5),
        nv_ratios=getattr(risk_cfg_base, "nv_ratios", (1.0, 0.8, 0.5, 0.3)),
        dd_ratios=getattr(risk_cfg_base, "dd_ratios", (1.0, 0.8, 0.5, 0.3)),
    )
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
    }

    processed_before_risk = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0],
            "close": [10.0, 10.5, 11.0],
            "position": [0, 1, 0],
            "net_value": [1.0, 1.05, 1.10],
            "buy_price": [float("nan"), 10.0, float("nan")],
            "sell_price": [float("nan"), float("nan"), 11.0],
            "trade_return": [float("nan"), float("nan"), 0.10],
        }
    )
    processed_after_risk = processed_before_risk.copy()
    processed_after_risk["trade_return"] = [float("nan"), float("nan"), -0.90]
    processed_after_risk["buy_price"] = [float("nan"), float("nan"), float("nan")]
    processed_after_risk["sell_price"] = [float("nan"), float("nan"), float("nan")]
    processed_after_risk["final_position_ratio"] = [1.0, 0.5, 0.5]
    processed_after_risk["equity_final"] = [1.0, 1.02, 1.01]

    engine_id = str(cfg.portfolio.engine)
    patch_target = "backtest.netvalue.merge.build_position_and_returns_close_result"
    if engine_id in {"slot", "slot_broker"}:
        patch_target = "backtest.netvalue.merge.build_position_and_returns_cash_result"
    with patch(
        patch_target,
        return_value=PositionAccountingResult(frame=processed_before_risk),
    ), patch(
        "backtest.netvalue.merge.apply_risk_control",
        return_value=processed_after_risk,
    ):
        result = merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(engine_id),
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    trades_df = result.trade_segments_df
    summary_df = result.trade_segments_summary_df
    assert trades_df is not None
    assert len(trades_df) == 1
    assert abs(float(trades_df.loc[0, "盈亏"]) - 0.10) < 1e-12
    assert summary_df is not None
    assert int(summary_df.loc[0, "实际交易段交易笔数"]) == 1
    assert abs(float(summary_df.loc[0, "实际交易段平均每笔收益率"]) - 0.10) < 1e-12


def test_merge_rebuilds_nan_daily_return_before_risk_control():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    risk_cfg_base = get_strategy_risk_config(module=strategy)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        warn_dd=getattr(risk_cfg_base, "warn_dd", -0.10),
        danger_dd=getattr(risk_cfg_base, "danger_dd", -0.20),
        lock_dd=getattr(risk_cfg_base, "lock_dd", -0.30),
        nv_warn=getattr(risk_cfg_base, "nv_warn", 0.9),
        nv_danger=getattr(risk_cfg_base, "nv_danger", 0.8),
        nv_clear=getattr(risk_cfg_base, "nv_clear", 0.5),
        nv_ratios=getattr(risk_cfg_base, "nv_ratios", (1.0, 0.8, 0.5, 0.3)),
        dd_ratios=getattr(risk_cfg_base, "dd_ratios", (1.0, 0.8, 0.5, 0.3)),
    )
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
    ]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=False),
    }
    processed_before_risk = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["AAA.SZ"] * 4,
            "open": [10.0, 10.0, 12.0, 12.0],
            "close": [10.0, 12.0, 12.5, 12.2],
            "direction": ["", "buy", "sell", ""],
            "position": [0, 1, 1, 0],
            "net_value": [1.0, 1.2, 1.25, 1.25],
            "buy_price": [float("nan"), 10.0, float("nan"), float("nan")],
            "sell_price": [float("nan"), float("nan"), float("nan"), 12.0],
            "trade_return": [float("nan"), float("nan"), float("nan"), 0.2],
            "cost_rate": [0.0, 0.0, 0.0, 0.002],
            "daily_return": [0.0, 0.2, 12.5 / 12.0 - 1.0, float("nan")],
        }
    )
    engine_id = str(cfg.portfolio.engine)
    patch_target = "backtest.netvalue.merge.build_position_and_returns_close_result"
    if engine_id in {"slot", "slot_broker"}:
        patch_target = "backtest.netvalue.merge.build_position_and_returns_cash_result"

    with patch(
        patch_target,
        return_value=PositionAccountingResult(frame=processed_before_risk),
    ):
        result = merge_net_value_result_from_trading_dfs(
            trading,
            **_merge_options(engine_id),
            trade_days=trade_days,
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    processed = result.processed_dfs["df_1_1"]
    assert processed["daily_return"].notna().all()
    assert processed["daily_return"].iloc[3] == pytest.approx((12.0 / 12.5) * (1.0 - 0.002) - 1.0)


def test_merge_preserves_explicit_trade_days_after_trailing_empty_prices():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 2,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    policy = get_execution_policy(cfg)
    risk_cfg_base = get_strategy_risk_config(module=strategy)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=False,
        enable_dd=False,
        warn_dd=getattr(risk_cfg_base, "warn_dd", -0.10),
        danger_dd=getattr(risk_cfg_base, "danger_dd", -0.20),
        lock_dd=getattr(risk_cfg_base, "lock_dd", -0.30),
        nv_warn=getattr(risk_cfg_base, "nv_warn", 0.9),
        nv_danger=getattr(risk_cfg_base, "nv_danger", 0.8),
        nv_clear=getattr(risk_cfg_base, "nv_clear", 0.5),
        nv_ratios=getattr(risk_cfg_base, "nv_ratios", (1.0, 0.8, 0.5, 0.3)),
        dd_ratios=getattr(risk_cfg_base, "dd_ratios", (1.0, 0.8, 0.5, 0.3)),
    )
    trade_days = [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
        pd.Timestamp("2024-01-04"),
        pd.Timestamp("2024-01-05"),
        pd.Timestamp("2024-01-08"),
        pd.Timestamp("2024-01-09"),
    ]
    active_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": ["AAA.SZ"] * len(trade_days),
            "open": [10.0, 10.0, 10.5, 10.8, float("nan"), float("nan")],
            "high": [10.2, 10.3, 10.7, 11.0, float("nan"), float("nan")],
            "low": [9.8, 9.9, 10.3, 10.6, float("nan"), float("nan")],
            "close": [10.0, 10.4, 10.8, 10.9, float("nan"), float("nan")],
            "direction": ["", "buy", "", "sell", "", ""],
            "volume": [1000, 1000, 1000, 1000, float("nan"), float("nan")],
        }
    )
    empty_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(trade_days),
            "stock_code": [None] * len(trade_days),
            "open": [float("nan")] * len(trade_days),
            "high": [float("nan")] * len(trade_days),
            "low": [float("nan")] * len(trade_days),
            "close": [float("nan")] * len(trade_days),
            "direction": [None] * len(trade_days),
            "volume": [float("nan")] * len(trade_days),
        }
    )

    result = merge_net_value_result_from_trading_dfs(
        {"df_1_1": active_df, "df_1_2": empty_df},
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    processed_active = result.processed_dfs["df_1_1"]
    assert pd.Timestamp(processed_active["trade_date"].iloc[-1]).normalize() == pd.Timestamp("2024-01-05")
    merged = result.merged_df
    assert merged is not None
    assert pd.to_datetime(merged["trade_date"]).tolist() == trade_days
    assert merged["avg_net_value"].iloc[-1] == pytest.approx(merged["avg_net_value"].iloc[3])


def main():
    class DummyStrategy:
        STRATEGY_META = {
            "sort_spec": ["stock_code"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
        }

    strategy = DummyStrategy()
    cfg = get_config()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")]
    trading = {
        "df_1_1": _make_trading_df(trade_days, with_dup=True),
        "df_1_2": _make_trading_df(trade_days, with_dup=False),
    }

    result = merge_net_value_result_from_trading_dfs(
        trading,
        **_merge_options(cfg.portfolio.engine),
        trade_days=trade_days,
        execution_policy=get_execution_policy(cfg),
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    out = result.merged_df

    if out is None or out.empty:
        raise AssertionError("merged net value should not be empty")
    if "avg_net_value" not in out.columns:
        raise AssertionError("avg_net_value missing")
    print("[OK] net_value_merge basic")


if __name__ == "__main__":
    main()
