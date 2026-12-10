from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backtest.engines.vectorized as vectorized_engine
from backtest.decisions import DecisionBatch, DecisionIdentity
from backtest.engines import EngineServices
from backtest.engines.contracts import CASH_LEDGER
from backtest.engines.vectorized import VectorizedPreset
from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
from backtest.netvalue.result import NetValueMergeResult, PositionAccountingResult
from backtest.reporting.stage_outputs import write_execution_outputs
from core.contracts.execution import get_execution_policy
from strategies.spec import get_strategy_risk_config, get_strategy_spec
from tests_support.panel_native_fixtures import make_panel_selection
from tests_support.run_result_factory import ledger_execution
from tests_support.slot_broker_engine import DummyStrategy
from tests_support.slot_broker_engine import make_processed_df as _make_processed_df
from tests_support.slot_broker_engine import make_slot_broker_cfg as _make_slot_broker_cfg
from tests_support.slot_broker_engine import make_trading_df as _make_trading_df

pytestmark = pytest.mark.integration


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

    accounting_result = PositionAccountingResult(frame=processed_df, orders_df=orders_df, fills_df=fills_df)
    with patch("backtest.netvalue.merge.build_position_and_returns_cash_result", return_value=accounting_result):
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
            equity_curve=pd.DataFrame({"trade_date": pd.to_datetime(["2024-01-02"]), "sum_net_value": [1.0]}),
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
    accounting_result = PositionAccountingResult(frame=processed_df, orders_df=orders_df, fills_df=pd.DataFrame())

    with patch("backtest.netvalue.merge.build_position_and_returns_cash_result", return_value=accounting_result):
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


def test_slot_broker_preset_projects_shadow_rejections_to_ledger_csv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dates = pd.DatetimeIndex(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))
    price_frame = pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ"] * len(dates),
            "open": [10.0] * len(dates),
            "high": [10.0] * len(dates),
            "low": [10.0] * len(dates),
            "close": [10.0] * len(dates),
            "volume": [1000.0] * len(dates),
        }
    )
    panel, selection = make_panel_selection(
        {"AAA.SZ": price_frame}, pd.DataFrame({"trade_date": [dates[0]], "stock_code": ["AAA.SZ"]})
    )
    merge_result = NetValueMergeResult(
        merged_df=pd.DataFrame({"trade_date": dates, "sum_net_value": [1.0, 1.0, 1.0]}),
        processed_dfs={},
        trade_segments_df=pd.DataFrame(),
        trade_segments_summary_df=pd.DataFrame(),
        portfolio_orders_df=pd.DataFrame(
            [
                {
                    "order_id": "order_1",
                    "slot_id": "slot_1",
                    "trade_date": "2024-01-02",
                    "stock_code": "AAA.SZ",
                    "side": "buy",
                    "qty": 100,
                    "filled_qty": 100,
                    "status": "filled",
                    "reason": "",
                    "source": "strategy",
                },
                {
                    "order_id": "order_8",
                    "slot_id": "slot_1",
                    "trade_date": "2024-01-04",
                    "stock_code": "AAA.SZ",
                    "side": "sell",
                    "qty": 100,
                    "filled_qty": 0,
                    "status": "skipped",
                    "reason": "limit_locked",
                    "source": "strategy",
                },
            ]
        ),
        portfolio_fills_df=pd.DataFrame(),
        risk_orders_df=pd.DataFrame(),
        risk_fills_df=pd.DataFrame(),
        strategy_rejections_df=pd.DataFrame(
            [
                {
                    "order_id": "order_7",
                    "slot_id": "slot_1",
                    "trade_date": "2024-01-03",
                    "stock_code": "BBB.SZ",
                    "side": "buy",
                    "qty": 100,
                    "requested_qty": 100,
                    "filled_qty": 0,
                    "status": "rejected",
                    "reason": "risk_position_cap",
                    "constraint_reason": "risk_position_cap",
                    "source": "strategy",
                },
                {
                    "order_id": "order_7",
                    "slot_id": "slot_1",
                    "trade_date": "2024-01-03",
                    "stock_code": "BBB.SZ",
                    "side": "buy",
                    "qty": 100,
                    "requested_qty": 100,
                    "filled_qty": 0,
                    "status": "rejected",
                    "reason": "risk_position_cap",
                    "constraint_reason": "risk_position_cap",
                    "source": "strategy",
                },
            ]
        ),
    )
    request = SimpleNamespace(
        engine_spec=SimpleNamespace(
            engine_id="slot_broker",
            calculation=CASH_LEDGER,
            strategy_spec=object(),
            runtime_config=_make_slot_broker_cfg(),
        ),
        decision=DecisionBatch(
            identity=DecisionIdentity(source="test"),
            selection=selection,
            quote_store=panel.quote_store(),
            trade_days=dates,
        ),
        execution_policy=object(),
        risk_policy=object(),
        run_spec=SimpleNamespace(),
        services=EngineServices(),
    )
    monkeypatch.setattr(
        vectorized_engine,
        "build_trade_segments",
        lambda **kwargs: SimpleNamespace(trading_dfs={"slot_1": pd.DataFrame()}, diagnostics={}),
    )
    monkeypatch.setattr(
        vectorized_engine, "merge_net_value_result_from_trading_dfs", lambda *args, **kwargs: merge_result
    )

    execution = VectorizedPreset("slot_broker", CASH_LEDGER).run(request).execution

    assert execution.rejections_df["order_id"].tolist() == ["order_7", "order_8"]
    assert execution.rejections_df["reason"].tolist() == ["risk_position_cap", "limit_locked"]
    output_cfg = SimpleNamespace(
        paths=SimpleNamespace(
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        )
    )
    write_execution_outputs(cfg=output_cfg, execution=execution)
    persisted = pd.read_csv(tmp_path / "net_value_unique_date" / "portfolio_rejections.csv")
    assert persisted["order_id"].tolist() == ["order_7", "order_8"]
