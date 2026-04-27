"""Basic shadow case factories for Engine V2 shadow runs."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2 import RunSpec
from engine_v2.adapters.shadow_contracts import (
    ShadowCase,
    ShadowEvidenceExpectation,
    ShadowExpectation,
    _coerce_int,
    _coerce_trade_date,
    _normalize_shadow_frame,
)
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, Order, OrderType, TimeInForce
from engine_v2.portfolio import (
    PortfolioContext,
    SignalPassthroughPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
)
from engine_v2.strategy import LegacySignalAdapter

def _case_legacy_next_open_hold() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_hold",
        title="Legacy next-open hold parity",
        description="Single-symbol legacy buy-and-hold slice that should stay parity between V1 and V2.",
        comparison_type="expected_parity",
        trade_pattern="hold",
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.0],
                "high": [1.0, 1.2, 1.3],
                "low": [1.0, 1.0, 1.0],
                "close": [1.0, 1.2, 1.3],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", ""],
                "score": [1.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_round_trip() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_round_trip",
        title="Legacy next-open round-trip parity",
        description="Single-symbol buy-then-sell slice that should keep parity on curve and summary return.",
        comparison_type="expected_parity",
        trade_pattern="round_trip",
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.1, 1.2],
                "high": [1.0, 1.1, 1.2, 1.2],
                "low": [1.0, 1.0, 1.0, 1.2],
                "close": [1.0, 1.1, 1.2, 1.2],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", "sell", ""],
                "score": [1.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_multi_order_cash_chain_partial_fill_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_order_cash_chain_partial_fill_parity",
        title="Legacy next-open multi-order cash-chain partial-fill parity",
        description=(
            "Two fixed buy orders share one execution-date cash chain. The first buy should fill in full, "
            "the second buy should partial-fill on remaining buying power, and V1/V2 should stay parity on the "
            "minimal portfolio-level curve and rejection fact."
        ),
        comparison_type="expected_parity",
        initial_capital=100.0,
        portfolio_shape="multi_order_same_day_cash_chain",
        trade_pattern="hold",
        cash_shape="same_day_cash_chain_partial_fill",
        fixed_orders=(
            Order(
                order_id="shadow-chain-buy-a",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_cash_chain_buy_a",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="shadow-chain-buy-b",
                trade_date="2024-01-02",
                symbol="BBB.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_cash_chain_buy_b",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_multi_order_same_day_funding_chain_divergence() -> ShadowCase:
    trade_dates = [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
        "2024-01-05",
        "2024-01-08",
        "2024-01-09",
        "2024-01-10",
        "2024-01-11",
    ]
    symbol_prices = {
        "AAA.SZ": [100.0] * len(trade_dates),
        "BBB.SZ": [300.0, 300.0, 300.0, 330.0, 330.0, 330.0, 330.0, 330.0],
        "CCC.SZ": [600.0] * len(trade_dates),
        "DDD.SZ": [100.0] * len(trade_dates),
    }
    frame_rows: list[dict[str, Any]] = []
    for symbol in ("AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"):
        for trade_date, price in zip(trade_dates, symbol_prices[symbol]):
            frame_rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": symbol,
                    "open": price,
                    "high": price,
                    "low": price,
                    "close": price,
                    "volume": 1_000.0,
                    "direction": "",
                    "score": 0.0,
                }
            )
    return ShadowCase(
        case_id="legacy_next_open_multi_order_same_day_funding_chain_divergence",
        title="Legacy next-open multi-order same-day funding-chain divergence",
        description=(
            "Four-symbol fixed-order slice where one later CCC buy only partially consumes a mixed settled-cash plus "
            "pending-proceeds source, and a second same-day DDD buy must inherit that already-mutated funding state "
            "instead of seeing a re-aggregated cash view."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        portfolio_shape="multi_order_same_day_funding_chain",
        trade_pattern="same_day_multi_order_funding_chain",
        cash_shape="same_day_multi_order_funding_chain",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="same_day_multi_order_funding_chain",
            summary=(
                "V2 should keep the same-day funding chain continuous: after the CCC buy spends the settled-cash "
                "slice first, the later DDD buy on the same execution date should see only the residual pending "
                "bucket, and the later settlement rows should converge without losing that intermediate chain state."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="BBB buy should start from the full AAA proceeds carried as pending buying power.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=100.0,
                    explanation="BBB buy should leave 100.0 of the AAA proceeds pending after partial reuse.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="BBB exit should begin with the leftover AAA bucket still pending.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="BBB exit should stack 990.0 of fresh proceeds on top of the older 100.0 bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="Before the CCC buy, the older leftover bucket should already have settled into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=990.0,
                    explanation="Before the CCC buy, the newer BBB exit proceeds should still be pending.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="CCC buy should see the mixed funding source as 100.0 cash plus 990.0 pending proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_after",
                    comparison="equals",
                    expected=0.0,
                    explanation="CCC buy should consume the settled-cash slice first.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=490.0,
                    explanation="CCC buy should leave only 490.0 of pending proceeds for the later same-day order.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.settled_cash_before",
                    comparison="equals",
                    expected=0.0,
                    explanation="The later DDD buy should not see any settled cash restored on the same execution day.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=490.0,
                    explanation="The later DDD buy should inherit the CCC buy's already-mutated pending bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.buying_power_before",
                    comparison="equals",
                    expected=490.0,
                    explanation="Same-day chain continuity means DDD buying power now equals only the residual bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=90.0,
                    explanation="After the DDD buy, only 90.0 of the BBB proceeds should remain pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="After both later buys on 2024-01-08, no settled cash should remain on the ledger row.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=90.0,
                    explanation="After both same-day buys, only the final 90.0 residual bucket should remain pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].buying_power",
                    comparison="equals",
                    expected=90.0,
                    explanation="Buying power should collapse to the final 90.0 residual bucket after both buys.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[6].metadata.settled_cash_before",
                    comparison="equals",
                    expected=90.0,
                    explanation="By the next day, the final residual bucket should have settled into cash before the CCC exit.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[6].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=600.0,
                    explanation="CCC exit should create a fresh 600.0 pending bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[7].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=600.0,
                    explanation="DDD exit should see the CCC exit proceeds already pending on the same execution day.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[7].metadata.buying_power_before",
                    comparison="equals",
                    expected=690.0,
                    explanation="DDD exit should see 90.0 settled cash plus the 600.0 fresh pending bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[7].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="After the DDD exit, both sell proceeds should remain pending before final settlement.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].cash",
                    comparison="equals",
                    expected=90.0,
                    explanation="On the sell day, only the final residual 90.0 bucket should be settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].pending_proceeds",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="On the sell day, the fresh CCC and DDD sell proceeds should remain pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].cash",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final settlement row should converge all proceeds into settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final convergence row.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-aaa",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_buy_aaa",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="sell-aaa",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_sell_aaa",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-bbb",
                trade_date="2024-01-03",
                symbol="BBB.SZ",
                side=ExecutionSide.BUY,
                quantity=3.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_buy_bbb",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="sell-bbb",
                trade_date="2024-01-04",
                symbol="BBB.SZ",
                side=ExecutionSide.SELL,
                quantity=3.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_sell_bbb",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-ccc",
                trade_date="2024-01-05",
                symbol="CCC.SZ",
                side=ExecutionSide.BUY,
                quantity=1.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_buy_ccc",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-ddd",
                trade_date="2024-01-05",
                symbol="DDD.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_buy_ddd",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="sell-ccc",
                trade_date="2024-01-08",
                symbol="CCC.SZ",
                side=ExecutionSide.SELL,
                quantity=1.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_sell_ccc",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="sell-ddd",
                trade_date="2024-01-08",
                symbol="DDD.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_same_day_chain_sell_ddd",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(frame_rows),
    )


def _case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_rank_competition_round_trip_parity",
        title="Legacy next-open multi-symbol rank-competition parity",
        description=(
            "Two buy candidates compete for one top_n slot on the same signal date. Only the higher-score symbol "
            "should open a position, later exit cleanly, and keep parity between the repo-local V1 broker bridge "
            "and V2 shadow."
        ),
        comparison_type="expected_parity",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_rank_competition",
        trade_pattern="round_trip",
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                ],
                "open": [100.0, 100.0, 120.0, 100.0, 100.0, 90.0],
                "high": [100.0, 100.0, 120.0, 100.0, 100.0, 90.0],
                "low": [100.0, 100.0, 120.0, 100.0, 100.0, 90.0],
                "close": [100.0, 100.0, 120.0, 100.0, 100.0, 90.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "sell", "", "buy", "", ""],
                "score": [10.0, 10.0, 0.0, 9.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_sell_position_limit_round_trip_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_sell_position_limit_round_trip_parity",
        title="Legacy next-open sell position-limit round-trip parity",
        description=(
            "A fixed round-trip where the sell order requests more than the available long position. The sell leg "
            "should partial-fill to the open quantity, emit a position-limit rejection, and keep parity between "
            "the repo-local V1 fixed-order bridge and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=100.0,
        portfolio_shape="single_symbol_position_limit_guardrail",
        trade_pattern="round_trip",
        fixed_orders=(
            Order(
                order_id="shadow-pos-buy-a",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_position_limit_buy",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="shadow-pos-sell-a",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=15.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_position_limit_sell",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


__all__ = [
    "_case_legacy_next_open_hold",
    "_case_legacy_next_open_multi_order_cash_chain_partial_fill_parity",
    "_case_legacy_next_open_multi_order_same_day_funding_chain_divergence",
    "_case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity",
    "_case_legacy_next_open_round_trip",
    "_case_legacy_next_open_sell_position_limit_round_trip_parity",
]
