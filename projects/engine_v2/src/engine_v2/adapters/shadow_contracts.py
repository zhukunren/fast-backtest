"""Shadow case data contracts and selector helpers for Engine V2."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2.domain import Order


DIFF_CATEGORIES = (
    "expected_parity",
    "intentional_divergence",
    "bug",
    "not_yet_supported",
)
COVERAGE_AXES = (
    "legacy_surface",
    "portfolio_shape",
    "trade_pattern",
    "orderbook_shape",
    "cash_shape",
)
SHADOW_CASE_SELECTORS = (
    "all",
    "cash_runtime_contract",
    "portfolio_runtime_contract",
    "ledger_runtime_contract",
    "execution_runtime_contract",
    "control_runtime_contract",
    "runtime_contract",
    "replace_gate_contract",
    "exact_order_cash_runtime_contract",
    "exact_order_portfolio_runtime_contract",
    "exact_order_execution_runtime_contract",
    "exact_order_bridge_contract",
    "exact_order_multi_order_contract",
)
BASELINE_PARITY_FLOOR_CASE_IDS = frozenset(
    {
        "legacy_next_open_hold",
        "legacy_next_open_neutral_orderbook_round_trip_parity",
        "legacy_next_open_round_trip",
        "legacy_next_open_trade_function_hold_parity",
        "legacy_next_open_trade_function_neutral_orderbook_round_trip_parity",
        "legacy_next_open_trade_function_round_trip_parity",
    }
)
BASELINE_PARITY_FLOOR_SUMMARY = (
    "These six hold/round-trip baseline slices are the fixed shadow sanity floor and remain part of the "
    "top-level replace-gate contract, even though they are intentionally kept outside the narrower runtime "
    "blind-spot family."
)
CASH_RUNTIME_CONTRACT_BY_SHAPE: dict[str, dict[str, str]] = {
    "run_end_pending_proceeds_carry": {
        "kind": "divergence_only",
        "summary": (
            "Single-symbol run-end cash split should stay frozen as intentional divergence, without requiring "
            "a later in-suite convergence row."
        ),
    },
    "same_day_proceeds_reuse": {
        "kind": "benign_parity",
        "summary": (
            "Same-day proceeds rotation is the benign parity neighbor of the cash-runtime family and should not "
            "be promoted into a false cash bug."
        ),
    },
    "same_day_proceeds_run_end_carry": {
        "kind": "divergence_only",
        "summary": (
            "Portfolio same-day proceeds rotation should still end with pending_proceeds carry at run end, and "
            "that terminal split should stay frozen as intentional divergence."
        ),
    },
    "settlement_lag_two_day_carry": {
        "kind": "divergence_then_convergence",
        "summary": (
            "Single-symbol settlement-lag carry should intentionally diverge on intermediate ledger rows before "
            "the later settlement row converges again."
        ),
    },
    "same_day_proceeds_settlement_lag_runtime": {
        "kind": "divergence_then_convergence",
        "summary": (
            "Portfolio same-day proceeds rotation should intentionally diverge across the carry window before the "
            "later settlement row converges again."
        ),
    },
    "same_day_proceeds_partial_reuse_settlement_mix": {
        "kind": "divergence_then_convergence",
        "summary": (
            "Partial-reuse settlement mix should intentionally expose mixed cash plus pending-proceeds rows before "
            "later settlement convergence."
        ),
    },
    "same_day_proceeds_partial_reuse_mixed_source_reentry": {
        "kind": "divergence_then_convergence",
        "summary": (
            "Later mixed-source reentry should intentionally expose joint settled-cash plus pending-proceeds "
            "consumption before the downstream settlement path converges."
        ),
    },
    "same_day_proceeds_partial_reuse_settled_cash_precedence": {
        "kind": "divergence_then_convergence",
        "summary": (
            "Partial mixed-source reuse should intentionally preserve settled-cash precedence before the remaining "
            "pending proceeds settle and converge."
        ),
    },
    "same_day_proceeds_pending_bucket_order": {
        "kind": "divergence_then_convergence",
        "summary": (
            "Stacked pending buckets should intentionally preserve release-order consumption before later "
            "settlement convergence closes the path."
        ),
    },
}
PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID: dict[str, dict[str, str]] = {
    "legacy_next_open_multi_order_cash_chain_partial_fill_parity": {
        "kind": "benign_parity",
        "focus": "same_day_cash_chain_partial_fill",
        "summary": (
            "A fixed-order same-day cash chain should remain benign parity, proving later buy orders consume the "
            "residual buying power without creating a false portfolio-runtime diff."
        ),
    },
    "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity": {
        "kind": "benign_parity",
        "focus": "same_day_cash_chain_partial_fill",
        "summary": (
            "A legacy adapter-generated same-day cash chain should remain benign parity, proving exact-quantity "
            "signal passthrough does not damage the minimal portfolio cash-chain surface."
        ),
    },
    "legacy_next_open_multi_symbol_rank_competition_round_trip_parity": {
        "kind": "benign_parity",
        "focus": "rank_competition_candidate_filter",
        "summary": (
            "Policy-level rank competition should remain benign parity, so loser candidates stay filtered out "
            "without creating a spurious portfolio-runtime diff."
        ),
    },
    "legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity": {
        "kind": "benign_parity",
        "focus": "rank_competition_candidate_filter",
        "summary": (
            "Legacy adapter-generated rank competition should remain benign parity, so rebuilt effective signals "
            "do not leak loser candidates back into the runtime stream."
        ),
    },
    "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity": {
        "kind": "benign_parity",
        "focus": "rank_competition_candidate_filter",
        "summary": (
            "Exact-order rank competition should remain benign parity, so policy-resolved winner streams survive "
            "the hint bridge without reintroducing loser candidates."
        ),
    },
    "legacy_next_open_multi_order_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_multi_order_funding_chain",
        "summary": (
            "Fixed-order same-day funding chains should intentionally diverge on intermediate funding paths when "
            "later orders inherit prior cash-state mutations, before the final end-state converges."
        ),
    },
    "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_multi_order_funding_chain",
        "summary": (
            "Legacy adapter-generated same-day funding chains should intentionally diverge on intermediate funding "
            "paths before the final end-state converges."
        ),
    },
    "legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "topn_same_day_multi_order_funding_chain",
        "summary": (
            "Policy-generated top-n same-day funding chains should intentionally diverge on intermediate funding "
            "paths when later buys inherit earlier mutations, before the final end-state converges."
        ),
    },
    "legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "topn_same_day_multi_order_funding_chain",
        "summary": (
            "Legacy adapter-generated top-n same-day funding chains should intentionally diverge on intermediate "
            "funding paths before the final end-state converges."
        ),
    },
    "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "topn_same_day_multi_order_funding_chain",
        "summary": (
            "Legacy trade-function exact-order top-n same-day funding chains should intentionally diverge on "
            "intermediate funding paths, proving the hint bridge preserves the real policy-generated later-buy "
            "funding continuity before the final end-state converges."
        ),
    },
}
LEDGER_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS: dict[str, str] = {
    "run_end_pending_proceeds_carry": (
        "This case belongs to the broader ledger-runtime terminal-carry family, so it contributes to whether "
        "single-symbol run-end pending-proceeds carry already has minimal closure."
    ),
    "same_day_proceeds_reuse": (
        "This case belongs to the broader ledger-runtime same-day proceeds reuse family, so it contributes to "
        "whether the benign parity neighbor of the funding-runtime surface already has minimal closure."
    ),
    "same_day_proceeds_run_end_carry": (
        "This case belongs to the broader ledger-runtime portfolio run-end carry family, so it contributes to "
        "whether same-day proceeds rotations preserve their terminal pending-proceeds split as intentional "
        "divergence."
    ),
    "settlement_lag_two_day_carry": (
        "This case belongs to the broader ledger-runtime settlement-lag carry family, so it contributes to "
        "whether intermediate carry rows still converge on the later settlement date."
    ),
    "same_day_proceeds_settlement_lag_runtime": (
        "This case belongs to the broader ledger-runtime portfolio settlement-lag family, so it contributes to "
        "whether same-day proceeds rotations preserve intermediate carry rows before later convergence."
    ),
    "same_day_proceeds_partial_reuse_settlement_mix": (
        "This case belongs to the broader ledger-runtime mixed settlement family, so it contributes to whether "
        "intermediate cash-plus-pending-proceeds rows already have minimal closure."
    ),
    "same_day_proceeds_partial_reuse_mixed_source_reentry": (
        "This case belongs to the broader ledger-runtime mixed-source reentry family, so it contributes to whether "
        "later buys consume settled cash plus pending proceeds through the intended funding path."
    ),
    "same_day_proceeds_partial_reuse_settled_cash_precedence": (
        "This case belongs to the broader ledger-runtime settled-cash precedence family, so it contributes to "
        "whether partial mixed-source reuse still preserves settled-cash-first consumption."
    ),
    "same_day_proceeds_pending_bucket_order": (
        "This case belongs to the broader ledger-runtime pending-bucket release-order family, so it contributes to "
        "whether stacked pending buckets preserve release-date consumption order."
    ),
    "same_day_cash_chain_partial_fill": (
        "This case belongs to the broader ledger-runtime same-day cash-chain family, so it contributes to whether "
        "later buy orders inherit the correct residual buying power without a false funding diff."
    ),
    "rank_competition_candidate_filter": (
        "This case belongs to the broader ledger-runtime rank-competition family, so it contributes to whether "
        "policy-level candidate filtering preserves the intended funded winner stream."
    ),
    "same_day_multi_order_funding_chain": (
        "This case belongs to the broader ledger-runtime same-day multi-order funding family, so it contributes to "
        "whether later orders inherit earlier same-day funding-state mutations before final convergence."
    ),
    "topn_same_day_multi_order_funding_chain": (
        "This case belongs to the broader ledger-runtime top-n funding-chain family, so it contributes to whether "
        "policy-generated later buys inherit earlier funding-state mutations before final convergence."
    ),
}
EXECUTION_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID: dict[str, str] = {
    "legacy_next_open_shared_bar_liquidity_queue_parity": "shared_bar_liquidity_queue",
    "legacy_next_open_sell_position_limit_round_trip_parity": "sell_side_position_limit_guardrail",
    "legacy_next_open_fok_insufficient_depth_divergence": "minimum_order_intent_runtime",
    "legacy_next_open_limit_gtc_later_bar_cross_divergence": "minimum_order_intent_runtime",
    "legacy_next_open_trade_function_fok_insufficient_depth_divergence": "minimum_order_intent_runtime",
    "legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence": "minimum_order_intent_runtime",
    "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence": "minimum_order_intent_runtime",
    "legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence": "minimum_order_intent_runtime",
    "legacy_next_open_limit_ioc_buy_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_limit_day_buy_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_limit_day_sell_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_limit_ioc_sell_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence": "side_specific_limit_marketability",
    "legacy_next_open_ask_spread_cash_limit_hold_divergence": "pure_orderbook_price_path",
    "legacy_next_open_sell_bid_depth_round_trip_divergence": "pure_orderbook_price_path",
    "legacy_next_open_depth_vwap_hold_divergence": "pure_orderbook_price_path",
    "legacy_next_open_bid_ask_round_trip_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_depth_vwap_hold_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_bid_ask_round_trip_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence": "pure_orderbook_price_path",
    "legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence": "pure_orderbook_price_path",
    "legacy_next_open_volume_cap_hold_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_zero_volume_hold_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_sell_volume_cap_round_trip_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_sell_zero_volume_round_trip_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_volume_cap_hold_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_zero_volume_hold_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity": "open_only_liquidity_guardrail",
    "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence": "open_only_liquidity_guardrail",
}
EXECUTION_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS: dict[str, str] = {
    "shared_bar_liquidity_queue": (
        "This case belongs to the broader execution-runtime shared-bar liquidity queue family, so it contributes "
        "to whether queue-ordered shared liquidity consumption already has minimal closure."
    ),
    "sell_side_position_limit_guardrail": (
        "This case belongs to the broader execution-runtime sell-side position-limit guardrail family, so it "
        "contributes to whether exit-side position-cap behavior already has minimal closure."
    ),
    "minimum_order_intent_runtime": (
        "This case belongs to the broader execution-runtime order-intent family, so it contributes to whether "
        "order-type and time-in-force semantics already have minimal closure."
    ),
    "side_specific_limit_marketability": (
        "This case belongs to the broader execution-runtime limit-marketability family, so it contributes to "
        "whether ask-side and bid-side non-marketable branches already have minimal closure."
    ),
    "pure_orderbook_price_path": (
        "This case belongs to the broader execution-runtime pure orderbook price-path family, so it contributes "
        "to whether spread and depth-walking execution paths already have minimal closure."
    ),
    "open_only_liquidity_guardrail": (
        "This case belongs to the broader execution-runtime open-only liquidity guardrail family, so it contributes "
        "to whether volume-cap and no-volume guardrails already have minimal closure."
    ),
}
CONTROL_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID: dict[str, str] = {
    "legacy_next_open_gtc_resting_priority_queue_parity": "queue_priority_lineage_semantics",
    "legacy_next_open_gtc_replace_priority_reset_parity": "queue_priority_lineage_semantics",
    "legacy_next_open_gtc_cancel_acknowledged_parity": "control_event_acknowledgement",
    "legacy_next_open_gtc_modify_in_place_parity": "control_event_acknowledgement",
    "legacy_next_open_gtc_modify_then_replace_same_day_parity": "mixed_lineage_runtime",
    "legacy_next_open_gtc_multi_replace_chain_parity": "mixed_lineage_runtime",
    "legacy_next_open_gtc_replace_modify_residual_parity": "mixed_lineage_runtime",
    "legacy_next_open_gtc_replace_then_cancel_new_leaf_parity": "mixed_lineage_runtime",
    "legacy_next_open_gtc_modify_replace_cancel_same_day_parity": "mixed_cancel_terminal_branch",
    "legacy_next_open_gtc_multi_modify_then_cancel_parity": "mixed_cancel_terminal_branch",
    "legacy_next_open_gtc_replace_modify_cancel_residual_parity": "mixed_cancel_terminal_branch",
    "legacy_next_open_gtc_stale_cancel_ignored_parity": "stale_lineage_ignore",
    "legacy_next_open_gtc_stale_competing_replace_ignored_parity": "stale_lineage_ignore",
    "legacy_next_open_gtc_stale_modify_ignored_parity": "stale_lineage_ignore",
    "legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity": "post_cancel_target_resolution",
    "legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity": "post_cancel_target_resolution",
    "legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity": "terminal_target_boundary",
    "legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity": "terminal_target_boundary",
    "legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity": "terminal_target_precedence",
    "legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity": "terminal_target_precedence",
    "legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity": "terminal_target_precedence",
    "legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity": "terminal_target_precedence",
    "legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity": "terminal_target_kind_action_matrix",
    "legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity": "terminal_target_kind_action_matrix",
    "legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity": "terminal_target_kind_action_matrix",
    "legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity": "terminal_target_kind_action_matrix",
    "legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity": "terminal_target_kind_action_matrix",
    "legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity": "terminal_target_kind_action_matrix",
    "legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity": "terminal_higher_order_multibranch",
    "legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity": "terminal_higher_order_multibranch",
    "legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity": "terminal_higher_order_multibranch",
    "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity": "terminal_higher_order_multibranch",
    "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity": "terminal_higher_order_multibranch",
    "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity": "terminal_higher_order_multibranch",
}
CONTROL_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS: dict[str, str] = {
    "queue_priority_lineage_semantics": (
        "This case belongs to the broader control-runtime queue-priority family, so it contributes to whether "
        "resting queue age continuity and replacement-leaf priority reset already have minimal closure."
    ),
    "control_event_acknowledgement": (
        "This case belongs to the broader control-runtime acknowledgement family, so it contributes to whether "
        "minimal cancel and modify control events already have stable closure."
    ),
    "mixed_lineage_runtime": (
        "This case belongs to the broader control-runtime mixed-lineage family, so it contributes to whether "
        "active-leaf continuation across replace and modify branches already has minimal closure."
    ),
    "mixed_cancel_terminal_branch": (
        "This case belongs to the broader control-runtime mixed-cancel terminal family, so it contributes to "
        "whether multi-step lineage revisions preserve the correct terminal cancel branch."
    ),
    "stale_lineage_ignore": (
        "This case belongs to the broader control-runtime stale-lineage family, so it contributes to whether "
        "ancestor-targeted control requests still preserve intentional ignore semantics."
    ),
    "post_cancel_target_resolution": (
        "This case belongs to the broader control-runtime post-cancel target-resolution family, so it contributes "
        "to whether later control requests correctly switch from stale-ignore to inactive-target rejection."
    ),
    "terminal_target_boundary": (
        "This case belongs to the broader control-runtime terminal-boundary family, so it contributes to whether "
        "post-cancel replace requests preserve the inactive-target boundary across stale roots and inactive leaves."
    ),
    "terminal_target_precedence": (
        "This case belongs to the broader control-runtime terminal-precedence family, so it contributes to whether "
        "future and incompatible target classifications keep the intended rejection ordering."
    ),
    "terminal_target_kind_action_matrix": (
        "This case belongs to the broader control-runtime target-kind action-matrix family, so it contributes to "
        "whether missing and unsupported target kinds stay stable across cancel, modify, and replace actions."
    ),
    "terminal_higher_order_multibranch": (
        "This case belongs to the broader control-runtime higher-order multi-branch family, so it contributes to "
        "whether future, unsupported, and incompatible target combinations preserve their intended action invariance."
    ),
}
EXACT_ORDER_MULTI_ORDER_CONTRACT_BY_CASE_ID: dict[str, dict[str, str]] = {
    "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity": {
        "kind": "benign_parity",
        "focus": "same_day_cash_chain_partial_fill",
        "summary": (
            "Legacy trade-function exact-order generic multi-order cash-chain partial-fill should remain benign "
            "parity, proving the exact-order bridge does not introduce a false diff on this minimal cash/runtime "
            "surface."
        ),
    },
    "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_multi_order_funding_chain",
        "summary": (
            "Legacy trade-function exact-order generic multi-order same-day funding chains should intentionally "
            "diverge on intermediate funding paths before the final end-state converges again."
        ),
    },
}
EXACT_ORDER_CASH_RUNTIME_CONTRACT_BY_CASE_ID: dict[str, dict[str, str]] = {
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity": {
        "kind": "benign_parity",
        "focus": "same_day_proceeds_reuse",
        "summary": (
            "Exact-order same-day proceeds reuse should remain benign parity, proving the hint bridge does not "
            "promote the neighboring cash-runtime surface into a false diff."
        ),
    },
    "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence": {
        "kind": "divergence_only",
        "focus": "run_end_pending_proceeds_carry",
        "summary": (
            "Exact-order single-symbol run-end carry should stay frozen as intentional divergence, proving the hint "
            "bridge preserves terminal pending-proceeds carry without requiring an in-suite convergence row."
        ),
    },
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence": {
        "kind": "divergence_only",
        "focus": "same_day_proceeds_run_end_carry",
        "summary": (
            "Exact-order same-day proceeds rotation should still end with pending-proceeds carry at run end, "
            "proving the hint bridge preserves the terminal cash split as intentional divergence."
        ),
    },
    "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "settlement_lag_two_day_carry",
        "summary": (
            "Exact-order single-symbol settlement-lag carry should intentionally diverge across intermediate ledger "
            "rows before the later settlement row converges again."
        ),
    },
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_proceeds_settlement_lag_runtime",
        "summary": (
            "Exact-order same-day proceeds rotation should intentionally diverge across the carry window before the "
            "later settlement row converges again."
        ),
    },
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_proceeds_partial_reuse_settlement_mix",
        "summary": (
            "Exact-order partial-reuse settlement mix should intentionally expose mixed cash plus pending-proceeds "
            "rows before later settlement convergence."
        ),
    },
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_proceeds_partial_reuse_mixed_source_reentry",
        "summary": (
            "Exact-order mixed-source reentry should intentionally expose joint settled-cash plus pending-proceeds "
            "consumption before the downstream settlement path converges."
        ),
    },
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_proceeds_partial_reuse_settled_cash_precedence",
        "summary": (
            "Exact-order partial mixed-source reuse should intentionally preserve settled-cash precedence before the "
            "remaining pending proceeds settle and converge."
        ),
    },
    "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_proceeds_pending_bucket_order",
        "summary": (
            "Exact-order stacked pending buckets should intentionally preserve release-order consumption before "
            "later settlement convergence closes the path."
        ),
    },
}
EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID: dict[str, dict[str, str]] = {
    "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity": {
        "kind": "benign_parity",
        "focus": "same_day_cash_chain_partial_fill",
        "summary": (
            "Exact-order generic multi-order cash chains should remain benign parity, proving the hint bridge "
            "preserves the minimal same-day portfolio cash-chain surface without creating a false runtime diff."
        ),
    },
    "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity": {
        "kind": "benign_parity",
        "focus": "rank_competition_candidate_filter",
        "summary": (
            "Exact-order rank competition should remain benign parity, proving policy-resolved winner streams stay "
            "filtered without reintroducing loser candidates into the portfolio runtime."
        ),
    },
    "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "same_day_multi_order_funding_chain",
        "summary": (
            "Exact-order generic multi-order funding chains should intentionally diverge on intermediate funding "
            "paths before the final end-state converges again."
        ),
    },
    "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence": {
        "kind": "divergence_then_convergence",
        "focus": "topn_same_day_multi_order_funding_chain",
        "summary": (
            "Exact-order top-n same-day funding chains should intentionally diverge on intermediate funding paths, "
            "proving the hint bridge preserves the real policy-generated later-buy continuity before the final "
            "end-state converges."
        ),
    },
}
EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_BY_CASE_ID: dict[str, dict[str, str]] = {
    "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence": {
        "kind": "divergence_only",
        "focus": "minimum_order_intent_runtime",
        "summary": (
            "Exact-order FOK insufficient-depth behavior should stay frozen as intentional divergence, proving the "
            "hint bridge preserves minimum non-immediate order-intent runtime instead of degrading back to a "
            "default fill path."
        ),
    },
    "legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence": {
        "kind": "divergence_only",
        "focus": "minimum_order_intent_runtime",
        "summary": (
            "Exact-order resting GTC later-bar crosses should stay frozen as intentional divergence, proving the "
            "hint bridge preserves deferred crossing semantics instead of collapsing to same-bar execution."
        ),
    },
    "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence": {
        "kind": "divergence_only",
        "focus": "side_specific_limit_marketability",
        "summary": (
            "Exact-order buy-side IOC limit orders should still expire against ask-side marketability checks, "
            "proving the hint bridge preserves buy-side immediate-expiry branches."
        ),
    },
    "legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence": {
        "kind": "divergence_only",
        "focus": "side_specific_limit_marketability",
        "summary": (
            "Exact-order buy-side DAY limit orders should still keep single-bar ask-side expiry semantics, "
            "proving the hint bridge preserves non-marketable DAY behavior on the buy side."
        ),
    },
    "legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence": {
        "kind": "divergence_only",
        "focus": "side_specific_limit_marketability",
        "summary": (
            "Exact-order sell-side DAY limit orders should still keep single-bar bid-side expiry semantics, "
            "proving the hint bridge preserves non-marketable DAY behavior on the sell side."
        ),
    },
    "legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence": {
        "kind": "divergence_only",
        "focus": "side_specific_limit_marketability",
        "summary": (
            "Exact-order sell-side IOC limit orders should still expire against bid-side marketability checks, "
            "proving the hint bridge preserves sell-side immediate-expiry branches."
        ),
    },
    "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence": {
        "kind": "divergence_only",
        "focus": "pure_orderbook_price_path",
        "summary": (
            "Exact-order ask-spread cash-limited holds should stay frozen as intentional divergence, proving the "
            "hint bridge preserves ask-side price walking and cash-limited partial-fill behavior."
        ),
    },
    "legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence": {
        "kind": "divergence_only",
        "focus": "pure_orderbook_price_path",
        "summary": (
            "Exact-order sell-side bid-depth VWAP paths should stay frozen as intentional divergence, proving the "
            "hint bridge preserves sell-side depth-aware execution rather than regressing to shallow fills."
        ),
    },
    "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence": {
        "kind": "divergence_only",
        "focus": "pure_orderbook_price_path",
        "summary": (
            "Exact-order multi-level ask-depth VWAP holds should stay frozen as intentional divergence, proving "
            "the hint bridge preserves pure depth-walking price-path behavior."
        ),
    },
    "legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence": {
        "kind": "divergence_only",
        "focus": "pure_orderbook_price_path",
        "summary": (
            "Exact-order bid-ask round-trip spread paths should stay frozen as intentional divergence, proving the "
            "hint bridge preserves symmetric bid/ask reference-price execution."
        ),
    },
    "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity": {
        "kind": "benign_parity",
        "focus": "open_only_liquidity_guardrail",
        "summary": (
            "Exact-order buy-side open-only volume-cap holds should remain benign parity, proving the hint bridge "
            "does not turn partial-fill guardrail behavior into a false execution diff."
        ),
    },
    "legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence": {
        "kind": "divergence_only",
        "focus": "open_only_liquidity_guardrail",
        "summary": (
            "Exact-order buy-side zero-volume rejection should stay frozen as intentional divergence, proving the "
            "hint bridge preserves open-only no-volume guardrails."
        ),
    },
    "legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity": {
        "kind": "benign_parity",
        "focus": "open_only_liquidity_guardrail",
        "summary": (
            "Exact-order sell-side open-only volume-cap round trips should remain benign parity, proving the hint "
            "bridge does not create a false sell-side liquidity diff on partial exits."
        ),
    },
    "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence": {
        "kind": "divergence_only",
        "focus": "open_only_liquidity_guardrail",
        "summary": (
            "Exact-order sell-side zero-volume rejection should stay frozen as intentional divergence, proving the "
            "hint bridge preserves sell-side open-only no-volume guardrails."
        ),
    },
}
EXACT_ORDER_BRIDGE_SUMMARY_BY_FOCUS: dict[str, str] = {
    "cash_runtime_bridge": (
        "This case belongs to the broader exact-order cash-runtime bridge family, so it contributes to whether the "
        "hint bridge itself preserves funding, carry, and settlement-path closure."
    ),
    "portfolio_runtime_bridge": (
        "This case belongs to the broader exact-order portfolio-runtime bridge family, so it contributes to whether "
        "the hint bridge itself preserves candidate filtering, cash-chain continuity, and later-buy funding closure."
    ),
    "execution_runtime_bridge": (
        "This case belongs to the broader exact-order execution-runtime bridge family, so it contributes to whether "
        "the hint bridge itself preserves order-intent, marketability, orderbook, and open-only liquidity closure."
    ),
}


def _coerce_trade_date(value: Any) -> str | None:
    if value is None:
        return None
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        return None
    return timestamp.strftime("%Y-%m-%d")


def _coerce_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _normalize_shadow_frame(frame: pd.DataFrame) -> pd.DataFrame:
    normalized = frame.copy()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip()
    if normalized["stock_code"].eq("").any():
        raise ValueError("ShadowCase.frame contains empty stock_code values.")
    normalized = normalized.sort_values(["trade_date", "stock_code"], kind="mergesort").reset_index(drop=True)
    return normalized


def _extract_shadow_symbols_from_frame(frame: pd.DataFrame) -> tuple[str, ...]:
    normalized = _normalize_shadow_frame(frame)
    seen: list[str] = []
    for symbol in normalized["stock_code"].astype(str).tolist():
        if symbol in seen:
            continue
        seen.append(symbol)
    return tuple(sorted(seen, key=str.casefold))


@dataclass(frozen=True, slots=True)
class ShadowEvidenceExpectation:
    path: str
    comparison: str
    expected: Any
    explanation: str

    def __post_init__(self) -> None:
        if self.comparison not in {"equals", "at_least"}:
            raise ValueError(f"Unsupported ShadowEvidenceExpectation.comparison={self.comparison!r}.")


@dataclass(frozen=True, slots=True)
class ShadowExpectation:
    reason_code: str
    summary: str
    evidence_checks: tuple[ShadowEvidenceExpectation, ...] = ()


@dataclass(frozen=True, slots=True)
class ShadowCase:
    case_id: str
    title: str
    description: str
    comparison_type: str
    frame: pd.DataFrame
    expectation: ShadowExpectation | None = None
    symbol: str = "AAA.SZ"
    top_n: int = 1
    initial_capital: float = 1.0
    run_spec_start_date: str | None = None
    run_spec_end_date: str | None = None
    legacy_surface: str = "legacy_next_open_long_only"
    portfolio_shape: str = "single_symbol"
    trade_pattern: str = "hold"
    orderbook_shape: str = "open_only"
    cash_shape: str = "full_fill"
    portfolio_policy_mode: str = "top_n_equal_weight"
    v1_bridge_mode: str = "auto"
    fixed_orders: tuple[Order, ...] = ()
    legacy_trade_function: Any | None = None
    max_volume_fraction: float = 1.0
    sell_cash_settlement_lag: int = 1

    def __post_init__(self) -> None:
        if self.comparison_type not in {"expected_parity", "intentional_divergence"}:
            raise ValueError(f"Unsupported ShadowCase.comparison_type={self.comparison_type!r}.")
        if self.comparison_type == "intentional_divergence" and self.expectation is None:
            raise ValueError("Intentional-divergence ShadowCase requires expectation metadata.")
        if int(self.top_n) < 1:
            raise ValueError("ShadowCase.top_n must be >= 1.")
        required = {"trade_date", "stock_code", "open", "high", "low", "close", "volume", "direction", "score"}
        missing = sorted(required - set(self.frame.columns))
        if missing:
            raise ValueError(f"ShadowCase.frame missing columns: {missing}")
        if not self.symbols:
            raise ValueError("ShadowCase.frame must expose at least one non-empty stock_code.")
        for name in COVERAGE_AXES:
            if not str(getattr(self, name, "")).strip():
                raise ValueError(f"ShadowCase.{name} must be a non-empty string.")
        if float(self.max_volume_fraction) <= 0:
            raise ValueError("ShadowCase.max_volume_fraction must be positive.")
        if int(self.sell_cash_settlement_lag) < 0:
            raise ValueError("ShadowCase.sell_cash_settlement_lag must be non-negative.")
        if self.portfolio_policy_mode not in {"top_n_equal_weight", "signal_passthrough"}:
            raise ValueError(f"Unsupported ShadowCase.portfolio_policy_mode={self.portfolio_policy_mode!r}.")
        if self.v1_bridge_mode not in {"auto", "fixed_orders_from_signal_hints"}:
            raise ValueError(f"Unsupported ShadowCase.v1_bridge_mode={self.v1_bridge_mode!r}.")
        if self.uses_fixed_orders and self.legacy_trade_function is not None:
            raise ValueError("ShadowCase.legacy_trade_function is unsupported when fixed_orders are provided.")
        if self.uses_fixed_orders and self.portfolio_policy_mode != "top_n_equal_weight":
            raise ValueError("ShadowCase.fixed_orders cannot combine with portfolio_policy_mode='signal_passthrough'.")
        for order in self.fixed_orders:
            if order.symbol not in self.symbols:
                raise ValueError(
                    f"ShadowCase.fixed_orders contains symbol={order.symbol!r} outside frame universe={self.symbols!r}."
                )

    @property
    def symbols(self) -> tuple[str, ...]:
        return _extract_shadow_symbols_from_frame(self.frame)

    @property
    def is_multi_symbol(self) -> bool:
        return len(self.symbols) > 1

    @property
    def uses_fixed_orders(self) -> bool:
        return len(self.fixed_orders) > 0

    @property
    def uses_legacy_trade_function(self) -> bool:
        return self.legacy_trade_function is not None


@dataclass(frozen=True, slots=True)
class ShadowRunArtifacts:
    case: ShadowCase
    engine_mode: str
    output_dir: Path
    manifest: dict[str, Any]
    v1_result: dict[str, Any] | None
    v2_result: dict[str, Any] | None
    shadow_diff: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class ShadowSuiteArtifacts:
    case_ids: tuple[str, ...]
    engine_mode: str
    output_root: Path
    runs: tuple[ShadowRunArtifacts, ...]
    suite_manifest: dict[str, Any]


def _case_belongs_to_cash_runtime_contract(case: ShadowCase) -> bool:
    return case.cash_shape in CASH_RUNTIME_CONTRACT_BY_SHAPE


def _build_case_cash_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = CASH_RUNTIME_CONTRACT_BY_SHAPE.get(case.cash_shape)
    if contract is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current cash-runtime contract closure family.",
        }
    return {
        "kind": contract["kind"],
        "focus": case.cash_shape,
        "summary": contract["summary"],
    }


def _case_belongs_to_portfolio_runtime_contract(case: ShadowCase) -> bool:
    return case.case_id in PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID


def _build_case_portfolio_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current portfolio-runtime contract closure family.",
        }
    return {
        "kind": contract["kind"],
        "focus": contract["focus"],
        "summary": contract["summary"],
    }


def _case_belongs_to_ledger_runtime_contract(case: ShadowCase) -> bool:
    return _case_belongs_to_cash_runtime_contract(case) or _case_belongs_to_portfolio_runtime_contract(case)


def _build_case_ledger_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    cash_contract = _build_case_cash_runtime_contract_manifest(case)
    portfolio_contract = _build_case_portfolio_runtime_contract_manifest(case)
    cash_applicable = cash_contract["kind"] != "not_applicable"
    portfolio_applicable = portfolio_contract["kind"] != "not_applicable"
    if cash_applicable and portfolio_applicable:
        raise ValueError(
            f"Shadow case {case.case_id} unexpectedly belongs to both cash_runtime_contract and "
            "portfolio_runtime_contract while building ledger_runtime_contract."
        )
    if cash_applicable:
        focus = str(cash_contract["focus"])
        return {
            "kind": cash_contract["kind"],
            "focus": focus,
            "summary": LEDGER_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS[focus],
        }
    if portfolio_applicable:
        focus = str(portfolio_contract["focus"])
        return {
            "kind": portfolio_contract["kind"],
            "focus": focus,
            "summary": LEDGER_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS[focus],
        }
    return {
        "kind": "not_applicable",
        "focus": "not_applicable",
        "summary": "This case is outside the current ledger-runtime contract closure family.",
    }


def _case_belongs_to_execution_runtime_contract(case: ShadowCase) -> bool:
    return case.case_id in EXECUTION_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID


def _build_case_execution_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    focus = EXECUTION_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID.get(case.case_id)
    if focus is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current execution-runtime contract closure family.",
        }
    return {
        "kind": "benign_parity" if case.comparison_type == "expected_parity" else "divergence_only",
        "focus": focus,
        "summary": EXECUTION_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS[focus],
    }


def _case_belongs_to_control_runtime_contract(case: ShadowCase) -> bool:
    return case.case_id in CONTROL_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID


def _build_case_control_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    focus = CONTROL_RUNTIME_CONTRACT_FOCUS_BY_CASE_ID.get(case.case_id)
    if focus is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current control-runtime contract closure family.",
        }
    return {
        "kind": "benign_parity" if case.comparison_type == "expected_parity" else "divergence_only",
        "focus": focus,
        "summary": CONTROL_RUNTIME_CONTRACT_SUMMARY_BY_FOCUS[focus],
    }


def _case_belongs_to_runtime_contract(case: ShadowCase) -> bool:
    return (
        _case_belongs_to_ledger_runtime_contract(case)
        or _case_belongs_to_execution_runtime_contract(case)
        or _case_belongs_to_control_runtime_contract(case)
    )


def _build_case_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    applicable_contracts = [
        ("ledger_runtime_contract", _build_case_ledger_runtime_contract_manifest(case)),
        ("execution_runtime_contract", _build_case_execution_runtime_contract_manifest(case)),
        ("control_runtime_contract", _build_case_control_runtime_contract_manifest(case)),
    ]
    resolved_contracts = [
        (contract_name, manifest)
        for contract_name, manifest in applicable_contracts
        if manifest["kind"] != "not_applicable"
    ]
    if len(resolved_contracts) > 1:
        overlapping_contracts = ", ".join(contract_name for contract_name, _ in resolved_contracts)
        raise ValueError(
            f"Shadow case {case.case_id} unexpectedly belongs to multiple broader runtime contracts "
            f"while building runtime_contract: {overlapping_contracts}."
        )
    if resolved_contracts:
        _, manifest = resolved_contracts[0]
        return {
            "kind": manifest["kind"],
            "focus": manifest["focus"],
            "summary": manifest["summary"],
        }
    return {
        "kind": "not_applicable",
        "focus": "not_applicable",
        "summary": "This case is outside the current broader runtime contract closure family.",
    }


def _build_case_replace_gate_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    runtime_contract = _build_case_runtime_contract_manifest(case)
    runtime_applicable = runtime_contract["kind"] != "not_applicable"
    baseline_floor = case.case_id in BASELINE_PARITY_FLOOR_CASE_IDS
    if runtime_applicable and baseline_floor:
        raise ValueError(
            f"Shadow case {case.case_id} unexpectedly belongs to both runtime_contract and "
            "baseline_parity_floor while building replace_gate_contract."
        )
    if runtime_applicable:
        return {
            "kind": runtime_contract["kind"],
            "focus": runtime_contract["focus"],
            "summary": runtime_contract["summary"],
        }
    if baseline_floor:
        return {
            "kind": "benign_parity",
            "focus": "baseline_parity_floor",
            "summary": BASELINE_PARITY_FLOOR_SUMMARY,
        }
    raise ValueError(
        f"Shadow case {case.case_id} is unexpectedly outside runtime_contract and baseline_parity_floor "
        "while building replace_gate_contract."
    )


def _case_belongs_to_exact_order_cash_runtime_contract(case: ShadowCase) -> bool:
    return case.case_id in EXACT_ORDER_CASH_RUNTIME_CONTRACT_BY_CASE_ID


def _build_case_exact_order_cash_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = EXACT_ORDER_CASH_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current exact-order cash-runtime contract closure family.",
        }
    return {
        "kind": contract["kind"],
        "focus": contract["focus"],
        "summary": contract["summary"],
    }


def _case_belongs_to_exact_order_portfolio_runtime_contract(case: ShadowCase) -> bool:
    return case.case_id in EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID


def _build_case_exact_order_portfolio_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current exact-order portfolio-runtime contract closure family.",
        }
    return {
        "kind": contract["kind"],
        "focus": contract["focus"],
        "summary": contract["summary"],
    }


def _case_belongs_to_exact_order_execution_runtime_contract(case: ShadowCase) -> bool:
    return case.case_id in EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_BY_CASE_ID


def _build_case_exact_order_execution_runtime_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current exact-order execution-runtime contract closure family.",
        }
    return {
        "kind": contract["kind"],
        "focus": contract["focus"],
        "summary": contract["summary"],
    }


def _case_belongs_to_exact_order_bridge_contract(case: ShadowCase) -> bool:
    return (
        case.case_id in EXACT_ORDER_CASH_RUNTIME_CONTRACT_BY_CASE_ID
        or case.case_id in EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID
        or case.case_id in EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_BY_CASE_ID
    )


def _build_case_exact_order_bridge_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = EXACT_ORDER_CASH_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is not None:
        return {
            "kind": contract["kind"],
            "focus": "cash_runtime_bridge",
            "summary": EXACT_ORDER_BRIDGE_SUMMARY_BY_FOCUS["cash_runtime_bridge"],
        }
    contract = EXACT_ORDER_PORTFOLIO_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is not None:
        return {
            "kind": contract["kind"],
            "focus": "portfolio_runtime_bridge",
            "summary": EXACT_ORDER_BRIDGE_SUMMARY_BY_FOCUS["portfolio_runtime_bridge"],
        }
    contract = EXACT_ORDER_EXECUTION_RUNTIME_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is not None:
        return {
            "kind": contract["kind"],
            "focus": "execution_runtime_bridge",
            "summary": EXACT_ORDER_BRIDGE_SUMMARY_BY_FOCUS["execution_runtime_bridge"],
        }
    return {
        "kind": "not_applicable",
        "focus": "not_applicable",
        "summary": "This case is outside the current broader exact-order bridge contract closure family.",
    }


def _case_belongs_to_exact_order_multi_order_contract(case: ShadowCase) -> bool:
    return case.case_id in EXACT_ORDER_MULTI_ORDER_CONTRACT_BY_CASE_ID


def _build_case_exact_order_multi_order_contract_manifest(case: ShadowCase) -> dict[str, Any]:
    contract = EXACT_ORDER_MULTI_ORDER_CONTRACT_BY_CASE_ID.get(case.case_id)
    if contract is None:
        return {
            "kind": "not_applicable",
            "focus": "not_applicable",
            "summary": "This case is outside the current exact-order generic multi-order contract closure family.",
        }
    return {
        "kind": contract["kind"],
        "focus": contract["focus"],
        "summary": contract["summary"],
    }


def _resolve_shadow_case_selector(
    *,
    selector: str,
    registry: Mapping[str, ShadowCase],
) -> tuple[str, ...]:
    normalized = str(selector).strip()
    if normalized == "all":
        return tuple(sorted(registry, key=str.casefold))
    if normalized == "cash_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_cash_runtime_contract(registry[case_id])
        )
    if normalized == "portfolio_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_portfolio_runtime_contract(registry[case_id])
        )
    if normalized == "ledger_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_ledger_runtime_contract(registry[case_id])
        )
    if normalized == "execution_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_execution_runtime_contract(registry[case_id])
        )
    if normalized == "control_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_control_runtime_contract(registry[case_id])
        )
    if normalized == "runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_runtime_contract(registry[case_id])
        )
    if normalized == "replace_gate_contract":
        return tuple(sorted(registry, key=str.casefold))
    if normalized == "exact_order_cash_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_exact_order_cash_runtime_contract(registry[case_id])
        )
    if normalized == "exact_order_portfolio_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_exact_order_portfolio_runtime_contract(registry[case_id])
        )
    if normalized == "exact_order_execution_runtime_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_exact_order_execution_runtime_contract(registry[case_id])
        )
    if normalized == "exact_order_bridge_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_exact_order_bridge_contract(registry[case_id])
        )
    if normalized == "exact_order_multi_order_contract":
        return tuple(
            case_id
            for case_id in sorted(registry, key=str.casefold)
            if _case_belongs_to_exact_order_multi_order_contract(registry[case_id])
        )
    if normalized in registry:
        return (normalized,)
    available = ", ".join([*SHADOW_CASE_SELECTORS, *sorted(registry, key=str.casefold)])
    raise ValueError(f"Unknown shadow case selector={selector!r}. Available: {available}")


__all__ = [
    "COVERAGE_AXES",
    "DIFF_CATEGORIES",
    "SHADOW_CASE_SELECTORS",
    "ShadowCase",
    "ShadowEvidenceExpectation",
    "ShadowExpectation",
    "ShadowRunArtifacts",
    "ShadowSuiteArtifacts",
    "_build_case_cash_runtime_contract_manifest",
    "_build_case_control_runtime_contract_manifest",
    "_build_case_exact_order_bridge_contract_manifest",
    "_build_case_exact_order_cash_runtime_contract_manifest",
    "_build_case_exact_order_execution_runtime_contract_manifest",
    "_build_case_exact_order_multi_order_contract_manifest",
    "_build_case_exact_order_portfolio_runtime_contract_manifest",
    "_build_case_execution_runtime_contract_manifest",
    "_build_case_ledger_runtime_contract_manifest",
    "_build_case_portfolio_runtime_contract_manifest",
    "_build_case_replace_gate_contract_manifest",
    "_build_case_runtime_contract_manifest",
    "_coerce_int",
    "_coerce_trade_date",
    "_normalize_shadow_frame",
    "_resolve_shadow_case_selector",
]
