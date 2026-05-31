from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.api.models import RunSpec
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain.cashflow import PendingCashBucket
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide, PositionSide, SignalIntent
from engine_v2.domain.intents import TargetIntent
from engine_v2.domain.positions import PositionLot
from engine_v2.portfolio import (
    EqualWeightSizingPolicy,
    GridRebalancePortfolioPolicy,
    IntentNormalizer,
    ManagedExitPortfolioPolicy,
    MaxPositionsPortfolioPolicy,
    PyramidAddPortfolioPolicy,
    RebalanceToTargetPortfolioPolicy,
    RiskOverlayReducePortfolioPolicy,
    ScoreWeightedTopNPortfolioPolicy,
    PortfolioContext,
    SequentialEntryPortfolioPolicy,
    SignalPassthroughPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
    TopNRankPolicy,
)
from engine_v2.api.errors import InvalidEngineRequestError


pytestmark = pytest.mark.unit


def _make_run_spec(
    *,
    initial_cash: float = 10_000.0,
    max_margin_loan: float = 0.0,
    margin_buffer_ratio: float = 0.0,
    sell_cash_settlement_lag: int = 1,
) -> RunSpec:
    return RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-31",
        universe=("AAA.SZ", "BBB.SZ", "CCC.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=initial_cash,
        sell_cash_settlement_lag=sell_cash_settlement_lag,
        max_margin_loan=max_margin_loan,
        margin_buffer_ratio=margin_buffer_ratio,
    )


def _make_context(
    *,
    existing_positions: tuple[PositionLot, ...] = (),
    cash: float | None = None,
    equity: float | None = None,
    run_spec: RunSpec | None = None,
    pending_proceeds: tuple[PendingCashBucket, ...] = (),
) -> PortfolioContext:
    frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                "close": [10.0, 11.0],
                "open": [10.0, 10.0],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                "close": [20.0, 21.0],
                "open": [20.0, 20.0],
            }
        ),
        "CCC.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                "close": [8.0, 8.0],
                "open": [8.0, 8.0],
            }
        ),
    }
    return PortfolioContext(
        run_spec=run_spec or _make_run_spec(),
        market_data=MarketDataBundle(
            prices=PricePanel(frames=frames),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
        ),
        existing_positions=existing_positions,
        cash=cash,
        equity=equity,
        pending_proceeds=pending_proceeds,
    )


def test_intent_normalizer_rejects_non_signal_intents() -> None:
    normalizer = IntentNormalizer()

    with pytest.raises(InvalidEngineRequestError, match="only supports SignalIntent"):
        normalizer.normalize(
            (
                TargetIntent(
                    trade_date="2024-01-02",
                    symbol="AAA.SZ",
                    target_weight=0.5,
                ),
            )
        )


def test_intent_normalizer_defaults_to_long_only_sides() -> None:
    normalizer = IntentNormalizer()

    with pytest.raises(InvalidEngineRequestError, match="unsupported SignalIntent side"):
        normalizer.normalize(
            (
                SignalIntent(
                    "2024-01-02",
                    "AAA.SZ",
                    IntentSide.SHORT,
                    1.0,
                    metadata={"requested_quantity": 8.0},
                ),
            )
        )


def test_topn_rank_policy_and_equal_weight_sizer_are_deterministic() -> None:
    intents = (
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-02", "CCC.SZ", IntentSide.LONG, 1.0),
    )

    selected = TopNRankPolicy(top_n=2).select(intents)
    weights = EqualWeightSizingPolicy().allocate(selected)

    assert [intent.symbol for intent in selected] == ["AAA.SZ", "BBB.SZ"]
    assert weights == {"AAA.SZ": 0.5, "BBB.SZ": 0.5}


def test_score_weighted_topn_portfolio_policy_sizes_by_signal_score() -> None:
    context = _make_context(
        run_spec=_make_run_spec(initial_cash=1_000.0),
        cash=1_000.0,
        equity=1_000.0,
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 3.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
    )

    result = ScoreWeightedTopNPortfolioPolicy(top_n=2, lot_size=1, sizing_denominator=2).build_orders(
        intents=intents,
        context=context,
    )

    assert [(order.symbol, order.quantity) for order in result.orders] == [
        ("AAA.SZ", 75.0),
        ("BBB.SZ", 12.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["target_weight"] == pytest.approx(0.75)
    assert result.orders[1].metadata["target_weight"] == pytest.approx(0.25)
    assert result.orders[0].metadata["source"] == "score_weighted_topn_policy"


def test_topn_equal_weight_portfolio_policy_builds_entry_and_exit_orders() -> None:
    existing = (
        PositionLot(
            symbol="CCC.SZ",
            side=PositionSide.LONG,
            open_date="2023-12-20",
            quantity=300.0,
            cost_basis=7.5,
        ),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 9.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 5.0),
        SignalIntent("2024-01-02", "CCC.SZ", IntentSide.EXIT_LONG, 1.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1).build_orders(
        intents=intents,
        context=_make_context(existing_positions=existing),
    )
    orders = result.orders

    assert [(order.symbol, order.side.value, order.quantity) for order in orders] == [
        ("CCC.SZ", "sell", 300.0),
        ("AAA.SZ", "buy", 1200.0),
    ]
    assert result.rejections == ()
    assert orders[0].reason == "signal_exit"
    assert orders[1].reason == "top_n_entry"
    assert orders[1].metadata["target_weight"] == 1.0
    assert orders[1].metadata["reserved_cash"] == pytest.approx(12_000.0)
    assert orders[1].metadata["sizing_pending_proceeds_before"] == pytest.approx(2_400.0)
    assert orders[1].metadata["order_sequence"] == 2


def test_topn_equal_weight_portfolio_policy_uses_next_open_proxy_and_records_cash_rejection() -> None:
    context = PortfolioContext(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-31",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        market_data=MarketDataBundle(
            prices=PricePanel(
                frames={
                    "AAA.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                            "close": [10.0, 11.0],
                            "open": [10.0, 400.0],
                        }
                    ),
                    "BBB.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                            "close": [10.0, 11.0],
                            "open": [10.0, 600.0],
                        }
                    ),
                }
            ),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
        ),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=2, lot_size=1).build_orders(intents=intents, context=context)

    assert [(order.symbol, order.quantity) for order in result.orders] == [("AAA.SZ", 1.0)]
    assert result.orders[0].metadata["price_proxy"] == pytest.approx(400.0)
    assert len(result.rejections) == 1
    assert result.rejections[0].stage == "portfolio"
    assert result.rejections[0].reason_code == "insufficient_cash"
    assert result.rejections[0].symbol == "BBB.SZ"


def test_topn_equal_weight_portfolio_policy_reserves_min_commission_in_sizing() -> None:
    context = _make_context(cash=104.0, equity=104.0, run_spec=_make_run_spec(initial_cash=104.0))
    intents = (SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 1.0),)

    result = TopNEqualWeightPortfolioPolicy(
        top_n=1,
        lot_size=1,
        min_commission=5.0,
    ).build_orders(intents=intents, context=context)

    assert result.rejections == ()
    assert len(result.orders) == 1
    assert result.orders[0].quantity == pytest.approx(9.0)
    assert result.orders[0].metadata["reserved_cash"] == pytest.approx(95.0)


def test_topn_equal_weight_portfolio_policy_uses_signal_close_sell_proxy() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=9.0,
        ),
    )
    context = PortfolioContext(
        run_spec=_make_run_spec(initial_cash=1.0, sell_cash_settlement_lag=1),
        market_data=MarketDataBundle(
            prices=PricePanel(
                frames={
                    "AAA.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                            "close": [12.0, 50.0],
                            "open": [10.0, 99.0],
                        }
                    ),
                    "BBB.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                            "close": [20.0, 21.0],
                            "open": [20.0, 10.0],
                        }
                    ),
                }
            ),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
        ),
        existing_positions=existing,
        cash=0.0,
        equity=1_200.0,
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.EXIT_LONG, 1.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(
        top_n=1,
        lot_size=1,
        sell_timing="signal_close",
    ).build_orders(intents=intents, context=context)

    assert [(order.symbol, order.side.value) for order in result.orders] == [("AAA.SZ", "sell"), ("BBB.SZ", "buy")]
    assert result.orders[0].metadata["price_proxy"] == pytest.approx(12.0)
    assert result.orders[0].metadata["price_proxy_timing"] == "signal_close"
    assert result.orders[0].metadata["sizing_cash_date"] == "2024-01-02"
    assert result.orders[1].metadata["sizing_cash_date"] == "2024-01-03"
    assert result.orders[1].metadata["sizing_buying_power_before"] == pytest.approx(1_200.0)


def test_topn_equal_weight_portfolio_policy_can_size_against_fixed_slot_count() -> None:
    context = _make_context(run_spec=_make_run_spec(initial_cash=1_000.0))
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=4, lot_size=1, sizing_denominator=4).build_orders(
        intents=intents,
        context=context,
    )

    assert [(order.symbol, order.quantity) for order in result.orders] == [("AAA.SZ", 25.0)]
    assert result.rejections == ()
    assert result.orders[0].metadata["target_weight"] == pytest.approx(0.25)
    assert result.orders[0].metadata["reserved_cash"] == pytest.approx(250.0)


def test_topn_equal_weight_fixed_slot_sizes_from_equity_not_remaining_cash() -> None:
    context = _make_context(
        run_spec=_make_run_spec(initial_cash=1_000.0),
        cash=750.0,
        equity=1_000.0,
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=4, lot_size=1, sizing_denominator=4).build_orders(
        intents=intents,
        context=context,
    )

    assert [(order.symbol, order.quantity) for order in result.orders] == [
        ("AAA.SZ", 25.0),
        ("BBB.SZ", 12.0),
    ]
    assert result.rejections == ()
    assert [order.metadata["reserved_cash"] for order in result.orders] == pytest.approx([250.0, 240.0])
    assert result.orders[0].metadata["sizing_buying_power_before"] == pytest.approx(750.0)
    assert result.orders[1].metadata["sizing_buying_power_before"] == pytest.approx(500.0)


def test_sequential_entry_portfolio_policy_consumes_buying_power_per_entry() -> None:
    context = PortfolioContext(
        run_spec=RunSpec(
            start_date="2024-01-02",
            end_date="2024-01-31",
            universe=("AAA.SZ", "BBB.SZ"),
            benchmark=None,
            frequency=Frequency.DAILY,
            execution_timing=ExecutionTiming.NEXT_OPEN,
            initial_cash=1_000.0,
        ),
        market_data=MarketDataBundle(
            prices=PricePanel(
                frames={
                    "AAA.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                            "close": [10.0, 10.0],
                            "open": [10.0, 400.0],
                        }
                    ),
                    "BBB.SZ": pd.DataFrame(
                        {
                            "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
                            "close": [10.0, 10.0],
                            "open": [10.0, 600.0],
                        }
                    ),
                }
            ),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03")),
        ),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
    )

    result = SequentialEntryPortfolioPolicy(top_n=2, lot_size=1).build_orders(intents=intents, context=context)

    assert [(order.symbol, order.quantity) for order in result.orders] == [
        ("AAA.SZ", 1.0),
        ("BBB.SZ", 1.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["entry_mode"] == "sequential_entry"
    assert result.orders[0].metadata["remaining_entry_candidates_before"] == 2
    assert result.orders[1].metadata["remaining_entry_candidates_before"] == 1
    assert result.orders[1].metadata["sizing_buying_power_before"] == pytest.approx(600.0)
    assert result.orders[1].metadata["reserved_cash"] == pytest.approx(600.0)


def test_sequential_entry_portfolio_policy_rejects_when_current_budget_is_below_lot() -> None:
    context = _make_context(run_spec=_make_run_spec(initial_cash=199.0), cash=199.0)
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
    )

    result = SequentialEntryPortfolioPolicy(top_n=2, lot_size=10).build_orders(intents=intents, context=context)

    assert result.orders == ()
    assert [(item.symbol, item.reason_code) for item in result.rejections] == [
        ("AAA.SZ", "insufficient_cash"),
        ("BBB.SZ", "insufficient_cash"),
    ]
    assert result.rejections[0].metadata["entry_mode"] == "sequential_entry"
    assert result.rejections[0].metadata["remaining_entry_candidates_before"] == 2
    assert result.rejections[1].metadata["remaining_entry_candidates_before"] == 1


def test_topn_equal_weight_portfolio_policy_rejects_later_entries_without_buying_power() -> None:
    run_spec = _make_run_spec(initial_cash=10_000.0)
    frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                "close": [10.0, 10.0, 10.0],
                "open": [10.0, 10.0, 10.0],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                "close": [20.0, 20.0, 20.0],
                "open": [20.0, 20.0, 20.0],
            }
        ),
    }
    context = PortfolioContext(
        run_spec=run_spec,
        market_data=MarketDataBundle(
            prices=PricePanel(frames=frames),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
        ),
        existing_positions=(),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-03", "BBB.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1).build_orders(intents=intents, context=context)

    assert [(order.trade_date, order.symbol, order.quantity) for order in result.orders] == [
        ("2024-01-02", "AAA.SZ", 1000.0),
    ]
    assert len(result.rejections) == 1
    assert result.rejections[0].trade_date == "2024-01-03"
    assert result.rejections[0].symbol == "BBB.SZ"
    assert result.rejections[0].reason_code == "insufficient_cash"
    assert result.rejections[0].metadata["sizing_buying_power_before"] == pytest.approx(0.0)


def test_topn_equal_weight_portfolio_policy_uses_pending_proceeds_for_later_sizing() -> None:
    run_spec = _make_run_spec(initial_cash=10_000.0)
    frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                "close": [10.0, 10.0, 10.0],
                "open": [10.0, 10.0, 10.0],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-04")],
                "close": [20.0, 20.0, 20.0],
                "open": [20.0, 20.0, 20.0],
            }
        ),
    }
    context = PortfolioContext(
        run_spec=run_spec,
        market_data=MarketDataBundle(
            prices=PricePanel(frames=frames),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
        ),
        existing_positions=(),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-03", "AAA.SZ", IntentSide.EXIT_LONG, 1.0),
        SignalIntent("2024-01-03", "BBB.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1).build_orders(intents=intents, context=context)

    assert [(order.trade_date, order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("2024-01-02", "AAA.SZ", "buy", 1000.0),
        ("2024-01-03", "AAA.SZ", "sell", 1000.0),
        ("2024-01-03", "BBB.SZ", "buy", 500.0),
    ]
    assert result.orders[2].metadata["sizing_pending_proceeds_before"] == pytest.approx(10_000.0)
    assert result.orders[2].metadata["sizing_buying_power_before"] == pytest.approx(10_000.0)
    assert result.rejections == ()


def test_topn_equal_weight_portfolio_policy_respects_explicit_zero_cash() -> None:
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
        intents=intents,
        context=_make_context(cash=0.0),
    )

    assert result.orders == ()
    assert len(result.rejections) == 1
    assert result.rejections[0].reason_code == "insufficient_cash"
    assert result.rejections[0].metadata["sizing_buying_power_before"] == pytest.approx(0.0)
    assert result.rejections[0].metadata["sizing_settled_cash_before"] == pytest.approx(0.0)
    assert result.rejections[0].metadata["sizing_margin_headroom_before"] == pytest.approx(0.0)


def test_topn_equal_weight_portfolio_policy_seeds_pending_proceeds_from_context() -> None:
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
        intents=intents,
        context=_make_context(
            cash=0.0,
            pending_proceeds=(PendingCashBucket(release_date="2024-01-02", amount=100.0),),
        ),
    )

    assert [(order.symbol, order.quantity) for order in result.orders] == [("AAA.SZ", 10.0)]
    assert result.rejections == ()
    assert result.orders[0].metadata["sizing_settled_cash_before"] == pytest.approx(100.0)
    assert result.orders[0].metadata["sizing_pending_proceeds_before"] == pytest.approx(0.0)
    assert result.orders[0].metadata["sizing_buying_power_before"] == pytest.approx(100.0)


def test_topn_equal_weight_portfolio_policy_uses_margin_headroom_for_initial_sizing() -> None:
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
        intents=intents,
        context=_make_context(run_spec=_make_run_spec(initial_cash=100.0, max_margin_loan=50.0)),
    )

    assert [(order.symbol, order.quantity) for order in result.orders] == [("AAA.SZ", 15.0)]
    assert result.rejections == ()
    assert result.orders[0].metadata["reserved_cash"] == pytest.approx(150.0)
    assert result.orders[0].metadata["sizing_settled_cash_before"] == pytest.approx(100.0)
    assert result.orders[0].metadata["sizing_margin_headroom_before"] == pytest.approx(50.0)
    assert result.orders[0].metadata["sizing_margin_debt_before"] == pytest.approx(0.0)
    assert result.orders[0].metadata["sizing_buying_power_before"] == pytest.approx(150.0)
    assert result.orders[0].metadata["sizing_settled_cash_after"] == pytest.approx(0.0)
    assert result.orders[0].metadata["sizing_margin_headroom_after"] == pytest.approx(0.0)
    assert result.orders[0].metadata["sizing_margin_debt_after"] == pytest.approx(50.0)
    assert result.orders[0].metadata["sizing_buying_power_after"] == pytest.approx(0.0)


def test_topn_equal_weight_portfolio_policy_applies_margin_buffer_to_initial_sizing() -> None:
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
        intents=intents,
        context=_make_context(
            run_spec=_make_run_spec(
                initial_cash=100.0,
                max_margin_loan=100.0,
                margin_buffer_ratio=0.25,
            )
        ),
    )

    assert [(order.symbol, order.quantity) for order in result.orders] == [("AAA.SZ", 17.0)]
    assert result.rejections == ()
    assert result.orders[0].metadata["reserved_cash"] == pytest.approx(170.0)
    assert result.orders[0].metadata["sizing_settled_cash_before"] == pytest.approx(100.0)
    assert result.orders[0].metadata["sizing_margin_headroom_before"] == pytest.approx(75.0)
    assert result.orders[0].metadata["sizing_margin_debt_before"] == pytest.approx(0.0)
    assert result.orders[0].metadata["sizing_buying_power_before"] == pytest.approx(175.0)
    assert result.orders[0].metadata["sizing_settled_cash_after"] == pytest.approx(0.0)
    assert result.orders[0].metadata["sizing_margin_headroom_after"] == pytest.approx(5.0)
    assert result.orders[0].metadata["sizing_margin_debt_after"] == pytest.approx(70.0)
    assert result.orders[0].metadata["sizing_buying_power_after"] == pytest.approx(5.0)


def test_topn_equal_weight_portfolio_policy_releases_sizing_margin_headroom_after_repayment() -> None:
    run_spec = _make_run_spec(initial_cash=100.0, max_margin_loan=50.0, sell_cash_settlement_lag=0)
    frames = {
        "AAA.SZ": pd.DataFrame(
            {
                "trade_date": [
                    pd.Timestamp("2024-01-02"),
                    pd.Timestamp("2024-01-03"),
                    pd.Timestamp("2024-01-04"),
                ],
                "close": [10.0, 10.0, 10.0],
                "open": [10.0, 10.0, 10.0],
            }
        ),
        "BBB.SZ": pd.DataFrame(
            {
                "trade_date": [
                    pd.Timestamp("2024-01-02"),
                    pd.Timestamp("2024-01-03"),
                    pd.Timestamp("2024-01-04"),
                ],
                "close": [10.0, 10.0, 10.0],
                "open": [10.0, 10.0, 10.0],
            }
        ),
    }
    context = PortfolioContext(
        run_spec=run_spec,
        market_data=MarketDataBundle(
            prices=PricePanel(frames=frames),
            calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
        ),
        existing_positions=(),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
        SignalIntent("2024-01-03", "AAA.SZ", IntentSide.EXIT_LONG, 1.0),
        SignalIntent("2024-01-03", "BBB.SZ", IntentSide.LONG, 2.0),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(intents=intents, context=context)

    assert [(order.trade_date, order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("2024-01-02", "AAA.SZ", "buy", 15.0),
        ("2024-01-03", "AAA.SZ", "sell", 15.0),
        ("2024-01-03", "BBB.SZ", "buy", 15.0),
    ]
    assert result.orders[1].metadata["sizing_margin_debt_before"] == pytest.approx(50.0)
    assert result.orders[1].metadata["sizing_margin_debt_after"] == pytest.approx(0.0)
    assert result.orders[1].metadata["sizing_margin_headroom_after"] == pytest.approx(50.0)
    assert result.orders[2].metadata["sizing_margin_headroom_before"] == pytest.approx(50.0)
    assert result.orders[2].metadata["sizing_margin_debt_before"] == pytest.approx(0.0)
    assert result.orders[2].metadata["reserved_cash"] == pytest.approx(150.0)


def test_topn_equal_weight_portfolio_policy_applies_limit_gtc_request_metadata() -> None:
    intents = (
        SignalIntent(
            "2024-01-02",
            "AAA.SZ",
            IntentSide.LONG,
            2.0,
            metadata={
                "requested_order_type": "limit",
                "requested_time_in_force": "gtc",
                "requested_limit_price": 10.5,
                "requested_reason": "shadow_limit_gtc",
            },
        ),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
        intents=intents,
        context=_make_context(),
    )

    assert len(result.orders) == 1
    order = result.orders[0]
    assert order.order_type.value == "limit"
    assert order.tif.value == "gtc"
    assert order.limit_price == pytest.approx(10.5)
    assert order.reason == "shadow_limit_gtc"
    assert order.metadata["requested_order_type"] == "limit"
    assert order.metadata["requested_time_in_force"] == "gtc"
    assert order.metadata["requested_limit_price"] == pytest.approx(10.5)


def test_topn_equal_weight_portfolio_policy_applies_market_fok_request_metadata() -> None:
    intents = (
        SignalIntent(
            "2024-01-02",
            "AAA.SZ",
            IntentSide.LONG,
            2.0,
            metadata={
                "requested_order_type": "market",
                "requested_time_in_force": "fok",
            },
        ),
    )

    result = TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
        intents=intents,
        context=_make_context(),
    )

    assert len(result.orders) == 1
    order = result.orders[0]
    assert order.order_type.value == "market"
    assert order.tif.value == "fok"
    assert order.limit_price is None
    assert order.metadata["requested_order_type"] == "market"
    assert order.metadata["requested_time_in_force"] == "fok"


def test_topn_equal_weight_portfolio_policy_rejects_limit_request_without_price() -> None:
    intents = (
        SignalIntent(
            "2024-01-02",
            "AAA.SZ",
            IntentSide.LONG,
            2.0,
            metadata={
                "requested_order_type": "limit",
                "requested_time_in_force": "gtc",
            },
        ),
    )

    with pytest.raises(InvalidEngineRequestError, match="requested_limit_price"):
        TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1).build_orders(
            intents=intents,
            context=_make_context(),
        )


def test_signal_passthrough_portfolio_policy_builds_exact_quantity_orders_from_signal_metadata() -> None:
    intents = (
        SignalIntent(
            "2024-01-02",
            "AAA.SZ",
            IntentSide.LONG,
            5.0,
            metadata={
                "requested_order_sequence": 2,
                "requested_quantity": 8.0,
                "requested_reason": "shadow_buy_aaa",
            },
        ),
        SignalIntent(
            "2024-01-02",
            "BBB.SZ",
            IntentSide.LONG,
            4.0,
            metadata={
                "requested_order_sequence": 1,
                "requested_quantity": 3.0,
                "requested_order_type": "limit",
                "requested_time_in_force": "day",
                "requested_limit_price": 20.5,
                "requested_reason": "shadow_buy_bbb",
            },
        ),
        SignalIntent(
            "2024-01-03",
            "AAA.SZ",
            IntentSide.EXIT_LONG,
            1.0,
            metadata={
                "requested_quantity": 8.0,
                "requested_reason": "shadow_sell_aaa",
            },
        ),
    )

    result = SignalPassthroughPortfolioPolicy().build_orders(
        intents=intents,
        context=_make_context(),
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("BBB.SZ", "buy", 3.0),
        ("AAA.SZ", "buy", 8.0),
        ("AAA.SZ", "sell", 8.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].reason == "shadow_buy_bbb"
    assert result.orders[0].metadata["requested_order_sequence"] == 1
    assert result.orders[0].order_type.value == "limit"
    assert result.orders[0].tif.value == "day"
    assert result.orders[0].limit_price == pytest.approx(20.5)
    assert result.orders[1].reason == "shadow_buy_aaa"
    assert result.orders[1].metadata["requested_quantity"] == pytest.approx(8.0)
    assert result.orders[1].metadata["requested_order_sequence"] == 2
    assert result.orders[1].metadata["source"] == "signal_passthrough_policy"
    assert result.orders[2].reason == "shadow_sell_aaa"


def test_signal_passthrough_portfolio_policy_supports_short_and_cover_intents() -> None:
    intents = (
        SignalIntent(
            "2024-01-02",
            "AAA.SZ",
            IntentSide.SHORT,
            2.0,
            metadata={
                "requested_quantity": 8.0,
                "requested_reason": "shadow_short_aaa",
            },
        ),
        SignalIntent(
            "2024-01-03",
            "AAA.SZ",
            IntentSide.EXIT_SHORT,
            1.0,
            metadata={
                "requested_quantity": 8.0,
                "requested_reason": "shadow_cover_aaa",
            },
        ),
    )

    result = SignalPassthroughPortfolioPolicy().build_orders(
        intents=intents,
        context=_make_context(),
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "short_sell", 8.0),
        ("AAA.SZ", "buy_to_cover", 8.0),
    ]
    assert result.orders[0].reason == "shadow_short_aaa"
    assert result.orders[1].reason == "shadow_cover_aaa"


def test_signal_passthrough_portfolio_policy_requires_requested_quantity() -> None:
    intents = (
        SignalIntent(
            "2024-01-02",
            "AAA.SZ",
            IntentSide.LONG,
            1.0,
        ),
    )

    with pytest.raises(InvalidEngineRequestError, match="requested_quantity"):
        SignalPassthroughPortfolioPolicy().build_orders(
            intents=intents,
            context=_make_context(),
        )


def test_grid_rebalance_portfolio_policy_builds_base_entry() -> None:
    result = GridRebalancePortfolioPolicy(
        top_n=1,
        lot_size=1,
        sizing_denominator=4,
        grid_step_pct=0.05,
        grid_add_pct=0.25,
        grid_reduce_pct=0.25,
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),),
        context=_make_context(cash=1_000.0, equity=1_000.0),
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "buy", 25.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["source"] == "grid_rebalance_policy"
    assert result.orders[0].metadata["grid_action"] == "base_entry"
    assert result.orders[0].metadata["target_weight"] == pytest.approx(0.25)


def test_grid_rebalance_portfolio_policy_adds_when_price_breaks_lower_grid() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=1_000.0, equity=1_000.0)
    context.market_data.prices.frames["AAA.SZ"].loc[0, "close"] = 9.0

    result = GridRebalancePortfolioPolicy(
        top_n=1,
        lot_size=1,
        sizing_denominator=4,
        grid_step_pct=0.05,
        grid_add_pct=0.25,
        grid_reduce_pct=0.25,
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),),
        context=context,
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "buy", 6.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["grid_action"] == "add"
    assert result.orders[0].metadata["grid_add_trigger_price"] == pytest.approx(9.5)


def test_grid_rebalance_portfolio_policy_reduces_when_price_breaks_upper_grid() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=0.0, equity=1_100.0)
    context.market_data.prices.frames["AAA.SZ"].loc[0, "close"] = 11.0

    result = GridRebalancePortfolioPolicy(
        top_n=1,
        lot_size=1,
        sizing_denominator=4,
        grid_step_pct=0.05,
        grid_add_pct=0.25,
        grid_reduce_pct=0.25,
        sell_timing="signal_close",
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),),
        context=context,
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 25.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["grid_action"] == "reduce"
    assert result.orders[0].metadata["grid_reduce_trigger_price"] == pytest.approx(10.5)
    assert result.orders[0].metadata["price_proxy"] == pytest.approx(11.0)


def test_grid_rebalance_portfolio_policy_records_no_trigger_rejection() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )

    result = GridRebalancePortfolioPolicy(
        top_n=1,
        lot_size=1,
        sizing_denominator=4,
        grid_step_pct=0.05,
        grid_add_pct=0.25,
        grid_reduce_pct=0.25,
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),),
        context=_make_context(existing_positions=existing, cash=1_000.0, equity=1_000.0),
    )

    assert result.orders == ()
    assert len(result.rejections) == 1
    assert result.rejections[0].reason_code == "grid_no_trigger"
    assert result.rejections[0].metadata["grid_add_trigger_price"] == pytest.approx(9.5)
    assert result.rejections[0].metadata["grid_reduce_trigger_price"] == pytest.approx(10.5)


def test_grid_rebalance_portfolio_policy_respects_max_add_count_from_position_metadata() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
            metadata={"grid_add_count": 1},
        ),
    )
    context = _make_context(existing_positions=existing, cash=1_000.0, equity=1_000.0)
    context.market_data.prices.frames["AAA.SZ"].loc[0, "close"] = 9.0

    result = GridRebalancePortfolioPolicy(
        top_n=1,
        lot_size=1,
        sizing_denominator=4,
        grid_step_pct=0.05,
        grid_add_pct=0.25,
        grid_reduce_pct=0.25,
        max_add_count=1,
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),),
        context=context,
    )

    assert result.orders == ()
    assert len(result.rejections) == 1
    assert result.rejections[0].reason_code == "grid_max_add_count_reached"
    assert result.rejections[0].metadata["grid_add_count_before"] == 1
    assert result.rejections[0].metadata["max_add_count"] == 1


def test_pyramid_add_portfolio_policy_adds_when_price_breaks_profit_step() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=1_000.0, equity=1_200.0)
    context.market_data.prices.frames["AAA.SZ"].loc[0, "close"] = 11.0

    result = PyramidAddPortfolioPolicy(
        top_n=1,
        lot_size=1,
        sizing_denominator=4,
        pyramid_step_pct=0.05,
        pyramid_add_pct=0.25,
        max_add_count=2,
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),),
        context=context,
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "buy", 6.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["source"] == "pyramid_add_policy"
    assert result.orders[0].metadata["pyramid_action"] == "add"
    assert result.orders[0].metadata["pyramid_add_count_after"] == 1
    assert result.orders[0].metadata["pyramid_add_trigger_price"] == pytest.approx(10.5)


def test_rebalance_to_target_portfolio_policy_reduces_and_increases_to_targets() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=120.0,
            cost_basis=10.0,
        ),
        PositionLot(
            symbol="BBB.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=10.0,
            cost_basis=20.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=1_000.0, equity=2_000.0)

    result = RebalanceToTargetPortfolioPolicy(
        top_n=2,
        lot_size=1,
        sizing_denominator=2,
        rebalance_tolerance_pct=0.0,
        sell_timing="signal_close",
    ).build_orders(
        intents=(
            SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
            SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
        ),
        context=context,
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 20.0),
        ("BBB.SZ", "buy", 40.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["source"] == "rebalance_to_target_policy"
    assert result.orders[0].metadata["rebalance_action"] == "reduce"
    assert result.orders[1].metadata["rebalance_action"] == "increase"
    assert result.orders[1].metadata["target_weight"] == pytest.approx(0.5)


def test_risk_overlay_reduce_policy_reduces_positions_on_drawdown_trigger() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
        PositionLot(
            symbol="BBB.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=40.0,
            cost_basis=20.0,
        ),
    )
    base_context = _make_context(existing_positions=existing, cash=0.0, equity=900.0)
    context = PortfolioContext(
        run_spec=base_context.run_spec,
        market_data=base_context.market_data,
        existing_positions=base_context.existing_positions,
        cash=base_context.cash,
        pending_proceeds=base_context.pending_proceeds,
        margin_headroom=base_context.margin_headroom,
        margin_debt=base_context.margin_debt,
        equity=base_context.equity,
        metadata={
            "context_trade_date": "2024-01-02",
            "context_peak_equity": 1_000.0,
            "context_ledger_equity": 850.0,
            "context_drawdown_pct": 0.15,
        },
    )

    result = RiskOverlayReducePortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        risk_drawdown_pct=0.10,
        risk_reduce_pct=0.50,
        lot_size=1,
        sell_timing="signal_close",
    ).build_orders(
        intents=(SignalIntent("2024-01-02", "CCC.SZ", IntentSide.LONG, 3.0),),
        context=context,
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 50.0),
        ("BBB.SZ", "sell", 20.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].reason == "risk_overlay_reduce"
    assert result.orders[0].metadata["source"] == "risk_overlay_reduce_policy"
    assert result.orders[0].metadata["risk_current_drawdown_pct"] == pytest.approx(0.15)


def test_max_positions_policy_rejects_new_entries_when_capacity_is_full() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    intents = (
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 2.0),
    )
    policy = MaxPositionsPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        max_positions=1,
    )

    result = policy.build_orders(intents=intents, context=_make_context(existing_positions=existing))

    assert result.orders == ()
    assert len(result.rejections) == 1
    assert result.rejections[0].reason_code == "max_positions_reached"
    assert result.rejections[0].metadata["active_position_count"] == 1
    assert result.rejections[0].metadata["slot_capacity_mode"] == "fixed_slots"
    assert result.rejections[0].metadata["replacement_policy"] == "exit_releases_slot"
    assert result.rejections[0].metadata["active_position_count_before"] == 1
    assert result.rejections[0].metadata["available_entry_slots_before"] == 0


def test_max_positions_policy_allows_same_day_exit_to_release_capacity() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.EXIT_LONG, 1.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 2.0),
    )
    policy = MaxPositionsPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1),
        max_positions=1,
    )

    result = policy.build_orders(intents=intents, context=_make_context(existing_positions=existing))

    assert [(order.symbol, order.side.value) for order in result.orders] == [
        ("AAA.SZ", "sell"),
        ("BBB.SZ", "buy"),
    ]
    assert result.rejections == ()
    assert result.orders[0].metadata["slot_capacity_mode"] == "fixed_slots"
    assert result.orders[0].metadata["active_position_count_before"] == 1
    assert result.orders[1].metadata["slot_capacity_mode"] == "fixed_slots"
    assert result.orders[1].metadata["active_position_count_before"] == 0
    assert result.orders[1].metadata["available_entry_slots_before"] == 1


def test_max_positions_policy_keeps_slot_after_partial_grid_reduce() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=10_000.0, equity=1_100.0)
    context.market_data.prices.frames["AAA.SZ"].loc[0, "close"] = 11.0
    policy = MaxPositionsPortfolioPolicy(
        inner=GridRebalancePortfolioPolicy(
            top_n=2,
            lot_size=1,
            sizing_denominator=2,
            grid_step_pct=0.05,
            grid_add_pct=0.25,
            grid_reduce_pct=0.25,
            sell_timing="signal_close",
        ),
        max_positions=1,
    )

    result = policy.build_orders(
        intents=(
            SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 2.0),
            SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
        ),
        context=context,
    )

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 25.0),
    ]
    assert result.orders[0].metadata["grid_action"] == "reduce"
    assert result.orders[0].metadata["active_position_count_before"] == 1
    assert len(result.rejections) == 1
    assert result.rejections[0].symbol == "BBB.SZ"
    assert result.rejections[0].reason_code == "max_positions_reached"
    assert result.rejections[0].metadata["active_position_count_before"] == 1


def test_max_positions_policy_preserves_inner_topn_ordering() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    intents = (
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 1.0),
        SignalIntent("2024-01-02", "CCC.SZ", IntentSide.LONG, 9.0),
    )
    policy = MaxPositionsPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=2, lot_size=1),
        max_positions=2,
    )

    result = policy.build_orders(intents=intents, context=_make_context(existing_positions=existing))

    assert [(order.symbol, order.side.value) for order in result.orders] == [
        ("CCC.SZ", "buy"),
    ]
    assert len(result.rejections) == 1
    assert result.rejections[0].symbol == "BBB.SZ"
    assert result.rejections[0].reason_code == "max_positions_reached"


def test_managed_exit_policy_exits_after_holding_days() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=0.0, equity=1_100.0)
    context = PortfolioContext(
        run_spec=context.run_spec,
        market_data=context.market_data,
        existing_positions=context.existing_positions,
        cash=context.cash,
        pending_proceeds=context.pending_proceeds,
        margin_headroom=context.margin_headroom,
        margin_debt=context.margin_debt,
        equity=context.equity,
        metadata={"context_trade_date": "2024-01-02"},
    )
    policy = ManagedExitPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1, sell_timing="signal_close"),
        managed_exit_mode="hold_n_days",
        hold_n_days=1,
    )

    result = policy.build_orders(intents=(), context=context)

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 100.0),
    ]
    assert result.rejections == ()
    assert result.orders[0].reason == "managed_exit"
    assert result.orders[0].metadata["managed_exit_mode"] == "hold_n_days"
    assert result.orders[0].metadata["managed_exit_reasons"] == ("hold_n_days",)


def test_managed_exit_policy_exits_on_take_profit_or_stop_loss() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-01",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=0.0, equity=1_200.0)
    context.market_data.prices.frames["AAA.SZ"].loc[0, "close"] = 12.0
    context = PortfolioContext(
        run_spec=context.run_spec,
        market_data=context.market_data,
        existing_positions=context.existing_positions,
        cash=context.cash,
        pending_proceeds=context.pending_proceeds,
        margin_headroom=context.margin_headroom,
        margin_debt=context.margin_debt,
        equity=context.equity,
        metadata={"context_trade_date": "2024-01-02"},
    )
    policy = ManagedExitPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1, sell_timing="signal_close"),
        managed_exit_mode="take_profit_stop_loss",
        take_profit_pct=0.15,
        stop_loss_pct=0.08,
    )

    result = policy.build_orders(intents=(), context=context)

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 100.0),
    ]
    assert result.orders[0].metadata["managed_exit_reasons"] == ("take_profit",)


def test_managed_exit_policy_exits_on_trailing_stop() -> None:
    existing = (
        PositionLot(
            symbol="AAA.SZ",
            side=PositionSide.LONG,
            open_date="2024-01-02",
            quantity=100.0,
            cost_basis=10.0,
        ),
    )
    context = _make_context(existing_positions=existing, cash=0.0, equity=1_050.0)
    context.market_data.prices.frames["AAA.SZ"] = pd.DataFrame(
        {
            "trade_date": [
                pd.Timestamp("2024-01-02"),
                pd.Timestamp("2024-01-03"),
                pd.Timestamp("2024-01-04"),
            ],
            "close": [10.0, 12.0, 10.5],
            "open": [10.0, 12.0, 10.5],
        }
    )
    context = PortfolioContext(
        run_spec=context.run_spec,
        market_data=MarketDataBundle(
            prices=context.market_data.prices,
            calendar=TradingCalendar(("2024-01-02", "2024-01-03", "2024-01-04")),
        ),
        existing_positions=context.existing_positions,
        cash=context.cash,
        pending_proceeds=context.pending_proceeds,
        margin_headroom=context.margin_headroom,
        margin_debt=context.margin_debt,
        equity=context.equity,
        metadata={"context_trade_date": "2024-01-04"},
    )
    policy = ManagedExitPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=1, lot_size=1, sell_timing="signal_close"),
        managed_exit_mode="disabled",
        trailing_stop_pct=0.10,
    )

    result = policy.build_orders(intents=(), context=context)

    assert [(order.symbol, order.side.value, order.quantity) for order in result.orders] == [
        ("AAA.SZ", "sell", 100.0),
    ]
    assert result.orders[0].metadata["managed_exit_reasons"] == ("trailing_stop",)
    assert result.orders[0].metadata["trailing_stop_pct"] == pytest.approx(0.10)


def test_managed_exit_policy_rejects_entries_during_cooldown() -> None:
    context = _make_context(cash=1_000.0, equity=1_000.0)
    context = PortfolioContext(
        run_spec=context.run_spec,
        market_data=context.market_data,
        existing_positions=context.existing_positions,
        cash=context.cash,
        pending_proceeds=context.pending_proceeds,
        margin_headroom=context.margin_headroom,
        margin_debt=context.margin_debt,
        equity=context.equity,
        metadata={
            "context_trade_date": "2024-01-02",
            "last_exit_dates_by_symbol": {"AAA.SZ": "2024-01-01"},
        },
    )
    intents = (
        SignalIntent("2024-01-02", "AAA.SZ", IntentSide.LONG, 10.0),
        SignalIntent("2024-01-02", "BBB.SZ", IntentSide.LONG, 5.0),
    )
    policy = ManagedExitPortfolioPolicy(
        inner=TopNEqualWeightPortfolioPolicy(top_n=2, lot_size=1),
        cooldown_after_exit_days=2,
    )

    result = policy.build_orders(intents=intents, context=context)

    assert [order.symbol for order in result.orders] == ["BBB.SZ"]
    assert len(result.rejections) == 1
    assert result.rejections[0].symbol == "AAA.SZ"
    assert result.rejections[0].reason_code == "cooldown_after_exit"
    assert result.rejections[0].metadata["last_exit_date"] == "2024-01-01"
