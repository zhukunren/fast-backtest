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

from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.result import PositionAccountingResult
from core.execution_policy import get_execution_policy
from strategies.spec import get_strategy_spec
from tests_support.slot_broker_engine import (
    DummyStrategy,
    make_processed_df as _make_processed_df,
    make_slot_broker_cfg as _make_slot_broker_cfg,
    make_trading_df as _make_trading_df,
)


pytestmark = pytest.mark.integration


def test_merge_attaches_slot_broker_risk_fills():
    strategy = DummyStrategy()
    base_cfg = _make_slot_broker_cfg()
    cfg = replace(
        base_cfg,
        portfolio=replace(
            base_cfg.portfolio,
            initial_capital=1000.0,
            lot_size=1,
        ),
        trade_constraints=replace(
            base_cfg.trade_constraints,
            enable_no_trade_day=False,
            enable_limit=False,
        ),
    )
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
        cost_summary={
            "buy_cnt": 1,
            "sell_cnt": 0,
            "net_value_pre_cost": 1.11,
            "net_value_post_cost": 1.10,
            "cost_drag": 1.0 - 1.10 / 1.11,
            "cost_rate_sum": 0.01,
        },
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
        slot_result = merge_net_value_result_from_trading_dfs(
            trading,
            accounting_mode="cash",
            collect_ledger_artifacts=False,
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
    assert risk_fills_df["slot_id"].tolist() == ["df_1_1", "df_1_1"]
    assert risk_fills_df["side"].tolist() == ["sell", "sell"]
    assert risk_fills_df["qty"].tolist() == [50, 2]
    assert set(risk_fills_df["source"].astype(str)) == {"risk"}
    assert risk_orders_df["order_id"].tolist() == ["risk_2", "risk_3"]
    assert risk_orders_df["status"].tolist() == ["filled", "filled"]
    assert risk_orders_df["reason"].tolist() == ["净值风控触发", "净值风控触发"]
    risk_row = risk_fills_df.iloc[0]
    processed = result.processed_dfs["df_1_1"]
    closure_error = (
        pd.to_numeric(processed["cash"], errors="raise")
        + pd.to_numeric(processed["position_value_abs"], errors="raise")
        - pd.to_numeric(processed["equity"], errors="raise")
    ).abs()
    assert (closure_error < 1e-9).all()
    risk_day = pd.Timestamp(risk_row["trade_date"]).normalize()
    day_row = processed.loc[processed["trade_date"].eq(risk_day)].iloc[0]
    expected_economic_cost = (
        float(risk_row["commission"])
        + float(risk_row["stamp_tax"])
        + float(risk_row["slippage_cost"])
    )
    assert float(day_row["cash"]) == pytest.approx(float(risk_row["cash_after"]))
    assert int(day_row["shares"]) == int(risk_row["shares_after"])
    assert float(day_row["position_value_abs"]) == pytest.approx(
        int(risk_row["shares_after"]) * float(day_row["close"])
    )
    assert float(day_row["risk_total_cost"]) == pytest.approx(expected_economic_cost)
    assert float(day_row["equity"]) == pytest.approx(
        float(risk_row["cash_after"]) + float(day_row["position_value_abs"])
    )
    assert float(day_row["net_value"]) == pytest.approx(
        float(day_row["equity"]) / float(cfg.portfolio.initial_capital)
    )
    merged_day = result.merged_df.loc[result.merged_df["trade_date"].eq(risk_day)].iloc[0]
    assert float(merged_day["utilization_rate"]) == pytest.approx(
        float(day_row["accounting_utilization_rate"])
    )
    assert float(merged_day["position_value"]) == pytest.approx(float(day_row["position_value"]))
    cost_summary = result.cost_summary_df
    assert isinstance(cost_summary, pd.DataFrame)
    summary_row = cost_summary.loc[cost_summary["portfolio"].eq("df_1_1")].iloc[0]
    assert float(summary_row["risk_commission"]) == pytest.approx(
        float(risk_fills_df["commission"].sum())
    )
    assert float(summary_row["risk_stamp_tax"]) == pytest.approx(
        float(risk_fills_df["stamp_tax"].sum())
    )
    assert float(summary_row["risk_slippage_cost"]) == pytest.approx(
        float(risk_fills_df["slippage_cost"].sum())
    )
    assert float(summary_row["risk_total_cost"]) == pytest.approx(
        float(
            (
                risk_fills_df["commission"]
                + risk_fills_df["stamp_tax"]
                + risk_fills_df["slippage_cost"]
            ).sum()
        )
    )
    assert float(summary_row["net_value_post_cost"]) == pytest.approx(
        float(processed["net_value"].iloc[-1])
    )
    assert float(summary_row["raw_strategy_net_value_pre_cost"]) == pytest.approx(1.11)
    assert float(summary_row["raw_strategy_net_value_post_cost"]) == pytest.approx(1.10)
    assert int(summary_row["raw_strategy_buy_cnt"]) == 1
    assert int(summary_row["raw_strategy_sell_cnt"]) == 0
    assert int(summary_row["buy_cnt"]) == 1
    assert int(summary_row["sell_cnt"]) == 2
    assert float(summary_row["commission"]) == pytest.approx(float(processed["commission"].sum()))
    assert float(summary_row["stamp_tax"]) == pytest.approx(float(processed["stamp_tax"].sum()))
    assert float(summary_row["slippage_cost"]) == pytest.approx(
        float(processed["slippage_cost"].sum())
    )
    assert float(summary_row["total_cost"]) == pytest.approx(
        float(processed["total_cost"].sum()) + float(processed["slippage_cost"].sum())
    )
    assert float(summary_row["risk_net_value_pre_cost"]) > float(
        summary_row["risk_net_value_post_cost"]
    )
    assert slot_result.risk_fills_df is None
    assert slot_result.processed_dfs["df_1_1"]["net_value"].tolist() == pytest.approx(
        processed["net_value"].tolist()
    )

    no_cost_cfg = replace(
        cfg,
        transaction_cost=replace(
            cfg.transaction_cost,
            enable=True,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
        ),
    )
    with patch(
        "backtest.netvalue.merge.build_position_and_returns_cash_result",
        return_value=accounting_result,
    ), patch(
        "backtest.netvalue.merge.apply_risk_control",
        return_value=risk_processed_df,
    ):
        no_cost_result = merge_net_value_result_from_trading_dfs(
            trading,
            accounting_mode="cash",
            collect_ledger_artifacts=True,
            trade_days=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            execution_policy=policy,
            cfg=no_cost_cfg,
            spec=spec,
            risk_cfg=risk_cfg,
        )
    no_cost_processed = no_cost_result.processed_dfs["df_1_1"]
    assert no_cost_processed["net_value"].tolist() == pytest.approx([1.0, 1.05, 1.075])
    assert no_cost_processed["cash"].tolist() == pytest.approx([1000.0, 525.0, 547.0])
    assert no_cost_processed["shares"].tolist() == [0, 50, 48]
    assert (no_cost_processed["risk_total_cost"] == 0.0).all()
    assert (
        no_cost_processed["cash"] + no_cost_processed["position_value_abs"]
    ).tolist() == pytest.approx(no_cost_processed["equity"].tolist())
