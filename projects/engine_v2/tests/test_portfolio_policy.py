from __future__ import annotations

import pandas as pd
import pytest

from engine_v2.api.models import RunSpec
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionTiming, Frequency, IntentSide, PositionSide, SignalIntent
from engine_v2.domain.intents import TargetIntent
from engine_v2.domain.positions import PositionLot
from engine_v2.portfolio import (
    EqualWeightSizingPolicy,
    IntentNormalizer,
    PortfolioContext,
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
) -> RunSpec:
    return RunSpec(
        start_date="2024-01-02",
        end_date="2024-01-31",
        universe=("AAA.SZ", "BBB.SZ", "CCC.SZ"),
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=initial_cash,
        max_margin_loan=max_margin_loan,
        margin_buffer_ratio=margin_buffer_ratio,
    )


def _make_context(
    *,
    existing_positions: tuple[PositionLot, ...] = (),
    cash: float = 0.0,
    run_spec: RunSpec | None = None,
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
