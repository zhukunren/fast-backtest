from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.evaluation.assess import build_assess_summary_from_segments
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.positions import build_position_and_returns_cash_result
from backtest.netvalue.result import PositionAccountingResult
from backtest.slot_broker import _build_slot_snapshot_by_date
from core.contracts.execution import ExecutionPolicy, get_execution_policy
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests.support.backtest_execution import build_test_context
from tests.support.slot_broker_engine import DummyStrategy
from tests.support.slot_broker_engine import make_processed_df as _make_processed_df
from tests.support.slot_broker_engine import make_slot_broker_cfg as _make_slot_broker_cfg
from tests.support.slot_broker_engine import make_slot_like_cfg as _make_slot_like_cfg
from tests.support.slot_broker_engine import make_trading_df as _make_trading_df

pytestmark = pytest.mark.integration


def test_merge_uses_cash_accounting_for_slot_broker_engine():
    strategy = DummyStrategy()
    cfg = _make_slot_broker_cfg()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trading = {"df_1_1": _make_trading_df()}
    processed_df = _make_processed_df()

    with (
        patch(
            "backtest.netvalue.merge.build_position_and_returns_cash_result",
            return_value=PositionAccountingResult(frame=processed_df),
        ) as cash_mock,
        patch("backtest.netvalue.merge.build_position_and_returns_close_result") as close_mock,
    ):
        result = merge_net_value_result_from_trading_dfs(
            trading,
            accounting_mode="cash",
            collect_ledger_artifacts=True,
            trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            execution_policy=policy,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )

    assert cash_mock.called
    assert not close_mock.called
    assert isinstance(result.merged_df, pd.DataFrame)


def test_assess_uses_cash_accounting_for_slot_broker_engine():
    strategy = DummyStrategy()
    cfg = _make_slot_broker_cfg()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    ctx = build_test_context(cfg=cfg, spec=spec, execution_policy=policy, risk_cfg=risk_cfg)
    trading_df = _make_trading_df()
    processed_df = _make_processed_df()

    with (
        patch("backtest.evaluation.assess.add_position_and_returns_cash", return_value=processed_df) as cash_mock,
        patch("backtest.evaluation.assess.add_position_and_returns_close_auto") as close_mock,
    ):
        summary_df = build_assess_summary_from_segments(
            ctx, {"df_1_1": trading_df}, assess_stock_count=1, accounting_mode="cash"
        )

    assert cash_mock.called
    assert not close_mock.called
    assert isinstance(summary_df, pd.DataFrame)


def test_cash_accounting_result_exposes_slot_fill_events():
    cfg = _make_slot_broker_cfg()
    policy = get_execution_policy(cfg)

    result = build_position_and_returns_cash_result(
        _make_trading_df(), initial_capital=1000000.0, execution_policy=policy, cfg=cfg
    )

    fills_df = result.fills_df
    orders_df = result.orders_df
    assert isinstance(fills_df, pd.DataFrame)
    assert isinstance(orders_df, pd.DataFrame)
    assert not fills_df.empty
    assert not orders_df.empty
    assert fills_df["side"].tolist() == ["buy"]
    assert fills_df["exec_price_type"].tolist() == ["open"]
    assert set(fills_df["source"].astype(str)) == {"strategy"}
    assert orders_df["status"].tolist() == ["filled"]
    assert orders_df["filled_qty"].tolist() == fills_df["qty"].tolist()


def test_cash_accounting_result_exposes_skipped_slot_order_events():
    base_cfg = _make_slot_broker_cfg()
    cfg = replace(base_cfg, trade_constraints=replace(base_cfg.trade_constraints, enable_no_trade_day=True))
    policy = get_execution_policy(cfg)
    trading_df = _make_trading_df()
    trading_df.loc[2, ["open", "high", "low", "close", "volume"]] = [10.0, 10.0, 10.0, 10.0, 0.0]

    result = build_position_and_returns_cash_result(
        trading_df, initial_capital=1000000.0, execution_policy=policy, cfg=cfg
    )

    orders_df = result.orders_df
    fills_df = result.fills_df
    assert isinstance(orders_df, pd.DataFrame)
    assert isinstance(fills_df, pd.DataFrame)
    assert orders_df["status"].tolist() == ["skipped"]
    assert orders_df["reason"].tolist() == ["no_trade_day"]
    assert orders_df["filled_qty"].tolist() == [0]
    assert fills_df.empty


def test_merge_enforces_max_single_position_pct_against_slot_equity_cap():
    base_cfg = _make_slot_broker_cfg()
    cfg = replace(
        base_cfg,
        portfolio=replace(
            base_cfg.portfolio,
            initial_capital=1000000.0,
            max_single_position_pct=0.1,
            max_gross_exposure=1.0,
            cash_buffer_pct=0.0,
            lot_size=100,
        ),
        transaction_cost=replace(base_cfg.transaction_cost, enable=False),
    )
    policy = get_execution_policy(cfg)
    spec = SimpleNamespace(portfolio_num_j=1, portfolio_num_i=2)
    risk_cfg = SimpleNamespace(enabled=False)
    trading_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0],
            "close": [10.0, 10.0, 10.0],
            "pre_close": [10.0, 10.0, 10.0],
            "direction": ["", "buy", ""],
            "volume": [100000.0, 100000.0, 100000.0],
        }
    )

    result = merge_net_value_result_from_trading_dfs(
        {"df_1_1": trading_df},
        accounting_mode="cash",
        collect_ledger_artifacts=True,
        trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    processed = result.processed_dfs["df_1_1"]
    assert int(processed["shares"].iloc[2]) == 10000
    assert float(processed["cash"].iloc[2]) == 400000.0
    assert float(processed["position_value_abs"].iloc[2]) == 100000.0


@pytest.mark.parametrize("engine", ["slot", "slot_broker"])
def test_slot_like_merge_rolls_single_position_cap_with_slot_equity(engine: str):
    base_cfg = _make_slot_like_cfg(engine)
    cfg = replace(
        base_cfg,
        portfolio=replace(
            base_cfg.portfolio,
            initial_capital=1000000.0,
            max_single_position_pct=0.25,
            max_gross_exposure=1.0,
            cash_buffer_pct=0.0,
            lot_size=100,
        ),
        transaction_cost=replace(base_cfg.transaction_cost, enable=False),
    )
    policy = ExecutionPolicy(
        buy_timing="next_open", sell_timing="signal_close", shift_t1_sell=False, allow_intraday=True
    )
    spec = SimpleNamespace(portfolio_num_j=1, portfolio_num_i=4)
    risk_cfg = SimpleNamespace(enabled=False)
    trading_df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0, 10.0],
            "high": [10.0, 20.0, 10.0, 10.0],
            "low": [10.0, 10.0, 10.0, 10.0],
            "close": [10.0, 20.0, 10.0, 10.0],
            "pre_close": [10.0, 10.0, 20.0, 10.0],
            "direction": ["buy", "sell", "buy", ""],
            "volume": [100000.0, 100000.0, 100000.0, 100000.0],
        }
    )

    result = merge_net_value_result_from_trading_dfs(
        {"df_1_1": trading_df},
        accounting_mode="cash",
        trade_days=trading_df["trade_date"],
        execution_policy=policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )

    processed = result.processed_dfs["df_1_1"]
    assert int(processed["shares"].iloc[-1]) == 50000
    assert float(processed["cash"].iloc[-1]) == 0.0
    assert float(processed["equity"].iloc[-1]) == 500000.0


def test_build_slot_snapshot_treats_zero_share_row_as_end_of_day_flat_state():
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ"],
            "shares": [100, 100, 0],
            "close": [10.0, 11.0, 20.0],
        }
    )

    result = _build_slot_snapshot_by_date(df)

    assert result[pd.Timestamp("2024-01-02")] == {"AAA.SZ": {"qty": 100, "close": 10.0}}
    assert result[pd.Timestamp("2024-01-03")] == {}


def test_build_slot_snapshot_uses_last_same_day_row_as_slot_end_state():
    df = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-03", "2024-01-03"]),
            "stock_code": ["AAA.SZ", "BBB.SZ"],
            "shares": [100, 200],
            "close": [10.0, 20.0],
        }
    )

    result = _build_slot_snapshot_by_date(df)

    assert result[pd.Timestamp("2024-01-03")] == {"BBB.SZ": {"qty": 200, "close": 20.0}}
