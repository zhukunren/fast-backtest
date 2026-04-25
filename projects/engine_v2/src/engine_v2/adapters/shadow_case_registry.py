"""Shadow case registry and case factories for Engine V2 shadow runs."""
from __future__ import annotations

from dataclasses import replace
from typing import Mapping, Sequence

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


def build_shadow_case_registry() -> dict[str, ShadowCase]:
    return {
        "legacy_next_open_ask_spread_cash_limit_hold_divergence": _case_legacy_next_open_ask_spread_cash_limit_hold_divergence(),
        "legacy_next_open_bid_ask_round_trip_divergence": _case_legacy_next_open_bid_ask_round_trip_divergence(),
        "legacy_next_open_gtc_cancel_acknowledged_parity": _case_legacy_next_open_gtc_cancel_acknowledged_parity(),
        "legacy_next_open_gtc_modify_in_place_parity": _case_legacy_next_open_gtc_modify_in_place_parity(),
        "legacy_next_open_gtc_modify_replace_cancel_same_day_parity": _case_legacy_next_open_gtc_modify_replace_cancel_same_day_parity(),
        "legacy_next_open_gtc_modify_then_replace_same_day_parity": _case_legacy_next_open_gtc_modify_then_replace_same_day_parity(),
        "legacy_next_open_gtc_multi_modify_then_cancel_parity": _case_legacy_next_open_gtc_multi_modify_then_cancel_parity(),
        "legacy_next_open_gtc_multi_replace_chain_parity": _case_legacy_next_open_gtc_multi_replace_chain_parity(),
        "legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity": _case_legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity": _case_legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity": _case_legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity": _case_legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity": _case_legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity": _case_legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity(),
        "legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity": _case_legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity(),
        "legacy_next_open_depth_vwap_hold_divergence": _case_legacy_next_open_depth_vwap_hold_divergence(),
        "legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity": _case_legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity(),
        "legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity": _case_legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity(),
        "legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity": _case_legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity(),
        "legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity": _case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity(),
        "legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity": _case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity(),
        "legacy_next_open_gtc_replace_modify_cancel_residual_parity": _case_legacy_next_open_gtc_replace_modify_cancel_residual_parity(),
        "legacy_next_open_gtc_replace_modify_residual_parity": _case_legacy_next_open_gtc_replace_modify_residual_parity(),
        "legacy_next_open_gtc_replace_priority_reset_parity": _case_legacy_next_open_gtc_replace_priority_reset_parity(),
        "legacy_next_open_gtc_replace_then_cancel_new_leaf_parity": _case_legacy_next_open_gtc_replace_then_cancel_new_leaf_parity(),
        "legacy_next_open_gtc_resting_priority_queue_parity": _case_legacy_next_open_gtc_resting_priority_queue_parity(),
        "legacy_next_open_gtc_stale_cancel_ignored_parity": _case_legacy_next_open_gtc_stale_cancel_ignored_parity(),
        "legacy_next_open_gtc_stale_competing_replace_ignored_parity": _case_legacy_next_open_gtc_stale_competing_replace_ignored_parity(),
        "legacy_next_open_gtc_stale_modify_ignored_parity": _case_legacy_next_open_gtc_stale_modify_ignored_parity(),
        "legacy_next_open_fok_insufficient_depth_divergence": _case_legacy_next_open_fok_insufficient_depth_divergence(),
        "legacy_next_open_hold": _case_legacy_next_open_hold(),
        "legacy_next_open_limit_gtc_later_bar_cross_divergence": _case_legacy_next_open_limit_gtc_later_bar_cross_divergence(),
        "legacy_next_open_limit_day_buy_not_marketable_divergence": _case_legacy_next_open_limit_day_buy_not_marketable_divergence(),
        "legacy_next_open_limit_day_sell_not_marketable_divergence": _case_legacy_next_open_limit_day_sell_not_marketable_divergence(),
        "legacy_next_open_limit_ioc_buy_not_marketable_divergence": _case_legacy_next_open_limit_ioc_buy_not_marketable_divergence(),
        "legacy_next_open_limit_ioc_sell_not_marketable_divergence": _case_legacy_next_open_limit_ioc_sell_not_marketable_divergence(),
        "legacy_next_open_multi_order_cash_chain_partial_fill_parity": _case_legacy_next_open_multi_order_cash_chain_partial_fill_parity(),
        "legacy_next_open_multi_order_same_day_funding_chain_divergence": _case_legacy_next_open_multi_order_same_day_funding_chain_divergence(),
        "legacy_next_open_shared_bar_liquidity_queue_parity": _case_legacy_next_open_shared_bar_liquidity_queue_parity(),
        "legacy_next_open_multi_symbol_rank_competition_round_trip_parity": _case_legacy_next_open_multi_symbol_rank_competition_round_trip_parity(),
        "legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence": _case_legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence(),
        "legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity": _case_legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity(),
        "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence": _case_legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence(),
        "legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence": _case_legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence(),
        "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence": _case_legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence(),
        "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence": _case_legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence(),
        "legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence": _case_legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence(),
        "legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence": _case_legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence(),
        "legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence": _case_legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence(),
        "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence": _case_legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence(),
        "legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence": _case_legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence(),
        "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity": _case_legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence(),
        "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence": _case_legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence(),
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence": _case_legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence(),
        "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence": _case_legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence(),
        "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence": _case_legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence(),
        "legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence": _case_legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence(),
        "legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity": _case_legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity(),
        "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence": _case_legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence(),
        "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity": _case_legacy_next_open_trade_function_exact_order_volume_cap_hold_parity(),
        "legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence": _case_legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity(),
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence": _case_legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence(),
        "legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence": _case_legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence(),
        "legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence": _case_legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence(),
        "legacy_next_open_trade_function_bid_ask_round_trip_divergence": _case_legacy_next_open_trade_function_bid_ask_round_trip_divergence(),
        "legacy_next_open_trade_function_depth_vwap_hold_divergence": _case_legacy_next_open_trade_function_depth_vwap_hold_divergence(),
        "legacy_next_open_trade_function_fok_insufficient_depth_divergence": _case_legacy_next_open_trade_function_fok_insufficient_depth_divergence(),
        "legacy_next_open_trade_function_hold_parity": _case_legacy_next_open_trade_function_hold_parity(),
        "legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence": _case_legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence(),
        "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence": _case_legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence(),
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity": _case_legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity(),
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence": _case_legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence(),
        "legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence": _case_legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence(),
        "legacy_next_open_trade_function_neutral_orderbook_round_trip_parity": _case_legacy_next_open_trade_function_neutral_orderbook_round_trip_parity(),
        "legacy_next_open_trade_function_round_trip_parity": _case_legacy_next_open_trade_function_round_trip_parity(),
        "legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence": _case_legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence(),
        "legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence": _case_legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence(),
        "legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence": _case_legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence(),
        "legacy_next_open_trade_function_volume_cap_hold_divergence": _case_legacy_next_open_trade_function_volume_cap_hold_divergence(),
        "legacy_next_open_trade_function_zero_volume_hold_divergence": _case_legacy_next_open_trade_function_zero_volume_hold_divergence(),
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence": _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence(),
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence": _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence(),
        "legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence": _case_legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence(),
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence": _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence(),
        "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity": _case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity(),
        "legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence": _case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence(),
        "legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence": _case_legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence(),
        "legacy_next_open_neutral_orderbook_round_trip_parity": _case_legacy_next_open_neutral_orderbook_round_trip_parity(),
        "legacy_next_open_pending_proceeds_carry_at_run_end_divergence": _case_legacy_next_open_pending_proceeds_carry_at_run_end_divergence(),
        "legacy_next_open_round_trip": _case_legacy_next_open_round_trip(),
        "legacy_next_open_settlement_lag_two_day_carry_divergence": _case_legacy_next_open_settlement_lag_two_day_carry_divergence(),
        "legacy_next_open_sell_position_limit_round_trip_parity": _case_legacy_next_open_sell_position_limit_round_trip_parity(),
        "legacy_next_open_sell_bid_depth_round_trip_divergence": _case_legacy_next_open_sell_bid_depth_round_trip_divergence(),
        "legacy_next_open_sell_volume_cap_round_trip_divergence": _case_legacy_next_open_sell_volume_cap_round_trip_divergence(),
        "legacy_next_open_sell_zero_volume_round_trip_divergence": _case_legacy_next_open_sell_zero_volume_round_trip_divergence(),
        "legacy_next_open_volume_cap_hold_divergence": _case_legacy_next_open_volume_cap_hold_divergence(),
        "legacy_next_open_zero_volume_hold_divergence": _case_legacy_next_open_zero_volume_hold_divergence(),
    }


def list_shadow_case_ids() -> tuple[str, ...]:
    return tuple(sorted(build_shadow_case_registry(), key=str.casefold))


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


def _case_legacy_next_open_shared_bar_liquidity_queue_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_shared_bar_liquidity_queue_parity",
        title="Legacy next-open shared bar liquidity queue parity",
        description=(
            "Two fixed buy orders compete for the same symbol's next-open bar liquidity. The first order should "
            "consume queue priority first, the second should partial-fill on the remaining bar pool, and the "
            "repo-local V1 fixed-order bridge should stay parity with V2."
        ),
        comparison_type="expected_parity",
        initial_capital=100.0,
        portfolio_shape="multi_order_shared_bar_liquidity_queue",
        trade_pattern="hold",
        orderbook_shape="open_only_volume_cap",
        max_volume_fraction=0.5,
        fixed_orders=(
            Order(
                order_id="shadow-queue-buy-a1",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=3.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_queue_buy_a1",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="shadow-queue-buy-a2",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=3.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_queue_buy_a2",
                metadata={"order_sequence": 2},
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
                "volume": [1_000.0, 10.0],
                "direction": ["", ""],
                "score": [0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_resting_priority_queue_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_resting_priority_queue_parity",
        title="Legacy next-open GTC resting-priority queue parity",
        description=(
            "An older pending GTC limit order rests through one failed next-open attempt, then competes with a "
            "later DAY market order on the same execution bar. The older resting order should consume shared "
            "liquidity first, and the later order should keep only the residual volume-cap partial fill."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_queue_priority",
        trade_pattern="gtc_resting_queue",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        max_volume_fraction=0.5,
        fixed_orders=(
            Order(
                order_id="buy-gtc-resting",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_resting_priority",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-day-new",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_later_day_order",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0, 10.0],
                "high": [10.0, 11.0, 10.0],
                "low": [10.0, 11.0, 10.0],
                "close": [10.0, 11.0, 10.0],
                "volume": [1_000.0, 1_000.0, 10.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_priority_reset_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_priority_reset_parity",
        title="Legacy next-open GTC replace-priority-reset parity",
        description=(
            "A replacement GTC leaf should lose the old queue age. When the symbol finally becomes executable on a "
            "shared-liquidity bar, the older resting demand should fill first, the replacement leaf should only take "
            "the residual size, and the terminal facts should preserve minimal order_replaced + gtc_expired parity."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_priority_reset",
        trade_pattern="gtc_replace_priority_reset",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        max_volume_fraction=0.5,
        fixed_orders=(
            Order(
                order_id="buy-gtc-resting-old",
                trade_date="2024-01-01",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                reason="shadow_gtc_resting_old",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-01",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_root",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_leaf",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0, 11.0, 10.0],
                "high": [10.0, 11.0, 11.0, 10.0],
                "low": [10.0, 11.0, 11.0, 10.0],
                "close": [10.0, 11.0, 11.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 12.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_cancel_acknowledged_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_cancel_acknowledged_parity",
        title="Legacy next-open GTC cancel-acknowledged parity",
        description=(
            "A pending GTC limit order is cancelled before it can execute. V1 and V2 should both emit the minimal "
            "cancel-acknowledged control event, reject the target order as cancelled, and keep equity unchanged."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_cancel_ack",
        trade_pattern="gtc_cancel_ack",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-cancelled",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_cancel_target",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="cancel-buy-gtc",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-cancelled",
                reason="shadow_gtc_cancel_request",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 11.0, 10.0],
                "high": [10.0, 11.0, 10.0],
                "low": [10.0, 11.0, 10.0],
                "close": [10.0, 11.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_modify_in_place_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_modify_in_place_parity",
        title="Legacy next-open GTC modify-in-place parity",
        description=(
            "A pending GTC limit order is modified in place before the next-open attempt. V1 and V2 should both "
            "emit the minimal modify-acknowledged control event, preserve the target order id, and keep the "
            "post-modify fill path on the same broker-fact trajectory."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_modify_ack",
        trade_pattern="gtc_modify_in_place",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-target",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_modify_target",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                modify_target_order_id="buy-gtc-target",
                reason="shadow_gtc_modify_request",
                metadata={"order_sequence": 2},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 5.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_modify_then_replace_same_day_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_modify_then_replace_same_day_parity",
        title="Legacy next-open GTC modify-then-replace-same-day parity",
        description=(
            "A pending GTC order is modified and then replaced later on the same trade date after that day's "
            "attempt. V1 and V2 should preserve the same modify-then-replace event order, terminal facts, and "
            "final replacement-leaf fill path."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_modify_replace_crossover",
        trade_pattern="gtc_modify_then_replace_same_day",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_modify_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.25,
                modify_target_order_id="buy-gtc-root",
                reason="shadow_gtc_modify_before_replace",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-replacement",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_after_modify",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.2, 10.4],
                "high": [10.0, 10.6, 10.2, 10.4],
                "low": [10.0, 10.6, 10.2, 10.4],
                "close": [10.0, 10.6, 10.2, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_modify_replace_cancel_same_day_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
        title="Legacy next-open GTC modify-replace-cancel-same-day parity",
        description=(
            "A pending GTC order is modified, then replaced, then the new leaf is cancelled later on the same trade "
            "date after that day's attempt. V1 and V2 should preserve the same mixed control-event order and keep "
            "the cancel target on the active replacement leaf."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_modify_replace_cancel_same_day",
        trade_pattern="gtc_modify_replace_cancel_same_day",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_modify_replace_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.25,
                modify_target_order_id="buy-gtc-root",
                reason="shadow_gtc_modify_before_replace_cancel",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-replacement",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_before_cancel",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-replacement",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-replacement",
                reason="shadow_gtc_cancel_new_leaf_after_replace",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.2, 10.4],
                "high": [10.0, 10.6, 10.2, 10.4],
                "low": [10.0, 10.6, 10.2, 10.4],
                "close": [10.0, 10.6, 10.2, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_multi_modify_then_cancel_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_multi_modify_then_cancel_parity",
        title="Legacy next-open GTC multi-modify-then-cancel parity",
        description=(
            "A pending GTC order receives two same-lineage modify revisions across later dates, then a later "
            "same-day cancel after that day's attempt. V1 and V2 should keep the same multi-step fill/event/"
            "rejection trajectory."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_multi_modify_cancel",
        trade_pattern="gtc_multi_modify_then_cancel",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-target",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=12.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_multi_modify_target",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="modify-buy-gtc-1",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=11.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                modify_target_order_id="buy-gtc-target",
                reason="shadow_gtc_multi_modify_1",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-2",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.3,
                modify_target_order_id="buy-gtc-target",
                reason="shadow_gtc_multi_modify_2",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc",
                trade_date="2024-01-05",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-target",
                reason="shadow_gtc_multi_modify_cancel",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.15, 10.25, 10.4],
                "high": [10.0, 10.0, 10.15, 10.25, 10.4],
                "low": [10.0, 10.0, 10.15, 10.25, 10.4],
                "close": [10.0, 10.0, 10.15, 10.25, 10.4],
                "volume": [1_000.0, 4.0, 3.0, 1.0, 10.0],
                "direction": ["", "", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_multi_replace_chain_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_multi_replace_chain_parity",
        title="Legacy next-open GTC multi-replace-chain parity",
        description=(
            "A pending GTC order is replaced across two later dates. V1 and V2 should keep the same lineage-root, "
            "emit two replace acknowledgements, and only allow the final active leaf to fill."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_multi_replace_chain",
        trade_pattern="gtc_multi_replace_chain",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=12.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_multi_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-mid",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_multi_replace_mid",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.3,
                replace_target_order_id="buy-gtc-mid",
                reason="shadow_gtc_multi_replace_leaf",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.4, 10.35, 10.25],
                "high": [10.0, 10.4, 10.35, 10.25],
                "low": [10.0, 10.4, 10.35, 10.25],
                "close": [10.0, 10.4, 10.35, 10.25],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
        title="Legacy next-open GTC replace-cancel-then-stale-root-rejected parity",
        description=(
            "After a replacement leaf is cancelled, a later control request that still targets the old root should "
            "no longer be treated as stale-ignore. V1 and V2 should both reject it as an inactive control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_stale_root_rejected",
        trade_pattern="gtc_replace_cancel_stale_root_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_leaf_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-stale-root-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_stale_root_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity",
        title="Legacy next-open GTC replace-cancel-then-incompatible-stale-root-replace-rejected parity",
        description=(
            "After a replacement leaf is cancelled, a later replace request that still targets the old root but "
            "uses an incompatible side should reject as an incompatible control target instead of collapsing into "
            "an inactive-target rejection."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected",
        trade_pattern="gtc_replace_cancel_incompatible_stale_root_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_terminal_precedence_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_terminal_precedence_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_terminal_precedence_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-stale-root-wrong-side-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.4,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_terminal_precedence_incompatible_replace",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
        title="Legacy next-open GTC replace-cancel-then-stale-root-replace-rejected parity",
        description=(
            "After a replacement leaf is cancelled, a later replace request that still targets the old root "
            "should be rejected as an inactive control target instead of being treated like a stale-lineage ignore."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_stale_root_replace_rejected",
        trade_pattern="gtc_replace_cancel_stale_root_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_replace_leaf_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-stale-root-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.4,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_stale_root_replace_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a same-day order that "
            "has not been introduced yet should reject as a future control target instead of collapsing into an "
            "inactive-target rejection."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_future_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-future-resting-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-future",
                reason="shadow_gtc_future_target_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a same-day order "
            "that has not been introduced yet should reject as a future control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_target_replace_rejected",
        trade_pattern="gtc_post_cancel_future_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_target_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_target_replace_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-future-resting-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=5.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                replace_target_order_id="buy-gtc-future",
                reason="shadow_gtc_future_target_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_replace_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a same-day order "
            "that has not been introduced yet should reject as a future control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_target_modify_rejected",
        trade_pattern="gtc_post_cancel_future_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_target_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_target_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-future-resting-order",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=5.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                modify_target_order_id="buy-gtc-future",
                reason="shadow_gtc_future_target_modify_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_target_modify_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-missing-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a target order id "
            "that does not exist should reject as a missing control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_missing_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_missing_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_missing_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_missing_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_missing_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-missing-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="missing-gtc-target",
                reason="shadow_gtc_missing_target_cancel_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-missing-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a target order id "
            "that does not exist should reject as a missing control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_missing_target_replace_rejected",
        trade_pattern="gtc_post_cancel_missing_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_missing_target_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_missing_target_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_missing_target_replace_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-missing-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="missing-gtc-target",
                reason="shadow_gtc_missing_target_replace_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-missing-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a target order id "
            "that does not exist should reject as a missing control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_missing_target_modify_rejected",
        trade_pattern="gtc_post_cancel_missing_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_missing_target_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_missing_target_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_missing_target_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-missing-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="missing-gtc-target",
                reason="shadow_gtc_missing_target_modify_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-unsupported-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at an existing order "
            "which does not support pending GTC control should reject as an unsupported control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_unsupported_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_unsupported_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_unsupported_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_unsupported_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="buy-day-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_unsupported_target_day_order",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="cancel-unsupported-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-day-unsupported-target",
                reason="shadow_gtc_unsupported_target_cancel_request",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-unsupported-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at an existing order "
            "which does not support pending GTC control should reject as an unsupported control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_unsupported_target_modify_rejected",
        trade_pattern="gtc_post_cancel_unsupported_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_unsupported_target_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_unsupported_target_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_unsupported_target_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="buy-day-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_unsupported_target_modify_day_order",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="modify-unsupported-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=6.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                modify_target_order_id="buy-day-unsupported-target",
                reason="shadow_gtc_unsupported_target_modify_request",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-unsupported-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at an existing order "
            "which does not support pending GTC control should reject as an unsupported control target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_unsupported_target_replace_rejected",
        trade_pattern="gtc_post_cancel_unsupported_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_unsupported_target_replace_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_unsupported_target_replace_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_unsupported_target_replace_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="buy-day-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_unsupported_target_replace_day_order",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="replace-unsupported-target-after-terminal",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=6.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.1,
                replace_target_order_id="buy-day-unsupported-target",
                reason="shadow_gtc_unsupported_target_replace_request",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0],
                "high": [10.0, 10.6, 10.0],
                "low": [10.0, 10.6, 10.0],
                "close": [10.0, 10.6, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a future order "
            "which also does not support pending GTC control should still reject as an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-future-unsupported-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-day-future-unsupported-target",
                reason="shadow_gtc_future_unsupported_target_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_target_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-incompatible-target-cancel-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later cancel request that points at a future order "
            "which is both unsupported for pending GTC control and side-incompatible should still reject as "
            "an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_incompatible_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_leaf_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-future-unsupported-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-day-future-unsupported-incompatible-target",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_incompatible_cancel_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-incompatible-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a future order "
            "which is both unsupported for pending GTC control and side-incompatible should still reject as "
            "an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_incompatible_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_incompatible_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_incompatible_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-future-unsupported-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=6.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                modify_target_order_id="buy-day-future-unsupported-incompatible-target",
                reason="shadow_gtc_future_unsupported_incompatible_modify_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_incompatible_modify_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-unsupported-incompatible-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a future order "
            "which is both unsupported for pending GTC control and side-incompatible should still reject as "
            "an unsupported target."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected",
        trade_pattern="gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_unsupported_incompatible_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_unsupported_incompatible_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_unsupported_incompatible_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-future-unsupported-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                replace_target_order_id="buy-day-future-unsupported-incompatible-target",
                reason="shadow_gtc_future_unsupported_incompatible_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-day-future-unsupported-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_gtc_future_unsupported_incompatible_day_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-incompatible-target-replace-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later replace request that points at a future pending "
            "GTC order with the wrong side should still reject as a future target instead of an incompatible one."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected",
        trade_pattern="gtc_post_cancel_future_incompatible_target_replace_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_target_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_incompatible_target_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_incompatible_target_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="replace-future-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                replace_target_order_id="buy-gtc-future-incompatible-target",
                reason="shadow_gtc_future_incompatible_target_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_target_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity",
        title="Legacy next-open GTC post-cancel-future-incompatible-target-modify-rejected parity",
        description=(
            "After a replacement lineage is cancelled, a later modify request that points at a future pending "
            "GTC order with the wrong side should still reject as a future target instead of an incompatible one."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected",
        trade_pattern="gtc_post_cancel_future_incompatible_target_modify_rejected",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_future_incompatible_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_future_incompatible_modify_cancel_leaf",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="modify-future-incompatible-target",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=9.8,
                modify_target_order_id="buy-gtc-future-incompatible-target",
                reason="shadow_gtc_future_incompatible_modify_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="buy-gtc-future-incompatible-target",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=4.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_future_incompatible_modify_future_order",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.0, 10.0],
                "high": [10.0, 10.6, 10.0, 10.0],
                "low": [10.0, 10.6, 10.0, 10.0],
                "close": [10.0, 10.6, 10.0, 10.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_residual_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_residual_parity",
        title="Legacy next-open GTC replace-modify-residual parity",
        description=(
            "A replacement leaf is modified after earlier lineage fills already happened. V1 and V2 should keep "
            "the same replace-then-modify event path and continue later fills from lineage-total residual instead "
            "of reopening the leaf at its full modified quantity."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_residual",
        trade_pattern="gtc_replace_modify_residual",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_modify_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-06"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.6, 10.0],
                "high": [10.0, 10.0, 10.0, 10.6, 10.0],
                "low": [10.0, 10.0, 10.0, 10.6, 10.0],
                "close": [10.0, 10.0, 10.0, 10.6, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity",
        title="Legacy next-open GTC replace-modify-cancel-then-inactive-leaf-rejected parity",
        description=(
            "After a replacement leaf is modified and then cancelled, a later control request that still targets "
            "that cancelled leaf should be rejected as an inactive control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected",
        trade_pattern="gtc_replace_modify_cancel_inactive_leaf_rejected",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_modify_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="modify-cancelled-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_inactive_modify",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity",
        title="Legacy next-open GTC replace-modify-cancel-then-inactive-leaf-replace-rejected parity",
        description=(
            "After a replacement leaf is modified and then cancelled, a later replace request that still targets "
            "that cancelled leaf should be rejected as an inactive control target in both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected",
        trade_pattern="gtc_replace_modify_cancel_inactive_leaf_replace_rejected",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_post_cancel_replace_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_post_cancel_replace_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_replace_modify_request",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_replace_request",
                metadata={"order_sequence": 4},
            ),
            Order(
                order_id="replace-cancelled-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_post_cancel_inactive_replace",
                metadata={"order_sequence": 5},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_modify_cancel_residual_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_modify_cancel_residual_parity",
        title="Legacy next-open GTC replace-modify-cancel-residual parity",
        description=(
            "A replacement leaf is modified after earlier lineage fills, then cancelled later on the same trade "
            "date after that day's attempt. V1 and V2 should keep the same replace-then-modify-then-cancel path "
            "and preserve lineage-total residual facts at the cancel terminal branch."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_modify_cancel_residual",
        trade_pattern="gtc_replace_modify_cancel_residual",
        orderbook_shape="open_only_volume_cap",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_modify_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_modify_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                modify_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_modify_before_cancel",
                metadata={"order_sequence": 3},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_modify_cancel_request",
                metadata={"order_sequence": 4},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 10.0, 10.0],
                "high": [10.0, 10.0, 10.0, 10.0],
                "low": [10.0, 10.0, 10.0, 10.0],
                "close": [10.0, 10.0, 10.0, 10.0],
                "volume": [1_000.0, 3.0, 2.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_replace_then_cancel_new_leaf_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_replace_then_cancel_new_leaf_parity",
        title="Legacy next-open GTC replace-then-cancel-new-leaf parity",
        description=(
            "A same-day replacement should activate a new pending leaf immediately, and a later same-day cancel "
            "should target that new leaf instead of the old root. V1 and V2 should keep the same lineage/runtime "
            "facts."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_replace_cancel_leaf",
        trade_pattern="gtc_replace_then_cancel_new_leaf",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_replace_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_replace_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-leaf",
                reason="shadow_gtc_replace_cancel_leaf_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.4],
                "high": [10.0, 10.6, 10.4],
                "low": [10.0, 10.6, 10.4],
                "close": [10.0, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_stale_cancel_ignored_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_stale_cancel_ignored_parity",
        title="Legacy next-open GTC stale-cancel-ignored parity",
        description=(
            "A cancel request that still targets a replaced ancestor should be ignored, not acknowledged. The "
            "active replacement leaf should remain pending and fill later with the same minimal lineage facts in "
            "both V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_stale_cancel_ignore",
        trade_pattern="gtc_stale_cancel_ignored",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_stale_cancel_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_cancel_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="cancel-stale-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=0.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                cancel_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_cancel_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.6, 10.4],
                "high": [10.0, 10.6, 10.6, 10.4],
                "low": [10.0, 10.6, 10.6, 10.4],
                "close": [10.0, 10.6, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_stale_competing_replace_ignored_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_stale_competing_replace_ignored_parity",
        title="Legacy next-open GTC stale-competing-replace-ignored parity",
        description=(
            "When one replacement request already claimed the active leaf, a later same-target competing replace "
            "request should be ignored rather than becoming executable. V1 shadow and V2 should keep the same "
            "single-leaf runtime path."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_stale_competing_replace",
        trade_pattern="gtc_stale_competing_replace_ignored",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_stale_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-mid",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.3,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_mid",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="buy-gtc-stale-competitor",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=8.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.4,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_competitor",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.35, 10.25],
                "high": [10.0, 10.6, 10.35, 10.25],
                "low": [10.0, 10.6, 10.35, 10.25],
                "close": [10.0, 10.6, 10.35, 10.25],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_gtc_stale_modify_ignored_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_gtc_stale_modify_ignored_parity",
        title="Legacy next-open GTC stale-modify-ignored parity",
        description=(
            "A modify request that still targets a replaced ancestor should be ignored rather than acknowledged. "
            "The active replacement leaf should keep its quantity and limit-price, then fill later on the same "
            "minimal lineage facts in V1 shadow and V2."
        ),
        comparison_type="expected_parity",
        initial_capital=200.0,
        portfolio_shape="single_symbol_gtc_stale_modify_ignore",
        trade_pattern="gtc_stale_modify_ignored",
        orderbook_shape="open_only",
        cash_shape="full_fill",
        fixed_orders=(
            Order(
                order_id="buy-gtc-root",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.0,
                reason="shadow_gtc_stale_modify_root",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="buy-gtc-leaf",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=9.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.5,
                replace_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_modify_leaf",
                metadata={"order_sequence": 2},
            ),
            Order(
                order_id="modify-stale-root",
                trade_date="2024-01-04",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=7.0,
                order_type=OrderType.LIMIT,
                tif=TimeInForce.GTC,
                limit_price=10.2,
                modify_target_order_id="buy-gtc-root",
                reason="shadow_gtc_stale_modify_request",
                metadata={"order_sequence": 3},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.6, 10.6, 10.4],
                "high": [10.0, 10.6, 10.6, 10.4],
                "low": [10.0, 10.6, 10.6, 10.4],
                "close": [10.0, 10.6, 10.6, 10.4],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0],
            }
        ),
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


def _case_legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
        title="Legacy next-open multi-symbol same-day proceeds parity",
        description=(
            "Two-symbol rotation slice where V2 should sell symbol A and fund a same-execution-date buy in symbol B "
            "from pending proceeds while staying parity with the repo-local V1 broker bridge."
        ),
        comparison_type="expected_parity",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="round_trip",
        cash_shape="same_day_proceeds_reuse",
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                ],
                "open": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "high": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "low": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "close": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "sell", "", "", "", "buy", "sell", ""],
                "score": [10.0, 10.0, 0.0, 0.0, 0.0, 9.0, 9.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence() -> ShadowCase:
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
                    "direction": signal_map.get((symbol, trade_date), ""),
                    "score": score_map.get((symbol, trade_date), 0.0),
                }
            )
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence",
        title="Legacy next-open multi-symbol top_n same-day funding-chain divergence",
        description=(
            "Four-symbol signal-driven top_n=2 slice where real TopNEqualWeightPortfolioPolicy sizing should "
            "generate two later same-day buys, and the second DDD buy must inherit the mutated funding state left "
            "by the earlier CCC buy instead of replaying from a re-aggregated cash view."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=2,
        portfolio_shape="multi_symbol_topn_same_day_funding_chain",
        trade_pattern="topn_same_day_multi_order_funding_chain",
        cash_shape="topn_same_day_multi_order_funding_chain",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="topn_same_day_multi_order_funding_chain",
            summary=(
                "V2 should preserve same-day funding-chain continuity on the real top_n-generated order path: "
                "after the earlier CCC buy consumes the settled-cash slice and part of the pending bucket, the "
                "later DDD buy on the same execution date should inherit only the residual pending state before "
                "the final settlement rows converge again."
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


def _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        title="Legacy next-open multi-symbol same-day proceeds partial-reuse mixed-source reentry divergence",
        description=(
            "Three-symbol rotation slice where V2 should first form a partial-reuse settlement mix, then later fund "
            "a CCC entry from both settled cash and pending proceeds before the final CCC exit settles and "
            "converges again."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="same_day_proceeds_partial_reuse_mixed_source_reentry",
        cash_shape="same_day_proceeds_partial_reuse_mixed_source_reentry",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="same_day_proceeds_partial_reuse_mixed_source_reentry",
            summary=(
                "V2 should first leave a partial-reuse pending bucket, then later fund the CCC buy from a mixed "
                "source of settled cash plus remaining pending proceeds before the final CCC sell settles and "
                "converges again."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=100.0,
                    explanation="BBB entry should leave 100.0 of the AAA proceeds pending after partial reuse.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="BBB exit should build a combined pending bucket of 1090.0 before later settlement release.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="By the CCC entry, the older leftover bucket should have settled into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.available_cash_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="The CCC entry should expose only the settled 100.0 as available cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=990.0,
                    explanation="The newer BBB exit bucket should still be pending before the CCC entry executes.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="Buying power should combine settled cash and pending proceeds for the CCC entry.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_after",
                    comparison="equals",
                    expected=0.0,
                    explanation="The CCC entry should fully consume the settled-cash component of the mixed funding source.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=0.0,
                    explanation="The CCC entry should also fully consume the pending-proceeds component of the mixed funding source.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final CCC exit should rebuild pending proceeds before the last settlement convergence.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].cash",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final settlement row should converge the CCC exit proceeds back into settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final settlement row.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                ],
                "open": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                ],
                "high": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                ],
                "low": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                ],
                "close": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                    109.0,
                ],
                "volume": [1_000.0] * 24,
                "direction": [
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                ],
                "score": [
                    10.0,
                    10.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    9.0,
                    9.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    8.0,
                    8.0,
                    0.0,
                    0.0,
                    0.0,
                ],
            }
        ),
    )




def _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        title="Legacy next-open multi-symbol same-day proceeds partial-reuse settled-cash precedence divergence",
        description=(
            "Three-symbol rotation slice where V2 should first form a mixed settled-cash plus pending-proceeds funding "
            "source, then only partially consume it on the later CCC entry while spending settled cash before leaving "
            "the remaining pending proceeds to settle later."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="same_day_proceeds_partial_reuse_settled_cash_precedence",
        cash_shape="same_day_proceeds_partial_reuse_settled_cash_precedence",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="same_day_proceeds_partial_reuse_settled_cash_precedence",
            summary=(
                "V2 should partially reuse same-day proceeds until a later CCC buy sees both settled cash and pending "
                "proceeds, then consume the settled-cash slice first so the remaining pending proceeds and later "
                "settlement path stay visible before final convergence."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=100.0,
                    explanation="BBB entry should leave 100.0 of the AAA proceeds pending after partial reuse.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="BBB exit should rebuild a mixed funding source with 100.0 older proceeds plus 990.0 newer pending proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="Before the CCC entry, the older leftover bucket should already have settled into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.available_cash_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="The CCC entry should expose only the settled 100.0 as available cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=990.0,
                    explanation="The newer BBB exit proceeds should still be pending before the CCC entry executes.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="Buying power should combine the settled 100.0 with the pending 990.0 before the CCC entry.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_after",
                    comparison="equals",
                    expected=0.0,
                    explanation="The partial CCC entry should consume the settled-cash slice first.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=490.0,
                    explanation="After the partial CCC entry, only 490.0 of the newer pending proceeds should remain.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="The CCC entry day should end with no settled cash left after the settled-cash slice is consumed first.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=490.0,
                    explanation="The remaining buying power should stay in pending proceeds after the partial CCC entry.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].available_cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="No available cash should remain on the CCC entry row once the settled slice is consumed.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].buying_power",
                    comparison="equals",
                    expected=490.0,
                    explanation="Buying power should now equal only the remaining pending proceeds after the partial CCC entry.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.settled_cash_before",
                    comparison="equals",
                    expected=490.0,
                    explanation="By the CCC exit, the leftover pending bucket should have settled into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=0.0,
                    explanation="Before the CCC exit, no older pending bucket should still be outstanding.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=600.0,
                    explanation="The CCC exit should create a fresh 600.0 pending bucket after the settled-cash precedence has played out.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].cash",
                    comparison="equals",
                    expected=490.0,
                    explanation="On the CCC exit day, the previously pending 490.0 should already be settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].pending_proceeds",
                    comparison="equals",
                    expected=600.0,
                    explanation="The fresh CCC sell proceeds should become the only pending bucket on the exit day.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].cash",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final settlement row should converge all CCC proceeds back into settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final settlement row.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                ],
                "open": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                ],
                "high": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                ],
                "low": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                ],
                "close": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                    600.0,
                ],
                "volume": [1_000.0] * 24,
                "direction": [
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                ],
                "score": [
                    10.0,
                    10.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    9.0,
                    9.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    8.0,
                    8.0,
                    0.0,
                    0.0,
                    0.0,
                ],
            }
        ),
    )





def _case_legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
        title="Legacy next-open multi-symbol same-day proceeds pending-bucket order divergence",
        description=(
            "Three-symbol rotation slice where V2 should partially reuse AAA proceeds for BBB, stack the older AAA "
            "leftover with the newer BBB proceeds, then partially fund a CCC entry from those pending buckets in "
            "release-date order so the earlier settlement day still shows no cash release before the later CCC exit "
            "converges again."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="same_day_proceeds_pending_bucket_order",
        cash_shape="same_day_proceeds_pending_bucket_order",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="same_day_proceeds_pending_bucket_order",
            summary=(
                "V2 should partially reuse the AAA proceeds for BBB, then consume the stacked pending buckets in "
                "release-date order during the later CCC entry so the older bucket no longer settles into cash on the "
                "earlier settlement day."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="BBB buy should still see the full AAA proceeds as pending before partial reuse.",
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
                    explanation="BBB exit should start with the leftover AAA bucket still pending.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="BBB exit should stack 990.0 of new proceeds on top of the older 100.0 bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.settled_cash_before",
                    comparison="equals",
                    expected=0.0,
                    explanation="Before the CCC entry, none of the stacked pending buckets should have settled yet.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="CCC buy should see the combined pending buckets before partial consumption.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="Buying power should equal the combined stacked pending buckets before the CCC entry.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[4].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=90.0,
                    explanation="CCC buy should leave only the newer 90.0 bucket pending after consuming the older bucket first.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="On the CCC entry day, all remaining buying power should still stay pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].pending_proceeds",
                    comparison="equals",
                    expected=90.0,
                    explanation="The CCC entry day should carry only the newer 90.0 bucket forward.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="The older settlement day should no longer release cash after that bucket is fully consumed.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=90.0,
                    explanation="Only the newer bucket should remain pending on the earlier settlement date.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.settled_cash_before",
                    comparison="equals",
                    expected=90.0,
                    explanation="By the CCC exit, only the later bucket should have settled into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=0.0,
                    explanation="Before the CCC exit, no older pending bucket should still remain outstanding.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[5].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="The CCC exit should create a fresh pending bucket after the earlier bucket-order divergence has converged.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].cash",
                    comparison="equals",
                    expected=90.0,
                    explanation="The CCC exit day should start from the later-settling 90.0 cash release.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].pending_proceeds",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="After the CCC exit, the fresh sell proceeds should become the only pending bucket.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].cash",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final settlement row should converge both the later bucket release and the CCC exit proceeds into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[7].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final convergence row.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-10",
                        "2024-01-11",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                    "CCC.SZ",
                ],
                "open": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                ],
                "high": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                ],
                "low": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                ],
                "close": [
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    300.0,
                    300.0,
                    300.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    330.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                    100.0,
                ],
                "volume": [1_000.0] * 24,
                "direction": [
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "buy",
                    "sell",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                    "buy",
                    "",
                    "sell",
                    "",
                    "",
                    "",
                ],
                "score": [
                    10.0,
                    10.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    9.0,
                    9.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    8.0,
                    8.0,
                    8.0,
                    0.0,
                    0.0,
                    0.0,
                ],
            }
        ),
    )

def _case_legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        title="Legacy next-open multi-symbol same-day proceeds partial-reuse settlement-mix divergence",
        description=(
            "Two-symbol rotation slice where V2 should still fund the same-execution-date BBB entry from pending "
            "proceeds, but only partially reuse the AAA sell proceeds so later settlement produces an intermediate "
            "ledger row with both settled cash and a remaining pending_proceeds bucket before final convergence."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="same_day_proceeds_partial_reuse_settlement_mix",
        cash_shape="same_day_proceeds_partial_reuse_settlement_mix",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="same_day_proceeds_partial_reuse_settlement_mix",
            summary=(
                "V2 should reuse same-day proceeds during the AAA -> BBB rotation, leave a 100.0 pending bucket "
                "after the partial BBB entry, then show an intermediate mixed row with settled cash plus remaining "
                "pending_proceeds before the final settlement date converges."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="BBB buy should still see the full AAA sell proceeds as pending before partial reuse.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="Buying power should expose the full same-day proceeds before the BBB entry executes.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=100.0,
                    explanation="Partial reuse should leave 100.0 of the AAA proceeds pending after the BBB buy.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=100.0,
                    explanation="The BBB exit should start with the leftover 100.0 pending bucket still carried forward.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The BBB exit should add 990.0 of new proceeds on top of the 100.0 still pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="On the BBB exit day, both proceeds buckets should still be fully pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].pending_proceeds",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The BBB exit day should carry the combined 1090.0 in pending proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].cash",
                    comparison="equals",
                    expected=100.0,
                    explanation="The older leftover bucket should settle first and reappear as cash on the mixed row.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=990.0,
                    explanation="The newer BBB exit bucket should still remain pending on the mixed row.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].available_cash",
                    comparison="equals",
                    expected=100.0,
                    explanation="Available cash should expose only the settled 100.0 while the rest is still pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].buying_power",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="Buying power should still see both the settled cash and the still-pending proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].cash",
                    comparison="equals",
                    expected=1_090.0,
                    explanation="The final settlement day should converge the remaining BBB proceeds into cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final settlement row.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                ],
                "open": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 300.0, 300.0, 300.0, 330.0, 330.0, 330.0],
                "high": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 300.0, 300.0, 300.0, 330.0, 330.0, 330.0],
                "low": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 300.0, 300.0, 300.0, 330.0, 330.0, 330.0],
                "close": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 300.0, 300.0, 300.0, 330.0, 330.0, 330.0],
                "volume": [1_000.0] * 12,
                "direction": ["buy", "sell", "", "", "", "", "", "buy", "sell", "", "", ""],
                "score": [10.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 9.0, 9.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence",
        title="Legacy next-open multi-symbol same-day proceeds run-end carry divergence",
        description=(
            "Two-symbol rotation slice where V2 should still reuse pending proceeds to fund the same-execution-date "
            "BBB entry, but finish with the terminal BBB exit carried as pending_proceeds at run end while the "
            "repo-local V1 broker bridge still reports settled cash."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="same_day_proceeds_run_end_carry",
        cash_shape="same_day_proceeds_run_end_carry",
        expectation=ShadowExpectation(
            reason_code="same_day_proceeds_run_end_carry",
            summary=(
                "V2 should keep same-day proceeds reusable via buying_power during the rotation, then carry the "
                "final BBB sell proceeds as pending_proceeds at run end while V1 still reports settled cash."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="BBB buy should consume same-day proceeds that remain visible as pending_proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="Buying power should expose the carried same-day proceeds before the BBB entry executes.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="The final BBB exit should leave its proceeds in pending_proceeds instead of settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="Run-end pending proceeds should keep V2 cash at zero on the final ledger row.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].pending_proceeds",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="The final ledger row should carry the BBB exit proceeds in pending_proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].available_cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="Run-end pending proceeds should not leak into available_cash before settlement.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].buying_power",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="Buying power should still recognize the carried pending proceeds at run end.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                ],
                "open": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "high": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "low": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "close": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["buy", "sell", "", "", "", "buy", "sell", ""],
                "score": [10.0, 10.0, 0.0, 0.0, 0.0, 9.0, 9.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence",
        title="Legacy next-open multi-symbol same-day proceeds settlement-lag runtime divergence",
        description=(
            "Two-symbol rotation slice where V2 should still reuse pending proceeds to fund the same-execution-date "
            "BBB entry, then carry the terminal BBB exit proceeds across later ledger rows before settlement "
            "converges on the final date while the repo-local V1 broker bridge reports immediate settled cash "
            "throughout the carry window."
        ),
        comparison_type="intentional_divergence",
        initial_capital=1_000.0,
        top_n=1,
        portfolio_shape="multi_symbol_topn_rotation",
        trade_pattern="same_day_proceeds_settlement_lag_runtime",
        cash_shape="same_day_proceeds_settlement_lag_runtime",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="same_day_proceeds_settlement_lag_runtime",
            summary=(
                "V2 should reuse same-day proceeds during the AAA -> BBB rotation, then carry the final BBB sell "
                "proceeds across intermediate ledger rows before settlement converges on the final date while V1 "
                "still reports immediate settled cash during the carry window."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.pending_proceeds_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="BBB buy should still consume same-day proceeds that remain visible as pending_proceeds.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[2].metadata.buying_power_before",
                    comparison="equals",
                    expected=1_000.0,
                    explanation="Buying power should expose the carried same-day proceeds before the BBB entry executes.",
                ),
                ShadowEvidenceExpectation(
                    path="fills[3].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="The BBB exit should first leave its proceeds in pending_proceeds instead of settling immediately.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="On the BBB exit day, settlement lag should keep V2 cash at zero.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].pending_proceeds",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="The BBB exit day should carry the proceeds in pending_proceeds instead of settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="The proceeds should still be pending on the next ledger row before settlement releases them.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].available_cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="Available cash should stay zero while the BBB exit proceeds are still pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].buying_power",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="Buying power should continue to recognize the carried proceeds during the lag window.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].cash",
                    comparison="equals",
                    expected=1_200.0,
                    explanation="The final settlement day should converge the carried BBB proceeds back into settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[5].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the final settlement row.",
                ),
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    [
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                        "2024-01-02",
                        "2024-01-03",
                        "2024-01-04",
                        "2024-01-05",
                        "2024-01-08",
                        "2024-01-09",
                    ]
                ),
                "stock_code": [
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "AAA.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                    "BBB.SZ",
                ],
                "open": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0, 120.0, 120.0],
                "high": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0, 120.0, 120.0],
                "low": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0, 120.0, 120.0],
                "close": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 120.0, 120.0, 120.0],
                "volume": [1_000.0] * 12,
                "direction": ["buy", "sell", "", "", "", "", "", "buy", "sell", "", "", ""],
                "score": [10.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 9.0, 9.0, 0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_pending_proceeds_carry_at_run_end_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
        title="Legacy next-open pending proceeds carry at run end divergence",
        description=(
            "Single-symbol fixed-order round-trip where V2 should carry the terminal sell proceeds as pending_proceeds "
            "at run end, while the repo-local V1 fixed bridge still reports the same amount as settled cash."
        ),
        comparison_type="intentional_divergence",
        initial_capital=100.0,
        portfolio_shape="single_symbol_pending_proceeds_run_end",
        trade_pattern="run_end_pending_proceeds_carry",
        cash_shape="run_end_pending_proceeds_carry",
        expectation=ShadowExpectation(
            reason_code="run_end_pending_proceeds_carry",
            summary=(
                "V2 should keep the final sell proceeds in pending_proceeds at run end while V1 still reports "
                "settled cash, even though both sides finish with the same equity."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="ledger[2].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="Run-end pending proceeds should leave V2 cash at zero instead of immediately settling it.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].pending_proceeds",
                    comparison="equals",
                    expected=120.0,
                    explanation="The final sell proceeds should remain visible as pending_proceeds on the last ledger row.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].available_cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="Run-end pending proceeds should not leak into available_cash before settlement.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].buying_power",
                    comparison="equals",
                    expected=120.0,
                    explanation="Buying power should still recognize the carried pending proceeds even while cash stays zero.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="carry-buy-a",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_pending_proceeds_buy",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="carry-sell-a",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_pending_proceeds_sell",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 12.0],
                "high": [10.0, 10.0, 12.0],
                "low": [10.0, 10.0, 12.0],
                "close": [10.0, 10.0, 12.0],
                "volume": [1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", ""],
                "score": [0.0, 0.0, 0.0],
            }
        ),
    )


def _case_legacy_next_open_settlement_lag_two_day_carry_divergence() -> ShadowCase:
    return ShadowCase(
        case_id="legacy_next_open_settlement_lag_two_day_carry_divergence",
        title="Legacy next-open settlement lag two-day carry divergence",
        description=(
            "Single-symbol fixed-order round-trip where V2 should carry the sell proceeds across two later ledger rows "
            "before settling them back into cash, while the repo-local V1 fixed bridge still reports immediate settled cash."
        ),
        comparison_type="intentional_divergence",
        initial_capital=100.0,
        portfolio_shape="single_symbol_settlement_lag_runtime",
        trade_pattern="settlement_lag_two_day_carry",
        cash_shape="settlement_lag_two_day_carry",
        sell_cash_settlement_lag=2,
        expectation=ShadowExpectation(
            reason_code="settlement_lag_two_day_carry",
            summary=(
                "V2 should carry sell proceeds in pending_proceeds across two later ledger rows before settlement, "
                "while V1 still reports the same amount as settled cash immediately."
            ),
            evidence_checks=(
                ShadowEvidenceExpectation(
                    path="fills[1].metadata.pending_proceeds_after",
                    comparison="equals",
                    expected=120.0,
                    explanation="The sell fill should leave its proceeds in pending_proceeds right after execution.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="On the sell execution day, settlement lag should keep cash at zero.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].pending_proceeds",
                    comparison="equals",
                    expected=120.0,
                    explanation="On the sell execution day, the proceeds should remain pending instead of settling immediately.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].available_cash",
                    comparison="equals",
                    expected=0.0,
                    explanation="Available cash should stay zero while the proceeds are still pending.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[2].buying_power",
                    comparison="equals",
                    expected=120.0,
                    explanation="Buying power should still recognize the pending proceeds on the sell execution day.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[3].pending_proceeds",
                    comparison="equals",
                    expected=120.0,
                    explanation="The proceeds should still be pending on the next ledger row before settlement is released.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].cash",
                    comparison="equals",
                    expected=120.0,
                    explanation="The settlement day should bring the pending proceeds back into settled cash.",
                ),
                ShadowEvidenceExpectation(
                    path="ledger[4].pending_proceeds",
                    comparison="equals",
                    expected=0.0,
                    explanation="Pending proceeds should fully clear on the settlement day.",
                ),
            ),
        ),
        fixed_orders=(
            Order(
                order_id="settlement-lag-buy-a",
                trade_date="2024-01-02",
                symbol="AAA.SZ",
                side=ExecutionSide.BUY,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_settlement_lag_buy",
                metadata={"order_sequence": 1},
            ),
            Order(
                order_id="settlement-lag-sell-a",
                trade_date="2024-01-03",
                symbol="AAA.SZ",
                side=ExecutionSide.SELL,
                quantity=10.0,
                order_type=OrderType.MARKET,
                tif=TimeInForce.DAY,
                reason="shadow_settlement_lag_sell",
                metadata={"order_sequence": 1},
            ),
        ),
        frame=pd.DataFrame(
            {
                "trade_date": pd.to_datetime(
                    ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]
                ),
                "stock_code": ["AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ", "AAA.SZ"],
                "open": [10.0, 10.0, 12.0, 12.0, 12.0],
                "high": [10.0, 10.0, 12.0, 12.0, 12.0],
                "low": [10.0, 10.0, 12.0, 12.0, 12.0],
                "close": [10.0, 10.0, 12.0, 12.0, 12.0],
                "volume": [1_000.0, 1_000.0, 1_000.0, 1_000.0, 1_000.0],
                "direction": ["", "", "", "", ""],
                "score": [0.0, 0.0, 0.0, 0.0, 0.0],
            }
        ),
    )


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


def _build_shadow_price_frames(case: ShadowCase) -> dict[str, pd.DataFrame]:
    normalized = _normalize_shadow_frame(case.frame)
    frames: dict[str, pd.DataFrame] = {}
    for symbol, group in normalized.groupby("stock_code", sort=False):
        frames[str(symbol)] = group.reset_index(drop=True)
    return {
        symbol: frames[symbol]
        for symbol in sorted(frames, key=str.casefold)
    }


def _build_shadow_calendar_dates(case: ShadowCase) -> tuple[str, ...]:
    normalized = _normalize_shadow_frame(case.frame)
    return tuple(normalized["trade_date"].dt.strftime("%Y-%m-%d").drop_duplicates().tolist())


def _resolve_shadow_signal_input_mode(case: ShadowCase) -> str:
    if case.uses_fixed_orders:
        return "fixed_orders"
    if case.uses_legacy_trade_function:
        return "legacy_trade_function"
    return "annotated_frame"


def _identity_legacy_trade_function(frame: pd.DataFrame) -> pd.DataFrame:
    return frame


def _build_shadow_run_spec(case: ShadowCase) -> RunSpec:
    calendar_dates = _build_shadow_calendar_dates(case)
    start_date = case.run_spec_start_date or calendar_dates[0]
    end_date = case.run_spec_end_date or calendar_dates[-1]
    return RunSpec(
        start_date=start_date,
        end_date=end_date,
        universe=case.symbols,
        benchmark=None,
        frequency=Frequency.DAILY,
        execution_timing=ExecutionTiming.NEXT_OPEN,
        initial_cash=case.initial_capital,
        sell_cash_settlement_lag=int(case.sell_cash_settlement_lag),
    )


def _build_shadow_market_data(case: ShadowCase) -> MarketDataBundle:
    return MarketDataBundle(
        prices=PricePanel(frames=_build_shadow_price_frames(case)),
        calendar=TradingCalendar(_build_shadow_calendar_dates(case)),
    )


def _build_shadow_signal_adapter(case: ShadowCase) -> LegacySignalAdapter:
    return LegacySignalAdapter(
        legacy_strategy=(
            case.legacy_trade_function
            if case.uses_legacy_trade_function
            else _identity_legacy_trade_function
        )
    )


def _build_shadow_intents(case: ShadowCase) -> tuple[Any, ...]:
    if case.uses_fixed_orders:
        return ()
    adapter = _build_shadow_signal_adapter(case)
    return adapter.generate_intents(
        run_spec=_build_shadow_run_spec(case),
        market_data=_build_shadow_market_data(case),
    )


def _resolve_shadow_signal_direction(intent: Any) -> str:
    metadata = getattr(intent, "metadata", {})
    if isinstance(metadata, Mapping):
        legacy_direction = str(metadata.get("legacy_direction") or "").strip().lower()
        if legacy_direction in {"buy", "sell"}:
            return legacy_direction

    side = getattr(intent, "side", None)
    side_value = getattr(side, "value", side)
    normalized_side = str(side_value or "").strip().lower()
    if normalized_side == "long":
        return "buy"
    if normalized_side == "exit_long":
        return "sell"
    if normalized_side in {"buy", "sell"}:
        return normalized_side
    raise ValueError(f"Unsupported shadow signal intent side={side!r}.")


def _build_shadow_signal_df(case: ShadowCase) -> pd.DataFrame:
    if case.uses_fixed_orders:
        return pd.DataFrame(columns=["trade_date", "stock_code", "direction", "score"])

    intents = _build_shadow_intents(case)
    signal_rows = [
        {
            "trade_date": pd.Timestamp(intent.trade_date),
            "stock_code": str(intent.symbol),
            "direction": _resolve_shadow_signal_direction(intent),
            "score": float(intent.score),
        }
        for intent in intents
    ]
    if not signal_rows:
        return pd.DataFrame(columns=["trade_date", "stock_code", "direction", "score"])
    return pd.DataFrame(signal_rows).sort_values(
        ["trade_date", "stock_code"],
        kind="mergesort",
    ).reset_index(drop=True)


def _build_shadow_broker_price_frames(
    case: ShadowCase,
    *,
    signal_df: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    normalized = _normalize_shadow_frame(case.frame)
    if case.uses_fixed_orders:
        return _build_shadow_price_frames(case)

    effective_signal_df = signal_df if signal_df is not None else _build_shadow_signal_df(case)
    direction_map: dict[tuple[pd.Timestamp, str], str] = {}
    score_map: dict[tuple[pd.Timestamp, str], float] = {}
    for row in effective_signal_df.to_dict(orient="records"):
        key = (
            pd.Timestamp(row["trade_date"]).normalize(),
            str(row["stock_code"]).strip(),
        )
        direction_map[key] = str(row["direction"]).strip().lower()
        score_map[key] = float(row["score"])

    broker_frame = normalized.copy()
    direction_values: list[str] = []
    score_values: list[float] = []
    for row in broker_frame.to_dict(orient="records"):
        key = (
            pd.Timestamp(row["trade_date"]).normalize(),
            str(row["stock_code"]).strip(),
        )
        direction_values.append(direction_map.get(key, ""))
        score_values.append(score_map.get(key, 0.0))
    broker_frame["direction"] = direction_values
    broker_frame["score"] = score_values

    frames: dict[str, pd.DataFrame] = {}
    for symbol, group in broker_frame.groupby("stock_code", sort=False):
        frames[str(symbol)] = group.reset_index(drop=True)
    return {
        symbol: frames[symbol]
        for symbol in sorted(frames, key=str.casefold)
    }


def _build_shadow_bar_lookup(case: ShadowCase) -> dict[tuple[str, str], dict[str, Any]]:
    normalized = _normalize_shadow_frame(case.frame)
    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for row in normalized.to_dict(orient="records"):
        symbol = str(row["stock_code"]).strip()
        trade_date = _coerce_trade_date(row.get("trade_date"))
        if trade_date is None:
            continue
        lookup[(symbol, trade_date)] = row
    return lookup


def _fixed_order_sort_key(order: Order) -> tuple[pd.Timestamp, int, str]:
    order_sequence = _coerce_int(order.metadata.get("order_sequence")) or 0
    return (
        pd.Timestamp(order.trade_date),
        int(order_sequence),
        str(order.order_id),
    )


def _sorted_fixed_orders(case: ShadowCase) -> tuple[Order, ...]:
    return tuple(sorted(case.fixed_orders, key=_fixed_order_sort_key))


__all__ = [
    "_build_shadow_bar_lookup",
    "_build_shadow_broker_price_frames",
    "_build_shadow_calendar_dates",
    "_build_shadow_intents",
    "_build_shadow_materialized_orders",
    "_build_shadow_market_data",
    "_build_shadow_price_frames",
    "_build_shadow_run_spec",
    "_build_shadow_signal_adapter",
    "_build_shadow_signal_df",
    "_resolve_shadow_signal_input_mode",
    "_sorted_fixed_orders",
    "build_shadow_case_registry",
    "list_shadow_case_ids",
]
