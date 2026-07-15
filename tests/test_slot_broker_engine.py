from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.context import create_backtest_context
from backtest.evaluation.assess import build_assess_summary_from_segments
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.positions import build_position_and_returns_cash_result
from backtest.netvalue.result import PositionAccountingResult
from backtest.slot_broker import _build_slot_snapshot_by_date
from backtest.reporting.stage_outputs import write_execution_outputs
from config import get_config
from core.execution_policy import ExecutionPolicy
from core.execution_policy import get_execution_policy
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from tests_support.run_result_factory import ledger_execution


pytestmark = pytest.mark.integration


class DummyStrategy:
    STRATEGY_META = {
        "sort_spec": ["stock_code"],
        "portfolio_num_j": 1,
        "portfolio_num_i": 1,
    }


def _make_slot_broker_cfg():
    return _make_slot_like_cfg("slot_broker")


def _make_slot_like_cfg(engine: str = "slot_broker"):
    cfg = get_config()
    portfolio_cfg = replace(
        cfg.portfolio,
        engine=engine,
    )
    return replace(cfg, portfolio=portfolio_cfg)


def _make_trading_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0],
            "high": [10.0, 10.5, 11.0],
            "low": [10.0, 9.5, 9.8],
            "close": [10.0, 10.5, 11.0],
            "direction": ["", "buy", "sell"],
            "volume": [1000.0, 1000.0, 1000.0],
        }
    )


def _make_processed_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0, 10.0],
            "close": [10.0, 10.5, 11.0],
            "position": [0, 1, 0],
            "shares": [0, 100, 0],
            "cash": [1000.0, 0.0, 1100.0],
            "net_value": [1.0, 1.05, 1.1],
            "utilization_rate": [0.0, 1.0, 0.0],
            "buy_price": [float("nan"), 10.0, float("nan")],
            "sell_price": [float("nan"), float("nan"), 11.0],
            "trade_return": [float("nan"), float("nan"), 0.1],
            "commission": [0.0, 0.0, 0.0],
            "stamp_tax": [0.0, 0.0, 0.0],
            "slippage_cost": [0.0, 0.0, 0.0],
            "total_cost": [0.0, 0.0, 0.0],
        }
    )


def test_merge_uses_cash_accounting_for_slot_broker_engine():
    strategy = DummyStrategy()
    cfg = _make_slot_broker_cfg()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trading = {"df_1_1": _make_trading_df()}
    processed_df = _make_processed_df()

    with patch(
        "backtest.netvalue.merge.build_position_and_returns_cash_result",
        return_value=PositionAccountingResult(frame=processed_df),
    ) as cash_mock, patch(
        "backtest.netvalue.merge.build_position_and_returns_close_result"
    ) as close_mock:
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
    ctx = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=policy,
        risk_cfg=risk_cfg,
    )
    trading_df = _make_trading_df()
    processed_df = _make_processed_df()

    with patch("backtest.evaluation.assess.add_position_and_returns_cash", return_value=processed_df) as cash_mock, patch(
        "backtest.evaluation.assess.add_position_and_returns_close_auto"
    ) as close_mock:
        summary_df = build_assess_summary_from_segments(
            ctx,
            {"df_1_1": trading_df},
            assess_stock_count=1,
            accounting_mode="cash",
        )

    assert cash_mock.called
    assert not close_mock.called
    assert isinstance(summary_df, pd.DataFrame)


def test_cash_accounting_result_exposes_slot_fill_events():
    cfg = _make_slot_broker_cfg()
    policy = get_execution_policy(cfg)

    result = build_position_and_returns_cash_result(
        _make_trading_df(),
        initial_capital=1000000.0,
        execution_policy=policy,
        cfg=cfg,
    )

    fills_df = result.fills_df
    orders_df = result.orders_df
    assert isinstance(fills_df, pd.DataFrame)
    assert isinstance(orders_df, pd.DataFrame)
    assert not fills_df.empty
    assert not orders_df.empty
    assert fills_df["side"].tolist() == ["buy", "sell"]
    assert fills_df["exec_price_type"].tolist() == ["open", "close"]
    assert set(fills_df["source"].astype(str)) == {"strategy"}
    assert orders_df["status"].tolist() == ["filled", "filled"]
    assert orders_df["filled_qty"].tolist() == fills_df["qty"].tolist()


def test_cash_accounting_result_exposes_skipped_slot_order_events():
    base_cfg = _make_slot_broker_cfg()
    cfg = replace(
        base_cfg,
        trade_constraints=replace(base_cfg.trade_constraints, enable_no_trade_day=True),
    )
    policy = get_execution_policy(cfg)
    trading_df = _make_trading_df()
    trading_df.loc[2, ["open", "high", "low", "close", "volume"]] = [10.0, 10.0, 10.0, 10.0, 0.0]

    result = build_position_and_returns_cash_result(
        trading_df,
        initial_capital=1000000.0,
        execution_policy=policy,
        cfg=cfg,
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
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=True,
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


def test_merge_builds_slot_broker_orders_and_fills_from_processed_slots(tmp_path: Path):
    strategy = DummyStrategy()
    cfg = _make_slot_broker_cfg()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trading = {"df_1_1": _make_trading_df()}
    processed_df = _make_processed_df()
    orders_df = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": "2024-01-02",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "buy",
                "qty": 100,
                "filled_qty": 0,
                "price": 10.0,
                "status": "skipped",
                "reason": "limit_locked",
                "cash_before": 1000.0,
                "cash_after": 1000.0,
                "shares_before": 0,
                "shares_after": 0,
                "exec_price_type": "open",
                "source": "strategy",
                "note": "",
            },
            {
                "_slot_event_seq": 2,
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "buy",
                "qty": 100,
                "filled_qty": 100,
                "price": 10.0,
                "status": "filled",
                "reason": "",
                "cash_before": 1000.0,
                "cash_after": 0.0,
                "shares_before": 0,
                "shares_after": 100,
                "exec_price_type": "open",
                "source": "strategy",
                "note": "",
            },
            {
                "_slot_event_seq": 3,
                "trade_date": "2024-01-04",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "sell",
                "qty": 100,
                "filled_qty": 100,
                "price": 11.0,
                "status": "filled",
                "reason": "",
                "cash_before": 0.0,
                "cash_after": 1100.0,
                "shares_before": 100,
                "shares_after": 0,
                "exec_price_type": "close",
                "source": "strategy",
                "note": "",
            },
        ]
    )
    fills_df = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "commission": 0.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 0.0,
                "cash_delta": -1000.0,
                "cash_before": 1000.0,
                "cash_after": 0.0,
                "shares_before": 0,
                "shares_after": 100,
                "exec_price_type": "open",
                "source": "strategy",
                "note": "",
            },
            {
                "_slot_event_seq": 2,
                "trade_date": "2024-01-04",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "sell",
                "qty": 100,
                "price": 11.0,
                "commission": 0.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 0.0,
                "cash_delta": 1100.0,
                "cash_before": 0.0,
                "cash_after": 1100.0,
                "shares_before": 100,
                "shares_after": 0,
                "exec_price_type": "close",
                "source": "strategy",
                "note": "",
            },
        ]
    )

    accounting_result = PositionAccountingResult(
        frame=processed_df,
        orders_df=orders_df,
        fills_df=fills_df,
    )
    with patch(
        "backtest.netvalue.merge.build_position_and_returns_cash_result",
        return_value=accounting_result,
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

    assert isinstance(result.portfolio_orders_df, pd.DataFrame)
    assert isinstance(result.portfolio_fills_df, pd.DataFrame)
    assert result.portfolio_orders_df["order_id"].tolist() == ["order_1", "order_2", "order_3"]
    assert result.portfolio_orders_df["status"].tolist() == ["skipped", "filled", "filled"]
    assert result.portfolio_orders_df["reason"].tolist() == ["limit_locked", "", ""]
    assert result.portfolio_orders_df["filled_qty"].tolist() == [0, 100, 100]
    assert result.portfolio_fills_df["order_id"].tolist() == ["order_2", "order_3"]
    assert result.portfolio_fills_df["slot_id"].tolist() == ["df_1_1", "df_1_1"]
    assert result.portfolio_fills_df["side"].tolist() == ["buy", "sell"]

    write_execution_outputs(
        cfg=SimpleNamespace(
            run=SimpleNamespace(fast_pipeline=False),
            portfolio=SimpleNamespace(engine="slot_broker"),
            paths=SimpleNamespace(
                signal_data=tmp_path / "signal_data",
                return_date=tmp_path / "return_date",
                return_date_with_returns=tmp_path / "return_date_with_returns",
                net_value_unique_date=tmp_path / "net_value_unique_date",
            ),
        ),
        execution=ledger_execution(
            equity_curve=pd.DataFrame(
                {"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}
            ),
            orders_df=result.portfolio_orders_df,
            fills_df=result.portfolio_fills_df,
        ),
    )
    assert (tmp_path / "net_value_unique_date" / "portfolio_orders.csv").exists()
    assert (tmp_path / "net_value_unique_date" / "portfolio_fills.csv").exists()


def test_merge_keeps_rejected_slot_broker_orders_without_fills():
    strategy = DummyStrategy()
    cfg = _make_slot_broker_cfg()
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    policy = get_execution_policy(cfg)
    trading = {"df_1_1": _make_trading_df()}
    processed_df = _make_processed_df()
    orders_df = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "buy",
                "qty": 100,
                "filled_qty": 0,
                "price": 10.0,
                "status": "rejected",
                "reason": "insufficient_cash",
                "cash_before": 500.0,
                "cash_after": 500.0,
                "shares_before": 0,
                "shares_after": 0,
                "exec_price_type": "open",
                "source": "strategy",
                "note": "",
            }
        ]
    )
    accounting_result = PositionAccountingResult(
        frame=processed_df,
        orders_df=orders_df,
        fills_df=pd.DataFrame(),
    )

    with patch(
        "backtest.netvalue.merge.build_position_and_returns_cash_result",
        return_value=accounting_result,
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

    assert isinstance(result.portfolio_orders_df, pd.DataFrame)
    assert isinstance(result.portfolio_fills_df, pd.DataFrame)
    assert result.portfolio_orders_df["status"].tolist() == ["rejected"]
    assert result.portfolio_orders_df["reason"].tolist() == ["insufficient_cash"]
    assert result.portfolio_fills_df.empty


def test_merge_attaches_slot_broker_risk_fills():
    strategy = DummyStrategy()
    base_cfg = _make_slot_broker_cfg()
    cfg = replace(base_cfg, portfolio=replace(base_cfg.portfolio, lot_size=1))
    spec = get_strategy_spec(module=strategy)
    policy = get_execution_policy(cfg)
    risk_cfg = SimpleNamespace(
        enabled=True,
        enable_nv=True,
        enable_dd=False,
        warn_dd=-0.1,
        danger_dd=-0.2,
        lock_dd=-0.3,
        nv_warn=0.9,
        nv_danger=0.8,
        nv_clear=0.5,
        nv_ratios=(1.0, 0.8, 0.5, 0.3),
        dd_ratios=(1.0, 0.8, 0.5, 0.3),
    )
    trading = {"df_1_1": _make_trading_df()}
    processed_df = _make_processed_df()
    processed_df["position"] = [0, 1, 1]
    processed_df["shares"] = [0, 100, 100]
    processed_df["cash"] = [1000.0, 0.0, 0.0]
    processed_df["equity"] = [1000.0, 1050.0, 1100.0]
    processed_df["utilization_rate"] = [0.0, 1.0, 1.0]
    processed_df["trade_return"] = [float("nan"), float("nan"), float("nan")]
    strategy_fills_df = pd.DataFrame(
        [
            {
                "_slot_event_seq": 1,
                "trade_date": "2024-01-03",
                "stock_code": "AAA.SZ",
                "stock_name": "",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "commission": 0.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 0.0,
                "cash_delta": -1000.0,
                "cash_before": 1000.0,
                "cash_after": 0.0,
                "shares_before": 0,
                "shares_after": 100,
                "exec_price_type": "open",
                "source": "strategy",
                "note": "",
            }
        ]
    )
    risk_processed_df = processed_df.copy()
    risk_processed_df["utilization_rate_raw"] = [0.0, 1.0, 1.0]
    risk_processed_df["effective_position_ratio"] = [0.0, 0.5, 0.5]
    risk_processed_df["risk_state"] = ["NORMAL", "REDUCE_50", "REDUCE_50"]
    risk_processed_df["dd_state"] = ["NORMAL", "NORMAL", "NORMAL"]

    accounting_result = PositionAccountingResult(
        frame=processed_df,
        orders_df=pd.DataFrame(),
        fills_df=strategy_fills_df,
    )
    with patch(
        "backtest.netvalue.merge.build_position_and_returns_cash_result",
        return_value=accounting_result,
    ), patch(
        "backtest.netvalue.merge.apply_risk_control",
        return_value=risk_processed_df,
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

    risk_fills_df = result.risk_fills_df
    risk_orders_df = result.risk_orders_df
    assert isinstance(risk_fills_df, pd.DataFrame)
    assert isinstance(risk_orders_df, pd.DataFrame)
    assert not risk_fills_df.empty
    assert not risk_orders_df.empty
    assert risk_fills_df["slot_id"].tolist() == ["df_1_1"]
    assert risk_fills_df["side"].tolist() == ["sell"]
    assert risk_fills_df["qty"].tolist() == [50]
    assert set(risk_fills_df["source"].astype(str)) == {"risk"}
    assert risk_orders_df["order_id"].tolist() == ["risk_2"]
    assert risk_orders_df["status"].tolist() == ["filled"]
    assert risk_orders_df["reason"].tolist() == ["净值风控触发"]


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
