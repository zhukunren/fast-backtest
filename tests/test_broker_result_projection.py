from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.broker.result import BrokerResultProjector
from backtest.broker.risk_portfolio_overlay import (
    RiskOverlayResult,
    apply_risk_overlay,
)


pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def _cost_config() -> SimpleNamespace:
    return SimpleNamespace(
        enable=False,
        commission_rate=0.0,
        min_commission=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=0.0,
        include_buy_commission=True,
        include_sell_commission=True,
    )


def _state(*, with_fill: bool = False) -> SimpleNamespace:
    costs = _cost_config()
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=1000.0,
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
        ),
        cost_cfg=costs,
        cash=1000.0,
    )
    if with_fill:
        fill = broker.buy(
            trade_date="2024-01-02",
            stock_code="AAA.SZ",
            price=10.0,
            qty=10,
        )
        assert fill is not None
    return SimpleNamespace(
        cfg=SimpleNamespace(
            portfolio=SimpleNamespace(
                initial_capital=1000.0,
                allow_partial_fill=True,
            ),
            transaction_cost=costs,
        ),
        risk_cfg=None,
        broker=broker,
        lot_size=1,
        constraints=SimpleNamespace(),
        daily_rows=[
            {
                "trade_date": pd.Timestamp("2024-01-03"),
                "equity": 1100.0,
                "cash": 1000.0 if with_fill else 1100.0,
                "position_value": 100.0 if with_fill else 0.0,
                "utilization_rate": 100.0 / 1100.0 if with_fill else 0.0,
            },
            {
                "trade_date": pd.Timestamp("2024-01-02"),
                "equity": 1000.0,
                "cash": 900.0 if with_fill else 1000.0,
                "position_value": 100.0 if with_fill else 0.0,
                "utilization_rate": 0.1 if with_fill else 0.0,
            },
        ],
        daily_position_snapshots=[
            {"trade_date": "2024-01-02", "positions": []},
            {"trade_date": "2024-01-03", "positions": []},
        ],
    )


def test_broker_result_projector_builds_empty_portfolio_curve() -> None:
    trade_days = [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")]

    result = BrokerResultProjector.empty(trade_days, initial_capital=1000.0)

    assert result.merged_df["trade_date"].tolist() == trade_days
    assert result.merged_df["sum_net_value"].tolist() == [1.0, 1.0]
    assert result.orders_df.empty
    assert result.fills_df.empty
    assert result.risk_fills_df.empty
    assert result.daily_position_snapshots == ()


def test_broker_result_projector_sorts_curve_and_projects_strategy_fill() -> None:
    state = _state(with_fill=True)

    result = BrokerResultProjector(state).build()

    assert result.merged_df["trade_date"].tolist() == [
        pd.Timestamp("2024-01-02"),
        pd.Timestamp("2024-01-03"),
    ]
    assert result.merged_df["sum_net_value"].tolist() == [1.0, 1.1]
    assert result.merged_df["daily_return"].tolist() == pytest.approx([0.0, 0.1])
    assert result.fills_df["stock_code"].tolist() == ["AAA.SZ"]
    assert result.fills_df["source"].tolist() == ["strategy"]
    assert result.risk_fills_df.empty


def test_disabled_risk_overlay_returns_typed_unchanged_projection() -> None:
    state = _state()
    equity_curve = pd.DataFrame(state.daily_rows)
    fills_df = pd.DataFrame()

    result = apply_risk_overlay(state, equity_curve, fills_df)

    assert isinstance(result, RiskOverlayResult)
    assert result.equity_curve is equity_curve
    assert result.strategy_fills_df is fills_df
    assert result.risk_fills_df.empty
    assert result.strategy_rejections_df.empty
    assert result.daily_position_snapshots == tuple(state.daily_position_snapshots)
    curve, strategy_fills, risk_fills, rejections, snapshots = result
    assert curve is equity_curve
    assert strategy_fills is fills_df
    assert risk_fills.empty
    assert rejections.empty
    assert snapshots == tuple(state.daily_position_snapshots)


def test_broker_result_owners_keep_one_way_dependencies_and_size() -> None:
    def imported_modules(relative_path: str) -> set[str]:
        tree = ast.parse((ROOT / relative_path).read_text(encoding="utf-8"))
        return {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }

    result_imports = imported_modules("backtest/broker/result.py")
    risk_imports = imported_modules("backtest/broker/risk_portfolio_overlay.py")
    runner_imports = imported_modules("backtest/broker/runner.py")
    assert "runner" not in result_imports | risk_imports
    assert "result" in runner_imports

    relative_paths = (
        "backtest/broker/runner.py",
        "backtest/broker/result.py",
        "backtest/broker/risk_portfolio_overlay.py",
    )
    assert all(
        len((ROOT / path).read_text(encoding="utf-8").splitlines()) < 500
        for path in relative_paths
    )
