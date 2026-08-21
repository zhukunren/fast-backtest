from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.broker.cost_summary import build_broker_cost_summary
from backtest.broker.result import BrokerPortfolioResult
from backtest.broker.risk_fills import build_synthetic_risk_fill_result
from backtest.decisions import (
    DecisionIdentity,
    SignalDecision,
)
from backtest.engines.broker import BrokerPreset
from core.exceptions import DataValidationError
from tests_support.panel_native_fixtures import make_panel_selection


pytestmark = pytest.mark.integration


def _cost_config() -> SimpleNamespace:
    return SimpleNamespace(
        enable=True,
        commission_rate=0.01,
        min_commission=5.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        include_buy_commission=False,
        include_sell_commission=True,
    )


def _broker_result_with_partial_strategy_exit() -> tuple[BrokerPortfolioResult, SimpleNamespace]:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    cost_cfg = _cost_config()
    fills_df = pd.DataFrame(
        [
            {
                "order_id": "order_1",
                "trade_date": dates[0],
                "stock_code": "AAA.SZ",
                "side": "buy",
                "qty": 100,
                "price": 10.0,
                "commission": 0.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 0.0,
                "cash_delta": -1000.0,
                "source": "strategy",
            },
            {
                "order_id": "order_2",
                "trade_date": dates[1],
                "stock_code": "AAA.SZ",
                "side": "sell",
                "qty": 100,
                "price": 10.0,
                "commission": 10.0,
                "stamp_tax": 0.0,
                "slippage_cost": 0.0,
                "total_cost": 10.0,
                "cash_delta": 990.0,
                "source": "strategy",
            },
        ]
    )
    risk_result = build_synthetic_risk_fill_result(
        df_out=pd.DataFrame(
            {
                "trade_date": dates,
                "utilization_rate_raw": [1.0, 0.0],
                "effective_position_ratio": [0.5, 0.0],
                "risk_state": ["REDUCE_50", "REDUCE_50"],
                "dd_state": ["NORMAL", "NORMAL"],
            }
        ),
        fills_df=fills_df,
        daily_position_snapshots=[
            {
                "trade_date": "2024-01-02",
                "positions": [{"stock_code": "AAA.SZ", "qty": 100, "close": 10.0}],
            },
            {"trade_date": "2024-01-03", "positions": []},
        ],
        initial_cash=1000.0,
        lot_size=1,
        allow_partial_fill=True,
        cost_cfg=cost_cfg,
    )
    merged_df = risk_result.daily_accounting_df.copy()
    merged_df["net_value"] = merged_df["equity"] / 1000.0
    return (
        BrokerPortfolioResult(
            merged_df=merged_df,
            orders_df=pd.DataFrame(),
            fills_df=fills_df,
            risk_fills_df=risk_result.fills_df,
            daily_position_snapshots=(),
        ),
        cost_cfg,
    )


def test_direct_broker_cost_summary_uses_shadow_applied_strategy_costs() -> None:
    broker_result, cost_cfg = _broker_result_with_partial_strategy_exit()

    summary = build_broker_cost_summary(
        merged_df=broker_result.merged_df,
        fills_df=broker_result.fills_df,
        risk_fills_df=broker_result.risk_fills_df,
        initial_capital=1000.0,
        cost_cfg=cost_cfg,
    )

    assert isinstance(summary, pd.DataFrame)
    row = summary.iloc[0]
    assert row["cost_counterfactual_basis"] == "fixed_fill_quantities"
    assert int(row["strategy_buy_cnt"]) == 1
    assert int(row["strategy_sell_cnt"]) == 1
    assert int(row["risk_sell_cnt"]) == 1
    assert float(broker_result.fills_df["commission"].sum()) == pytest.approx(10.0)
    assert float(row["strategy_commission"]) == pytest.approx(5.0)
    assert float(row["risk_commission"]) == pytest.approx(5.0)
    assert float(row["commission"]) == pytest.approx(10.0)
    assert float(row["total_cost"]) == pytest.approx(10.0)
    assert float(row["net_value_post_cost"]) == pytest.approx(0.99)
    assert float(row["net_value_pre_cost"]) == pytest.approx(1.0)
    assert float(row["cost_drag_pct"]) == pytest.approx(1.0)


def test_broker_preset_attaches_cost_summary_to_ledger_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    broker_result, cost_cfg = _broker_result_with_partial_strategy_exit()
    dates = pd.DatetimeIndex(broker_result.merged_df["trade_date"])
    price_frame = pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ"] * len(dates),
            "open": [10.0] * len(dates),
            "high": [10.0] * len(dates),
            "low": [10.0] * len(dates),
            "close": [10.0] * len(dates),
            "volume": [100.0] * len(dates),
        }
    )
    selected = pd.DataFrame(
        {"trade_date": [dates[0]], "stock_code": ["AAA.SZ"]}
    )
    panel, selection = make_panel_selection(
        {"AAA.SZ": price_frame},
        selected,
    )
    decision = SignalDecision(
        identity=DecisionIdentity(source="test"),
        selection=selection,
        quote_store=panel.quote_store(),
        trade_days=dates,
    )
    runtime_config = SimpleNamespace(
        portfolio=SimpleNamespace(initial_capital=1000.0),
        transaction_cost=cost_cfg,
    )
    request = SimpleNamespace(
        engine_spec=SimpleNamespace(
            engine_id="broker",
            strategy_spec=object(),
            runtime_config=runtime_config,
        ),
        decision=decision,
        execution_policy=object(),
        risk_policy=object(),
        services=SimpleNamespace(
            logger=None,
            run_id=None,
            output_root=tmp_path,
            net_value_runtime=None,
        ),
    )
    monkeypatch.setattr(
        "backtest.engines.broker.run_broker_portfolio",
        lambda *args, **kwargs: broker_result,
    )
    monkeypatch.setattr(
        "backtest.engines.broker.build_actual_trade_segments_from_broker",
        lambda **kwargs: pd.DataFrame(),
    )
    monkeypatch.setattr(
        "backtest.engines.broker.build_actual_trade_segments_summary_from_broker",
        lambda **kwargs: pd.DataFrame(),
    )

    engine_result = BrokerPreset().run(request)

    summary = engine_result.execution.cost_summary_df
    assert isinstance(summary, pd.DataFrame)
    assert float(summary.iloc[0]["total_cost"]) == pytest.approx(10.0)


def test_broker_preset_exposes_nonfilled_orders_as_rejections(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    broker_result, cost_cfg = _broker_result_with_partial_strategy_exit()
    broker_result = BrokerPortfolioResult(
        merged_df=broker_result.merged_df,
        orders_df=pd.DataFrame(
            [
                {
                    "order_id": "order_1",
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
                    "order_id": "order_4",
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
        fills_df=broker_result.fills_df,
        risk_fills_df=broker_result.risk_fills_df,
        daily_position_snapshots=broker_result.daily_position_snapshots,
        strategy_rejections_df=pd.DataFrame(
            [
                {
                    "order_id": "order_3",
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
                    "order_id": "order_3",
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
    dates = pd.DatetimeIndex(broker_result.merged_df["trade_date"])
    price_frame = pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ"] * len(dates),
            "open": [10.0] * len(dates),
            "high": [10.0] * len(dates),
            "low": [10.0] * len(dates),
            "close": [10.0] * len(dates),
            "volume": [100.0] * len(dates),
        }
    )
    panel, selection = make_panel_selection(
        {"AAA.SZ": price_frame},
        pd.DataFrame({"trade_date": [dates[0]], "stock_code": ["AAA.SZ"]}),
    )
    request = SimpleNamespace(
        engine_spec=SimpleNamespace(
            engine_id="broker",
            strategy_spec=object(),
            runtime_config=SimpleNamespace(
                portfolio=SimpleNamespace(initial_capital=1000.0),
                transaction_cost=cost_cfg,
            ),
        ),
        decision=SignalDecision(
            identity=DecisionIdentity(source="test"),
            selection=selection,
            quote_store=panel.quote_store(),
            trade_days=dates,
        ),
        execution_policy=object(),
        risk_policy=object(),
        services=SimpleNamespace(logger=None, run_id=None, output_root=tmp_path, net_value_runtime=None),
    )
    monkeypatch.setattr("backtest.engines.broker.run_broker_portfolio", lambda *args, **kwargs: broker_result)
    monkeypatch.setattr("backtest.engines.broker.build_actual_trade_segments_from_broker", lambda **kwargs: pd.DataFrame())
    monkeypatch.setattr("backtest.engines.broker.build_actual_trade_segments_summary_from_broker", lambda **kwargs: pd.DataFrame())

    execution = BrokerPreset().run(request).execution

    assert execution.rejections_df["order_id"].tolist() == ["order_3", "order_4"]
    assert execution.rejections_df["reason"].tolist() == ["risk_position_cap", "limit_locked"]
    assert execution.rejections_df["status"].tolist() == ["rejected", "skipped"]


def test_direct_broker_cost_summary_is_absent_when_costs_are_disabled() -> None:
    broker_result, cost_cfg = _broker_result_with_partial_strategy_exit()
    cost_cfg.enable = False

    summary = build_broker_cost_summary(
        merged_df=broker_result.merged_df,
        fills_df=broker_result.fills_df,
        risk_fills_df=broker_result.risk_fills_df,
        initial_capital=1000.0,
        cost_cfg=cost_cfg,
    )

    assert summary is None


def test_direct_broker_cost_summary_falls_back_to_fill_ledgers() -> None:
    merged_df = pd.DataFrame({"net_value": [0.99]})
    fills_df = pd.DataFrame(
        {
            "side": [" BUY ", "sell"],
            "commission": [1.0, 2.0],
            "slippage_cost": [0.5, 0.5],
            "total_cost": [1.0, 2.0],
        }
    )
    risk_fills_df = pd.DataFrame(
        {
            "side": ["SELL"],
            "commission": [3.0],
            "stamp_tax": [1.0],
            "slippage_cost": [0.25],
            "total_cost": [4.0],
        }
    )

    summary = build_broker_cost_summary(
        merged_df=merged_df,
        fills_df=fills_df,
        risk_fills_df=risk_fills_df,
        initial_capital=1000.0,
        cost_cfg=_cost_config(),
    )

    assert summary is not None
    row = summary.iloc[0]
    assert row["strategy_buy_cnt"] == 1
    assert row["strategy_sell_cnt"] == 1
    assert row["risk_buy_cnt"] == 0
    assert row["risk_sell_cnt"] == 1
    assert row["commission"] == pytest.approx(6.0)
    assert row["stamp_tax"] == pytest.approx(1.0)
    assert row["slippage_cost"] == pytest.approx(1.25)
    assert row["total_cost"] == pytest.approx(8.25)


def test_direct_broker_cost_summary_handles_empty_ledgers_and_missing_nav() -> None:
    summary = build_broker_cost_summary(
        merged_df=pd.DataFrame(),
        fills_df=pd.DataFrame(),
        risk_fills_df=pd.DataFrame(),
        initial_capital=1000.0,
        cost_cfg=_cost_config(),
    )

    assert summary is not None
    row = summary.iloc[0]
    assert row["buy_cnt"] == 0
    assert row["sell_cnt"] == 0
    assert pd.isna(row["net_value_post_cost"])
    assert pd.isna(row["cost_drag_pct"])


@pytest.mark.parametrize("initial_capital", [0.0, float("nan"), float("inf")])
def test_direct_broker_cost_summary_rejects_nonpositive_or_nonfinite_capital(
    initial_capital: float,
) -> None:
    with pytest.raises(DataValidationError, match="initial_capital"):
        build_broker_cost_summary(
            merged_df=pd.DataFrame({"net_value": [1.0]}),
            fills_df=pd.DataFrame(),
            risk_fills_df=pd.DataFrame(),
            initial_capital=initial_capital,
            cost_cfg=_cost_config(),
        )
