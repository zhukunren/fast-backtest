from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.broker.entry_execution import BrokerEntryExecutor
from backtest.broker.execution_contracts import PriceMeta
from backtest.broker.exit_execution import BrokerExitExecutor
from backtest.broker.order import Position
from backtest.broker.plan import TradePlan
from trading.market_rules import limit_price

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]


def _cost_config(*, enabled: bool = False, commission_rate: float = 0.0, slippage_bps: float = 0.0) -> SimpleNamespace:
    return SimpleNamespace(
        enable=enabled,
        commission_rate=commission_rate,
        min_commission=0.0,
        stamp_duty_rate=0.0,
        slippage_bps=slippage_bps,
        include_buy_commission=True,
        include_sell_commission=True,
    )


def _constraints(
    *, enable_limit: bool = False, enable_volume_limit: bool = False, max_participation_rate: float = 1.0
) -> SimpleNamespace:
    return SimpleNamespace(
        enable_no_trade_day=False,
        enable_limit=enable_limit,
        limit_up_pct=0.098,
        limit_down_pct=0.098,
        enable_volume_limit=enable_volume_limit,
        max_participation_rate=max_participation_rate,
    )


def _price_meta(
    dates: pd.DatetimeIndex,
    *,
    prices: list[float],
    volumes: list[float] | None = None,
    pre_close: list[float] | None = None,
) -> PriceMeta:
    values = np.asarray(prices, dtype=np.float64)
    return {
        "dates": dates.to_numpy(dtype="datetime64[ns]"),
        "open": values.copy(),
        "high": values.copy(),
        "low": values.copy(),
        "close": values.copy(),
        "pre_close": (np.asarray(pre_close, dtype=np.float64) if pre_close is not None else None),
        "volume": (np.asarray(volumes, dtype=np.float64) if volumes is not None else None),
        "stock_name": None,
    }


def _plan(date: pd.Timestamp, *, entry_price_type: str = "open", exit_price_type: str = "close") -> TradePlan:
    return TradePlan(
        stock_code="AAA.SZ",
        signal_date=date,
        entry_date=date,
        exit_date=date,
        entry_price_type=entry_price_type,
        exit_price_type=exit_price_type,
        signal_row=3,
        priority=0,
    )


def _state(
    dates: pd.DatetimeIndex,
    *,
    cash: float = 1000.0,
    allow_partial_fill: bool = True,
    cost_cfg: SimpleNamespace | None = None,
    constraints: SimpleNamespace | None = None,
    prices: list[float] | None = None,
    volumes: list[float] | None = None,
    pre_close: list[float] | None = None,
) -> SimpleNamespace:
    costs = cost_cfg or _cost_config()
    broker = SimpleBroker(
        cfg=BrokerConfig(initial_cash=cash, lot_size=1, allow_partial_fill=allow_partial_fill, cash_buffer_pct=0.0),
        cost_cfg=costs,
        cash=cash,
    )
    price_values = prices or [10.0] * len(dates)
    return SimpleNamespace(
        cfg=SimpleNamespace(portfolio=SimpleNamespace(cash_buffer_pct=0.0, position_size_method="equal")),
        broker=broker,
        price_meta={"AAA.SZ": _price_meta(dates, prices=price_values, volumes=volumes, pre_close=pre_close)},
        constraints=constraints or _constraints(),
        lot_size=1,
        max_positions=1,
        max_gross_exposure=1.0,
        max_single_position_pct=1.0,
        score_col=None,
        score_values=None,
        allow_intraday=False,
        force_close_mode="mark_to_market",
        last_trade_date=dates[-1],
        logger=None,
        entries_by_date={},
        retry_entries_by_date={},
        exits_by_date={},
        intraday_exits_by_date={},
        pending_exits=set(),
        filled_entry_cycles=set(),
    )


def _execute_entry(state: SimpleNamespace, plan: TradePlan, date: pd.Timestamp) -> None:
    BrokerEntryExecutor(state).process_entries(
        [plan],
        date=date,
        date_np=np.datetime64(date, "ns"),
        equity_for_budget=float(state.broker.cash),
        invested_value=0.0,
        price_map_for_budget={},
    )


def test_entry_executor_empty_input_leaves_ledger_unchanged() -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    state = _state(dates)

    BrokerEntryExecutor(state).process_entries(
        [],
        date=dates[0],
        date_np=np.datetime64(dates[0], "ns"),
        equity_for_budget=1000.0,
        invested_value=0.0,
        price_map_for_budget={},
    )

    assert state.broker.cash == 1000.0
    assert state.broker.positions == {}
    assert state.broker.orders == []
    assert state.broker.fills == []


def test_entry_executor_commits_normal_fill_and_cycle_state() -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    state = _state(dates)

    _execute_entry(state, _plan(dates[0]), dates[0])

    assert state.broker.position_qty("AAA.SZ") == 100
    assert state.broker.cash == 0.0
    assert [fill.qty for fill in state.broker.fills] == [100]
    assert state.filled_entry_cycles == {3}


def test_entry_executor_preserves_broker_partial_fill_accounting() -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    state = _state(dates, cash=100.0, cost_cfg=_cost_config(enabled=True, commission_rate=0.10))

    _execute_entry(state, _plan(dates[0]), dates[0])

    assert [fill.qty for fill in state.broker.fills] == [9]
    assert state.broker.position_qty("AAA.SZ") == 9
    assert state.broker.cash == pytest.approx(1.0)


def test_entry_executor_enforces_position_budget_after_costs_and_slippage() -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    state = _state(
        dates, cash=100_000.0, cost_cfg=_cost_config(enabled=True, commission_rate=0.0003, slippage_bps=100.0)
    )
    state.max_gross_exposure = 0.5
    state.max_single_position_pct = 0.5

    _execute_entry(state, _plan(dates[0]), dates[0])

    fill = state.broker.fills[0]
    assert 0 < fill.qty < 5_000
    assert float(state.broker.cash) >= 50_000.0
    assert 100_000.0 - float(state.broker.cash) <= 50_000.0


@pytest.mark.parametrize(
    ("cash_buffer", "gross_limit", "single_limit", "quantities", "cash"),
    [
        (0.0, 1.0, 1.0, [50, 49], 0.1),
        (0.2, 1.0, 1.0, [40, 39], 202.1),
        (0.0, 0.5, 1.0, [25, 24], 505.1),
        (0.0, 1.0, 0.25, [24, 24], 515.2),
    ],
)
def test_ranked_entries_pay_fees_from_shared_cash_with_hard_limits(
    cash_buffer, gross_limit, single_limit, quantities, cash
) -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    state = _state(dates, cost_cfg=_cost_config(enabled=True, commission_rate=0.01))
    state.max_positions = 2
    state.max_gross_exposure = gross_limit
    state.max_single_position_pct = single_limit
    state.cfg.portfolio.cash_buffer_pct = cash_buffer
    state.price_meta["BBB.SZ"] = _price_meta(dates, prices=[10.0])
    first = _plan(dates[0])
    second = replace(first, stock_code="BBB.SZ", signal_row=4, priority=1)

    BrokerEntryExecutor(state).process_entries(
        [first, second],
        date=dates[0],
        date_np=np.datetime64(dates[0], "ns"),
        equity_for_budget=1000.0,
        invested_value=0.0,
        price_map_for_budget={},
    )

    assert [fill.stock_code for fill in state.broker.fills] == ["AAA.SZ", "BBB.SZ"]
    assert [fill.qty for fill in state.broker.fills] == quantities
    assert state.broker.cash == pytest.approx(cash)
    assert state.broker.cash >= 1000.0 * max(cash_buffer, 1 - gross_limit)
    assert all(fill.qty * fill.price + fill.commission <= 1000.0 * single_limit for fill in state.broker.fills)


def test_entry_executor_records_market_risk_rejection_without_fill() -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    locked_price = limit_price(10.0, 0.098, side="up")
    state = _state(dates, constraints=_constraints(enable_limit=True), prices=[locked_price], pre_close=[10.0])

    _execute_entry(state, _plan(dates[0]), dates[0])

    assert state.broker.cash == 1000.0
    assert state.broker.positions == {}
    assert state.broker.fills == []
    assert [order.reason for order in state.broker.orders] == ["limit_locked"]


def test_entry_executor_failed_submission_rolls_back_financial_state() -> None:
    dates = pd.DatetimeIndex([pd.Timestamp("2024-01-02")])
    state = _state(
        dates, cash=100.0, allow_partial_fill=False, cost_cfg=_cost_config(enabled=True, commission_rate=0.10)
    )

    _execute_entry(state, _plan(dates[0]), dates[0])

    assert state.broker.cash == 100.0
    assert state.broker.positions == {}
    assert state.broker.fills == []
    assert [(order.status, order.reason) for order in state.broker.orders] == [("rejected", "insufficient_cash")]


def test_exit_executor_transitions_partial_fill_to_pending_then_closed() -> None:
    dates = pd.date_range("2024-01-02", periods=2, freq="D")
    state = _state(
        dates, constraints=_constraints(enable_volume_limit=True, max_participation_rate=0.5), volumes=[100.0, 100.0]
    )
    state.broker.positions["AAA.SZ"] = Position(stock_code="AAA.SZ", qty=100, avg_cost=10.0, last_price=10.0)
    plan = _plan(dates[0])
    executor = BrokerExitExecutor(state)

    executor.execute_exit_plans([plan], date=dates[0], date_np=np.datetime64(dates[0], "ns"))

    assert state.broker.position_qty("AAA.SZ") == 50
    assert state.pending_exits == {"AAA.SZ"}

    executor.process_open_exits(date=dates[1], date_np=np.datetime64(dates[1], "ns"))

    assert state.broker.position_qty("AAA.SZ") == 0
    assert not state.pending_exits
    assert [fill.qty for fill in state.broker.fills] == [50, 50]


def test_broker_order_owners_keep_one_way_dependencies() -> None:
    def imported_modules(relative_path: str) -> set[str]:
        tree = ast.parse((ROOT / relative_path).read_text(encoding="utf-8"))
        return {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module is not None}

    owner_paths = (
        "src/backtest/broker/execution_contracts.py",
        "src/backtest/broker/entry_execution.py",
        "src/backtest/broker/exit_execution.py",
    )
    for path in owner_paths:
        assert "runner" not in imported_modules(path)

    runner_imports = imported_modules("src/backtest/broker/runner.py")
    assert {"entry_execution", "execution_contracts", "exit_execution"} <= runner_imports


def test_broker_order_owner_files_stay_below_500_lines() -> None:
    relative_paths = (
        "src/backtest/broker/runner.py",
        "src/backtest/broker/execution_contracts.py",
        "src/backtest/broker/entry_execution.py",
        "src/backtest/broker/exit_execution.py",
    )
    line_counts = {path: len((ROOT / path).read_text(encoding="utf-8").splitlines()) for path in relative_paths}

    assert {path: lines for path, lines in line_counts.items() if lines >= 500} == {}
