from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.broker.engine import BrokerConfig, SimpleBroker
from backtest.broker.order import Position
from backtest.decisions.contracts import DecisionIdentity, TargetWeightProgramDecision
from backtest.panel_native import ColumnStore, PricePanel
from backtest.portfolio_quotes import mark_account
from backtest.target_weight.context import build_decision_context
from backtest.target_weight.schedule import build_decision_schedule
from core.exceptions import DataValidationError
from strategies.advanced import PortfolioConstructionSpec
from strategies.api import BaseStrategy, FeatureBatch, LoadedStrategyDescriptor
from strategies.target_weights import ResolvedPortfolioPolicy

pytestmark = pytest.mark.unit


def _construction(frequency="daily", *, dates=()):
    return PortfolioConstructionSpec.from_value(
        {"mode": "target_weight", "rebalance_frequency": frequency, "rebalance_dates": dates}
    )


def _broker():
    return SimpleBroker(BrokerConfig(initial_cash=10_000, enforce_t1=True), SimpleNamespace(enable=False))


class ContextStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "portfolio_construction": {"mode": "target_weight"},
    }
    TARGET_WEIGHT_INPUT_FIELDS = ("close", "score", "new_buy_eligible")

    def compute_features(self, panel):
        return FeatureBatch(columns={"score": panel.column("close").copy()})

    def build_target_weights(self, context):
        return {}


def _program(frame=None, *, include_mask=True, include_score=True):
    if frame is None:
        frame = pd.DataFrame(
            [
                {
                    "stock_code": code,
                    "trade_date": day,
                    "open": price - 1,
                    "high": price + 2,
                    "low": price - 2,
                    "close": price,
                    "volume": 1000.0,
                    "__universe_eligible": code == "000001.SZ",
                }
                for code, price in (("000001.SZ", 12.0), ("000002.SZ", 22.0))
                for day in pd.to_datetime(["2025-01-03", "2025-01-06", "2025-01-07"])
            ]
        )
    if not include_mask:
        frame = frame.drop(columns="__universe_eligible", errors="ignore")
    panel = PricePanel.from_frame(frame.sort_values(["stock_code", "trade_date"]).reset_index(drop=True))
    store = ColumnStore(panel)
    if include_score:
        store.register("score", panel.columns["close"].copy(), owner="fixture")
    descriptor = LoadedStrategyDescriptor.build(module_path="tests.context_fixture", strategy=ContextStrategy())
    return TargetWeightProgramDecision(
        identity=DecisionIdentity(source="strategy"),
        plan=descriptor.plan,
        price_panel=panel,
        column_store=store,
        quote_store=panel.quote_store(),
        trade_days=pd.to_datetime(["2025-01-03", "2025-01-06", "2025-01-07"]),
        policy=ResolvedPortfolioPolicy(1.0, 0.0, 1.0),
        parameters={"lookback": 5, "nested": {"values": [1, 2]}},
    )


def _context(program, broker, day="2025-01-06", *, target=None, feedback=()):
    return build_decision_context(
        program,
        broker,
        pd.Timestamp(day),
        execution_date=pd.Timestamp("2025-01-07"),
        last_target_weights={} if target is None else target,
        execution_feedback=feedback,
    )


def test_daily_schedule_includes_final_decision_without_inventing_next_session():
    days = pd.to_datetime(["2025-01-03", "2025-01-06", "2025-01-07"])
    assert build_decision_schedule(days, _construction()) == {days[0]: days[1], days[1]: days[2], days[2]: None}


@pytest.mark.parametrize(
    ("frequency", "values", "expected"),
    [
        (
            "week_end",
            ["2024-12-27", "2024-12-30", "2024-12-31", "2025-01-02", "2025-01-03"],
            {"2024-12-27": "2024-12-30"},
        ),
        ("week_end", ["2025-01-27", "2025-02-05", "2025-02-06"], {"2025-01-27": "2025-02-05"}),
        ("month_end", ["2025-01-27", "2025-02-05", "2025-02-06"], {"2025-01-27": "2025-02-05"}),
        ("month_end", ["2024-12-30", "2024-12-31", "2025-01-02"], {"2024-12-31": "2025-01-02"}),
        ("week_end", ["2025-01-03"], {}),
        ("month_end", ["2025-01-31"], {}),
    ],
)
def test_period_ends_require_successor_evidence(frequency, values, expected):
    assert build_decision_schedule(pd.to_datetime(values), _construction(frequency)) == {
        pd.Timestamp(day): pd.Timestamp(next_day) for day, next_day in expected.items()
    }


@pytest.mark.parametrize(
    "values", [["2025-01-06", "2025-01-03"], ["2025-01-03", "2025-01-03"], ["2025-01-03 09:30"], [None]]
)
def test_invalid_official_calendars_are_rejected(values):
    with pytest.raises(DataValidationError, match="official trade_days"):
        build_decision_schedule(pd.to_datetime(values), _construction())


def test_custom_dates_must_belong_to_covered_official_calendar():
    days = pd.to_datetime(["2025-01-03", "2025-01-06"])
    assert build_decision_schedule(days, _construction("custom", dates=("2025-01-06",))) == {days[1]: None}
    for missing in ("2025-01-04", "2024-12-31", "2025-01-07"):
        with pytest.raises(DataValidationError, match="covered official calendar"):
            build_decision_schedule(days, _construction("custom", dates=(missing,)))


def test_phase_valuation_uses_open_and_explicit_stale_fallback_without_reading_close():
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    broker.buy(trade_date="2025-01-03", stock_code="000003.SZ", price=7.0, qty=100)
    program = _program()
    mark = mark_account(broker, program.quote_store, "2025-01-06", column="open")
    assert mark.equity == 10_100.0
    assert mark.prices == {"000001.SZ": 11.0, "000003.SZ": 7.0}
    assert mark.stale_codes == ("000003.SZ",)
    assert broker.cash == 8300.0
    assert broker.positions["000001.SZ"].last_price == 11.0
    assert len(broker.fills) == 2
    with pytest.raises(TypeError):
        mark.prices["000001.SZ"] = 999.0


@pytest.mark.parametrize("bad_price", [float("nan"), float("inf"), 0.0, -1.0])
def test_invalid_latest_price_keeps_known_position_value(bad_price):
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    program = _program()
    frame = program.quote_store.to_frame()
    frame.loc[(frame.stock_code == "000001.SZ") & (frame.trade_date == "2025-01-06"), "close"] = bad_price
    program = _program(frame)
    mark = mark_account(broker, program.quote_store, "2025-01-06", column="close")
    assert mark.equity == 10_000.0
    assert mark.stale_codes == ("000001.SZ",)


def test_nonzero_position_without_valid_mark_fails_instead_of_becoming_zero_value():
    broker = _broker()
    broker.positions["000003.SZ"] = Position("000003.SZ", 100, 10.0, float("nan"))
    with pytest.raises(DataValidationError, match="no valid current or historical mark"):
        mark_account(broker, _program().quote_store, "2025-01-06", column="close")


@pytest.mark.parametrize("bad_cash", [float("nan"), float("inf"), -0.01])
def test_invalid_broker_cash_fails_before_valuation(bad_cash):
    broker = _broker()
    broker.cash = bad_cash
    with pytest.raises(DataValidationError, match="broker cash"):
        mark_account(broker, _program().quote_store, "2025-01-06", column="close")


def test_overflowing_position_value_fails():
    broker = _broker()
    broker.positions["000003.SZ"] = Position("000003.SZ", 100, 1.0, 1e308)
    with pytest.raises(DataValidationError, match="broker equity"):
        mark_account(broker, _program().quote_store, "2025-01-06", column="close")


def test_context_separates_actual_drift_from_targets_and_keeps_current_t1_lock():
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    broker.buy(trade_date="2025-01-06", stock_code="000001.SZ", price=11.0, qty=100)
    context = _context(_program(), broker, target={"000001.SZ": 0.3})
    assert context.cash == 7900.0
    assert context.equity == 10_300.0
    assert context.actual_weights == {"000001.SZ": 2400.0 / 10_300.0}
    assert context.last_target_weights == {"000001.SZ": 0.3}
    assert context.positions == {"000001.SZ": 200}
    assert context.sellable_quantities == {"000001.SZ": 100}
    assert broker.sellable_qty("000001.SZ", trade_date="2025-01-06") == 100
    assert context.average_costs == {"000001.SZ": 10.5}
    assert context.mark_prices == {"000001.SZ": 12.0}
    assert context.execution_date == pd.Timestamp("2025-01-07")


def test_context_preserves_noneligible_and_missing_held_symbols_without_fabricating_bars():
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000002.SZ", price=20.0, qty=100)
    broker.buy(trade_date="2025-01-03", stock_code="000003.SZ", price=7.0, qty=100)
    context = _context(_program(), broker)
    frame = context.market_slice.set_index("stock_code")
    assert frame.index.tolist() == ["000001.SZ", "000002.SZ", "000003.SZ"]
    assert frame.new_buy_eligible.tolist() == [True, False, False]
    assert frame.quote_available.tolist() == [True, True, False]
    assert frame.mark_price_stale.tolist() == [False, False, True]
    assert frame.loc["000003.SZ", ["open", "high", "low", "close", "volume", "score"]].isna().all()
    assert context.mark_prices["000003.SZ"] == 7.0
    assert context.sellable_quantities == {"000002.SZ": 100, "000003.SZ": 100}


def test_context_without_universe_mask_allows_all_current_rows():
    frame = _context(_program(include_mask=False), _broker()).market_slice
    assert frame.new_buy_eligible.tolist() == [True, True]


@pytest.mark.parametrize("missing_session", [False, True])
@pytest.mark.parametrize("method", ["equal_weight", "score_weight", "inverse_volatility"])
@pytest.mark.parametrize("invalid_mask", [False, True])
def test_declarative_allocation_keeps_missing_held_names_ineligible(missing_session, method, invalid_mask):
    class Declarative(ContextStrategy):
        STRATEGY_META = {
            **ContextStrategy.STRATEGY_META,
            "portfolio_construction": {
                "mode": "target_weight",
                "allocation_method": method,
                "eligibility_col": "can_allocate",
                "volatility_col": "score",
                "target_exposure": 0.3,
            },
        }
        build_target_weights = None

    program = _program()
    if missing_session:
        frame = program.quote_store.to_frame()
        program = _program(frame.loc[frame.trade_date != "2025-01-06"].copy())
    program.column_store.register(
        "can_allocate", np.ones(program.price_panel.row_count, dtype=int if invalid_mask else bool), owner="fixture"
    )
    descriptor = LoadedStrategyDescriptor.build(module_path="tests.declarative_context_fixture", strategy=Declarative())
    program = replace(program, plan=descriptor.plan)
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    broker.buy(trade_date="2025-01-03", stock_code="000003.SZ", price=7.0, qty=100)
    context = _context(program, broker)
    if invalid_mask:
        with pytest.raises(ValueError, match="eligibility must be non-null boolean"):
            program.plan.execute_target_weights(context)
        return
    frame = context.market_slice.set_index("stock_code")
    assert pd.api.types.is_bool_dtype(frame.can_allocate.dtype)
    assert not frame.can_allocate.isna().any()
    assert not frame.loc["000003.SZ", "can_allocate"]
    assert frame.loc["000003.SZ", ["open", "high", "low", "close", "volume", "score"]].isna().all()
    assert context.mark_prices["000003.SZ"] == 7.0
    expected = {} if missing_session else {"000001.SZ": 0.3}
    assert dict(program.plan.execute_target_weights(context)) == expected
    assert program.column_store.column("can_allocate").all()


def test_whole_missing_quote_session_preserves_positions_on_official_date():
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    frame = _program().quote_store.to_frame()
    program = _program(frame.loc[frame.trade_date != "2025-01-06"].copy())
    context = _context(program, broker)
    snapshot = context.market_slice
    assert len(snapshot) == 1
    assert snapshot.iloc[0].stock_code == "000001.SZ"
    assert snapshot.iloc[0].trade_date == pd.Timestamp("2025-01-06")
    assert not snapshot.iloc[0].quote_available
    assert not snapshot.iloc[0].new_buy_eligible
    assert snapshot.iloc[0].mark_price_stale
    assert pd.isna(snapshot.iloc[0].close)
    assert context.mark_prices == {"000001.SZ": 10.0}
    assert context.equity == 10_000.0
    assert context.sellable_quantities == {"000001.SZ": 100}


def test_empty_account_and_missing_quote_session_remain_valid_zero_exposure():
    frame = _program().quote_store.to_frame()
    program = _program(frame.loc[frame.trade_date != "2025-01-06"].copy())
    broker = _broker()
    broker.cash = 0.0
    context = _context(program, broker)
    assert context.market_slice.empty
    assert context.actual_weights == {}
    assert context.positions == {}
    assert context.cash == context.equity == 0.0


def test_context_uses_indexed_current_rows_without_materializing_quote_history(monkeypatch):
    program = _program()
    seen_dates = []
    index_type = type(program.price_panel.index)
    original = index_type.date_rows

    def date_rows(index, date_id):
        seen_dates.append(pd.Timestamp(index.unique_trade_dates[date_id]))
        return original(index, date_id)

    def no_frame(*args, **kwargs):
        raise AssertionError("decision context cannot materialize complete quote history")

    monkeypatch.setattr(index_type, "date_rows", date_rows)
    monkeypatch.setattr(type(program.quote_store), "to_frame", no_frame)
    context = _context(program, _broker())
    assert len(context.market_slice) == 2
    assert seen_dates == [pd.Timestamp("2025-01-06")]


def test_account_valuation_reads_only_held_quotes_without_scanning_the_market(monkeypatch):
    program = _program()
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    quote_type = type(program.quote_store)
    original = quote_type.position
    observed = []

    def position(quotes, code, day):
        observed.append(code)
        return original(quotes, code, day)

    def reject_market_scan(*args, **kwargs):
        raise AssertionError("account valuation must not scan all market rows")

    monkeypatch.setattr(quote_type, "position", position)
    monkeypatch.setattr(type(program.price_panel.index), "date_rows", reject_market_scan)
    mark = mark_account(broker, program.quote_store, "2025-01-06", column="open")
    assert mark.equity == 10_100.0
    assert observed == ["000001.SZ"]


def test_declared_inputs_fail_when_missing():
    with pytest.raises(DataValidationError, match="TARGET_WEIGHT_INPUT_FIELDS.*score"):
        _context(_program(include_score=False), _broker())


def test_future_rows_and_quote_only_fields_do_not_reach_decision_snapshot():
    original = _program()
    frame = original.quote_store.to_frame()
    frame.loc[frame.trade_date == "2025-01-07", ["open", "high", "low", "close", "volume"]] *= 1000
    mutated = _program(frame)
    mutated = replace(mutated, quote_store=mutated.price_panel.quote_store({"next_open": np.full(len(frame), 9999.0)}))
    first = _context(original, _broker())
    second = _context(mutated, _broker())
    pd.testing.assert_frame_equal(first.market_slice, second.market_slice)
    assert "next_open" not in second.market_slice
    assert second.market_slice.trade_date.tolist() == [pd.Timestamp("2025-01-06")] * 2


def test_context_owns_detached_market_account_and_nested_parameter_data():
    broker = _broker()
    broker.buy(trade_date="2025-01-03", stock_code="000001.SZ", price=10.0, qty=100)
    program = _program()
    target = {"000001.SZ": 0.3}
    feedback = ({"reason": "partial", "details": {"remaining": [100]}},)
    context = _context(program, broker, target=target, feedback=feedback)
    changed = context.market_slice
    changed.loc[:, "close"] = 9999
    target["000001.SZ"] = 0.8
    program.parameters["nested"]["values"].append(3)
    feedback[0]["details"]["remaining"].append(200)
    broker.positions["000001.SZ"].qty = 500
    assert context.market_slice.close.tolist() == [12.0, 22.0]
    assert program.column_store.column("close")[0] == 12.0
    assert context.last_target_weights == {"000001.SZ": 0.3}
    assert context.positions == {"000001.SZ": 100}
    assert context.parameters["nested"]["values"] == (1, 2)
    assert context.execution_feedback[0]["details"]["remaining"] == (100,)
    with pytest.raises(TypeError):
        context.actual_weights["000001.SZ"] = 1.0


def test_context_rejects_nonofficial_or_nonadjacent_execution_dates():
    program = _program()
    with pytest.raises(DataValidationError, match="official trading calendar"):
        _context(program, _broker(), day="2025-01-04")
    with pytest.raises(DataValidationError, match="next official trading session"):
        build_decision_context(
            program, _broker(), "2025-01-03", execution_date=pd.Timestamp("2025-01-07"), last_target_weights={}
        )
