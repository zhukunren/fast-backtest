"""Orderbook, liquidity, and limit-order shadow case factories for Engine V2 shadow runs."""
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

def _case_legacy_next_open_depth_vwap_hold_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_depth_vwap_hold_divergence",
        title="Legacy next-open depth VWAP divergence",
        description=(
            "Single-symbol buy-and-hold slice where V2 consumes multi-level ask depth and should diverge "
            "intentionally from the V1 open-price fill."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="hold",
        orderbook_shape="multi_level_ask_depth_vwap",
        expectation=ShadowExpectation(
            reason_code="orderbook_depth_vwap",
            summary="V2 should consume multi-level ask depth with VWAP pricing while V1 still assumes the next-open reference price.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.liquidity_pool",
                    comparison="equals",
                    expected="ask_depth",
                    explanation="The intentional divergence should come from ask-side depth consumption, not a generic market fill.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="ask_price_1",
                    explanation="The first fill should still reference the top ask price source before walking depth.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.depth_level_count_consumed",
                    comparison="at_least",
                    expected=2,
                    explanation="VWAP divergence only makes sense if the fill really consumed more than one ask level.",
                ),
            ),
        ),
        initial_capital=6.4,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.2],
                "high": [1.0, 1.2, 1.2],
                "low": [1.0, 1.0, 1.2],
                "close": [1.0, 1.2, 1.2],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", ""],
                "score": [1.0, 0.0, 0.0],
                "ask_price_1": [1.0, 1.0, 1.2],
                "ask_volume_1": [1_000.0, 2.0, 1_000.0],
                "ask_price_2": [1.0, 1.1, 1.2],
                "ask_volume_2": [1_000.0, 4.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_bid_ask_round_trip_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_bid_ask_round_trip_divergence",
        title="Legacy next-open bid/ask round-trip divergence",
        description=(
            "Single-symbol buy-then-sell slice where V2 uses ask/bid references and should diverge "
            "intentionally from the V1 open-price path."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="round_trip",
        orderbook_shape="bid_ask_spread",
        expectation=ShadowExpectation(
            reason_code="bid_ask_round_trip_spread",
            summary="V2 should buy from ask and sell into bid, while V1 still prices the round-trip on the next-open reference path.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="ask_price_1",
                    explanation="The buy leg should explicitly use ask-side pricing.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.reference_price_source",
                    comparison="equals",
                    expected="bid_price_1",
                    explanation="The sell leg should explicitly use bid-side pricing.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.liquidity_pool",
                    comparison="equals",
                    expected="ask_depth",
                    explanation="The buy leg should consume ask-side liquidity.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.liquidity_pool",
                    comparison="equals",
                    expected="bid_depth",
                    explanation="The sell leg should consume bid-side liquidity.",
                ),
            ),
        ),
        initial_capital=5.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.2, 1.2],
                "high": [1.0, 1.1, 1.2, 1.2],
                "low": [1.0, 1.0, 1.1, 1.2],
                "close": [1.0, 1.1, 1.2, 1.2],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", "sell", ""],
                "score": [1.0, 0.0, 0.0, 0.0],
                "ask_price_1": [1.0, 1.05, 1.2, 1.2],
                "ask_volume_1": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "bid_price_1": [1.0, 1.0, 1.2, 1.15],
                "bid_volume_1": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_ask_spread_cash_limit_hold_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_ask_spread_cash_limit_hold_divergence",
        title="Legacy next-open ask-spread cash-limit hold divergence",
        description=(
            "Single-symbol buy-and-hold slice where V2 buys from the ask and partially rejects on cash limit, "
            "while V1 still fills the full quantity on the open-price path."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="hold",
        orderbook_shape="ask_spread",
        cash_shape="cash_limit_partial_fill",
        expectation=ShadowExpectation(
            reason_code="ask_spread_cash_limit",
            summary="V2 should buy from ask and partially reject due to cash limit while V1 still buys full size at open.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="partial_fill_cash_limit",
                    explanation="The divergence should surface as a partial_fill_cash_limit rejection on the buy leg.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="ask_price_1",
                    explanation="The buy leg should explicitly use ask-side pricing.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.liquidity_pool",
                    comparison="equals",
                    expected="ask_depth",
                    explanation="The buy leg should consume ask-side orderbook liquidity.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].quantity",
                    comparison="equals",
                    expected=4.0,
                    explanation="Cash-limited divergence should reduce the buy quantity from 5 to 4 shares.",
                ),
            ),
        ),
        initial_capital=5.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.2],
                "high": [1.0, 1.2, 1.2],
                "low": [1.0, 1.0, 1.2],
                "close": [1.0, 1.2, 1.2],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", ""],
                "score": [1.0, 0.0, 0.0],
                "ask_price_1": [1.0, 1.1, 1.2],
                "ask_volume_1": [1_000.0, 1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_neutral_orderbook_round_trip_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_neutral_orderbook_round_trip_parity",
        title="Legacy next-open neutral-orderbook round-trip parity",
        description=(
            "Single-symbol buy-then-sell slice with explicit bid/ask columns that stay neutral to the open-price path "
            "and should therefore keep parity between V1 and V2."
        ),
        comparison_type="expected_parity",
        trade_pattern="round_trip",
        orderbook_shape="neutral_bid_ask",
        initial_capital=5.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.2, 1.2],
                "high": [1.0, 1.1, 1.2, 1.2],
                "low": [1.0, 1.0, 1.1, 1.2],
                "close": [1.0, 1.1, 1.2, 1.2],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", "sell", ""],
                "score": [1.0, 0.0, 0.0, 0.0],
                "ask_price_1": [1.0, 1.0, 1.2, 1.2],
                "ask_volume_1": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "bid_price_1": [1.0, 1.0, 1.2, 1.2],
                "bid_volume_1": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_volume_cap_hold_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_volume_cap_hold_divergence",
        title="Legacy next-open volume-cap hold divergence",
        description=(
            "Single-symbol buy-and-hold slice where V2 partially fills against next-open bar volume, "
            "while V1 still assumes full next-open liquidity."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="hold",
        orderbook_shape="open_only_volume_cap",
        expectation=ShadowExpectation(
            reason_code="open_only_volume_cap",
            summary="V2 should partial-fill against next-open bar volume while V1 still buys the full size on the legacy path.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="partial_fill_volume_cap",
                    explanation="The liquidity divergence should surface as a partial_fill_volume_cap rejection.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.liquidity_pool",
                    comparison="equals",
                    expected="volume",
                    explanation="The partial fill should come from the open-bar volume pool, not bid/ask depth.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].quantity",
                    comparison="equals",
                    expected=5.0,
                    explanation="The fixed divergence should cap the buy fill at 5 shares.",
                ),
            ),
        ),
        initial_capital=10.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 2.0],
                "high": [1.0, 2.0, 2.0],
                "low": [1.0, 1.0, 2.0],
                "close": [1.0, 2.0, 2.0],
                "volume": [1_000.0, 5.0, 1_000.0],
                "direction": ["buy", "", ""],
                "score": [1.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_zero_volume_hold_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_zero_volume_hold_divergence",
        title="Legacy next-open zero-volume rejection divergence",
        description=(
            "Single-symbol buy-and-hold slice where V2 rejects the buy on a zero-volume execution bar, "
            "while V1 still follows the legacy next-open fill assumption."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="hold",
        orderbook_shape="zero_volume_open_only",
        expectation=ShadowExpectation(
            reason_code="zero_volume_rejection",
            summary="V2 should reject the buy on a zero-volume next-open bar while V1 still records a legacy buy fill.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="no_volume",
                    explanation="The rejection-driven divergence should surface as a no_volume execution rejection.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=0,
                    explanation="The zero-volume case should not produce a V2 fill.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.rejection_count",
                    comparison="equals",
                    expected=1,
                    explanation="The zero-volume case should emit exactly one execution rejection.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.0],
                "high": [1.0, 1.0, 1.0],
                "low": [1.0, 1.0, 1.0],
                "close": [1.0, 1.0, 1.0],
                "volume": [1_000.0, 0.0, 1_000.0],
                "direction": ["buy", "", ""],
                "score": [1.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_sell_volume_cap_round_trip_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_sell_volume_cap_round_trip_divergence",
        title="Legacy next-open sell-side volume-cap round-trip divergence",
        description=(
            "Single-symbol round-trip slice where V2 partially fills the sell leg against next-open bar volume, "
            "while V1 still closes the whole position on the legacy signal-close path."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="round_trip",
        orderbook_shape="sell_open_only_volume_cap",
        expectation=ShadowExpectation(
            reason_code="sell_open_only_volume_cap",
            summary="V2 should partial-fill the sell leg against next-open bar volume while V1 still exits the full position on the legacy path.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="partial_fill_volume_cap",
                    explanation="The sell-side liquidity divergence should surface as a partial_fill_volume_cap rejection.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].side",
                    comparison="equals",
                    expected="sell",
                    explanation="The second fill should be the constrained sell leg.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].quantity",
                    comparison="equals",
                    expected=5.0,
                    explanation="The sell leg should be capped at 5 shares by the next-open volume limit.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.liquidity_pool",
                    comparison="equals",
                    expected="volume",
                    explanation="The sell-side partial fill should come from the open-bar volume pool.",
                ),
            ),
        ),
        initial_capital=10.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.5, 2.0, 2.0],
                "high": [1.0, 1.0, 1.5, 2.0, 2.0],
                "low": [1.0, 1.0, 1.5, 2.0, 2.0],
                "close": [1.0, 1.0, 1.5, 2.0, 2.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 5.0, 1_000.0],
                "direction": ["buy", "", "sell", "", ""],
                "score": [1.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_sell_bid_depth_round_trip_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_sell_bid_depth_round_trip_divergence",
        title="Legacy next-open sell-side bid-depth round-trip divergence",
        description=(
            "Single-symbol round-trip slice where V2 exits across multi-level bid depth with VWAP pricing, "
            "while V1 still closes on the legacy signal-close path."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="round_trip",
        orderbook_shape="sell_bid_depth_vwap",
        expectation=ShadowExpectation(
            reason_code="sell_bid_depth_vwap",
            summary="V2 should consume multiple bid levels on the sell leg while V1 still exits on the legacy signal-close reference path.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[1].side",
                    comparison="equals",
                    expected="sell",
                    explanation="The second fill should be the sell leg driven by bid-depth divergence.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.liquidity_pool",
                    comparison="equals",
                    expected="bid_depth",
                    explanation="The sell-side divergence should come from bid-depth liquidity, not the open-volume pool.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.reference_price_source",
                    comparison="equals",
                    expected="bid_price_1",
                    explanation="The first sell reference should still start from the top bid before walking depth.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.depth_level_count_consumed",
                    comparison="at_least",
                    expected=2,
                    explanation="Sell-side VWAP divergence only makes sense if at least two bid levels were consumed.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[1].price",
                    comparison="equals",
                    expected=1.88,
                    explanation="The sell-side VWAP should freeze the multi-level bid average execution price.",
                ),
            ),
        ),
        initial_capital=10.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.5, 2.0, 2.0],
                "high": [1.0, 1.0, 1.5, 2.0, 2.0],
                "low": [1.0, 1.0, 1.5, 2.0, 2.0],
                "close": [1.0, 1.0, 1.5, 2.0, 2.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", "sell", "", ""],
                "score": [1.0, 0.0, 0.0, 0.0, 0.0],
                "bid_price_1": [1.0, 1.0, 1.5, 2.0, 2.0],
                "bid_volume_1": [1_000.0, 1_000.0, 1_000.0, 4.0, 1_000.0],
                "bid_price_2": [1.0, 1.0, 1.5, 1.8, 2.0],
                "bid_volume_2": [1_000.0, 1_000.0, 1_000.0, 6.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_sell_zero_volume_round_trip_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_sell_zero_volume_round_trip_divergence",
        title="Legacy next-open sell-side zero-volume rejection divergence",
        description=(
            "Single-symbol round-trip slice where V2 rejects the sell leg on a zero-volume next-open bar, "
            "while V1 still exits on the legacy signal-close path."
        ),
        comparison_type="intentional_divergence",
        trade_pattern="round_trip",
        orderbook_shape="sell_zero_volume_open_only",
        expectation=ShadowExpectation(
            reason_code="sell_zero_volume_rejection",
            summary="V2 should reject the sell leg on a zero-volume next-open bar while V1 still records a legacy sell exit.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="no_volume",
                    explanation="The sell-side rejection divergence should surface as a no_volume rejection.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=1,
                    explanation="The zero-volume sell case should keep only the buy fill in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.rejection_count",
                    comparison="equals",
                    expected=1,
                    explanation="The zero-volume sell case should emit exactly one rejection.",
                ),
            ),
        ),
        initial_capital=10.0,
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [1.0, 1.0, 1.5, 2.0, 2.0],
                "high": [1.0, 1.0, 1.5, 2.0, 2.0],
                "low": [1.0, 1.0, 1.5, 2.0, 2.0],
                "close": [1.0, 1.0, 1.5, 2.0, 2.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 0.0, 1_000.0],
                "direction": ["buy", "", "sell", "", ""],
                "score": [1.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_fok_insufficient_depth_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_fok_insufficient_depth_divergence",
        title="Legacy next-open FOK insufficient-depth divergence",
        description=(
            "Single-symbol fixed-order slice where V2 should kill a FOK buy when full next-open ask depth is "
            "unavailable, while the repo-local V1 fixed bridge still follows the legacy fill path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        portfolio_shape="single_symbol_fok_insufficient_depth",
        trade_pattern="fok_insufficient_depth",
        orderbook_shape="fok_multi_level_ask_depth",
        cash_shape="fok_full_or_kill",
        expectation=ShadowExpectation(
            reason_code="fok_insufficient_depth",
            summary="V2 should reject a FOK order when full ask depth is unavailable while V1 still records a legacy buy fill.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="fok_expired",
                    explanation="The runtime divergence should surface as a fill-or-kill expiry rejection in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=0,
                    explanation="A valid FOK divergence should leave V2 with no fill at all.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.time_in_force",
                    comparison="equals",
                    expected="fok",
                    explanation="The rejection must come from FOK handling, not a generic DAY-order path.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.max_fillable_quantity",
                    comparison="equals",
                    expected=4.0,
                    explanation="The failure should explicitly show that only 4 shares were fillable on the next bar.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-fok-depth",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=5.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.FOK,
                reason="shadow_fok_depth",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0],
                "high": [10.0, 10.1],
                "low": [10.0, 9.8],
                "close": [10.0, 10.0],
                "volume": [1_000.0, 10.0],
                "direction": ["", ""],
                "score": [0.0, 0.0],
                "ask_price_1": [10.0, 10.0],
                "ask_volume_1": [1_000.0, 3.0],
                "ask_price_2": [10.0, 10.1],
                "ask_volume_2": [1_000.0, 1.0],
                "bid_price_1": [10.0, 9.8],
                "bid_volume_1": [1_000.0, 10.0],
            }
        ),
    )


def _case_legacy_next_open_limit_gtc_later_bar_cross_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_limit_gtc_later_bar_cross_divergence",
        title="Legacy next-open limit-GTC later-bar-cross divergence",
        description=(
            "Single-symbol fixed-order slice where V2 should keep a limit GTC resting until a later bar finally "
            "crosses, while the repo-local V1 fixed bridge still follows the earlier legacy fill path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        portfolio_shape="single_symbol_limit_gtc_later_bar_cross",
        trade_pattern="limit_gtc_later_bar_cross",
        orderbook_shape="later_bar_limit_cross",
        cash_shape="full_fill",
        expectation=ShadowExpectation(
            reason_code="later_bar_gtc_limit_cross",
            summary="V2 should keep the limit GTC resting until a later bar crosses, while V1 still buys on the earlier legacy next-open path.",
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[0].trade_date",
                    comparison="equals",
                    expected="2024-01-04",
                    explanation="The V2 fill should only appear on the later bar that actually crosses the limit.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.is_resting_order",
                    comparison="equals",
                    expected=True,
                    explanation="The later-bar fill must come from a resting GTC order rather than a same-bar DAY order.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.execution_attempt_count",
                    comparison="equals",
                    expected=2,
                    explanation="The divergence only makes sense if V2 really attempted the order on two bars.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].price",
                    comparison="equals",
                    expected=9.5,
                    explanation="The later cross should freeze the ask-side execution price from the bar that finally trades.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-limit-gtc",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_limit_gtc_later_bar",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 9.5],
                "close": [10.0, 10.0, 9.5],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
                "ask_price": [10.0, 10.5, 9.5],
                "bid_price": [10.0, 9.9, 9.3],
                "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_limit_day_buy_not_marketable_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_limit_day_buy_not_marketable_divergence",
        title="Legacy next-open limit-DAY buy not-marketable divergence",
        description=(
            "Single-symbol fixed-order slice where V2 should expire a buy-side DAY limit order against the ask-side "
            "reference price, while the repo-local V1 fixed bridge still follows the legacy open-price fill path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=200.0,
        portfolio_shape="single_symbol_limit_day_buy_not_marketable",
        trade_pattern="limit_day_buy_not_marketable",
        orderbook_shape="day_ask_above_limit",
        cash_shape="day_single_bar_expiry",
        expectation=ShadowExpectation(
            reason_code="day_buy_limit_not_marketable",
            summary=(
                "V2 should reject a buy-side DAY limit order when the next-bar ask stays above the limit, while "
                "V1 still records a legacy buy fill from the open-price path."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="limit_not_reached",
                    explanation="The DAY divergence should surface as a single-bar limit_not_reached rejection in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="ask_price",
                    explanation="The buy-side DAY contract should check ask-side marketability, not the legacy open price.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.observed_price",
                    comparison="equals",
                    expected=10.5,
                    explanation="The rejection should freeze the ask-side observed price that kept the DAY order non-marketable.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=0,
                    explanation="A non-marketable buy-side DAY divergence should leave V2 with no fill at all.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-limit-day-ask",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.DAY,
                limit_price=10.0,
                reason="shadow_limit_day_buy_not_marketable",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "volume": [1_000.0, 1_000.0],
                "direction": ["", ""],
                "score": [0.0, 0.0],
                "ask_price": [10.0, 10.5],
                "bid_price": [10.0, 9.5],
                "ask_volume": [1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_limit_day_sell_not_marketable_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_limit_day_sell_not_marketable_divergence",
        title="Legacy next-open limit-DAY sell not-marketable divergence",
        description=(
            "Single-symbol fixed-order slice where V2 should expire a sell-side DAY limit order against the bid-side "
            "reference price, while the repo-local V1 fixed bridge still follows the legacy open-price exit path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=100.0,
        portfolio_shape="single_symbol_limit_day_sell_not_marketable",
        trade_pattern="limit_day_sell_not_marketable",
        orderbook_shape="day_bid_below_limit",
        cash_shape="day_single_bar_expiry",
        expectation=ShadowExpectation(
            reason_code="day_sell_limit_not_marketable",
            summary=(
                "V2 should reject a sell-side DAY limit order when the next-bar bid stays below the limit, while "
                "V1 still records a legacy sell fill from the open-price path."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="limit_not_reached",
                    explanation="The sell-side DAY divergence should surface as a single-bar limit_not_reached rejection in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="bid_price",
                    explanation="The sell-side DAY contract should check bid-side marketability, not the legacy open price.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.observed_price",
                    comparison="equals",
                    expected=9.5,
                    explanation="The rejection should freeze the bid-side observed price that kept the DAY order non-marketable.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=1,
                    explanation="The sell-side DAY divergence should keep only the initial inventory-building buy fill in V2.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-seed-day-long",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_limit_day_sell_seed_long",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="sell-limit-day-bid",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.DAY,
                limit_price=10.0,
                reason="shadow_limit_day_sell_not_marketable",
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
                "ask_price": [10.0, 10.0, 10.5],
                "bid_price": [10.0, 10.0, 9.5],
                "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_limit_ioc_buy_not_marketable_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_limit_ioc_buy_not_marketable_divergence",
        title="Legacy next-open limit-IOC buy not-marketable divergence",
        description=(
            "Single-symbol fixed-order slice where V2 should expire a buy-side IOC limit order against the ask-side "
            "reference price, while the repo-local V1 fixed bridge still follows the legacy open-price fill path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=200.0,
        portfolio_shape="single_symbol_limit_ioc_buy_not_marketable",
        trade_pattern="limit_ioc_buy_not_marketable",
        orderbook_shape="ioc_ask_above_limit",
        cash_shape="ioc_immediate_cancel",
        expectation=ShadowExpectation(
            reason_code="ioc_buy_limit_not_marketable",
            summary=(
                "V2 should reject a buy-side IOC limit order when the next-bar ask stays above the limit, while "
                "V1 still records a legacy buy fill from the open-price path."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="ioc_expired",
                    explanation="The IOC divergence should surface as an immediate-or-cancel expiry rejection in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="ask_price",
                    explanation="The buy-side IOC contract should check ask-side marketability, not the legacy open price.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.observed_price",
                    comparison="equals",
                    expected=10.5,
                    explanation="The rejection should freeze the ask-side observed price that kept the limit non-marketable.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=0,
                    explanation="A non-marketable buy-side IOC divergence should leave V2 with no fill at all.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-limit-ioc-ask",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.IOC,
                limit_price=10.0,
                reason="shadow_limit_ioc_buy_not_marketable",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "volume": [1_000.0, 1_000.0],
                "direction": ["", ""],
                "score": [0.0, 0.0],
                "ask_price": [10.0, 10.5],
                "bid_price": [10.0, 9.5],
                "ask_volume": [1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0],
            }
        ),
    )


def _case_legacy_next_open_limit_ioc_sell_not_marketable_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_limit_ioc_sell_not_marketable_divergence",
        title="Legacy next-open limit-IOC sell not-marketable divergence",
        description=(
            "Single-symbol fixed-order slice where V2 should expire a sell-side IOC limit order against the bid-side "
            "reference price, while the repo-local V1 fixed bridge still follows the legacy open-price exit path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=100.0,
        portfolio_shape="single_symbol_limit_ioc_sell_not_marketable",
        trade_pattern="limit_ioc_sell_not_marketable",
        orderbook_shape="ioc_bid_below_limit",
        cash_shape="ioc_immediate_cancel",
        expectation=ShadowExpectation(
            reason_code="ioc_sell_limit_not_marketable",
            summary=(
                "V2 should reject a sell-side IOC limit order when the next-bar bid stays below the limit, while "
                "V1 still records a legacy sell fill from the open-price path."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="ioc_expired",
                    explanation="The sell-side IOC divergence should surface as an immediate-or-cancel expiry rejection in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="bid_price",
                    explanation="The sell-side IOC contract should check bid-side marketability, not the legacy open price.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.observed_price",
                    comparison="equals",
                    expected=9.5,
                    explanation="The rejection should freeze the bid-side observed price that kept the limit non-marketable.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=1,
                    explanation="The sell-side IOC divergence should keep only the initial inventory-building buy fill in V2.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="buy-seed-long",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_limit_ioc_sell_seed_long",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="sell-limit-ioc-bid",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.IOC,
                limit_price=10.0,
                reason="shadow_limit_ioc_sell_not_marketable",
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
                "ask_price": [10.0, 10.0, 10.5],
                "bid_price": [10.0, 10.0, 9.5],
                "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            }
        ),
    )


__all__ = [
    "_case_legacy_next_open_ask_spread_cash_limit_hold_divergence",
    "_case_legacy_next_open_bid_ask_round_trip_divergence",
    "_case_legacy_next_open_depth_vwap_hold_divergence",
    "_case_legacy_next_open_fok_insufficient_depth_divergence",
    "_case_legacy_next_open_limit_day_buy_not_marketable_divergence",
    "_case_legacy_next_open_limit_day_sell_not_marketable_divergence",
    "_case_legacy_next_open_limit_gtc_later_bar_cross_divergence",
    "_case_legacy_next_open_limit_ioc_buy_not_marketable_divergence",
    "_case_legacy_next_open_limit_ioc_sell_not_marketable_divergence",
    "_case_legacy_next_open_neutral_orderbook_round_trip_parity",
    "_case_legacy_next_open_sell_bid_depth_round_trip_divergence",
    "_case_legacy_next_open_sell_volume_cap_round_trip_divergence",
    "_case_legacy_next_open_sell_zero_volume_round_trip_divergence",
    "_case_legacy_next_open_volume_cap_hold_divergence",
    "_case_legacy_next_open_zero_volume_hold_divergence",
]
