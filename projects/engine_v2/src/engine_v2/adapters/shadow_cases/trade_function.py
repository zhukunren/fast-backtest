"""Legacy trade-function shadow case factories for Engine V2 shadow runs."""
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

from engine_v2.adapters.shadow_cases.basic import (
    _case_legacy_next_open_hold,
    _case_legacy_next_open_multi_order_cash_chain_partial_fill_parity,
    _case_legacy_next_open_multi_order_same_day_funding_chain_divergence,
    _case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity,
    _case_legacy_next_open_round_trip,
)

from engine_v2.adapters.shadow_cases.builders import (
    _build_shadow_intents,
    _build_shadow_market_data,
    _build_shadow_run_spec,
    _sorted_fixed_orders,
)

from engine_v2.adapters.shadow_cases.cash import (
    _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence,
    _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence,
    _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence,
    _case_legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence,
    _case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity,
    _case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence,
    _case_legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence,
    _case_legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence,
    _case_legacy_next_open_pending_proceeds_carry_at_run_end_divergence,
    _case_legacy_next_open_settlement_lag_two_day_carry_divergence,
)

from engine_v2.adapters.shadow_cases.microstructure import (
    _case_legacy_next_open_ask_spread_cash_limit_hold_divergence,
    _case_legacy_next_open_bid_ask_round_trip_divergence,
    _case_legacy_next_open_depth_vwap_hold_divergence,
    _case_legacy_next_open_limit_day_buy_not_marketable_divergence,
    _case_legacy_next_open_limit_ioc_sell_not_marketable_divergence,
    _case_legacy_next_open_neutral_orderbook_round_trip_parity,
    _case_legacy_next_open_sell_bid_depth_round_trip_divergence,
    _case_legacy_next_open_sell_volume_cap_round_trip_divergence,
    _case_legacy_next_open_sell_zero_volume_round_trip_divergence,
    _case_legacy_next_open_volume_cap_hold_divergence,
    _case_legacy_next_open_zero_volume_hold_divergence,
)

def _shadow_legacy_trade_function_from_hints(frame: pd.DataFrame) -> pd.DataFrame:
    rename_map = {
        "legacy_direction_hint": "direction",
        "legacy_score_hint": "score",
        "legacy_order_sequence_hint": "requested_order_sequence",
        "legacy_order_type_hint": "requested_order_type",
        "legacy_time_in_force_hint": "requested_time_in_force",
        "legacy_limit_price_hint": "requested_limit_price",
        "legacy_requested_quantity_hint": "requested_quantity",
        "legacy_reason_hint": "requested_reason",
    }
    columns = [
        "trade_date",
        "legacy_direction_hint",
        "legacy_score_hint",
    ]
    columns.extend(column for column in rename_map if column.startswith("legacy_") and column in frame.columns and column not in columns)
    signals = frame.loc[
        frame["legacy_direction_hint"].astype(str).str.strip().ne(""),
        columns,
    ].copy()
    signals = signals.rename(columns={key: value for key, value in rename_map.items() if key in signals.columns})
    return signals.reset_index(drop=True)


def _build_legacy_trade_function_shadow_frame(frame: pd.DataFrame) -> pd.DataFrame:
    trade_function_frame = frame.copy()
    trade_function_frame["legacy_direction_hint"] = trade_function_frame["direction"]
    trade_function_frame["legacy_score_hint"] = trade_function_frame["score"]
    trade_function_frame["direction"] = ""
    trade_function_frame["score"] = 0.0
    return trade_function_frame


def _build_blank_legacy_trade_function_shadow_frame(frame: pd.DataFrame) -> pd.DataFrame:
    trade_function_frame = frame.copy()
    trade_function_frame["legacy_direction_hint"] = ""
    trade_function_frame["legacy_score_hint"] = 0.0
    trade_function_frame["direction"] = ""
    trade_function_frame["score"] = 0.0
    return trade_function_frame


def _build_shadow_materialized_orders(
    case: ShadowCase,
    *,
    portfolio_policy_mode: str | None = None,
) -> tuple[Order, ...]:
    if case.uses_fixed_orders:
        return _sorted_fixed_orders(case)

    context = PortfolioContext(
        run_spec=_build_shadow_run_spec(case),
        market_data=_build_shadow_market_data(case),
        existing_positions=(),
        cash=float(case.initial_capital),
    )
    intents = _build_shadow_intents(case)
    effective_mode = portfolio_policy_mode or case.portfolio_policy_mode
    portfolio_policy = (
        SignalPassthroughPortfolioPolicy()
        if effective_mode == "signal_passthrough"
        else TopNEqualWeightPortfolioPolicy(top_n=case.top_n, lot_size=1)
    )
    result = portfolio_policy.build_orders(intents=intents, context=context)
    return tuple(result.orders)


def _inject_order_hints_into_legacy_trade_function_frame(
    *,
    frame: pd.DataFrame,
    orders: Sequence[Order],
    preserve_original_signal_hints: bool = True,
) -> pd.DataFrame:
    trade_function_frame = (
        _build_legacy_trade_function_shadow_frame(frame)
        if preserve_original_signal_hints
        else _build_blank_legacy_trade_function_shadow_frame(frame)
    )
    trade_function_frame["legacy_order_sequence_hint"] = pd.NA
    trade_function_frame["legacy_requested_quantity_hint"] = pd.NA
    trade_function_frame["legacy_order_type_hint"] = pd.NA
    trade_function_frame["legacy_time_in_force_hint"] = pd.NA
    trade_function_frame["legacy_limit_price_hint"] = pd.NA
    trade_function_frame["legacy_reason_hint"] = pd.NA

    row_index_by_key: dict[tuple[pd.Timestamp, str], int] = {}
    for index, row in trade_function_frame.reset_index(drop=True).iterrows():
        key = (pd.Timestamp(row["trade_date"]), str(row["stock_code"]).strip())
        if key in row_index_by_key:
            raise ValueError(
                "Legacy trade_function hint bridge requires unique trade_date + stock_code rows. "
                f"duplicate key={key!r}."
            )
        row_index_by_key[key] = int(index)

    for order in orders:
        key = (pd.Timestamp(order.trade_date), str(order.symbol).strip())
        if key not in row_index_by_key:
            raise ValueError(
                "Legacy trade_function hint bridge could not find a matching frame row for "
                f"order_id={order.order_id!r} key={key!r}."
            )
        row_index = row_index_by_key[key]
        order_sequence = int(order.metadata.get("order_sequence", 0) or 0)
        trade_function_frame.at[row_index, "legacy_direction_hint"] = "buy" if order.side is ExecutionSide.BUY else "sell"
        trade_function_frame.at[row_index, "legacy_score_hint"] = float(order_sequence or 1)
        trade_function_frame.at[row_index, "legacy_order_sequence_hint"] = order_sequence or 1
        trade_function_frame.at[row_index, "legacy_requested_quantity_hint"] = float(order.quantity)
        trade_function_frame.at[row_index, "legacy_order_type_hint"] = order.order_type.value
        trade_function_frame.at[row_index, "legacy_time_in_force_hint"] = order.tif.value
        trade_function_frame.at[row_index, "legacy_reason_hint"] = order.reason
        if order.limit_price is not None:
            trade_function_frame.at[row_index, "legacy_limit_price_hint"] = float(order.limit_price)

    return trade_function_frame


def _build_fixed_order_legacy_trade_function_shadow_frame(base_case: ShadowCase) -> pd.DataFrame:
    if not base_case.uses_fixed_orders:
        raise ValueError("Fixed-order legacy trade_function frame requires base_case.fixed_orders.")
    return _inject_order_hints_into_legacy_trade_function_frame(
        frame=base_case.frame,
        orders=_sorted_fixed_orders(base_case),
    )


def _build_policy_generated_exact_order_legacy_trade_function_shadow_frame(base_case: ShadowCase) -> pd.DataFrame:
    if base_case.uses_fixed_orders:
        raise ValueError("Policy-generated exact-order legacy trade_function frame requires non-fixed base_case.")
    return _inject_order_hints_into_legacy_trade_function_frame(
        frame=base_case.frame,
        orders=_build_shadow_materialized_orders(base_case, portfolio_policy_mode="top_n_equal_weight"),
        preserve_original_signal_hints=False,
    )


def _clone_shadow_case_with_legacy_trade_function_input(
    *,
    base_case: ShadowCase,
    case_id: str,
    title: str,
    description: str,
    expectation_summary: str | None = None,
) -> ShadowCase:
    if base_case.uses_fixed_orders:
        raise ValueError("Legacy trade_function input variant is unsupported for fixed-order shadow cases.")

    expectation = None
    if base_case.expectation is not None:
        if expectation_summary is None:
            raise ValueError("Legacy trade_function input variant requires expectation summary metadata.")
        expectation = ShadowExpectation(
            reason_code=base_case.expectation.reason_code,
            summary=expectation_summary,
            evidence_checks=base_case.expectation.evidence_checks,
        )

    return replace(
        base_case,
        case_id=case_id,
        title=title,
        description=description,
        frame=_build_legacy_trade_function_shadow_frame(base_case.frame),
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
        expectation=expectation,
    )


def _clone_fixed_order_case_with_legacy_trade_function_input(
    *,
    base_case: ShadowCase,
    case_id: str,
    title: str,
    description: str,
    expectation_summary: str | None = None,
) -> ShadowCase:
    if not base_case.uses_fixed_orders:
        raise ValueError("Fixed-order legacy trade_function input variant requires base_case.fixed_orders.")

    expectation = None
    if base_case.expectation is not None:
        if expectation_summary is None:
            raise ValueError("Fixed-order legacy trade_function input variant requires expectation summary metadata.")
        expectation = ShadowExpectation(
            reason_code=base_case.expectation.reason_code,
            summary=expectation_summary,
            evidence_checks=base_case.expectation.evidence_checks,
        )

    return replace(
        base_case,
        case_id=case_id,
        title=title,
        description=description,
        frame=_build_fixed_order_legacy_trade_function_shadow_frame(base_case),
        fixed_orders=(),
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
        portfolio_policy_mode="signal_passthrough",
        v1_bridge_mode="fixed_orders_from_signal_hints",
        expectation=expectation,
    )


def _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
    *,
    base_case: ShadowCase,
    case_id: str,
    title: str,
    description: str,
    portfolio_shape: str,
    expectation_summary: str | None = None,
) -> ShadowCase:
    if base_case.uses_fixed_orders:
        raise ValueError("Policy-generated exact-order legacy trade_function input variant requires non-fixed base_case.")

    expectation = None
    if base_case.expectation is not None:
        if expectation_summary is None:
            raise ValueError("Policy-generated exact-order legacy trade_function input variant requires expectation summary metadata.")
        expectation = ShadowExpectation(
            reason_code=base_case.expectation.reason_code,
            summary=expectation_summary,
            evidence_checks=base_case.expectation.evidence_checks,
        )

    return replace(
        base_case,
        case_id=case_id,
        title=title,
        description=description,
        frame=_build_policy_generated_exact_order_legacy_trade_function_shadow_frame(base_case),
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
        portfolio_policy_mode="signal_passthrough",
        v1_bridge_mode="fixed_orders_from_signal_hints",
        portfolio_shape=portfolio_shape,
        expectation=expectation,
    )


def _clone_fixed_order_case_with_exact_order_legacy_trade_function_input(
    *,
    base_case: ShadowCase,
    case_id: str,
    title: str,
    description: str,
    portfolio_shape: str,
    expectation_summary: str | None = None,
) -> ShadowCase:
    if not base_case.uses_fixed_orders:
        raise ValueError("Fixed-order exact-order legacy trade_function input variant requires base_case.fixed_orders.")

    signal_hint_case = _clone_fixed_order_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id=f"{case_id}__signal_hint_seed",
        title=title,
        description=description,
        expectation_summary=expectation_summary,
    )
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=signal_hint_case,
        case_id=case_id,
        title=title,
        description=description,
        portfolio_shape=portfolio_shape,
        expectation_summary=expectation_summary,
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity",
        title="Legacy next-open trade-function multi-symbol same-day proceeds round-trip parity",
        description=(
            "Multi-symbol same-day proceeds round-trip slice where raw shadow input no longer pre-writes direction "
            "rows; instead a real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds "
            "the effective order path before V1 and V2 still remain fully aligned."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity",
        title="Legacy next-open trade-function multi-symbol rank-competition round-trip parity",
        description=(
            "Multi-symbol rank-competition round-trip slice where raw shadow input no longer pre-writes direction "
            "rows; instead a real legacy trade_function emits the candidate buy/sell signals and "
            "LegacySignalAdapter rebuilds the effective order path before top_n slot competition still remains "
            "fully aligned."
        ),
    )


def _case_legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_ask_spread_cash_limit_hold_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence",
        title="Legacy next-open trade-function ask-spread cash-limit hold divergence",
        description=(
            "Single-symbol hold slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits the buy signal and LegacySignalAdapter rebuilds the effective order path "
            "before V2 still diverges on ask-side execution price and cash-limited partial fill sizing."
        ),
        expectation_summary=(
            "V2 should preserve the same ask-spread cash-limit intentional divergence even when the hold slice is "
            "driven by a real legacy trade_function adapter path: the buy should still price off ask-side depth, "
            "fill only four shares, and emit partial_fill_cash_limit as structured execution evidence."
        ),
    )


def _case_legacy_next_open_trade_function_hold_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_hold()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_hold_parity",
        title="Legacy next-open trade-function hold parity",
        description=(
            "Single-symbol hold slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits the buy signal and LegacySignalAdapter rebuilds the effective order path "
            "before V1 and V2 still remain fully aligned."
        ),
    )


def _case_legacy_next_open_trade_function_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_round_trip()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_round_trip_parity",
        title="Legacy next-open trade-function round-trip parity",
        description=(
            "Single-symbol round-trip slice where raw shadow input no longer pre-writes direction rows; instead a "
            "real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds the effective "
            "order path before V1 and V2 still remain fully aligned on the open-only surface."
        ),
    )


def _case_legacy_next_open_trade_function_neutral_orderbook_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_neutral_orderbook_round_trip_parity()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_neutral_orderbook_round_trip_parity",
        title="Legacy next-open trade-function neutral orderbook round-trip parity",
        description=(
            "Single-symbol round-trip slice where raw shadow input no longer pre-writes direction rows; instead a "
            "real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds the effective "
            "order path before the neutral bid/ask surface still remains fully aligned."
        ),
    )


def _case_legacy_next_open_trade_function_bid_ask_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_bid_ask_round_trip_divergence()
    case = _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_bid_ask_round_trip_divergence",
        title="Legacy next-open trade-function bid/ask round-trip divergence",
        description=(
            "Single-symbol round-trip slice where raw shadow input no longer pre-writes direction rows; instead a "
            "real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds the effective "
            "order path before V2 still diverges on the symmetric ask-side entry and bid-side exit reference prices."
        ),
        expectation_summary=(
            "V2 should preserve the same bid/ask round-trip intentional divergence even when the round-trip is "
            "driven by a real legacy trade_function adapter path: the entry should still reference ask-side depth, "
            "the exit should still reference bid-side depth, and the round-trip spread split should stay frozen as "
            "structured execution evidence."
        ),
    )
    return replace(case, initial_capital=5.25)


def _case_legacy_next_open_trade_function_depth_vwap_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_depth_vwap_hold_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_depth_vwap_hold_divergence",
        title="Legacy next-open trade-function depth VWAP hold divergence",
        description=(
            "Single-symbol hold slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits the buy signal and LegacySignalAdapter rebuilds the effective order path "
            "before V2 still diverges on buy-side multi-level ask-depth VWAP execution."
        ),
        expectation_summary=(
            "V2 should preserve the same ask-depth VWAP intentional divergence even when the hold slice is driven "
            "by a real legacy trade_function adapter path: the buy should still walk multiple ask levels, price off "
            "ask-side depth, and freeze the multi-level VWAP evidence."
        ),
    )


def _case_legacy_next_open_trade_function_fok_insufficient_depth_divergence() -> ShadowCase:
    frame = _build_legacy_trade_function_shadow_frame(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0],
                "high": [10.0, 10.1],
                "low": [10.0, 9.8],
                "close": [10.0, 10.0],
                "volume": [1_000.0, 10.0],
                "direction": ["buy", ""],
                "score": [1.0, 0.0],
                "legacy_order_type_hint": ["market", ""],
                "legacy_time_in_force_hint": ["fok", ""],
                "ask_price_1": [10.0, 10.0],
                "ask_volume_1": [1_000.0, 3.0],
                "ask_price_2": [10.0, 10.1],
                "ask_volume_2": [1_000.0, 1.0],
                "bid_price_1": [10.0, 9.8],
                "bid_volume_1": [1_000.0, 10.0],
            }
        )
    )
    return ShadowCase(
        case_id="legacy_next_open_trade_function_fok_insufficient_depth_divergence",
        title="Legacy next-open trade-function FOK insufficient-depth divergence",
        description=(
            "Single-symbol trade-function slice where raw shadow input no longer pre-writes direction rows; instead "
            "a real legacy trade_function emits a buy signal plus minimal FOK order-intent metadata, and "
            "LegacySignalAdapter must carry that runtime contract into the shared V2 path before V2 kills the order "
            "on insufficient next-open ask depth while V1 still keeps the legacy fill path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=50.0,
        portfolio_shape="single_symbol_fok_insufficient_depth",
        trade_pattern="fok_insufficient_depth",
        orderbook_shape="fok_multi_level_ask_depth",
        cash_shape="fok_full_or_kill",
        expectation=ShadowExpectation(
            reason_code="fok_insufficient_depth",
            summary=(
                "V2 should preserve the same FOK insufficient-depth intentional divergence even when the order is "
                "requested through real legacy trade_function metadata: the buy should still expire with "
                "fok_expired while V1 keeps the legacy fill."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="fok_expired",
                    explanation="The adapter-generated runtime divergence should still surface as fok_expired in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.time_in_force",
                    comparison="equals",
                    expected="fok",
                    explanation="The rejection must still prove that the shared path carried FOK semantics into V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.max_fillable_quantity",
                    comparison="equals",
                    expected=4.0,
                    explanation="The runtime evidence should still show that only four shares were fillable.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=0,
                    explanation="A valid FOK divergence should leave V2 with no buy fill at all.",
                ),
            ),
        ),
        frame=frame,
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
    )


def _case_legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence() -> ShadowCase:
    frame = _build_legacy_trade_function_shadow_frame(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 9.5],
                "close": [10.0, 10.0, 9.5],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "", ""],
                "score": [1.0, 0.0, 0.0],
                "legacy_order_type_hint": ["limit", "", ""],
                "legacy_time_in_force_hint": ["gtc", "", ""],
                "legacy_limit_price_hint": [10.0, None, None],
                "ask_price": [10.0, 10.5, 9.5],
                "bid_price": [10.0, 9.9, 9.3],
                "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            }
        )
    )
    return ShadowCase(
        case_id="legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence",
        title="Legacy next-open trade-function limit-GTC later-bar-cross divergence",
        description=(
            "Single-symbol trade-function slice where raw shadow input no longer pre-writes direction rows; instead "
            "a real legacy trade_function emits a buy signal plus minimal limit-GTC order-intent metadata, and "
            "LegacySignalAdapter must carry the resting-order semantics into the shared V2 path before V2 waits "
            "for the later bar that finally crosses while V1 still follows the earlier legacy fill path."
        ),
        comparison_type="intentional_divergence",
        initial_capital=100.0,
        portfolio_shape="single_symbol_limit_gtc_later_bar_cross",
        trade_pattern="limit_gtc_later_bar_cross",
        orderbook_shape="later_bar_limit_cross",
        cash_shape="full_fill",
        expectation=ShadowExpectation(
            reason_code="later_bar_gtc_limit_cross",
            summary=(
                "V2 should preserve the same later-bar limit-GTC intentional divergence even when the order is "
                "requested through real legacy trade_function metadata: the order should still rest through the "
                "middle bar and fill only once the later bar crosses the limit."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[0].trade_date",
                    comparison="equals",
                    expected="2024-01-04",
                    explanation="The adapter-generated GTC order should still fill only on the later crossing bar.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.is_resting_order",
                    comparison="equals",
                    expected=True,
                    explanation="The later fill must still come from a resting GTC order.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].metadata.execution_attempt_count",
                    comparison="equals",
                    expected=2,
                    explanation="The shared path should still prove that the order was attempted across two bars.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[0].price",
                    comparison="equals",
                    expected=9.5,
                    explanation="The execution price should still come from the later bar that finally crosses.",
                ),
            ),
        ),
        frame=frame,
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
    )


def _case_legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence() -> ShadowCase:
    frame = _build_legacy_trade_function_shadow_frame(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
                "stock_code": ["AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0],
                "high": [10.0, 10.0],
                "low": [10.0, 10.0],
                "close": [10.0, 10.0],
                "volume": [1_000.0, 1_000.0],
                "direction": ["buy", ""],
                "score": [1.0, 0.0],
                "legacy_order_type_hint": ["limit", ""],
                "legacy_time_in_force_hint": ["ioc", ""],
                "legacy_limit_price_hint": [10.0, None],
                "ask_price": [10.0, 10.5],
                "bid_price": [10.0, 9.5],
                "ask_volume": [1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0],
            }
        )
    )
    return ShadowCase(
        case_id="legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
        title="Legacy next-open trade-function limit-IOC buy not-marketable divergence",
        description=(
            "Single-symbol trade-function slice where raw shadow input no longer pre-writes direction rows; instead "
            "a real legacy trade_function emits a buy signal plus minimal limit-IOC order-intent metadata, and "
            "LegacySignalAdapter must carry the ask-side marketability contract into the shared V2 path before V2 "
            "expires the order as ioc_expired while V1 still keeps the legacy open-price fill path."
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
                "V2 should preserve the same buy-side IOC limit-not-marketable intentional divergence even when the "
                "order is requested through real legacy trade_function metadata: the order should still expire "
                "immediately against the ask-side reference path."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="ioc_expired",
                    explanation="The adapter-generated runtime divergence should still surface as ioc_expired in V2.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="ask_price",
                    explanation="The shared path should still enforce ask-side buy marketability.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.observed_price",
                    comparison="equals",
                    expected=10.5,
                    explanation="The rejection should still freeze the ask-side observed price that blocked execution.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=0,
                    explanation="A valid IOC buy divergence should leave V2 with no fill at all.",
                ),
            ),
        ),
        frame=frame,
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
    )


def _case_legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence() -> ShadowCase:
    frame = _build_legacy_trade_function_shadow_frame(
        pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "sell", ""],
                "score": [1.0, 0.0, 0.0],
                "legacy_order_type_hint": ["market", "limit", ""],
                "legacy_time_in_force_hint": ["day", "day", ""],
                "legacy_limit_price_hint": [None, 10.0, None],
                "ask_price": [10.0, 10.0, 10.5],
                "bid_price": [10.0, 10.0, 9.5],
                "ask_volume": [1_000.0, 1_000.0, 1_000.0],
                "bid_volume": [1_000.0, 1_000.0, 1_000.0],
            }
        )
    )
    return ShadowCase(
        case_id="legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence",
        title="Legacy next-open trade-function limit-DAY sell not-marketable divergence",
        description=(
            "Single-symbol trade-function slice where raw shadow input no longer pre-writes direction rows; instead "
            "a real legacy trade_function emits a seed buy plus later sell signal and attaches minimal market/day "
            "then limit/day order-intent metadata, and LegacySignalAdapter must carry the sell-side bid "
            "marketability contract into the shared V2 path before V2 expires the sell as limit_not_reached while "
            "V1 still keeps the legacy signal-close exit path."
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
                "V2 should preserve the same sell-side DAY limit-not-marketable intentional divergence even when "
                "the seed buy and later sell are requested through real legacy trade_function metadata: the exit "
                "should still expire against the bid-side reference path."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="rejections[0].reason_code",
                    comparison="equals",
                    expected="limit_not_reached",
                    explanation="The adapter-generated sell-side DAY divergence should still surface as limit_not_reached.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.reference_price_source",
                    comparison="equals",
                    expected="bid_price",
                    explanation="The shared path should still enforce bid-side sell marketability.",
                ),
                ShadowEvidenceExpectation(
                    path="rejections[0].metadata.observed_price",
                    comparison="equals",
                    expected=9.5,
                    explanation="The rejection should still freeze the bid-side observed price that blocked the exit.",
                ),
                ShadowEvidenceExpectation(
                    path="summary.fill_count",
                    comparison="equals",
                    expected=1,
                    explanation="The sell-side DAY divergence should keep only the seed long buy fill in V2.",
                ),
            ),
        ),
        frame=frame,
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
    )


def _case_legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_order_cash_chain_partial_fill_parity()
    return _clone_fixed_order_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        title="Legacy next-open trade-function multi-order cash-chain partial-fill parity",
        description=(
            "Two same-day buy orders are emitted through a real legacy trade_function path with explicit exact-share "
            "quantity hints, so LegacySignalAdapter plus the passthrough portfolio bridge must preserve the same "
            "cash-chain partial-fill parity that was previously frozen only behind fixed_orders."
        ),
    )


def _case_legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_order_same_day_funding_chain_divergence()
    return _clone_fixed_order_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
        title="Legacy next-open trade-function multi-order same-day funding-chain divergence",
        description=(
            "A real legacy trade_function path emits the exact multi-order same-day funding chain through quantity "
            "hints, so the adapter-generated runtime should now preserve the same mixed-source continuity evidence "
            "that was previously only frozen behind fixed_orders."
        ),
        expectation_summary=(
            "legacy trade_function exact-order passthrough path: after the earlier CCC buy consumes the settled-cash "
            "slice and leaves only the residual pending bucket, the later same-day DDD buy should inherit that "
            "already-mutated funding state instead of seeing a re-aggregated cash view."
        ),
    )


def _case_legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_sell_bid_depth_round_trip_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence",
        title="Legacy next-open trade-function sell bid-depth round-trip divergence",
        description=(
            "Single-symbol round-trip slice where raw shadow input no longer pre-writes direction rows; instead a "
            "real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds the effective "
            "order path before V2 still diverges on sell-side bid-depth VWAP execution."
        ),
        expectation_summary=(
            "V2 should preserve the same sell-side bid-depth intentional divergence even when the round-trip is "
            "driven by a real legacy trade_function adapter path: the exit should still walk multiple bid levels, "
            "price off bid-side depth, and freeze the sell-side VWAP evidence."
        ),
    )


def _case_legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_sell_volume_cap_round_trip_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence",
        title="Legacy next-open trade-function sell volume-cap round-trip divergence",
        description=(
            "Single-symbol round-trip slice where raw shadow input no longer pre-writes direction rows; instead a "
            "real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds the effective "
            "order path before V2 still diverges on sell-side open-only volume-cap partial exit semantics."
        ),
        expectation_summary=(
            "V2 should preserve the same sell-side open-only volume-cap intentional divergence even when the "
            "round-trip is driven by a real legacy trade_function adapter path: the exit should still partial-fill "
            "against bar volume, keep the residual position, and emit partial_fill_volume_cap as structured "
            "execution evidence."
        ),
    )


def _case_legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_sell_zero_volume_round_trip_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence",
        title="Legacy next-open trade-function sell zero-volume round-trip divergence",
        description=(
            "Single-symbol round-trip slice where raw shadow input no longer pre-writes direction rows; instead a "
            "real legacy trade_function emits the buy/sell signals and LegacySignalAdapter rebuilds the effective "
            "order path before V2 still diverges on sell-side zero-volume hard rejection semantics."
        ),
        expectation_summary=(
            "V2 should preserve the same sell-side zero-volume intentional divergence even when the round-trip is "
            "driven by a real legacy trade_function adapter path: the exit should still be rejected with no fill, "
            "the buy leg should remain open, and no_volume should remain frozen as structured execution evidence."
        ),
    )


def _case_legacy_next_open_trade_function_volume_cap_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_volume_cap_hold_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_volume_cap_hold_divergence",
        title="Legacy next-open trade-function volume-cap hold divergence",
        description=(
            "Single-symbol hold slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits the buy signal and LegacySignalAdapter rebuilds the effective order path "
            "before V2 still diverges on buy-side open-only volume-cap partial fill semantics."
        ),
        expectation_summary=(
            "V2 should preserve the same buy-side open-only volume-cap intentional divergence even when the hold "
            "slice is driven by a real legacy trade_function adapter path: the entry should still partial-fill "
            "against bar volume, keep the residual demand unfilled, and emit partial_fill_volume_cap as structured "
            "execution evidence."
        ),
    )


def _case_legacy_next_open_trade_function_zero_volume_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_zero_volume_hold_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_zero_volume_hold_divergence",
        title="Legacy next-open trade-function zero-volume hold divergence",
        description=(
            "Single-symbol hold slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits the buy signal and LegacySignalAdapter rebuilds the effective order path "
            "before V2 still diverges on buy-side zero-volume hard rejection semantics."
        ),
        expectation_summary=(
            "V2 should preserve the same buy-side zero-volume intentional divergence even when the hold slice is "
            "driven by a real legacy trade_function adapter path: the entry should still reject with no fill, keep "
            "no_volume frozen as structured execution evidence, and preserve the same open-price rejection metadata."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence() -> ShadowCase:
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
    price_map = {
        "AAA.SZ": [100.0] * len(trade_dates),
        "BBB.SZ": [300.0, 300.0, 300.0, 330.0, 330.0, 330.0, 330.0, 330.0],
        "CCC.SZ": [500.0] * len(trade_dates),
        "DDD.SZ": [100.0] * len(trade_dates),
    }
    signal_map = {
        ("AAA.SZ", "2024-01-02"): "buy",
        ("AAA.SZ", "2024-01-03"): "sell",
        ("BBB.SZ", "2024-01-03"): "buy",
        ("BBB.SZ", "2024-01-04"): "sell",
        ("CCC.SZ", "2024-01-05"): "buy",
        ("DDD.SZ", "2024-01-05"): "buy",
        ("CCC.SZ", "2024-01-08"): "sell",
        ("DDD.SZ", "2024-01-08"): "sell",
    }
    score_map = {
        ("AAA.SZ", "2024-01-02"): 10.0,
        ("AAA.SZ", "2024-01-03"): 10.0,
        ("BBB.SZ", "2024-01-03"): 9.0,
        ("BBB.SZ", "2024-01-04"): 9.0,
        ("CCC.SZ", "2024-01-05"): 8.0,
        ("DDD.SZ", "2024-01-05"): 7.0,
        ("CCC.SZ", "2024-01-08"): 8.0,
        ("DDD.SZ", "2024-01-08"): 7.0,
    }

    frame_rows: list[dict[str, Any]] = []
    for symbol in ("AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"):
        for trade_date, price in zip(trade_dates, price_map[symbol]):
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
                    "legacy_direction_hint": signal_map.get((symbol, trade_date), ""),
                    "legacy_score_hint": score_map.get((symbol, trade_date), 0.0),
                }
            )
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence",
        title="Legacy next-open multi-symbol trade-function top_n same-day funding-chain divergence",
        description=(
            "Four-symbol top_n=2 slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before the second same-day DDD buy inherits the mutated funding state left by "
            "the earlier CCC buy."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=2,
        portfolio_shape="multi_symbol_topn_same_day_funding_chain",
        trade_pattern="topn_same_day_multi_order_funding_chain",
        cash_shape="topn_same_day_multi_order_funding_chain",
        sell_cash_settlement_lag=2,
        legacy_trade_function=_shadow_legacy_trade_function_from_hints,
        expectation=ShadowExpectation(
            reason_code="topn_same_day_multi_order_funding_chain",
            summary=(
                "V2 should preserve same-day funding-chain continuity even when the top_n orders come from a real "
                "legacy trade_function adapter path: after the earlier CCC buy consumes the settled-cash slice and "
                "part of the pending bucket, the later DDD buy on the same execution date should inherit only the "
                "residual pending state before the final settlement rows converge again."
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
                    path="fills[4].metadata.available_cash_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="Before the CCC buy, only the settled 100.0 should be available cash.",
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
                    explanation="CCC buy should fully consume the settled-cash slice first.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=590.0,
                    explanation="CCC buy should leave only the residual pending proceeds for the later DDD buy.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.settled_cash_before",
                    comparison="equals",
                    expected=0.0,
                    explanation="DDD buy should not regain any settled cash after the earlier CCC buy mutates the chain.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=590.0,
                    explanation="DDD buy should inherit the residual pending state left by the earlier CCC buy.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.buying_power_before",
                    comparison="equals",
                    expected=590.0,
                    explanation="DDD buy should see only the chain-mutated buying power, not the original 1090.0.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=90.0,
                    explanation="DDD buy should leave 90.0 of the mixed-source chain pending after consuming 500.0.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="The execution-day ledger row should show no settled cash left after both buys execute.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=90.0,
                    explanation="The execution-day ledger row should carry only the residual 90.0 pending bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].buying_power",
                    comparison="equals",
                    expected=90.0,
                    explanation="Buying power should collapse to the residual pending bucket after the two same-day buys.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].cash",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final settlement row should converge all proceeds back into settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final settlement row.",
                ),
            ),
        ),
        frame=pd.DataFrame(frame_rows),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        title="Legacy next-open trade-function exact-order pending-bucket-order divergence",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should preserve pending-bucket release-date consumption order without "
            "depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
        expectation_summary=(
            "legacy trade_function exact-order funding-source path: after partial reuse creates stacked pending "
            "buckets, the later CCC entry should still consume them in release-date order so the older bucket does "
            "not reappear as settled cash on the earlier settlement day."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
        title="Legacy next-open trade-function exact-order ask-spread cash-limit hold divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact order stream through quantity, "
            "order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still preserve "
            "buy-side ask-spread cash-limit partial-fill execution instead of collapsing back to legacy open-price "
            "sizing."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order orderbook path: after policy materialization resolves the exact buy "
            "order, the bridge should still preserve ask-side spread pricing, ask-depth liquidity, and cash-limit "
            "partial-fill semantics, so V2 buys only four shares at 1.1 and emits partial_fill_cash_limit instead "
            "of silently reusing the legacy five-share open-price fill."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_bid_ask_round_trip_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence",
        title="Legacy next-open trade-function exact-order bid/ask round-trip divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy-then-sell order stream through "
            "quantity, order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still "
            "preserve the symmetric ask-side entry plus bid-side exit reference split instead of collapsing back to "
            "a legacy open-price round-trip."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order orderbook path: after policy materialization resolves the exact "
            "round-trip order stream, the bridge should still preserve the ask-side buy leg and bid-side sell leg "
            "reference-price split, so V2 keeps the symmetric bid/ask spread evidence instead of silently falling "
            "back to the legacy open-price round-trip."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_depth_vwap_hold_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
        title="Legacy next-open trade-function exact-order depth VWAP hold divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy order stream through quantity, "
            "order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still preserve "
            "buy-side multi-level ask-depth walking instead of collapsing back to a legacy open-price hold fill."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order orderbook path: after policy materialization resolves the exact buy "
            "order, the bridge should still preserve multi-level ask-depth walking and VWAP pricing, so V2 keeps "
            "`ask_depth` plus `depth_level_count_consumed >= 2` evidence instead of silently falling back to the "
            "legacy single-price open fill."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_fok_insufficient_depth_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
        title="Legacy next-open trade-function exact-order FOK insufficient-depth divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact order stream through quantity, "
            "order-sequence, and minimal FOK order-intent hints, so the adapter-generated runtime should preserve "
            "full-or-kill insufficient-depth behavior without depending on default market/DAY fallbacks."
        ),
        portfolio_shape="single_symbol_fok_insufficient_depth",
        expectation_summary=(
            "legacy trade_function exact-order order-intent path: after policy materialization resolves the exact buy "
            "order, the bridge should still preserve market+FOK semantics, so V2 expires the order as fok_expired "
            "with the same four-share max fillable depth instead of silently degrading back to a plain DAY fill."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence",
        title="Legacy next-open trade-function exact-order limit-GTC later-bar-cross divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact order stream through quantity, "
            "order-sequence, and minimal limit-GTC order-intent hints, so the adapter-generated runtime should "
            "preserve resting-order semantics without collapsing back to same-bar market/DAY execution."
        ),
        portfolio_shape="single_symbol_limit_gtc_later_bar_cross",
        expectation_summary=(
            "legacy trade_function exact-order order-intent path: after policy materialization resolves the exact buy "
            "order, the bridge should still preserve limit+GTC semantics, so V2 rests through the middle bar and "
            "fills only once the later bar crosses the limit instead of dropping the limit_price or resting intent."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
        title="Legacy next-open trade-function exact-order limit-IOC buy not-marketable divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact order stream through quantity, "
            "order-sequence, and minimal limit-IOC order-intent hints, so the adapter-generated runtime should "
            "preserve buy-side ask-marketability expiry instead of collapsing back to a default open-price fill."
        ),
        portfolio_shape="single_symbol_limit_ioc_buy_not_marketable",
        expectation_summary=(
            "legacy trade_function exact-order limit-marketability path: after policy materialization resolves the "
            "exact buy order, the bridge should still preserve limit+IOC ask-side marketability, so V2 expires the "
            "buy as ioc_expired against ask_price instead of silently filling it at the open."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_limit_day_buy_not_marketable_divergence()
    return _clone_fixed_order_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence",
        title="Legacy next-open trade-function exact-order limit-DAY buy not-marketable divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy order stream through quantity, "
            "order-sequence, and minimal limit-DAY order-intent hints, so the adapter-generated runtime should "
            "preserve buy-side ask-marketability single-bar expiry instead of collapsing back to a default open-price "
            "fill."
        ),
        portfolio_shape="single_symbol_limit_day_buy_not_marketable",
        expectation_summary=(
            "legacy trade_function exact-order limit-marketability path: after policy materialization resolves the "
            "exact buy order, the bridge should still preserve limit+DAY ask-side marketability, so V2 expires the "
            "buy as limit_not_reached against ask_price instead of silently filling it at the open."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence",
        title="Legacy next-open trade-function exact-order limit-DAY sell not-marketable divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy-then-sell order stream through "
            "quantity, order-sequence, and minimal limit-DAY order-intent hints, so the adapter-generated runtime "
            "should preserve sell-side bid-marketability expiry instead of collapsing back to a default same-bar exit."
        ),
        portfolio_shape="single_symbol_limit_day_sell_not_marketable",
        expectation_summary=(
            "legacy trade_function exact-order limit-marketability path: after policy materialization resolves the "
            "seed buy plus later sell order stream, the bridge should still preserve limit+DAY bid-side marketability, "
            "so V2 expires the sell as limit_not_reached against bid_price instead of silently exiting at the open."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_limit_ioc_sell_not_marketable_divergence()
    return _clone_fixed_order_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence",
        title="Legacy next-open trade-function exact-order limit-IOC sell not-marketable divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy-then-sell order stream through "
            "quantity, order-sequence, and minimal limit-IOC order-intent hints, so the adapter-generated runtime "
            "should preserve sell-side bid-marketability immediate expiry instead of collapsing back to a default "
            "same-bar exit."
        ),
        portfolio_shape="single_symbol_limit_ioc_sell_not_marketable",
        expectation_summary=(
            "legacy trade_function exact-order limit-marketability path: after policy materialization resolves the "
            "seed buy plus later sell order stream, the bridge should still preserve limit+IOC bid-side "
            "marketability, so V2 expires the sell as ioc_expired against bid_price instead of silently exiting at "
            "the open."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence",
        title="Legacy next-open trade-function exact-order sell bid-depth round-trip divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy-then-sell order stream through "
            "quantity, order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still "
            "preserve sell-side bid-depth VWAP execution instead of collapsing back to the legacy shallow-price exit."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order orderbook path: after policy materialization resolves the exact "
            "round-trip order stream, the bridge should still preserve sell-side bid-depth walking, so V2 exits at "
            "1.88 through multiple bid levels instead of silently falling back to the legacy 1.5 open-price sell."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence()
    case = _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity",
        title="Legacy next-open trade-function exact-order sell volume-cap round-trip parity",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy-then-sell order stream through "
            "quantity, order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still "
            "preserve sell-side open-only volume-cap partial-exit behavior without introducing a new shadow diff on "
            "the exact-order bridge."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order open-only liquidity path: after policy materialization resolves the "
            "exact round-trip order stream, the bridge should still preserve sell-side open-volume guardrails, so "
            "both sides keep the same five-share partial exit and partial_fill_volume_cap evidence."
        ),
    )
    return replace(
        case,
        comparison_type="expected_parity",
        expectation=None,
    )


def _case_legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
        title="Legacy next-open trade-function exact-order sell zero-volume round-trip divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy-then-sell order stream through "
            "quantity, order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still "
            "preserve sell-side zero-volume hard rejection instead of collapsing back to the legacy same-bar exit."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order open-only liquidity path: after policy materialization resolves the "
            "exact round-trip order stream, the bridge should still preserve sell-side zero-volume guardrails, so "
            "V2 rejects the exit with no_volume, keeps the buy leg open, and avoids silently replaying the legacy "
            "open-price sell."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_volume_cap_hold_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_volume_cap_hold_divergence()
    case = _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
        title="Legacy next-open trade-function exact-order volume-cap hold parity",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy order stream through quantity, "
            "order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still preserve "
            "buy-side open-only volume-cap partial-fill behavior without introducing a new shadow diff on the "
            "exact-order bridge."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order open-only liquidity path: after policy materialization resolves the "
            "exact buy order, the bridge should still preserve open-volume guardrails, so V2 partial-fills only "
            "five shares, leaves the residual demand unfilled, and keeps partial_fill_volume_cap frozen as the "
            "structured execution evidence."
        ),
    )
    return replace(
        case,
        comparison_type="expected_parity",
        expectation=None,
    )


def _case_legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_trade_function_zero_volume_hold_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence",
        title="Legacy next-open trade-function exact-order zero-volume hold divergence",
        description=(
            "A real legacy trade_function path emits the policy-generated exact buy order stream through quantity, "
            "order-sequence, and baseline market/DAY hints, so the adapter-generated runtime should still preserve "
            "buy-side zero-volume hard rejection instead of collapsing back to the legacy open-price fill."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order open-only liquidity path: after policy materialization resolves the "
            "exact buy order, the bridge should still preserve zero-volume guardrails, so V2 emits no_volume with "
            "no fill instead of silently reusing the legacy buy on the empty open bar."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        title="Legacy next-open trade-function exact-order mixed-source reentry divergence",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should still fund the later CCC entry from both settled cash and "
            "pending proceeds without depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
        expectation_summary=(
            "legacy trade_function exact-order mixed-source reentry path: after partial reuse leaves an older slice "
            "settled and the newer slice still pending, the later CCC entry should still consume both sources "
            "together before the final CCC exit rebuilds pending proceeds and later converges."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        title="Legacy next-open trade-function exact-order settled-cash-precedence divergence",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should still consume settled cash before newer pending proceeds without "
            "depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
        expectation_summary=(
            "legacy trade_function exact-order funding-source path: when the later CCC entry sees both settled cash "
            "and pending proceeds, it should still consume the settled slice first and leave only the newer pending "
            "bucket visible before later convergence."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        title="Legacy next-open trade-function exact-order same-day proceeds round-trip parity",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should preserve the same benign same-day proceeds round-trip parity "
            "without depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
    )


def _case_legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
        title="Legacy next-open trade-function exact-order rank-competition round-trip parity",
        description=(
            "A real legacy trade_function path emits the policy-resolved exact order stream through quantity and "
            "order-sequence hints while the raw frame still retains the losing BBB candidate rows, so the shared "
            "bridge should preserve only the winner AAA round-trip without leaking the loser candidate back into "
            "runtime."
        ),
        portfolio_shape="multi_symbol_exact_order_rank_competition",
    )


def _case_legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        title="Legacy next-open trade-function exact-order top_n same-day funding-chain divergence",
        description=(
            "A real legacy trade_function path emits the policy-materialized exact top_n order stream through "
            "quantity and order-sequence hints, so the adapter-generated runtime should still preserve the same "
            "top_n later-buy funding continuity without re-running TopNEqualWeightPortfolioPolicy sizing inside "
            "the bridge."
        ),
        portfolio_shape="multi_symbol_topn_same_day_funding_chain",
        expectation_summary=(
            "legacy trade_function exact-order top_n funding-chain path: after policy materialization resolves the "
            "CCC and DDD same-day winner stream, the later DDD buy should still inherit only the residual pending "
            "state left by the earlier CCC buy before the final settlement rows converge again."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        title="Legacy next-open trade-function exact-order settlement-mix divergence",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should still project the partial-reuse blind spot into an intermediate "
            "mixed cash-plus-pending ledger row without depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
        expectation_summary=(
            "legacy trade_function exact-order settlement-runtime path: after partial reuse leaves an older bucket "
            "settled and the newer bucket still pending, the intermediate ledger row should still expose "
            "`cash > 0 + pending_proceeds > 0` before later convergence."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_pending_proceeds_carry_at_run_end_divergence()
    return _clone_fixed_order_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        title="Legacy next-open trade-function exact-order pending-proceeds carry at run end divergence",
        description=(
            "A real legacy trade_function path emits the policy-materialized exact single-symbol buy-then-sell order "
            "stream through quantity and order-sequence hints, so the adapter-generated runtime should still leave "
            "the terminal sell proceeds in pending_proceeds at run end instead of depending on the fixed-order "
            "bridge directly."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order single-symbol run-end carry path: after policy materialization "
            "resolves the exact round-trip, the final sell proceeds should still finish as `cash = 0`, "
            "`pending_proceeds > 0`, and `buying_power > 0` on the terminal ledger row."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        title="Legacy next-open trade-function exact-order run-end carry divergence",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should still leave the final BBB exit proceeds in pending_proceeds at "
            "run end without depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
        expectation_summary=(
            "legacy trade_function exact-order run-end carry path: the BBB entry should still consume same-day "
            "proceeds, while the final BBB exit should still finish with `cash = 0`, `pending_proceeds > 0`, and "
            "`buying_power > 0` on the terminal ledger row before any later settlement."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence()
    return _clone_policy_generated_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        title="Legacy next-open trade-function exact-order settlement-lag-runtime divergence",
        description=(
            "A real legacy trade_function path emits the exact order stream through quantity and order-sequence hints, "
            "so the adapter-generated runtime should still keep final sell proceeds in pending_proceeds across the "
            "carry window before later settlement convergence without depending on TopNEqualWeightPortfolioPolicy sizing."
        ),
        portfolio_shape="multi_symbol_exact_order_rotation",
        expectation_summary=(
            "legacy trade_function exact-order settlement-runtime path: after the final BBB exit, proceeds should "
            "still remain in pending_proceeds across later ledger rows before the last settlement row reconverges."
        ),
    )


def _case_legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_settlement_lag_two_day_carry_divergence()
    return _clone_fixed_order_case_with_exact_order_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
        title="Legacy next-open trade-function exact-order settlement-lag two-day carry divergence",
        description=(
            "A real legacy trade_function path emits the policy-materialized exact single-symbol buy-then-sell order "
            "stream through quantity and order-sequence hints, so the adapter-generated runtime should still carry "
            "the sell proceeds across the two-day settlement window before later convergence instead of depending on "
            "the fixed-order bridge directly."
        ),
        portfolio_shape="single_symbol",
        expectation_summary=(
            "legacy trade_function exact-order single-symbol settlement-lag path: after policy materialization "
            "resolves the exact round-trip, the sell proceeds should still remain in `pending_proceeds` across the "
            "two carry rows before the later settlement row reconverges to cash."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence",
        title="Legacy next-open multi-symbol trade-function same-day proceeds pending-bucket-order divergence",
        description=(
            "Three-symbol rotation slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before the later CCC buy consumes stacked pending buckets in release-date "
            "order."
        ),
        expectation_summary=(
            "V2 should preserve pending-bucket release-date consumption order even when the same-day proceeds "
            "rotation is driven by a real legacy trade_function adapter path: the later CCC buy should consume the "
            "older bucket before the newer BBB exit bucket so settlement-day cash release timing stays visible "
            "before final convergence."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        title="Legacy next-open multi-symbol trade-function same-day proceeds partial-reuse settled-cash-precedence divergence",
        description=(
            "Three-symbol rotation slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before the later partial CCC buy consumes the settled-cash slice ahead of the "
            "newer pending proceeds."
        ),
        expectation_summary=(
            "V2 should preserve mixed-source settled-cash precedence even when the same-day proceeds partial-reuse "
            "rotation is driven by a real legacy trade_function adapter path: the later partial CCC buy should "
            "consume settled cash before leaving the newer pending proceeds so the downstream funding shape and "
            "settlement path stay visible before final convergence."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        title="Legacy next-open multi-symbol trade-function same-day proceeds partial-reuse settlement-mix divergence",
        description=(
            "Two-symbol rotation slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before partial reuse leaves an intermediate mixed row with both settled cash "
            "and pending proceeds."
        ),
        expectation_summary=(
            "V2 should preserve the intermediate mixed settlement row even when the partial-reuse same-day proceeds "
            "rotation is driven by a real legacy trade_function adapter path: the older leftover bucket should "
            "settle into cash while the newer BBB exit bucket remains pending until the final settlement date "
            "converges."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        title="Legacy next-open multi-symbol trade-function same-day proceeds partial-reuse mixed-source reentry divergence",
        description=(
            "Three-symbol rotation slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before the later CCC buy consumes both settled cash and pending proceeds from "
            "the earlier mixed settlement state."
        ),
        expectation_summary=(
            "V2 should preserve mixed-source reentry funding-path visibility even when the partial-reuse same-day "
            "proceeds rotation is driven by a real legacy trade_function adapter path: the later CCC buy should "
            "still expose settled cash, pending proceeds, and combined buying power before fully consuming the mixed "
            "source ahead of final convergence."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence",
        title="Legacy next-open multi-symbol trade-function same-day proceeds run-end carry divergence",
        description=(
            "Two-symbol rotation slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before the final BBB sell still leaves run-end proceeds in pending_proceeds."
        ),
        expectation_summary=(
            "V2 should preserve the same run-end cash split even when the same-day proceeds rotation is driven by a "
            "real legacy trade_function adapter path: the BBB entry should still consume carried proceeds, while the "
            "final BBB exit should finish with pending_proceeds at run end instead of settled cash."
        ),
    )


def _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence() -> ShadowCase:
    base_case = _case_legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence()
    return _clone_shadow_case_with_legacy_trade_function_input(
        base_case=base_case,
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence",
        title="Legacy next-open multi-symbol trade-function same-day proceeds settlement-lag-runtime divergence",
        description=(
            "Two-symbol rotation slice where raw shadow input no longer pre-writes direction rows; instead a real "
            "legacy trade_function emits per-symbol signal rows and omits stock_code so LegacySignalAdapter must "
            "inject fallback symbols before the final BBB sell leaves proceeds in pending_proceeds across later "
            "ledger rows until settlement converges."
        ),
        expectation_summary=(
            "V2 should preserve portfolio-level settlement-lag carry and later convergence even when the same-day "
            "proceeds rotation is driven by a real legacy trade_function adapter path: the BBB entry should still "
            "consume same-day proceeds, while the final BBB exit should keep proceeds in pending_proceeds across "
            "the carry window before the last settlement row reconverges."
        ),
    )


__all__ = [
    "_build_blank_legacy_trade_function_shadow_frame",
    "_build_fixed_order_legacy_trade_function_shadow_frame",
    "_build_legacy_trade_function_shadow_frame",
    "_build_policy_generated_exact_order_legacy_trade_function_shadow_frame",
    "_build_shadow_materialized_orders",
    "_case_legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence",
    "_case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence",
    "_case_legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence",
    "_case_legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence",
    "_case_legacy_next_open_trade_function_bid_ask_round_trip_divergence",
    "_case_legacy_next_open_trade_function_depth_vwap_hold_divergence",
    "_case_legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
    "_case_legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence",
    "_case_legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
    "_case_legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
    "_case_legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence",
    "_case_legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence",
    "_case_legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence",
    "_case_legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
    "_case_legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence",
    "_case_legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
    "_case_legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
    "_case_legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
    "_case_legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence",
    "_case_legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity",
    "_case_legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
    "_case_legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
    "_case_legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
    "_case_legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
    "_case_legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence",
    "_case_legacy_next_open_trade_function_fok_insufficient_depth_divergence",
    "_case_legacy_next_open_trade_function_hold_parity",
    "_case_legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence",
    "_case_legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence",
    "_case_legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
    "_case_legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
    "_case_legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
    "_case_legacy_next_open_trade_function_neutral_orderbook_round_trip_parity",
    "_case_legacy_next_open_trade_function_round_trip_parity",
    "_case_legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence",
    "_case_legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence",
    "_case_legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence",
    "_case_legacy_next_open_trade_function_volume_cap_hold_divergence",
    "_case_legacy_next_open_trade_function_zero_volume_hold_divergence",
    "_clone_fixed_order_case_with_exact_order_legacy_trade_function_input",
    "_clone_fixed_order_case_with_legacy_trade_function_input",
    "_clone_policy_generated_case_with_exact_order_legacy_trade_function_input",
    "_clone_shadow_case_with_legacy_trade_function_input",
    "_inject_order_hints_into_legacy_trade_function_frame",
    "_shadow_legacy_trade_function_from_hints",
]
