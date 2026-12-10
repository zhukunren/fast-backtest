from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.runtime_host import CancellationToken, RuntimeCancelledError
from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.execution_state_machine import AccountPhases, ExecutionStateMachine, run_account_days
from backtest.portfolio_quotes import mark_account_prices, snapshot_account
from config import apply_config_overrides
from core.contracts.execution import get_execution_policy
from core.exceptions import DataValidationError
from strategies.api import load_strategy_descriptor
from tests.backtest import test_prepared_backtest as preparation_fixtures
from tests_support.backtest_execution import compute_test_backtest

offline_inputs = preparation_fixtures.offline_inputs

PHASE_ORDER = (
    "open_prepare",
    "open_exits",
    "open_entries",
    "close_exits",
    "close_entries",
    "same_day_exits",
    "snapshot",
    "close_decision",
)


def _broker():
    return SimpleBroker(BrokerConfig(initial_cash=10_000.0, enforce_t1=True), SimpleNamespace(enable=False))


def test_account_phases_settle_inventory_before_orders_and_snapshot_before_decisions():
    broker = _broker()
    broker.buy(trade_date="2025-01-02", stock_code="000001.SZ", price=10.0, qty=100)
    events, boundaries, decisions = [], [], []

    def record(name):
        def phase(day):
            events.append((day.date.date().isoformat(), name))
            if name == "open_prepare":
                boundaries.append((day.first_fill, broker.sellable_qty("000001.SZ", trade_date=str(day.date.date()))))
            elif name == "open_exits":
                assert broker.sell(trade_date=str(day.date.date()), stock_code="000001.SZ", price=10.0, qty=100)
            elif name == "open_entries":
                assert broker.buy(trade_date=str(day.date.date()), stock_code="000001.SZ", price=10.0, qty=100)
            elif name == "snapshot":
                mark = mark_account_prices(broker, {"000001.SZ": 10.0}, day.date)
                snapshot = snapshot_account(broker, mark, day.date, initial_capital=10_000.0)
                assert snapshot.equity == snapshot.cash + snapshot.position_value == 10_000.0
                assert len(broker.fills) - day.first_fill == 2
            elif name == "close_decision":
                decisions.append(broker.sellable_qty("000001.SZ", trade_date=str(day.date.date())))

        return phase

    # The keyword insertion order cannot change the financial phase order.
    phases = AccountPhases(**{name: record(name) for name in reversed(PHASE_ORDER)})
    run_account_days(broker=broker, trade_days=("2025-01-03", "2025-01-06"), phases=phases)
    assert events == [(date, name) for date in ("2025-01-03", "2025-01-06") for name in PHASE_ORDER]
    assert boundaries == [(1, 100), (3, 100)]
    assert decisions == [0, 0]


@pytest.mark.parametrize("cancel_after", PHASE_ORDER)
def test_cancellation_stops_before_the_next_account_phase(cancel_after):
    broker = _broker()
    token = CancellationToken()
    events = []

    def record(name):
        def phase(day):
            events.append(name)
            if name == cancel_after:
                token.cancel()

        return phase

    with pytest.raises(RuntimeCancelledError):
        run_account_days(
            broker=broker,
            trade_days=("2025-01-03", "2025-01-06"),
            phases=AccountPhases(**{name: record(name) for name in PHASE_ORDER}),
            check_cancelled=token.raise_if_cancelled,
        )
    assert events == list(PHASE_ORDER[: PHASE_ORDER.index(cancel_after) + 1])


@pytest.mark.parametrize("bad_day", ["not-a-date", "2025-01-02", None])
def test_invalid_calendar_cannot_release_unsettled_inventory(bad_day):
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    with pytest.raises(DataValidationError):
        run_account_days(
            broker=broker,
            trade_days=("2025-01-06", bad_day),
            phases=AccountPhases(snapshot=lambda day: pytest.fail("invalid calendar reached valuation")),
        )
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-03") == 0
    assert len(broker.fills) == 1


@pytest.mark.parametrize("phase", PHASE_ORDER)
def test_invalid_account_handler_is_rejected_before_execution(phase):
    handlers = {"snapshot": lambda day: None, phase: 3}
    with pytest.raises(DataValidationError, match="handler"):
        AccountPhases(**handlers)


def test_failed_account_phase_never_publishes_a_daily_snapshot_or_next_decision():
    broker = _broker()
    original_error = RuntimeError("order phase failed")

    def fail(day):
        broker.buy(trade_date=str(day.date.date()), stock_code="000001.SZ", price=10.0, qty=100)
        raise original_error

    with pytest.raises(RuntimeError) as raised:
        run_account_days(
            broker=broker,
            trade_days=("2025-01-03",),
            phases=AccountPhases(
                open_entries=fail,
                snapshot=lambda day: pytest.fail("failed account day was valued"),
                close_decision=lambda day: pytest.fail("failed account day reached strategy decision"),
            ),
        )
    assert raised.value is original_error
    assert len(broker.fills) == 1  # This abandoned account is not reused as a completed run.


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("current_price", [None, 20.0])
def test_shared_valuation_preserves_prior_marks_and_account_identity(strict, current_price):
    broker = _broker()
    broker.buy(trade_date="2025-01-02", stock_code="000001.SZ", price=10.0, qty=100)
    prices = {} if current_price is None else {"000001.SZ": current_price}
    mark = mark_account_prices(broker, prices, "2025-01-03", strict=strict)
    snapshot = snapshot_account(broker, mark, "2025-01-03", initial_capital=10_000.0)
    assert mark.stale_codes == (("000001.SZ",) if current_price is None else ())
    assert mark.prices == {"000001.SZ": current_price or 10.0}
    assert snapshot.equity == 9000.0 + 100.0 * (current_price or 10.0)
    assert snapshot.net_value == snapshot.equity / 10_000.0
    with pytest.raises(TypeError):
        mark.prices["000001.SZ"] = 99.0


def test_strict_valuation_rejects_unknown_position_value_before_committing_any_mark():
    broker = _broker()
    broker.buy(trade_date="2025-01-02", stock_code="000001.SZ", price=10.0, qty=100)
    position = broker.positions["000001.SZ"]
    position.last_price = float("nan")
    original_date = position.last_date
    with pytest.raises(DataValidationError, match="no valid current or historical mark"):
        mark_account_prices(broker, {}, "2025-01-03", strict=True)
    assert position.last_date == original_date
    # The existing non-strict account policy remains an explicit different policy.
    fallback = mark_account_prices(broker, {}, "2025-01-03", strict=False)
    assert fallback.equity == broker.cash == 9000.0


@pytest.mark.parametrize("engine", ["broker", "fixed_rebalance", "target_weight"])
def test_real_account_consumers_use_the_same_settlement_and_valuation_boundary(offline_inputs, monkeypatch, engine):
    cfg = apply_config_overrides(
        offline_inputs,
        {
            "portfolio.engine": engine,
            "strategy.module": (
                "strategy_library.builtin.target_weight_smoke"
                if engine == "target_weight"
                else offline_inputs.strategy.module
            ),
        },
    )
    descriptor = load_strategy_descriptor(cfg.strategy.module)
    original_run = ExecutionStateMachine.run
    sequences = []

    def observed_run(machine):
        names = tuple(phase.name for phase in machine.phases)
        if "settlement" in names:
            sequences.append(names)
            for name in names:
                assert name == "settlement" or name in PHASE_ORDER
            assert names[0] == "settlement"
            assert names.count("snapshot") == 1
            expected = ("settlement",) + tuple(name for name in PHASE_ORDER if name in names)
            assert names == expected
        return original_run(machine)

    monkeypatch.setattr(ExecutionStateMachine, "run", observed_run)
    fixed = engine == "fixed_rebalance"
    result = compute_test_backtest(
        cfg.backtest.start_time,
        cfg.backtest.end_time,
        cfg=cfg,
        spec=None if fixed else descriptor.spec,
        execution_policy=get_execution_policy(cfg),
        risk_cfg=descriptor.risk_control,
        strategy=None if fixed else descriptor.strategy,
        strategy_descriptor=None if fixed else descriptor,
    )
    assert result.payload.execution is not None
    assert len(sequences) == 1
    assert ("close_decision" in sequences[0]) is (engine == "target_weight")
    assert "open_exits" in sequences[0] and "open_entries" in sequences[0]
