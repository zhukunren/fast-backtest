from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.broker.order import Position
from backtest.panel_native import PricePanel
from backtest.portfolio_quotes import mark_account
from backtest.target_weight.orders import TargetOrderBook, TargetSnapshot
from config import apply_config_overrides, get_config
from strategies.target_weights import ResolvedPortfolioPolicy

pytestmark = pytest.mark.unit


def _book(
    prices, *, volume_overrides=None, open_overrides=None, eligibility_overrides=None, policy=None, cost_overrides=None
):
    volumes = volume_overrides or {}
    opens = open_overrides or {}
    eligibility = eligibility_overrides
    rows = []
    for code, daily in sorted(prices.items()):
        for day, price in sorted(daily.items()):
            row = {
                "stock_code": code,
                "trade_date": pd.Timestamp(day),
                "open": opens.get((code, day), price),
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": volumes.get((code, day), 100_000.0),
            }
            if eligibility is not None:
                row["__universe_eligible"] = bool(eligibility.get((code, day), True))
            rows.append(row)
    frame = pd.DataFrame(rows)
    frame.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
    # Synthetic no-corporate-action quote references are part of this fixture.
    frame["pre_close"] = frame.groupby("stock_code", sort=False)["close"].shift(1).fillna(frame["close"])
    panel = PricePanel.from_frame(frame)
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "portfolio.initial_capital": 10_000.0,
            "portfolio.lot_size": 100,
            "portfolio.allow_partial_fill": True,
            "transaction_cost.enable": False,
            "portfolio.max_positions": 0,
            "trade_constraints.enable_no_trade_day": True,
            "trade_constraints.enable_limit": False,
            "trade_constraints.enable_volume_limit": False,
            **(cost_overrides or {}),
        },
    )
    program = SimpleNamespace(
        quote_store=panel.quote_store(), price_panel=panel, policy=policy or ResolvedPortfolioPolicy(1.0, 0.0, 1.0)
    )
    broker = SimpleBroker(BrokerConfig(initial_cash=10_000.0, lot_size=100, enforce_t1=True), cfg.transaction_cost)
    return TargetOrderBook(program, broker, cfg), broker


def _activate(book, weights, *, day="2025-01-06", target_id="target_1", eligible=None):
    execution_day = pd.Timestamp(day)
    snapshot = TargetSnapshot(
        target_id=target_id,
        decision_date=execution_day - pd.Timedelta(days=1),
        execution_date=execution_day,
        weights=weights,
        eligible_codes=frozenset(weights if eligible is None else eligible),
    )
    mark = mark_account(book.broker, book.program.quote_store, execution_day, column="open")
    book.activate(snapshot, execution_day, mark)


def test_target_snapshot_detaches_mutable_weights_and_eligibility():
    weights = {"000001.SZ": 0.3}
    eligible = {"000001.SZ"}
    snapshot = TargetSnapshot("frozen", pd.Timestamp("2025-01-03"), pd.Timestamp("2025-01-06"), weights, eligible)
    weights["000001.SZ"] = 1.0
    eligible.clear()
    assert snapshot.weights == {"000001.SZ": 0.3}
    assert snapshot.eligible_codes == frozenset({"000001.SZ"})
    with pytest.raises(TypeError):
        snapshot.weights["000001.SZ"] = 0.9


def test_trading_cost_does_not_block_another_stock_when_a_holding_has_drifted_above_its_cap():
    existing, new = "000001.SZ", "000002.SZ"
    date = "2025-01-06"
    book, broker = _book(
        {existing: {date: 10.0}, new: {date: 10.0}},
        policy=ResolvedPortfolioPolicy(1.0, 0.0, 0.5),
        cost_overrides={"transaction_cost.enable": True, "transaction_cost.min_commission": 5.0},
    )
    broker.positions[existing] = Position(existing, 600, 10.0, 10.0)
    broker.cash = 4000.0
    _activate(book, {existing: 0.6, new: 0.2}, day=date)
    book.execute_open(pd.Timestamp(date))
    assert [(fill.stock_code, fill.qty) for fill in broker.fills] == [(new, 200)]
    assert broker.position_qty(existing) == 600


def test_opening_sides_preserve_frozen_targets_and_same_day_idempotency():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}, "000002.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}}
    )
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=1000)
    _activate(book, {"000002.SZ": 1.0})
    day = pd.Timestamp("2025-01-06")
    with pytest.raises(ValueError, match="completed sell phase"):
        book.execute_open_buys(day)
    assert broker.cash == 0.0 and broker.position_qty("000001.SZ") == 1000
    book.execute_open_sells(day)
    assert broker.cash == 10_000.0 and not broker.positions
    with pytest.raises(ValueError, match="unfinished opening"):
        _activate(book, {}, day="2025-01-07", target_id="replacement")
    book.execute_open_buys(day)
    assert broker.position_qty("000002.SZ") == 1000
    order_count, fill_count = len(broker.orders), len(broker.fills)
    book.execute_open_sells(day)
    book.execute_open_buys(day)
    book.execute_open(day)
    assert (len(broker.orders), len(broker.fills)) == (order_count, fill_count)


def test_failed_buy_phase_cannot_be_resumed_with_half_processed_candidates(monkeypatch):
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}})
    _activate(book, {"000001.SZ": 0.3})
    day = pd.Timestamp("2025-01-06")
    book.execute_open_sells(day)
    original = RuntimeError("buy preparation failed")

    def fail(*args):
        raise original

    monkeypatch.setattr(book, "_buy_quantities", fail)
    with pytest.raises(RuntimeError) as raised:
        book.execute_open_buys(day)
    assert raised.value is original
    with pytest.raises(ValueError, match="previously failed"):
        book.execute_open_buys(day)
    assert broker.cash == 10_000.0 and broker.fills == []


def test_absolute_thirty_percent_target_retains_seventy_percent_cash():
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}})
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000001.SZ") == 300
    assert broker.cash == 7000.0
    orders, fills, intents = book.frames()
    assert orders.filled_qty.tolist() == [300]
    assert fills.cash_delta.tolist() == [-3000.0]
    assert intents.status.tolist() == ["filled"]
    assert intents.remaining_qty.tolist() == [0]


def test_open_marks_once_per_buy_and_uses_actual_post_fill_cash(monkeypatch):
    from backtest.target_weight import orders

    prices = {code: {"2025-01-03": 10.0, "2025-01-06": 10.0} for code in ("000001.SZ", "000002.SZ")}
    book, broker = _book(
        prices,
        cost_overrides={
            "transaction_cost.enable": True,
            "transaction_cost.commission_rate": 0.0,
            "transaction_cost.min_commission": 5.0,
            "transaction_cost.slippage_bps": 0.0,
            "transaction_cost.include_buy_commission": True,
        },
    )
    _activate(book, {"000001.SZ": 0.5, "000002.SZ": 0.5})
    original = orders.mark_account
    observed = []

    def record_mark(*args, **kwargs):
        result = original(*args, **kwargs)
        observed.append((broker.cash, result.equity, dict(result.prices)))
        return result

    monkeypatch.setattr(orders, "mark_account", record_mark)
    book.execute_open(pd.Timestamp("2025-01-06"))

    assert observed == [(10_000.0, 10_000.0, {}), (4_995.0, 9_995.0, {"000001.SZ": 10.0})]
    assert [fill.qty for fill in broker.fills] == [500, 400]
    assert broker.cash == 990.0


def test_blocked_sell_does_not_fund_buys_and_actual_cash_is_shared_proportionally():
    prices = {code: {"2025-01-03": 10.0, "2025-01-06": 10.0} for code in ("000001.SZ", "000002.SZ", "000003.SZ")}
    book, broker = _book(prices, open_overrides={("000003.SZ", "2025-01-06"): 0.0})
    broker.buy(trade_date="2025-01-03", stock_code="000003.SZ", price=10.0, qty=600)
    _activate(book, {"000002.SZ": 0.5, "000001.SZ": 0.5})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000003.SZ") == 600
    assert broker.position_qty("000001.SZ") == 200
    assert broker.position_qty("000002.SZ") == 200
    assert broker.cash == 0.0
    assert broker.orders[1].side == "sell"
    assert broker.orders[1].reason == "no_trade_day"
    assert [intent.remaining_qty for intent in book.active if intent.side == "buy"] == [300, 300]


def test_partial_buys_retry_only_remaining_quantity_after_blocked_sell_recovers():
    prices = {
        code: {"2025-01-03": 10.0, "2025-01-06": 10.0, "2025-01-07": 10.0}
        for code in ("000001.SZ", "000002.SZ", "000003.SZ")
    }
    book, broker = _book(prices, open_overrides={("000003.SZ", "2025-01-06"): 0.0})
    broker.buy(trade_date="2025-01-03", stock_code="000003.SZ", price=10.0, qty=600)
    _activate(book, {"000002.SZ": 0.5, "000001.SZ": 0.5})

    book.execute_open(pd.Timestamp("2025-01-06"))
    assert {code: broker.position_qty(code) for code in ("000001.SZ", "000002.SZ", "000003.SZ")} == {
        "000001.SZ": 200,
        "000002.SZ": 200,
        "000003.SZ": 600,
    }

    book.execute_open(pd.Timestamp("2025-01-07"))

    assert set(broker.positions) == {"000001.SZ", "000002.SZ"}
    assert broker.position_qty("000001.SZ") == broker.position_qty("000002.SZ") == 500
    assert broker.cash == 0.0
    assert [(fill.stock_code, fill.side, fill.qty) for fill in broker.fills if fill.source == "target_weight"] == [
        ("000001.SZ", "buy", 200),
        ("000002.SZ", "buy", 200),
        ("000003.SZ", "sell", 600),
        ("000001.SZ", "buy", 300),
        ("000002.SZ", "buy", 300),
    ]
    assert [intent.attempts for intent in book.active] == [2, 2, 2]
    assert [intent.remaining_qty for intent in book.active] == [0, 0, 0]


def test_execution_eligibility_change_blocks_new_buy_until_it_recovers():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0, "2025-01-07": 10.0}},
        eligibility_overrides={("000001.SZ", "2025-01-06"): False, ("000001.SZ", "2025-01-07"): True},
    )
    _activate(book, {"000001.SZ": 0.3})

    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.positions == {}
    assert book.intents[0].status == "pending"
    assert book.intents[0].reason == "execution_ineligible"
    assert book.intents[0].remaining_qty == 300

    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.position_qty("000001.SZ") == 300
    assert broker.cash == 7000.0
    assert book.intents[0].attempts == 2
    assert book.intents[0].status == "filled"


def test_execution_ineligibility_does_not_block_liquidating_an_existing_position():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 11.0}},
        eligibility_overrides={("000001.SZ", "2025-01-06"): False},
    )
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=300)
    _activate(book, {})

    book.execute_open(pd.Timestamp("2025-01-06"))

    assert broker.positions == {}
    assert broker.cash == 10_300.0
    assert book.intents[0].status == "filled"


def test_lower_limit_blocks_liquidation_until_a_later_open_is_executable():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0, "2025-01-07": 10.0}},
        open_overrides={("000001.SZ", "2025-01-06"): 9.0},
        cost_overrides={"trade_constraints.enable_limit": True},
    )
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=300)
    _activate(book, {})

    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000001.SZ") == 300
    assert book.intents[0].reason == "limit_locked"

    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.positions == {}
    assert broker.cash == 10_000.0
    assert book.intents[0].attempts == 2
    assert book.intents[0].status == "filled"


def test_completed_period_target_does_not_rebalance_again_after_price_drift():
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0, "2025-01-07": 15.0}})
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.position_qty("000001.SZ") == 300
    assert broker.cash == 7000.0
    assert len(broker.fills) == 1
    assert book.intents[0].attempts == 1


def test_duplicate_open_attempt_is_idempotent():
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}})
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert len(broker.orders) == len(broker.fills) == 1
    assert broker.cash == 7000.0
    assert book.intents[0].attempts == 1


def test_new_cash_target_cancels_unfilled_buy_instead_of_retrying_it():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0, "2025-01-07": 10.0}},
        open_overrides={("000001.SZ", "2025-01-06"): 0.0},
    )
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    _activate(book, {}, day="2025-01-07", target_id="target_2")
    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.positions == {}
    assert broker.cash == 10_000.0
    assert book.intents[0].status == "cancelled"
    assert book.intents[0].reason == "superseded"
    assert len(broker.fills) == 0


def test_empty_target_sells_existing_holdings_and_keeps_real_cash():
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 12.0}})
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=300)
    _activate(book, {})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.positions == {}
    assert broker.cash == 10_600.0
    assert book.intents[0].filled_qty == 300


def test_missing_execution_quote_freezes_quantity_from_prior_close_and_retries_only_that_quantity():
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-07": 20.0}})
    _activate(book, {"000001.SZ": 0.3})
    assert book.intents[0].initial_qty == 300
    assert book.intents[0].sizing_source == "last_known_close"
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.positions == {}
    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.position_qty("000001.SZ") == 300
    assert broker.cash == 4000.0
    assert book.intents[0].attempts == 2


def test_star_quantity_keeps_one_share_step_after_two_hundred_share_minimum():
    book, broker = _book({"688001.SH": {"2025-01-03": 10.0, "2025-01-06": 10.0}})
    _activate(book, {"688001.SH": 0.333})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("688001.SH") == 333
    assert broker.cash == 6670.0


def test_cash_buffer_is_applied_once_to_absolute_target_weights():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}}, policy=ResolvedPortfolioPolicy(0.3, 0.7, 1.0)
    )
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000001.SZ") == 300
    assert broker.cash == 7000.0


def test_minimum_commission_enters_affordability_before_stable_lot_remainder():
    prices = {code: {"2025-01-03": 10.0, "2025-01-06": 10.0} for code in ("000001.SZ", "000002.SZ")}
    book, broker = _book(
        prices,
        cost_overrides={
            "transaction_cost.enable": True,
            "transaction_cost.commission_rate": 0.0,
            "transaction_cost.min_commission": 5.0,
            "transaction_cost.slippage_bps": 0.0,
            "transaction_cost.include_buy_commission": True,
        },
    )
    _activate(book, {"000002.SZ": 0.5, "000001.SZ": 0.5})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000001.SZ") == 500
    assert broker.position_qty("000002.SZ") == 400
    assert broker.cash == 990.0
    assert [fill.commission for fill in broker.fills] == [5.0, 5.0]


def test_open_limit_price_blocks_order_until_next_executable_session():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 11.0, "2025-01-07": 11.0}},
        cost_overrides={"trade_constraints.enable_limit": True},
    )
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert not broker.fills
    assert book.intents[0].reason == "limit_locked"
    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.position_qty("000001.SZ") == 200


def test_opening_phase_availability_ignores_final_daily_volume():
    positions = []
    for final_volume in (0.0, 100_000.0):
        book, broker = _book(
            {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}},
            volume_overrides={("000001.SZ", "2025-01-06"): final_volume},
        )
        _activate(book, {"000001.SZ": 0.3})
        book.execute_open(pd.Timestamp("2025-01-06"))
        positions.append(broker.position_qty("000001.SZ"))

    assert positions == [300, 300]


def test_missing_opening_quote_is_a_no_trade_day_even_with_final_daily_volume():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}}, open_overrides={("000001.SZ", "2025-01-06"): 0.0}
    )
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))

    assert broker.positions == {}
    assert book.intents[0].reason == "no_trade_day"


def test_order_book_retries_t1_blocked_reduction_on_next_session():
    book, broker = _book({"000001.SZ": {"2025-01-06": 10.0, "2025-01-07": 11.0}})
    broker.buy(trade_date="2025-01-06", stock_code="000001.SZ", price=10.0, qty=300)
    _activate(book, {})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000001.SZ") == 300
    assert book.intents[0].reason == "t_plus_one"
    assert book.intents[0].status == "pending"
    book.execute_open(pd.Timestamp("2025-01-07"))
    assert broker.positions == {}
    assert broker.cash == 10_300.0
    assert book.intents[0].attempts == 2
    assert book.intents[0].status == "filled"


def test_expired_unfilled_target_keeps_remaining_quantity_and_reason():
    book, broker = _book(
        {"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}}, open_overrides={("000001.SZ", "2025-01-06"): 0.0}
    )
    _activate(book, {"000001.SZ": 0.3})
    book.execute_open(pd.Timestamp("2025-01-06"))
    book.finish()
    assert broker.cash == 10_000.0
    assert book.intents[0].remaining_qty == 300
    assert book.intents[0].status == "expired"
    assert book.intents[0].reason == "window_end"


def test_existing_drift_violation_does_not_block_a_buy_that_leaves_it_unchanged():
    prices = {
        "000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 20.0},
        "000002.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0},
    }
    book, broker = _book(
        prices, policy=ResolvedPortfolioPolicy(1.0, 0.0, 0.5), open_overrides={("000001.SZ", "2025-01-06"): 0.0}
    )
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=400)
    _activate(book, {"000001.SZ": 0.4, "000002.SZ": 0.2})
    book.execute_open(pd.Timestamp("2025-01-06"))
    # A stays at 8000/14000 while the blocked reduction remains pending.
    # Buying B for 2000 changes neither equity nor A's existing exposure.
    assert broker.position_qty("000001.SZ") == 400
    assert broker.position_qty("000002.SZ") == 200
    assert broker.cash == 4000.0


def test_held_symbol_outside_quote_universe_keeps_retryable_sell_intent():
    book, broker = _book({"000001.SZ": {"2025-01-03": 10.0, "2025-01-06": 10.0}})
    broker.buy(trade_date="2025-01-03", stock_code="000003.SZ", price=7.0, qty=100)
    _activate(book, {})
    book.execute_open(pd.Timestamp("2025-01-06"))
    assert broker.position_qty("000003.SZ") == 100
    assert broker.cash == 9300.0
    assert book.intents[0].initial_qty == 100
    assert book.intents[0].remaining_qty == 100
    assert book.intents[0].status == "pending"
    assert book.intents[0].reason == "missing_quote"
