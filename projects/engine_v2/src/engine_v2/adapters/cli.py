"""Repo-local CLI helpers for Engine V2 shadow runs."""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import asdict, dataclass, is_dataclass, replace
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

import pandas as pd

from engine_v2 import EngineRequest, RunSpec, run_backtest_v2
from engine_v2.accounting import LongOnlyAccountingPolicy
from engine_v2.analytics import DefaultAnalyticsPolicy
from engine_v2.data import MarketDataBundle, PricePanel, TradingCalendar
from engine_v2.domain import ExecutionSide, ExecutionTiming, Frequency, Order, OrderType, TimeInForce
from engine_v2.execution import LongOnlyNextOpenExecutionPolicy
from engine_v2.portfolio import (
    PortfolioBuildResult,
    PortfolioContext,
    SignalPassthroughPortfolioPolicy,
    TopNEqualWeightPortfolioPolicy,
)
from engine_v2.strategy import LegacySignalAdapter


PROJECT_ROOT = Path(__file__).resolve().parents[3]
REPO_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "out" / "v2_shadow"
ENGINE_MODES = ("v1", "v2_shadow", "v2")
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


class _EmptyLegacyStrategy:
    def generate_intents(self, *, run_spec, market_data):
        del run_spec, market_data
        return ()


@dataclass(frozen=True, slots=True)
class _FixedOrdersPortfolioPolicy:
    orders: tuple[Order, ...]

    def build_orders(self, *, intents, context):
        del intents, context
        return PortfolioBuildResult(orders=self.orders)


@dataclass(slots=True)
class _FixedShadowPendingOrder:
    order: Order
    requested_quantity: int
    remaining_quantity: int
    next_execution_index: int | None
    priority_trade_date: str
    priority_sequence: int
    lineage_root_order_id: str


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


def run_shadow_suite(
    *,
    case_ids: Sequence[str] | None = None,
    engine_mode: str = "v2_shadow",
    output_root: str | Path | None = None,
) -> ShadowSuiteArtifacts:
    if engine_mode not in ENGINE_MODES:
        raise ValueError(f"Unsupported engine_mode={engine_mode!r}.")

    registry = build_shadow_case_registry()
    selected_case_ids = (
        tuple(sorted(registry, key=str.casefold))
        if case_ids is None
        else tuple(case_ids)
    )
    root = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    root.mkdir(parents=True, exist_ok=True)

    runs = tuple(
        run_shadow_case(case_id=case_id, engine_mode=engine_mode, output_root=root)
        for case_id in selected_case_ids
    )
    suite_manifest = _build_shadow_suite_manifest(
        case_ids=selected_case_ids,
        engine_mode=engine_mode,
        output_root=root,
        runs=runs,
    )
    _write_json(root / "shadow_suite_manifest.json", suite_manifest)
    return ShadowSuiteArtifacts(
        case_ids=selected_case_ids,
        engine_mode=engine_mode,
        output_root=root,
        runs=runs,
        suite_manifest=suite_manifest,
    )


def run_shadow_case(
    *,
    case_id: str,
    engine_mode: str = "v2_shadow",
    output_root: str | Path | None = None,
) -> ShadowRunArtifacts:
    if engine_mode not in ENGINE_MODES:
        raise ValueError(f"Unsupported engine_mode={engine_mode!r}.")

    registry = build_shadow_case_registry()
    if case_id not in registry:
        available = ", ".join(sorted(registry, key=str.casefold))
        raise ValueError(f"Unknown shadow case_id={case_id!r}. Available: {available}")

    case = registry[case_id]
    root = Path(output_root) if output_root is not None else DEFAULT_OUTPUT_ROOT
    output_dir = root / case.case_id
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest = _build_case_manifest(case=case, engine_mode=engine_mode, output_dir=output_dir)
    _write_json(output_dir / "case_manifest.json", manifest)

    v1_result = _run_v1_case(case=case) if engine_mode in {"v1", "v2_shadow"} else None
    if v1_result is not None:
        _write_json(output_dir / "v1_result.json", v1_result)

    v2_result = _run_v2_case(case=case) if engine_mode in {"v2", "v2_shadow"} else None
    if v2_result is not None:
        _write_json(output_dir / "v2_result.json", v2_result)

    shadow_diff = None
    if engine_mode == "v2_shadow":
        shadow_diff = _build_shadow_diff(case=case, v1_result=v1_result, v2_result=v2_result)
        _write_json(output_dir / "shadow_diff.json", shadow_diff)

    return ShadowRunArtifacts(
        case=case,
        engine_mode=engine_mode,
        output_dir=output_dir,
        manifest=manifest,
        v1_result=v1_result,
        v2_result=v2_result,
        shadow_diff=shadow_diff,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run repo-local Engine V2 shadow cases.")
    parser.add_argument(
        "--case",
        default="all",
        help=(
            "Shadow case id, or selector: 'all', 'cash_runtime_contract', "
            "'portfolio_runtime_contract', 'ledger_runtime_contract', 'execution_runtime_contract', "
            "'control_runtime_contract', 'runtime_contract', 'replace_gate_contract', "
            "'exact_order_cash_runtime_contract', "
            "'exact_order_portfolio_runtime_contract', 'exact_order_execution_runtime_contract', "
            "'exact_order_bridge_contract', "
            "'exact_order_multi_order_contract'."
        ),
    )
    parser.add_argument(
        "--engine",
        choices=ENGINE_MODES,
        default="v2_shadow",
        help="Run V1 only, V2 only, or V1 formal + V2 shadow.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="Directory used to write per-case JSON artifacts.",
    )
    parser.add_argument(
        "--list-cases",
        action="store_true",
        help="List available fixed shadow case ids and exit.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    registry = build_shadow_case_registry()
    if args.list_cases:
        for case_id in sorted(registry, key=str.casefold):
            print(case_id)
        return 0

    suite = run_shadow_suite(
        case_ids=_resolve_shadow_case_selector(selector=args.case, registry=registry),
        engine_mode=args.engine,
        output_root=args.output_dir,
    )

    exit_code = 0
    for artifacts in suite.runs:
        unexpected_diffs = (
            int(artifacts.shadow_diff["unexpected_diff_count"])
            if artifacts.shadow_diff is not None
            else 0
        )
        print(
            f"[v2_shadow] case={artifacts.case.case_id} mode={artifacts.engine_mode} "
            f"output={artifacts.output_dir} unexpected_diffs={unexpected_diffs}"
        )
        if unexpected_diffs > 0:
            exit_code = 1
    return exit_code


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


def _build_case_manifest(*, case: ShadowCase, engine_mode: str, output_dir: Path) -> dict[str, Any]:
    normalized = _normalize_shadow_frame(case.frame)
    intents = _build_shadow_intents(case)
    effective_signal_df = _build_shadow_signal_df(case)
    dates = normalized["trade_date"]
    gtc_order_count = sum(1 for order in case.fixed_orders if order.tif is TimeInForce.GTC)
    control_request_count = sum(
        1
        for order in case.fixed_orders
        if (
            order.cancel_target_order_id is not None
            or order.replace_target_order_id is not None
            or order.modify_target_order_id is not None
        )
    )
    cancel_request_count = sum(1 for order in case.fixed_orders if order.cancel_target_order_id is not None)
    replace_request_count = sum(1 for order in case.fixed_orders if order.replace_target_order_id is not None)
    modify_request_count = sum(1 for order in case.fixed_orders if order.modify_target_order_id is not None)
    raw_signal_count = int(normalized["direction"].astype(str).str.strip().ne("").sum())
    requested_order_type_counts: Counter[str] = Counter()
    requested_time_in_force_counts: Counter[str] = Counter()
    requested_limit_price_count = 0
    requested_order_sequence_count = 0
    requested_quantity_count = 0
    for intent in intents:
        metadata = getattr(intent, "metadata", {})
        if not isinstance(metadata, Mapping):
            continue
        requested_order_type = str(metadata.get("requested_order_type") or "").strip().lower()
        if requested_order_type:
            requested_order_type_counts[requested_order_type] += 1
        requested_time_in_force = str(metadata.get("requested_time_in_force") or "").strip().lower()
        if requested_time_in_force:
            requested_time_in_force_counts[requested_time_in_force] += 1
        requested_limit_price = metadata.get("requested_limit_price")
        if requested_limit_price is not None and not pd.isna(requested_limit_price):
            requested_limit_price_count += 1
        requested_order_sequence = metadata.get("requested_order_sequence")
        if requested_order_sequence is not None and not pd.isna(requested_order_sequence):
            requested_order_sequence_count += 1
        requested_quantity = metadata.get("requested_quantity")
        if requested_quantity is not None and not pd.isna(requested_quantity):
            requested_quantity_count += 1
    return {
        "case_id": case.case_id,
        "title": case.title,
        "description": case.description,
        "comparison_type": case.comparison_type,
        "engine_mode": engine_mode,
        "output_dir": str(output_dir),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "expectation": _build_case_expectation_manifest(case),
        "coverage": _build_case_coverage_manifest(case),
        "cash_runtime_contract": _build_case_cash_runtime_contract_manifest(case),
        "portfolio_runtime_contract": _build_case_portfolio_runtime_contract_manifest(case),
        "ledger_runtime_contract": _build_case_ledger_runtime_contract_manifest(case),
        "execution_runtime_contract": _build_case_execution_runtime_contract_manifest(case),
        "control_runtime_contract": _build_case_control_runtime_contract_manifest(case),
        "runtime_contract": _build_case_runtime_contract_manifest(case),
        "replace_gate_contract": _build_case_replace_gate_contract_manifest(case),
        "exact_order_cash_runtime_contract": _build_case_exact_order_cash_runtime_contract_manifest(case),
        "exact_order_portfolio_runtime_contract": _build_case_exact_order_portfolio_runtime_contract_manifest(case),
        "exact_order_execution_runtime_contract": _build_case_exact_order_execution_runtime_contract_manifest(case),
        "exact_order_bridge_contract": _build_case_exact_order_bridge_contract_manifest(case),
        "exact_order_multi_order_contract": _build_case_exact_order_multi_order_contract_manifest(case),
        "input_summary": {
            "symbol": case.symbol,
            "symbols": list(case.symbols),
            "symbol_count": int(len(case.symbols)),
            "top_n": int(case.top_n),
            "uses_fixed_orders": bool(case.uses_fixed_orders),
            "portfolio_policy_mode": case.portfolio_policy_mode,
            "v1_bridge_mode": case.v1_bridge_mode,
            "signal_input_mode": _resolve_shadow_signal_input_mode(case),
            "fixed_order_count": int(len(case.fixed_orders)),
            "gtc_order_count": int(gtc_order_count),
            "control_request_count": int(control_request_count),
            "cancel_request_count": int(cancel_request_count),
            "replace_request_count": int(replace_request_count),
            "modify_request_count": int(modify_request_count),
            "max_volume_fraction": float(case.max_volume_fraction),
            "sell_cash_settlement_lag": int(case.sell_cash_settlement_lag),
            "row_count": int(len(normalized)),
            "raw_signal_count": int(raw_signal_count),
            "signal_count": int(len(effective_signal_df)),
            "requested_order_type_counts": {
                key: int(requested_order_type_counts[key])
                for key in sorted(requested_order_type_counts, key=str.casefold)
            },
            "requested_time_in_force_counts": {
                key: int(requested_time_in_force_counts[key])
                for key in sorted(requested_time_in_force_counts, key=str.casefold)
            },
            "requested_limit_price_count": int(requested_limit_price_count),
            "requested_order_sequence_count": int(requested_order_sequence_count),
            "requested_quantity_count": int(requested_quantity_count),
            "start_date": str(dates.min().date()),
            "end_date": str(dates.max().date()),
            "directions": tuple(str(value).strip().lower() for value in effective_signal_df["direction"].tolist()),
        },
    }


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


def _resolve_shadow_next_execution_date(*, order_trade_date: str, calendar_dates: Sequence[str]) -> str | None:
    order_timestamp = pd.Timestamp(order_trade_date)
    for trade_date in calendar_dates:
        if pd.Timestamp(trade_date) > order_timestamp:
            return trade_date
    return None


def _coerce_fixed_order_quantity(quantity: float, *, order_id: str) -> int:
    numeric_quantity = float(quantity)
    rounded_quantity = int(round(numeric_quantity))
    if rounded_quantity <= 0 or not math.isclose(numeric_quantity, rounded_quantity, abs_tol=1e-12):
        raise ValueError(
            f"Repo-local fixed-order V1 bridge currently requires positive whole-share quantities. "
            f"order_id={order_id!r} quantity={quantity!r}."
        )
    return rounded_quantity


def _resolve_fixed_order_bar_liquidity(
    *,
    case: ShadowCase,
    bar_lookup: Mapping[tuple[str, str], Mapping[str, Any]],
    symbol: str,
    execution_trade_date: str,
) -> int | None:
    bar = bar_lookup.get((symbol, execution_trade_date))
    if bar is None:
        return None
    bar_volume = _coerce_numeric(bar.get("volume"))
    if bar_volume is None:
        return None
    return max(int(math.floor(float(bar_volume) * float(case.max_volume_fraction))), 0)


def _build_v1_bridge_payload(
    *,
    case: ShadowCase,
    trade_records: Sequence[Mapping[str, Any]],
    curve_records: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    fills = _derive_v1_fills(
        case=case,
        trade_records=trade_records,
        curve_records=curve_records,
    )
    return {
        "orders": _derive_v1_orders_from_fills(fills),
        "fills": fills,
        "events": [],
        "rejections": [],
        "ledger": _derive_v1_ledger(curve_records),
    }


def _derive_v1_fills(
    *,
    case: ShadowCase,
    trade_records: Sequence[Mapping[str, Any]],
    curve_records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    open_quantity: float | None = None
    fill_sequence = 1
    for trade_index, trade in enumerate(trade_records, start=1):
        buy_date = _coerce_trade_date(trade.get("买入日"))
        buy_price = _coerce_numeric(trade.get("买入价"))
        if buy_date is not None and buy_price is not None:
            buy_quantity = _derive_v1_buy_quantity(
                case=case,
                curve_records=curve_records,
                buy_date=buy_date,
                buy_price=buy_price,
            )
            open_quantity = buy_quantity
            fills.append(
                {
                    "fill_id": f"v1:{case.case_id}:{fill_sequence:04d}:fill",
                    "order_id": f"v1:{case.case_id}:{trade_index:04d}:buy_order",
                    "trade_date": buy_date,
                    "symbol": case.symbol,
                    "side": "buy",
                    "quantity": buy_quantity,
                    "price": buy_price,
                    "metadata": {
                        "source": "repo_local_v1_bridge",
                        "legacy_reason": _to_jsonable(trade.get("买入原因")),
                    },
                }
            )
            fill_sequence += 1

        sell_reason = str(trade.get("卖出原因") or "").strip().lower()
        if sell_reason == "final_exit":
            continue
        sell_date = _coerce_trade_date(trade.get("卖出日"))
        sell_price = _coerce_numeric(trade.get("卖出价"))
        if sell_date is not None and sell_price is not None and open_quantity is not None:
            fills.append(
                {
                    "fill_id": f"v1:{case.case_id}:{fill_sequence:04d}:fill",
                    "order_id": f"v1:{case.case_id}:{trade_index:04d}:sell_order",
                    "trade_date": sell_date,
                    "symbol": case.symbol,
                    "side": "sell",
                    "quantity": open_quantity,
                    "price": sell_price,
                    "metadata": {
                        "source": "repo_local_v1_bridge",
                        "legacy_reason": _to_jsonable(trade.get("卖出原因")),
                    },
                }
            )
            fill_sequence += 1
            open_quantity = None
    return fills


def _derive_v1_buy_quantity(
    *,
    case: ShadowCase,
    curve_records: Sequence[Mapping[str, Any]],
    buy_date: str,
    buy_price: float,
) -> float:
    if math.isclose(buy_price, 0.0, abs_tol=1e-12):
        return 0.0
    buy_timestamp = pd.Timestamp(buy_date)
    previous_equity = float(case.initial_capital)
    for row in curve_records:
        trade_date = _coerce_trade_date(row.get("trade_date"))
        if trade_date is None:
            continue
        if pd.Timestamp(trade_date) >= buy_timestamp:
            break
        equity = _coerce_numeric(row.get("equity"))
        if equity is not None:
            previous_equity = equity
    return float(previous_equity / buy_price)


def _derive_v1_orders_from_fills(fills: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    for fill in fills:
        quantity = _coerce_numeric(fill.get("quantity"))
        orders.append(
            {
                "order_id": fill.get("order_id"),
                "trade_date": fill.get("trade_date"),
                "symbol": fill.get("symbol"),
                "side": fill.get("side"),
                "quantity": quantity,
                "requested_quantity": quantity,
                "filled_quantity": quantity,
                "status": "filled",
                "order_type": "market",
                "tif": "day",
                "reason": "repo_local_v1_bridge",
                "metadata": {
                    "source_fill_id": fill.get("fill_id"),
                    "source": "repo_local_v1_bridge",
                },
            }
        )
    return orders


def _derive_v1_ledger(curve_records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    ledger: list[dict[str, Any]] = []
    for row in curve_records:
        trade_date = _coerce_trade_date(row.get("trade_date"))
        equity = _coerce_numeric(row.get("equity")) or 0.0
        position = _coerce_numeric(row.get("position")) or 0.0
        is_invested = not math.isclose(float(position), 0.0, abs_tol=1e-12)
        ledger.append(
            {
                "trade_date": trade_date,
                "equity": equity,
                "cash": 0.0 if is_invested else equity,
                "market_value_long": equity if is_invested else 0.0,
                "position": position,
            }
        )
    return ledger


def _build_signal_passthrough_orders(case: ShadowCase) -> tuple[Order, ...]:
    return _build_shadow_materialized_orders(case, portfolio_policy_mode="signal_passthrough")


def _run_v1_signal_hint_fixed_order_case(*, case: ShadowCase) -> dict[str, Any]:
    fixed_order_case = replace(
        case,
        fixed_orders=_build_signal_passthrough_orders(case),
        legacy_trade_function=None,
        portfolio_policy_mode="top_n_equal_weight",
        v1_bridge_mode="auto",
    )
    return _run_v1_fixed_order_case(case=fixed_order_case)


def _run_v1_case(*, case: ShadowCase) -> dict[str, Any]:
    if case.v1_bridge_mode == "fixed_orders_from_signal_hints":
        return _run_v1_signal_hint_fixed_order_case(case=case)
    if case.uses_fixed_orders:
        return _run_v1_fixed_order_case(case=case)
    if case.is_multi_symbol:
        return _run_v1_broker_case(case=case)

    signal_df: pd.DataFrame | None = None
    if case.uses_legacy_trade_function:
        signal_df = _build_shadow_signal_df(case)
    return _run_v1_single_symbol_case(case=case, signal_df=signal_df)


def _run_v1_single_symbol_case(
    *,
    case: ShadowCase,
    signal_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    # Single-symbol legacy trade_function cases need rebuilt effective signals,
    # but they must still preserve the old backtest_results signal-close exit semantics.
    single_symbol_signal_df: pd.DataFrame | None = None
    if signal_df is not None:
        single_symbol_signal_df = signal_df.loc[:, ["trade_date", "direction"]].copy()

    _ensure_repo_root_on_sys_path()
    from backtest.engine_metrics import backtest_results
    from core.execution_policy import ExecutionPolicy

    normalized = _normalize_shadow_frame(case.frame)
    policy = ExecutionPolicy(
        buy_timing="next_open",
        sell_timing="signal_close",
        shift_t1_sell=False,
        allow_intraday=False,
    )
    metrics, trades_df, equity_curve = backtest_results(
        normalized,
        initial_capital=case.initial_capital,
        stock_code=case.symbols[0],
        signal_df=single_symbol_signal_df,
        execution_policy=policy,
        return_details=True,
    )
    curve_records = _serialize_v1_curve(equity_curve)
    trade_records = _frame_to_records(trades_df)
    bridge_payload = _build_v1_bridge_payload(
        case=case,
        trade_records=trade_records,
        curve_records=curve_records,
    )
    end_equity = float(curve_records[-1]["equity"]) if curve_records else float(case.initial_capital)
    return {
        "engine": "v1",
        "summary": {
            "total_return": _coerce_numeric(metrics.get("累计收益率")),
            "end_equity": end_equity,
            "max_drawdown": _coerce_numeric(metrics.get("最大回撤")),
            "trade_count": _coerce_int(metrics.get("交易笔数")),
            "win_rate": _coerce_numeric(metrics.get("胜率")),
            "curve_point_count": int(len(curve_records)),
        },
        "metrics": _to_jsonable(metrics),
        "trades": trade_records,
        "curve": curve_records,
        "orders": bridge_payload["orders"],
        "fills": bridge_payload["fills"],
        "events": bridge_payload["events"],
        "rejections": bridge_payload["rejections"],
        "ledger": bridge_payload["ledger"],
    }


def _fixed_shadow_pending_sort_key(state: _FixedShadowPendingOrder) -> tuple[pd.Timestamp, int, str]:
    return (
        pd.Timestamp(state.priority_trade_date),
        int(state.priority_sequence),
        str(state.order.order_id),
    )


def _is_fixed_shadow_replace_request(order: Order) -> bool:
    return order.replace_target_order_id is not None


def _is_fixed_shadow_cancel_request(order: Order) -> bool:
    return order.cancel_target_order_id is not None


def _is_fixed_shadow_modify_request(order: Order) -> bool:
    return order.modify_target_order_id is not None


def _is_fixed_shadow_gtc_limit_order(order: Order) -> bool:
    return order.tif is TimeInForce.GTC and order.order_type is OrderType.LIMIT


def _can_fixed_shadow_order_execute(*, order: Order, exec_price: float) -> bool:
    if order.order_type is OrderType.MARKET:
        return True
    if order.order_type is not OrderType.LIMIT or order.limit_price is None:
        return False
    if order.side is ExecutionSide.BUY:
        return float(exec_price) <= float(order.limit_price)
    if order.side is ExecutionSide.SELL:
        return float(exec_price) >= float(order.limit_price)
    return False


def _next_calendar_index(current_index: int, calendar_dates: Sequence[str]) -> int | None:
    next_index = int(current_index) + 1
    return next_index if next_index < len(calendar_dates) else None


def _build_fixed_shadow_event(
    *,
    event_sequence: int,
    order: Order,
    event_type: str,
    target_order_id: str,
    extra_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "source": "repo_local_v1_fixed_order_bridge",
        "target_order_id": target_order_id,
    }
    if extra_metadata:
        metadata.update({str(key): value for key, value in extra_metadata.items()})
    return {
        "event_id": f"v1:fixed:{event_sequence:04d}:event",
        "event_type": event_type,
        "order_id": order.order_id,
        "trade_date": order.trade_date,
        "symbol": order.symbol,
        "side": order.side.value,
        "metadata": metadata,
    }


def _fixed_shadow_control_action_kind(order: Order) -> str:
    if _is_fixed_shadow_cancel_request(order):
        return "cancel"
    if _is_fixed_shadow_replace_request(order):
        return "replace"
    if _is_fixed_shadow_modify_request(order):
        return "modify"
    raise ValueError(f"Order {order.order_id!r} is not a fixed-shadow control request.")


def _build_fixed_shadow_invalid_control_rejection(
    *,
    rejection_sequence: int,
    order: Order,
    target_order_id: str,
    reason_code: str = "invalid_control_target",
    target_lookup_status: str,
    target_order: Order | None,
) -> dict[str, Any]:
    action_kind = _fixed_shadow_control_action_kind(order)
    action_label = {
        "cancel": "Cancel",
        "replace": "Replace",
        "modify": "Modify",
    }[action_kind]
    if reason_code == "incompatible_control_target":
        message = f"{action_label} request targeted a pending GTC order with incompatible symbol/side."
    elif target_lookup_status == "missing_target":
        message = f"{action_label} request referenced a target order that does not exist."
    elif target_lookup_status == "unsupported_target":
        message = f"{action_label} request targeted an order that does not support pending GTC control."
    elif target_lookup_status == "future_target":
        message = f"{action_label} request targeted an order that was not yet active at the action timestamp."
    else:
        message = f"{action_label} request targeted an inactive pending GTC order."
    queue_sequence = _coerce_int(order.metadata.get("order_sequence")) or 0
    metadata: dict[str, Any] = {
        "source": "repo_local_v1_fixed_order_bridge",
        "control_action_kind": action_kind,
        "control_scope": "pending_gtc",
        "control_action_order_id": order.order_id,
        "control_action_trade_date": order.trade_date,
        "control_action_sequence": queue_sequence,
        "queue_sequence": queue_sequence,
        "target_order_id": target_order_id,
        "target_lookup_status": target_lookup_status,
    }
    if order.cancel_target_order_id is not None:
        metadata["cancel_target_order_id"] = order.cancel_target_order_id
    if order.replace_target_order_id is not None:
        metadata["replace_target_order_id"] = order.replace_target_order_id
    if order.modify_target_order_id is not None:
        metadata["modify_target_order_id"] = order.modify_target_order_id
    if target_order is not None:
        metadata.update(
            {
                "target_trade_date": target_order.trade_date,
                "target_symbol": target_order.symbol,
                "target_side": target_order.side.value,
                "target_order_type": target_order.order_type.value,
                "target_time_in_force": target_order.tif.value,
            }
        )
    return {
        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
        "order_id": order.order_id,
        "stage": "execution",
        "trade_date": order.trade_date,
        "symbol": order.symbol,
        "side": order.side.value,
        "requested_quantity": float(order.quantity),
        "reason_code": reason_code,
        "message": message,
        "metadata": metadata,
    }


def _fixed_shadow_control_target_is_compatible(*, order: Order, target_order: Order) -> bool:
    return target_order.symbol == order.symbol and target_order.side is order.side


def _classify_fixed_shadow_control_target(
    *,
    order: Order,
    target_order_id: str,
    order_by_id: Mapping[str, Order],
    active_pending_orders: Mapping[str, _FixedShadowPendingOrder],
) -> tuple[str, Order | None, _FixedShadowPendingOrder | None]:
    target_order = order_by_id.get(target_order_id)
    if target_order is None:
        return "missing_target", None, None
    if not _is_fixed_shadow_gtc_limit_order(target_order):
        return "unsupported_target", target_order, None
    if _fixed_order_sort_key(target_order) > _fixed_order_sort_key(order):
        return "future_target", target_order, None
    if not _fixed_shadow_control_target_is_compatible(order=order, target_order=target_order):
        return "incompatible_target", target_order, None
    target_state = active_pending_orders.get(target_order_id)
    if target_state is None:
        return "inactive_target", target_order, None
    return "active_target", target_order, target_state


def _build_fixed_shadow_pending_state(
    *,
    case: ShadowCase,
    order: Order,
    current_index: int,
    calendar_dates: Sequence[str],
    scheduled_execution_trade_date_by_order_id: dict[str, str | None],
    lineage_root_order_id: str | None = None,
) -> _FixedShadowPendingOrder:
    next_execution_index = _next_calendar_index(current_index, calendar_dates)
    if next_execution_index is None:
        raise ValueError(
            f"Shadow fixed-order case {case.case_id!r} has no next-open execution date for order_id={order.order_id!r}."
        )
    scheduled_execution_trade_date_by_order_id.setdefault(order.order_id, calendar_dates[next_execution_index])
    requested_qty_int = _coerce_fixed_order_quantity(order.quantity, order_id=order.order_id)
    return _FixedShadowPendingOrder(
        order=order,
        requested_quantity=requested_qty_int,
        remaining_quantity=requested_qty_int,
        next_execution_index=next_execution_index,
        priority_trade_date=order.trade_date,
        priority_sequence=_coerce_int(order.metadata.get("order_sequence")) or 0,
        lineage_root_order_id=str(lineage_root_order_id or order.order_id),
    )


def _activate_fixed_shadow_pending_state(
    *,
    state: _FixedShadowPendingOrder,
    active_pending_orders: dict[str, _FixedShadowPendingOrder],
    lineage_root_by_order_id: dict[str, str],
    active_order_id_by_lineage_root: dict[str, str],
) -> None:
    active_pending_orders[state.order.order_id] = state
    lineage_root_by_order_id[state.order.order_id] = state.lineage_root_order_id
    active_order_id_by_lineage_root[state.lineage_root_order_id] = state.order.order_id


def _remove_fixed_shadow_active_order(
    *,
    order_id: str,
    active_pending_orders: dict[str, _FixedShadowPendingOrder],
    active_order_id_by_lineage_root: dict[str, str],
) -> _FixedShadowPendingOrder | None:
    state = active_pending_orders.pop(order_id, None)
    if state is None:
        return None
    if active_order_id_by_lineage_root.get(state.lineage_root_order_id) == order_id:
        del active_order_id_by_lineage_root[state.lineage_root_order_id]
    return state


def _resolve_fixed_shadow_stale_lineage_root(
    *,
    target_order_id: str,
    active_pending_orders: Mapping[str, _FixedShadowPendingOrder],
    lineage_root_by_order_id: Mapping[str, str],
    active_order_id_by_lineage_root: Mapping[str, str],
) -> str | None:
    lineage_root_order_id = lineage_root_by_order_id.get(target_order_id)
    if lineage_root_order_id is None:
        return None
    active_order_id = active_order_id_by_lineage_root.get(lineage_root_order_id)
    if active_order_id is None or active_order_id == target_order_id:
        return None
    if active_order_id not in active_pending_orders:
        return None
    return lineage_root_order_id


def _resolve_fixed_shadow_lineage_filled_quantity(
    *,
    order_id: str,
    lineage_root_by_order_id: Mapping[str, str],
    filled_quantity_by_order_id: Mapping[str, float],
) -> int:
    lineage_root_order_id = lineage_root_by_order_id.get(order_id, order_id)
    lineage_filled_quantity = 0.0
    for candidate_order_id, filled_quantity in filled_quantity_by_order_id.items():
        if lineage_root_by_order_id.get(candidate_order_id, candidate_order_id) == lineage_root_order_id:
            lineage_filled_quantity += float(filled_quantity)
    return int(round(lineage_filled_quantity))


def _run_v1_fixed_order_case(*, case: ShadowCase) -> dict[str, Any]:
    _ensure_repo_root_on_sys_path()
    from backtest.broker.engine import BrokerConfig, SimpleBroker

    calendar_dates = _build_shadow_calendar_dates(case)
    bar_lookup = _build_shadow_bar_lookup(case)
    calendar_index_by_date = {trade_date: index for index, trade_date in enumerate(calendar_dates)}
    broker = SimpleBroker(
        cfg=BrokerConfig(
            initial_cash=float(case.initial_capital),
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
        ),
        cost_cfg=SimpleNamespace(
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
    )

    orders_by_trade_date: dict[str, list[Order]] = {}
    for order in _sorted_fixed_orders(case):
        orders_by_trade_date.setdefault(order.trade_date, []).append(order)
    order_by_id = {order.order_id: order for order in _sorted_fixed_orders(case)}

    active_pending_orders: dict[str, _FixedShadowPendingOrder] = {}
    filled_quantity_by_order_id: dict[str, float] = {}
    scheduled_execution_trade_date_by_order_id: dict[str, str | None] = {}
    lineage_root_by_order_id: dict[str, str] = {}
    active_order_id_by_lineage_root: dict[str, str] = {}
    fills: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    rejections: list[dict[str, Any]] = []
    curve: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    bar_liquidity_remaining: dict[tuple[str, str], int] = {}
    previous_equity: float | None = None
    fill_sequence = 1
    event_sequence = 1
    rejection_sequence = 1

    for trade_date in calendar_dates:
        current_index = calendar_index_by_date[trade_date]
        executable_states = sorted(
            (
                state
                for state in active_pending_orders.values()
                if state.next_execution_index == current_index and state.remaining_quantity > 0
            ),
            key=_fixed_shadow_pending_sort_key,
        )

        for state in executable_states:
            order = state.order
            bar = bar_lookup.get((order.symbol, trade_date))
            if bar is None:
                raise ValueError(
                    f"Shadow fixed-order case {case.case_id!r} is missing execution bar for "
                    f"symbol={order.symbol!r} trade_date={trade_date!r}."
                )
            exec_price = _coerce_numeric(bar.get("open"))
            if exec_price is None or exec_price <= 0:
                raise ValueError(
                    f"Shadow fixed-order case {case.case_id!r} requires a positive open price for "
                    f"symbol={order.symbol!r} trade_date={trade_date!r}."
                )
            requested_quantity = float(state.remaining_quantity)
            requested_qty_int = int(state.remaining_quantity)
            bar_key = (order.symbol, trade_date)
            if bar_key not in bar_liquidity_remaining:
                initial_bar_liquidity = _resolve_fixed_order_bar_liquidity(
                    case=case,
                    bar_lookup=bar_lookup,
                    symbol=order.symbol,
                    execution_trade_date=trade_date,
                )
                if initial_bar_liquidity is not None:
                    bar_liquidity_remaining[bar_key] = initial_bar_liquidity
            remaining_bar_liquidity = bar_liquidity_remaining.get(bar_key)
            effective_qty_int = requested_qty_int
            volume_limited = False
            if remaining_bar_liquidity is not None:
                effective_qty_int = min(requested_qty_int, max(int(remaining_bar_liquidity), 0))
                volume_limited = effective_qty_int < requested_qty_int
            position_qty_before = broker.position_qty(order.symbol)

            if not _can_fixed_shadow_order_execute(order=order, exec_price=float(exec_price)):
                if _is_fixed_shadow_gtc_limit_order(order):
                    state.next_execution_index = _next_calendar_index(current_index, calendar_dates)
                    continue
                filled_quantity = 0.0
                order_status = "rejected"
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": order.order_id,
                        "stage": "execution",
                        "trade_date": order.trade_date,
                        "symbol": order.symbol,
                        "side": order.side.value,
                        "requested_quantity": requested_quantity,
                        "reason_code": "limit_not_reached",
                        "message": "Derived from repo-local fixed-order V1 bridge limit check.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "execution_trade_date": trade_date,
                            "filled_quantity": 0.0,
                            "unfilled_quantity": float(requested_quantity),
                            "max_volume_fraction": float(case.max_volume_fraction),
                        },
                    }
                )
                rejection_sequence += 1
                filled_quantity_by_order_id[order.order_id] = float(
                    filled_quantity_by_order_id.get(order.order_id, 0.0)
                )
                _remove_fixed_shadow_active_order(
                    order_id=order.order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                continue

            if order.side is ExecutionSide.BUY:
                broker_fill = broker.buy(
                    trade_date=trade_date,
                    stock_code=order.symbol,
                    price=exec_price,
                    qty=effective_qty_int,
                )
            elif order.side is ExecutionSide.SELL:
                broker_fill = broker.sell(
                    trade_date=trade_date,
                    stock_code=order.symbol,
                    price=exec_price,
                    qty=effective_qty_int,
                )
            else:
                raise ValueError(
                    f"Shadow fixed-order case {case.case_id!r} does not support side={order.side!r}."
                )

            filled_quantity = float(broker_fill.qty) if broker_fill is not None else 0.0
            if order.order_id not in scheduled_execution_trade_date_by_order_id:
                scheduled_execution_trade_date_by_order_id[order.order_id] = trade_date
            filled_quantity_by_order_id[order.order_id] = float(
                filled_quantity_by_order_id.get(order.order_id, 0.0) + filled_quantity
            )
            if remaining_bar_liquidity is not None:
                bar_liquidity_remaining[bar_key] = max(int(remaining_bar_liquidity) - int(round(filled_quantity)), 0)

            if broker_fill is not None and filled_quantity > 0:
                fills.append(
                    {
                        "fill_id": f"v1:fixed:{fill_sequence:04d}:fill",
                        "order_id": order.order_id,
                        "trade_date": trade_date,
                        "symbol": order.symbol,
                        "side": order.side.value,
                        "quantity": filled_quantity,
                        "price": float(broker_fill.price),
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "legacy_reason": order.reason,
                        },
                    }
                )
                fill_sequence += 1

            remaining_quantity_after = max(float(requested_quantity) - filled_quantity, 0.0)
            state.remaining_quantity = int(round(remaining_quantity_after))

            if _is_fixed_shadow_gtc_limit_order(order):
                if state.remaining_quantity > 0:
                    state.next_execution_index = _next_calendar_index(current_index, calendar_dates)
                else:
                    _remove_fixed_shadow_active_order(
                        order_id=order.order_id,
                        active_pending_orders=active_pending_orders,
                        active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                    )
            else:
                _remove_fixed_shadow_active_order(
                    order_id=order.order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )

            if filled_quantity < requested_quantity and order.tif is not TimeInForce.GTC:
                reason_code = (
                    "partial_fill_position_limit"
                    if order.side is ExecutionSide.SELL and position_qty_before < requested_qty_int and filled_quantity > 0
                    else "no_position"
                    if order.side is ExecutionSide.SELL and position_qty_before < requested_qty_int
                    else "partial_fill_volume_cap"
                    if volume_limited
                    else "partial_fill_cash_limit"
                    if order.side is ExecutionSide.BUY and filled_quantity > 0
                    else "insufficient_cash"
                    if order.side is ExecutionSide.BUY
                    else "partial_fill_position_limit"
                    if filled_quantity > 0
                    else "no_position"
                )
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": order.order_id,
                        "stage": "execution",
                        "trade_date": order.trade_date,
                        "symbol": order.symbol,
                        "side": order.side.value,
                        "requested_quantity": requested_quantity,
                        "reason_code": reason_code,
                        "message": "Derived from repo-local fixed-order V1 bridge execution result.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "execution_trade_date": trade_date,
                            "filled_quantity": filled_quantity,
                            "unfilled_quantity": float(requested_quantity - filled_quantity),
                            "max_volume_fraction": float(case.max_volume_fraction),
                        },
                    }
                )
                rejection_sequence += 1

        for order in orders_by_trade_date.get(trade_date, ()):
            if _is_fixed_shadow_modify_request(order):
                target_order_id = str(order.modify_target_order_id)
                target_lookup_status, target_order, target_state = _classify_fixed_shadow_control_target(
                    order=order,
                    target_order_id=target_order_id,
                    order_by_id=order_by_id,
                    active_pending_orders=active_pending_orders,
                )
                if target_lookup_status != "active_target":
                    if target_lookup_status == "inactive_target":
                        if _resolve_fixed_shadow_stale_lineage_root(
                            target_order_id=target_order_id,
                            active_pending_orders=active_pending_orders,
                            lineage_root_by_order_id=lineage_root_by_order_id,
                            active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                        ) is not None:
                            continue
                    reason_code = (
                        "incompatible_control_target"
                        if target_lookup_status == "incompatible_target"
                        else "invalid_control_target"
                    )
                    rejections.append(
                        _build_fixed_shadow_invalid_control_rejection(
                            rejection_sequence=rejection_sequence,
                            order=order,
                            target_order_id=target_order_id,
                            reason_code=reason_code,
                            target_lookup_status=target_lookup_status,
                            target_order=target_order,
                        )
                    )
                    rejection_sequence += 1
                    continue
                if target_state is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved modify target={target_order_id!r} "
                        "as active but no pending state was available."
                    )
                if target_order is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved modify target={target_order_id!r} "
                        "as active but no target order was available."
                    )
                filled_quantity_before_modify = _resolve_fixed_shadow_lineage_filled_quantity(
                    order_id=target_order_id,
                    lineage_root_by_order_id=lineage_root_by_order_id,
                    filled_quantity_by_order_id=filled_quantity_by_order_id,
                )
                requested_qty_int = _coerce_fixed_order_quantity(order.quantity, order_id=order.order_id)
                if requested_qty_int < filled_quantity_before_modify:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} modify request reduces quantity below already "
                        f"filled size. order_id={order.order_id!r} target={target_order_id!r}."
                    )
                target_state.requested_quantity = requested_qty_int
                target_state.remaining_quantity = max(requested_qty_int - filled_quantity_before_modify, 0)
                target_state.order = Order(
                    order_id=target_state.order.order_id,
                    trade_date=target_state.order.trade_date,
                    symbol=target_state.order.symbol,
                    side=target_state.order.side,
                    quantity=float(requested_qty_int),
                    order_type=target_state.order.order_type,
                    tif=target_state.order.tif,
                    limit_price=order.limit_price,
                    reason=target_state.order.reason,
                    metadata=dict(target_state.order.metadata),
                )
                events.append(
                    _build_fixed_shadow_event(
                        event_sequence=event_sequence,
                        order=order,
                        event_type="modify_acknowledged",
                        target_order_id=target_order_id,
                        extra_metadata={
                            "new_requested_quantity": float(requested_qty_int),
                            "new_limit_price": _coerce_numeric(order.limit_price),
                            "modify_priority_preserved": True,
                        },
                    )
                )
                event_sequence += 1
                continue

            if _is_fixed_shadow_replace_request(order):
                target_order_id = str(order.replace_target_order_id)
                target_lookup_status, target_order, target_state = _classify_fixed_shadow_control_target(
                    order=order,
                    target_order_id=target_order_id,
                    order_by_id=order_by_id,
                    active_pending_orders=active_pending_orders,
                )
                if target_lookup_status != "active_target":
                    if target_lookup_status == "inactive_target":
                        stale_lineage_root_order_id = _resolve_fixed_shadow_stale_lineage_root(
                            target_order_id=target_order_id,
                            active_pending_orders=active_pending_orders,
                            lineage_root_by_order_id=lineage_root_by_order_id,
                            active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                        )
                        if stale_lineage_root_order_id is not None:
                            lineage_root_by_order_id[order.order_id] = stale_lineage_root_order_id
                            continue
                    reason_code = (
                        "incompatible_control_target"
                        if target_lookup_status == "incompatible_target"
                        else "invalid_control_target"
                    )
                    rejections.append(
                        _build_fixed_shadow_invalid_control_rejection(
                            rejection_sequence=rejection_sequence,
                            order=order,
                            target_order_id=target_order_id,
                            reason_code=reason_code,
                            target_lookup_status=target_lookup_status,
                            target_order=target_order,
                        )
                    )
                    rejection_sequence += 1
                    continue
                if target_state is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved replace target={target_order_id!r} "
                        "as active but no pending state was available."
                    )
                if target_order is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved replace target={target_order_id!r} "
                        "as active but no target order was available."
                    )
                events.append(
                    _build_fixed_shadow_event(
                        event_sequence=event_sequence,
                        order=order,
                        event_type="replace_acknowledged",
                        target_order_id=target_order_id,
                    )
                )
                event_sequence += 1
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": target_state.order.order_id,
                        "stage": "execution",
                        "trade_date": target_state.order.trade_date,
                        "symbol": target_state.order.symbol,
                        "side": target_state.order.side.value,
                        "requested_quantity": float(target_state.requested_quantity),
                        "reason_code": "order_replaced",
                        "message": "Derived from repo-local fixed-order V1 bridge replace action.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "replacement_order_id": order.order_id,
                            "filled_quantity": float(
                                filled_quantity_by_order_id.get(target_state.order.order_id, 0.0)
                            ),
                            "unfilled_quantity": float(target_state.remaining_quantity),
                            "remaining_order_quantity": float(target_state.remaining_quantity),
                            "lineage_remaining_quantity": float(target_state.remaining_quantity),
                        },
                    }
                )
                rejection_sequence += 1
                _remove_fixed_shadow_active_order(
                    order_id=target_order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                _activate_fixed_shadow_pending_state(
                    state=_build_fixed_shadow_pending_state(
                        case=case,
                        order=order,
                        current_index=current_index,
                        calendar_dates=calendar_dates,
                        scheduled_execution_trade_date_by_order_id=scheduled_execution_trade_date_by_order_id,
                        lineage_root_order_id=target_state.lineage_root_order_id,
                    ),
                    active_pending_orders=active_pending_orders,
                    lineage_root_by_order_id=lineage_root_by_order_id,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                continue

            if _is_fixed_shadow_cancel_request(order):
                target_order_id = str(order.cancel_target_order_id)
                target_lookup_status, target_order, target_state = _classify_fixed_shadow_control_target(
                    order=order,
                    target_order_id=target_order_id,
                    order_by_id=order_by_id,
                    active_pending_orders=active_pending_orders,
                )
                if target_lookup_status != "active_target":
                    if target_lookup_status == "inactive_target":
                        if _resolve_fixed_shadow_stale_lineage_root(
                            target_order_id=target_order_id,
                            active_pending_orders=active_pending_orders,
                            lineage_root_by_order_id=lineage_root_by_order_id,
                            active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                        ) is not None:
                            continue
                    reason_code = (
                        "incompatible_control_target"
                        if target_lookup_status == "incompatible_target"
                        else "invalid_control_target"
                    )
                    rejections.append(
                        _build_fixed_shadow_invalid_control_rejection(
                            rejection_sequence=rejection_sequence,
                            order=order,
                            target_order_id=target_order_id,
                            reason_code=reason_code,
                            target_lookup_status=target_lookup_status,
                            target_order=target_order,
                        )
                    )
                    rejection_sequence += 1
                    continue
                if target_state is None:
                    raise ValueError(
                        f"Shadow fixed-order case {case.case_id!r} resolved cancel target={target_order_id!r} "
                        "as active but no pending state was available."
                    )
                events.append(
                    _build_fixed_shadow_event(
                        event_sequence=event_sequence,
                        order=order,
                        event_type="cancel_acknowledged",
                        target_order_id=target_order_id,
                    )
                )
                event_sequence += 1
                rejections.append(
                    {
                        "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                        "order_id": target_state.order.order_id,
                        "stage": "execution",
                        "trade_date": target_state.order.trade_date,
                        "symbol": target_state.order.symbol,
                        "side": target_state.order.side.value,
                        "requested_quantity": float(target_state.requested_quantity),
                        "reason_code": "order_cancelled",
                        "message": "Derived from repo-local fixed-order V1 bridge cancel action.",
                        "metadata": {
                            "source": "repo_local_v1_fixed_order_bridge",
                            "cancel_order_id": order.order_id,
                            "filled_quantity": float(
                                filled_quantity_by_order_id.get(target_state.order.order_id, 0.0)
                            ),
                            "unfilled_quantity": float(target_state.remaining_quantity),
                            "remaining_order_quantity": float(target_state.remaining_quantity),
                        },
                    }
                )
                rejection_sequence += 1
                _remove_fixed_shadow_active_order(
                    order_id=target_order_id,
                    active_pending_orders=active_pending_orders,
                    active_order_id_by_lineage_root=active_order_id_by_lineage_root,
                )
                continue

            _activate_fixed_shadow_pending_state(
                state=_build_fixed_shadow_pending_state(
                    case=case,
                    order=order,
                    current_index=current_index,
                    calendar_dates=calendar_dates,
                    scheduled_execution_trade_date_by_order_id=scheduled_execution_trade_date_by_order_id,
                ),
                active_pending_orders=active_pending_orders,
                lineage_root_by_order_id=lineage_root_by_order_id,
                active_order_id_by_lineage_root=active_order_id_by_lineage_root,
            )

        close_price_map: dict[str, float] = {}
        for symbol in case.symbols:
            bar = bar_lookup.get((symbol, trade_date))
            if bar is None:
                continue
            close_price = _coerce_numeric(bar.get("close"))
            if close_price is None:
                close_price = _coerce_numeric(bar.get("open"))
            if close_price is None:
                continue
            close_price_map[symbol] = close_price

        equity = float(broker.mark_to_market(close_price_map, trade_date=trade_date))
        market_value_long = float(
            math.fsum(
                float(position.qty) * float(position.last_price)
                for position in broker.positions.values()
                if position.qty > 0 and position.last_price is not None
            )
        )
        daily_return = (
            None
            if previous_equity is None or math.isclose(previous_equity, 0.0, abs_tol=1e-12)
            else float(equity / previous_equity - 1.0)
        )
        curve.append(
            {
                "trade_date": trade_date,
                "equity": equity,
                "position": None,
                "daily_return": daily_return,
            }
        )
        ledger.append(
            {
                "trade_date": trade_date,
                "equity": equity,
                "cash": float(broker.cash),
                "market_value_long": market_value_long,
                "position": None,
            }
        )
        previous_equity = equity

    for state in sorted(active_pending_orders.values(), key=_fixed_shadow_pending_sort_key):
        if state.remaining_quantity <= 0 or state.order.tif is not TimeInForce.GTC:
            continue
        rejections.append(
            {
                "rejection_id": f"v1:fixed:{rejection_sequence:04d}:rejection",
                "order_id": state.order.order_id,
                "stage": "execution",
                "trade_date": state.order.trade_date,
                "symbol": state.order.symbol,
                "side": state.order.side.value,
                "requested_quantity": float(state.requested_quantity),
                "reason_code": "gtc_expired",
                "message": "Derived from repo-local fixed-order V1 bridge run-end cleanup.",
                "metadata": {
                    "source": "repo_local_v1_fixed_order_bridge",
                    "filled_quantity": float(filled_quantity_by_order_id.get(state.order.order_id, 0.0)),
                    "unfilled_quantity": float(state.remaining_quantity),
                    "remaining_order_quantity": float(state.remaining_quantity),
                },
            }
        )
        rejection_sequence += 1

    orders: list[dict[str, Any]] = []
    rejections = sorted(
        rejections,
        key=lambda row: (
            str(row.get("order_id") or ""),
            str(row.get("trade_date") or ""),
            str(row.get("rejection_id") or ""),
        ),
    )
    rejection_reason_codes_by_order_id: dict[str, list[str]] = {}
    for rejection in rejections:
        order_id = str(rejection.get("order_id") or "")
        if not order_id:
            continue
        rejection_reason_codes_by_order_id.setdefault(order_id, []).append(str(rejection.get("reason_code") or ""))

    for order in _sorted_fixed_orders(case):
        requested_quantity = float(order.quantity)
        filled_quantity = float(filled_quantity_by_order_id.get(order.order_id, 0.0))
        order_rejection_codes = rejection_reason_codes_by_order_id.get(order.order_id, ())
        if math.isclose(filled_quantity, requested_quantity, abs_tol=1e-12):
            order_status = "filled"
        elif filled_quantity > 0:
            order_status = "partially_filled"
        elif order_rejection_codes:
            order_status = "rejected"
        else:
            order_status = "pending"
        orders.append(
            {
                "order_id": order.order_id,
                "trade_date": order.trade_date,
                "symbol": order.symbol,
                "side": order.side.value,
                "quantity": requested_quantity,
                "requested_quantity": requested_quantity,
                "filled_quantity": filled_quantity,
                "status": order_status,
                "order_type": order.order_type.value,
                "tif": order.tif.value,
                "reason": order.reason,
                "metadata": {
                    "source": "repo_local_v1_fixed_order_bridge",
                    "execution_trade_date": scheduled_execution_trade_date_by_order_id.get(order.order_id),
                    "order_sequence": _coerce_int(order.metadata.get("order_sequence")) or 0,
                    "max_volume_fraction": float(case.max_volume_fraction),
                    "rejection_reason_codes": tuple(order_rejection_codes),
                },
            }
        )

    end_equity = float(curve[-1]["equity"]) if curve else float(case.initial_capital)
    return {
        "engine": "v1",
        "summary": {
            "total_return": _compute_total_return(end_equity=end_equity, initial_capital=case.initial_capital),
            "end_equity": end_equity,
            "max_drawdown": _compute_curve_max_drawdown(curve),
            "trade_count": int(len(fills)),
            "win_rate": None,
            "curve_point_count": int(len(curve)),
        },
        "metrics": {
            "source": "repo_local_v1_fixed_order_bridge",
            "order_count": int(len(orders)),
            "fill_count": int(len(fills)),
            "event_count": int(len(events)),
            "rejection_count": int(len(rejections)),
        },
        "trades": [],
        "curve": curve,
        "orders": orders,
        "fills": fills,
        "events": events,
        "rejections": rejections,
        "ledger": ledger,
    }


def _run_v1_broker_case(*, case: ShadowCase) -> dict[str, Any]:
    _ensure_repo_root_on_sys_path()
    from backtest.broker.runner import run_broker_portfolio

    signal_df = _build_shadow_signal_df(case)
    market_data = _build_shadow_market_data(case)
    result = run_broker_portfolio(
        signal_df,
        list(pd.DatetimeIndex(market_data.calendar.trade_dates)),
        price_frames=_build_shadow_broker_price_frames(case, signal_df=signal_df),
        logger=None,
        cfg=_build_v1_broker_cfg(case),
        spec=_build_v1_broker_spec(case),
        execution_policy=_build_v1_broker_execution_policy(),
    )
    curve_records = _serialize_v1_curve(result.merged_df)
    trade_records = _frame_to_records(result.fills_df)
    orders = _serialize_v1_broker_orders(result.orders_df)
    fills = _serialize_v1_broker_fills(result.fills_df)
    ledger = _derive_v1_broker_ledger(result.merged_df)
    end_equity = float(curve_records[-1]["equity"]) if curve_records else float(case.initial_capital)
    return {
        "engine": "v1",
        "summary": {
            "total_return": _compute_total_return(end_equity=end_equity, initial_capital=case.initial_capital),
            "end_equity": end_equity,
            "max_drawdown": _compute_curve_max_drawdown(curve_records),
            "trade_count": int(len(fills)),
            "win_rate": None,
            "curve_point_count": int(len(curve_records)),
        },
        "metrics": {
            "source": "repo_local_v1_broker_bridge",
            "order_count": int(len(orders)),
            "fill_count": int(len(fills)),
        },
        "trades": trade_records,
        "curve": curve_records,
        "orders": orders,
        "fills": fills,
        "events": [],
        "rejections": [],
        "ledger": ledger,
    }


def _build_v1_broker_cfg(case: ShadowCase) -> Any:
    return SimpleNamespace(
        run=SimpleNamespace(
            fast_pipeline=True,
            allow_missing_stock_data=False,
            topn_candidate_factor=1.0,
        ),
        paths=SimpleNamespace(
            signal_data=PROJECT_ROOT / ".tmp_shadow_signal_data",
        ),
        portfolio=SimpleNamespace(
            initial_capital=float(case.initial_capital),
            lot_size=1,
            allow_partial_fill=True,
            cash_buffer_pct=0.0,
            position_size_method="equal",
            max_positions=int(case.top_n),
            max_single_position_pct=1.0,
            max_gross_exposure=1.0,
        ),
        transaction_cost=SimpleNamespace(
            enable=False,
            commission_rate=0.0,
            min_commission=0.0,
            stamp_duty_rate=0.0,
            slippage_bps=0.0,
            include_buy_commission=True,
            include_sell_commission=True,
        ),
        trade_constraints=SimpleNamespace(
            enable_no_trade_day=False,
            enable_limit=False,
            limit_up_pct=0.098,
            limit_down_pct=0.098,
            enable_volume_limit=False,
            max_participation_rate=1.0,
            require_next_bar=False,
        ),
    )


def _build_v1_broker_spec(case: ShadowCase) -> Any:
    return SimpleNamespace(
        sort_spec=[("score", False)],
        portfolio_num_j=1,
        portfolio_num_i=int(case.top_n),
    )


def _build_v1_broker_execution_policy() -> Any:
    return SimpleNamespace(
        buy_timing="next_open",
        sell_timing="next_open",
        shift_t1_sell=False,
        allow_intraday=False,
    )


def _serialize_v1_broker_orders(orders_df: pd.DataFrame) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []
    for row in orders_df.to_dict(orient="records"):
        quantity = _coerce_numeric(row.get("qty"))
        status = str(row.get("status") or "filled").strip().lower() or "filled"
        orders.append(
            {
                "order_id": row.get("order_id"),
                "trade_date": _coerce_trade_date(row.get("trade_date")),
                "symbol": _to_jsonable(row.get("stock_code")),
                "side": _to_jsonable(row.get("side")),
                "quantity": quantity,
                "requested_quantity": quantity,
                "filled_quantity": quantity if status == "filled" else 0.0,
                "status": status,
                "order_type": "market",
                "tif": "day",
                "reason": "repo_local_v1_broker_bridge",
                "metadata": {
                    "legacy_reason": _to_jsonable(row.get("reason")),
                    "source": "repo_local_v1_broker_bridge",
                },
            }
        )
    return orders


def _serialize_v1_broker_fills(fills_df: pd.DataFrame) -> list[dict[str, Any]]:
    fills: list[dict[str, Any]] = []
    for fill_index, row in enumerate(fills_df.to_dict(orient="records"), start=1):
        fills.append(
            {
                "fill_id": f"v1:broker:{fill_index:04d}:fill",
                "order_id": row.get("order_id"),
                "trade_date": _coerce_trade_date(row.get("trade_date")),
                "symbol": _to_jsonable(row.get("stock_code")),
                "side": _to_jsonable(row.get("side")),
                "quantity": _coerce_numeric(row.get("qty")),
                "price": _coerce_numeric(row.get("price")),
                "metadata": {
                    "source": "repo_local_v1_broker_bridge",
                    "legacy_note": _to_jsonable(row.get("note")),
                },
            }
        )
    return fills


def _derive_v1_broker_ledger(merged_df: pd.DataFrame) -> list[dict[str, Any]]:
    ledger: list[dict[str, Any]] = []
    for row in merged_df.to_dict(orient="records"):
        ledger.append(
            {
                "trade_date": _coerce_trade_date(row.get("trade_date")),
                "equity": _coerce_numeric(row.get("equity")) or 0.0,
                "cash": _coerce_numeric(row.get("cash")) or 0.0,
                "market_value_long": _coerce_numeric(row.get("position_value")) or 0.0,
                "position": None,
            }
        )
    return ledger


def _compute_curve_max_drawdown(curve_records: Sequence[Mapping[str, Any]]) -> float:
    peak: float | None = None
    max_drawdown = 0.0
    for row in curve_records:
        equity = _coerce_numeric(row.get("equity"))
        if equity is None:
            continue
        peak = equity if peak is None else max(peak, equity)
        if math.isclose(float(peak), 0.0, abs_tol=1e-12):
            continue
        drawdown = float(equity / peak - 1.0)
        max_drawdown = min(max_drawdown, drawdown)
    return float(max_drawdown)


def _compute_total_return(*, end_equity: float, initial_capital: float) -> float:
    if math.isclose(float(initial_capital), 0.0, abs_tol=1e-12):
        return 0.0
    return float(float(end_equity) / float(initial_capital) - 1.0)


def _run_v2_case(*, case: ShadowCase) -> dict[str, Any]:
    result = run_backtest_v2(_build_v2_request(case=case))
    curve_records = [_to_jsonable(row) for row in result.diagnostics.get("curve", ())]
    assess = dict(result.diagnostics.get("assess", {}))
    return {
        "engine": "v2",
        "summary": {
            "total_return": _coerce_numeric(assess.get("total_return")),
            "end_equity": _coerce_numeric(assess.get("end_equity")),
            "max_drawdown": _coerce_numeric(assess.get("max_drawdown")),
            "order_count": int(len(result.orders)),
            "fill_count": int(len(result.fills)),
            "event_count": int(len(result.events)),
            "rejection_count": int(len(result.rejections)),
            "curve_point_count": int(len(curve_records)),
        },
        "assess": _to_jsonable(assess),
        "orders": [_to_jsonable(order) for order in result.orders],
        "fills": [_to_jsonable(fill) for fill in result.fills],
        "events": [_to_jsonable(event) for event in result.events],
        "rejections": [_to_jsonable(rejection) for rejection in result.rejections],
        "ledger": [_to_jsonable(snapshot) for snapshot in result.ledger],
        "curve": curve_records,
        "execution_replay": [_to_jsonable(row) for row in result.diagnostics.get("execution_replay", ())],
        "broker_report": [_to_jsonable(row) for row in result.diagnostics.get("broker_report", ())],
    }


def _build_v2_request(*, case: ShadowCase) -> EngineRequest:
    run_spec = _build_shadow_run_spec(case)
    market_data = _build_shadow_market_data(case)
    strategy = (
        _EmptyLegacyStrategy()
        if case.uses_fixed_orders
        else _build_shadow_signal_adapter(case)
    )
    portfolio_policy = (
        _FixedOrdersPortfolioPolicy(orders=_sorted_fixed_orders(case))
        if case.uses_fixed_orders
        else (
            SignalPassthroughPortfolioPolicy()
            if case.portfolio_policy_mode == "signal_passthrough"
            else TopNEqualWeightPortfolioPolicy(top_n=case.top_n, lot_size=1)
        )
    )

    return EngineRequest(
        run_spec=run_spec,
        strategy=strategy,
        market_data=market_data,
        portfolio_policy=portfolio_policy,
        execution_policy=LongOnlyNextOpenExecutionPolicy(
            lot_size=1,
            max_volume_fraction=case.max_volume_fraction,
        ),
        accounting_policy=LongOnlyAccountingPolicy(),
        analytics_policy=DefaultAnalyticsPolicy(),
    )


def _build_shadow_diff(
    *,
    case: ShadowCase,
    v1_result: Mapping[str, Any] | None,
    v2_result: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if v1_result is None or v2_result is None:
        raise ValueError("v2_shadow diff requires both v1_result and v2_result.")

    summary_checks = [
        _compare_scalar(
            field="total_return",
            v1_value=v1_result["summary"].get("total_return"),
            v2_value=v2_result["summary"].get("total_return"),
            comparison_type=case.comparison_type,
            explanation="Compare normalized total return from the shared fixed slice.",
        ),
        _compare_scalar(
            field="end_equity",
            v1_value=v1_result["summary"].get("end_equity"),
            v2_value=v2_result["summary"].get("end_equity"),
            comparison_type=case.comparison_type,
            explanation="Compare final equity on the shared fixed slice.",
        ),
        _compare_scalar(
            field="max_drawdown",
            v1_value=v1_result["summary"].get("max_drawdown"),
            v2_value=v2_result["summary"].get("max_drawdown"),
            comparison_type=case.comparison_type,
            explanation="Compare drawdown summary from the same input window.",
        ),
    ]
    curve_section = _compare_curve_section(
        comparison_type=case.comparison_type,
        v1_curve=v1_result.get("curve", ()),
        v2_curve=v2_result.get("curve", ()),
    )
    sections = {
        "summary": {
            "category": _dominant_category(summary_checks),
            "status": _section_status(summary_checks),
            "checks": summary_checks,
        },
        "orders": _compare_record_sequence_section(
            section_name="orders",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("orders", ()),
            v2_records=v2_result.get("orders", ()),
            field_paths=(
                "side",
                "quantity",
                "order_type",
                "tif",
            ),
            explanation="Compare the minimal repo-local broker-order facts bridged from the fixed V1 slice.",
        ),
        "fills": _compare_record_sequence_section(
            section_name="fills",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("fills", ()),
            v2_records=v2_result.get("fills", ()),
            field_paths=(
                "side",
                "quantity",
                "price",
            ),
            explanation="Compare the minimal bridged fill facts from V1 against V2 execution fills.",
        ),
        "events": _compare_record_sequence_section(
            section_name="events",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("events", ()),
            v2_records=v2_result.get("events", ()),
            field_paths=(
                "event_type",
                "order_id",
                "metadata.target_order_id",
                "metadata.new_requested_quantity",
                "metadata.new_limit_price",
                "metadata.modify_priority_preserved",
            ),
            explanation="Compare the minimal control-event facts bridged from the fixed V1 slice against V2.",
        ),
        "rejections": _compare_record_sequence_section(
            section_name="rejections",
            comparison_type=case.comparison_type,
            v1_records=_sort_shadow_rejections_for_diff(v1_result.get("rejections", ())),
            v2_records=_sort_shadow_rejections_for_diff(v2_result.get("rejections", ())),
            field_paths=("reason_code",),
            explanation="Compare structured rejection counts and reason codes when the fixed slice emits them.",
        ),
        "ledger": _compare_record_sequence_section(
            section_name="ledger",
            comparison_type=case.comparison_type,
            v1_records=v1_result.get("ledger", ()),
            v2_records=v2_result.get("ledger", ()),
            field_paths=(
                "trade_date",
                "equity",
            ),
            explanation="Compare the minimal bridged daily ledger snapshots needed for fixed-case shadow diagnostics.",
        ),
        "curve": curve_section,
    }
    intentional_divergence_explanation = _build_intentional_divergence_explanation(
        case=case,
        v2_result=v2_result,
    )
    unexpected_diff_count = sum(
        1
        for section in sections.values()
        for check in section.get("checks", ())
        if check["category"] == "bug" and check["status"] == "different"
    )
    unexpected_diff_count += sum(
        1
        for check in intentional_divergence_explanation.get("checks", ())
        if check["category"] == "bug" and check["status"] == "different"
    )
    return {
        "case_id": case.case_id,
        "comparison_type": case.comparison_type,
        "unexpected_diff_count": int(unexpected_diff_count),
        "intentional_divergence_explanation": intentional_divergence_explanation or None,
        "sections": sections,
    }


def _compare_curve_section(
    *,
    comparison_type: str,
    v1_curve: Sequence[Mapping[str, Any]],
    v2_curve: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(
        _compare_scalar(
            field="curve_length",
            v1_value=len(v1_curve),
            v2_value=len(v2_curve),
            comparison_type=comparison_type,
            explanation="Compare the number of curve points emitted for the fixed slice.",
        )
    )
    min_length = min(len(v1_curve), len(v2_curve))
    for index in range(min_length):
        checks.append(
            _compare_scalar(
                field=f"curve[{index}].trade_date",
                v1_value=v1_curve[index].get("trade_date"),
                v2_value=v2_curve[index].get("trade_date"),
                comparison_type=comparison_type,
                explanation="Compare aligned trade_date values on the equity curve.",
            )
        )
        checks.append(
            _compare_scalar(
                field=f"curve[{index}].equity",
                v1_value=v1_curve[index].get("equity"),
                v2_value=v2_curve[index].get("equity"),
                comparison_type=comparison_type,
                explanation="Compare aligned equity values on the curve.",
            )
        )
    return {
        "category": _dominant_category(checks),
        "status": _section_status(checks),
        "checks": checks,
    }


def _sort_shadow_rejections_for_diff(records: Sequence[Mapping[str, Any]]) -> tuple[Mapping[str, Any], ...]:
    return tuple(
        sorted(
            records,
            key=lambda row: (
                str(row.get("reason_code") or ""),
                str(row.get("order_id") or ""),
                str(row.get("trade_date") or ""),
                str(row.get("rejection_id") or ""),
            ),
        )
    )


def _compare_record_sequence_section(
    *,
    section_name: str,
    comparison_type: str,
    v1_records: Sequence[Mapping[str, Any]],
    v2_records: Sequence[Mapping[str, Any]],
    field_paths: Sequence[str],
    explanation: str,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append(
        _compare_scalar(
            field=f"{section_name}_length",
            v1_value=len(v1_records),
            v2_value=len(v2_records),
            comparison_type=comparison_type,
            explanation=f"{explanation} Compare record count first.",
        )
    )
    min_length = min(len(v1_records), len(v2_records))
    for index in range(min_length):
        for field_path in field_paths:
            checks.append(
                _compare_scalar(
                    field=f"{section_name}[{index}].{field_path}",
                    v1_value=_resolve_path(v1_records[index], field_path),
                    v2_value=_resolve_path(v2_records[index], field_path),
                    comparison_type=comparison_type,
                    explanation=explanation,
                )
            )
    return {
        "category": _dominant_category(checks),
        "status": _section_status(checks),
        "checks": checks,
    }


def _compare_scalar(
    *,
    field: str,
    v1_value: Any,
    v2_value: Any,
    comparison_type: str,
    explanation: str,
) -> dict[str, Any]:
    same = _values_match(v1_value, v2_value)
    category = comparison_type if same else ("bug" if comparison_type == "expected_parity" else "intentional_divergence")
    return {
        "field": field,
        "category": category,
        "status": "match" if same else "different",
        "v1": _to_jsonable(v1_value),
        "v2": _to_jsonable(v2_value),
        "explanation": explanation,
    }


def _build_case_expectation_manifest(case: ShadowCase) -> dict[str, Any] | None:
    if case.expectation is None:
        return None
    return {
        "reason_code": case.expectation.reason_code,
        "summary": case.expectation.summary,
        "evidence_checks": [_to_jsonable(check) for check in case.expectation.evidence_checks],
    }


def _build_case_coverage_manifest(case: ShadowCase) -> dict[str, str]:
    return {
        "legacy_surface": case.legacy_surface,
        "portfolio_shape": case.portfolio_shape,
        "trade_pattern": case.trade_pattern,
        "orderbook_shape": case.orderbook_shape,
        "cash_shape": case.cash_shape,
    }


def _build_shadow_suite_manifest(
    *,
    case_ids: Sequence[str],
    engine_mode: str,
    output_root: Path,
    runs: Sequence[ShadowRunArtifacts],
) -> dict[str, Any]:
    case_status_counts: Counter[str] = Counter()
    comparison_status_counts: Counter[str] = Counter()
    intentional_divergence_status_counts: Counter[str] = Counter()
    intentional_divergence_reason_counts: Counter[str] = Counter()
    bridge_gap_reason_counts: Counter[str] = Counter()
    comparison_type_counts: Counter[str] = Counter()
    unsupported_section_counts: Counter[str] = Counter()
    coverage_counts: dict[str, Counter[str]] = {axis: Counter() for axis in COVERAGE_AXES}
    cash_runtime_contract_counts: Counter[str] = Counter()
    cash_runtime_contract_focus_counts: Counter[str] = Counter()
    cash_runtime_contract_case_count = 0
    portfolio_runtime_contract_counts: Counter[str] = Counter()
    portfolio_runtime_contract_focus_counts: Counter[str] = Counter()
    portfolio_runtime_contract_case_count = 0
    ledger_runtime_contract_counts: Counter[str] = Counter()
    ledger_runtime_contract_focus_counts: Counter[str] = Counter()
    ledger_runtime_contract_case_count = 0
    execution_runtime_contract_counts: Counter[str] = Counter()
    execution_runtime_contract_focus_counts: Counter[str] = Counter()
    execution_runtime_contract_case_count = 0
    control_runtime_contract_counts: Counter[str] = Counter()
    control_runtime_contract_focus_counts: Counter[str] = Counter()
    control_runtime_contract_case_count = 0
    runtime_contract_counts: Counter[str] = Counter()
    runtime_contract_focus_counts: Counter[str] = Counter()
    runtime_contract_case_count = 0
    replace_gate_contract_counts: Counter[str] = Counter()
    replace_gate_contract_focus_counts: Counter[str] = Counter()
    replace_gate_contract_case_count = 0
    exact_order_cash_runtime_contract_counts: Counter[str] = Counter()
    exact_order_cash_runtime_contract_focus_counts: Counter[str] = Counter()
    exact_order_cash_runtime_contract_case_count = 0
    exact_order_portfolio_runtime_contract_counts: Counter[str] = Counter()
    exact_order_portfolio_runtime_contract_focus_counts: Counter[str] = Counter()
    exact_order_portfolio_runtime_contract_case_count = 0
    exact_order_execution_runtime_contract_counts: Counter[str] = Counter()
    exact_order_execution_runtime_contract_focus_counts: Counter[str] = Counter()
    exact_order_execution_runtime_contract_case_count = 0
    exact_order_bridge_contract_counts: Counter[str] = Counter()
    exact_order_bridge_contract_focus_counts: Counter[str] = Counter()
    exact_order_bridge_contract_case_count = 0
    exact_order_multi_order_contract_counts: Counter[str] = Counter()
    exact_order_multi_order_contract_focus_counts: Counter[str] = Counter()
    exact_order_multi_order_contract_case_count = 0
    unexpected_diff_total = 0
    unexpected_diff_case_count = 0
    case_rows: list[dict[str, Any]] = []

    for artifacts in runs:
        case = artifacts.case
        coverage = _build_case_coverage_manifest(case)
        cash_runtime_contract = _build_case_cash_runtime_contract_manifest(case)
        portfolio_runtime_contract = _build_case_portfolio_runtime_contract_manifest(case)
        ledger_runtime_contract = _build_case_ledger_runtime_contract_manifest(case)
        execution_runtime_contract = _build_case_execution_runtime_contract_manifest(case)
        control_runtime_contract = _build_case_control_runtime_contract_manifest(case)
        runtime_contract = _build_case_runtime_contract_manifest(case)
        replace_gate_contract = _build_case_replace_gate_contract_manifest(case)
        exact_order_cash_runtime_contract = _build_case_exact_order_cash_runtime_contract_manifest(case)
        exact_order_portfolio_runtime_contract = _build_case_exact_order_portfolio_runtime_contract_manifest(case)
        exact_order_execution_runtime_contract = _build_case_exact_order_execution_runtime_contract_manifest(case)
        exact_order_bridge_contract = _build_case_exact_order_bridge_contract_manifest(case)
        exact_order_multi_order_contract = _build_case_exact_order_multi_order_contract_manifest(case)
        case_status = _build_suite_case_status(artifacts)
        comparison_status = _build_suite_comparison_status(artifacts)
        intentional_divergence_status = _build_suite_intentional_divergence_status(artifacts)
        unsupported_reason_codes = _build_suite_unsupported_reason_codes(artifacts.shadow_diff)
        unexpected_bug_checks = _build_suite_unexpected_bug_checks(artifacts.shadow_diff)

        comparison_type_counts[case.comparison_type] += 1
        case_status_counts[case_status] += 1
        comparison_status_counts[comparison_status] += 1
        intentional_divergence_status_counts[intentional_divergence_status] += 1
        for axis in COVERAGE_AXES:
            coverage_counts[axis][coverage[axis]] += 1
        if case.expectation is not None:
            intentional_divergence_reason_counts[case.expectation.reason_code] += 1
        if cash_runtime_contract["kind"] != "not_applicable":
            cash_runtime_contract_case_count += 1
            cash_runtime_contract_counts[str(cash_runtime_contract["kind"])] += 1
            cash_runtime_contract_focus_counts[str(cash_runtime_contract["focus"])] += 1
        if portfolio_runtime_contract["kind"] != "not_applicable":
            portfolio_runtime_contract_case_count += 1
            portfolio_runtime_contract_counts[str(portfolio_runtime_contract["kind"])] += 1
            portfolio_runtime_contract_focus_counts[str(portfolio_runtime_contract["focus"])] += 1
        if ledger_runtime_contract["kind"] != "not_applicable":
            ledger_runtime_contract_case_count += 1
            ledger_runtime_contract_counts[str(ledger_runtime_contract["kind"])] += 1
            ledger_runtime_contract_focus_counts[str(ledger_runtime_contract["focus"])] += 1
        if execution_runtime_contract["kind"] != "not_applicable":
            execution_runtime_contract_case_count += 1
            execution_runtime_contract_counts[str(execution_runtime_contract["kind"])] += 1
            execution_runtime_contract_focus_counts[str(execution_runtime_contract["focus"])] += 1
        if control_runtime_contract["kind"] != "not_applicable":
            control_runtime_contract_case_count += 1
            control_runtime_contract_counts[str(control_runtime_contract["kind"])] += 1
            control_runtime_contract_focus_counts[str(control_runtime_contract["focus"])] += 1
        if runtime_contract["kind"] != "not_applicable":
            runtime_contract_case_count += 1
            runtime_contract_counts[str(runtime_contract["kind"])] += 1
            runtime_contract_focus_counts[str(runtime_contract["focus"])] += 1
        if replace_gate_contract["kind"] != "not_applicable":
            replace_gate_contract_case_count += 1
            replace_gate_contract_counts[str(replace_gate_contract["kind"])] += 1
            replace_gate_contract_focus_counts[str(replace_gate_contract["focus"])] += 1
        if exact_order_cash_runtime_contract["kind"] != "not_applicable":
            exact_order_cash_runtime_contract_case_count += 1
            exact_order_cash_runtime_contract_counts[str(exact_order_cash_runtime_contract["kind"])] += 1
            exact_order_cash_runtime_contract_focus_counts[str(exact_order_cash_runtime_contract["focus"])] += 1
        if exact_order_portfolio_runtime_contract["kind"] != "not_applicable":
            exact_order_portfolio_runtime_contract_case_count += 1
            exact_order_portfolio_runtime_contract_counts[str(exact_order_portfolio_runtime_contract["kind"])] += 1
            exact_order_portfolio_runtime_contract_focus_counts[
                str(exact_order_portfolio_runtime_contract["focus"])
            ] += 1
        if exact_order_execution_runtime_contract["kind"] != "not_applicable":
            exact_order_execution_runtime_contract_case_count += 1
            exact_order_execution_runtime_contract_counts[
                str(exact_order_execution_runtime_contract["kind"])
            ] += 1
            exact_order_execution_runtime_contract_focus_counts[
                str(exact_order_execution_runtime_contract["focus"])
            ] += 1
        if exact_order_bridge_contract["kind"] != "not_applicable":
            exact_order_bridge_contract_case_count += 1
            exact_order_bridge_contract_counts[str(exact_order_bridge_contract["kind"])] += 1
            exact_order_bridge_contract_focus_counts[str(exact_order_bridge_contract["focus"])] += 1
        if exact_order_multi_order_contract["kind"] != "not_applicable":
            exact_order_multi_order_contract_case_count += 1
            exact_order_multi_order_contract_counts[str(exact_order_multi_order_contract["kind"])] += 1
            exact_order_multi_order_contract_focus_counts[str(exact_order_multi_order_contract["focus"])] += 1

        unexpected_diff_count = (
            int(artifacts.shadow_diff["unexpected_diff_count"])
            if artifacts.shadow_diff is not None
            else 0
        )
        unexpected_diff_total += unexpected_diff_count
        if unexpected_diff_count > 0:
            unexpected_diff_case_count += 1

        unsupported_sections = []
        if artifacts.shadow_diff is not None:
            unsupported_sections = sorted(
                (
                    section_name
                    for section_name, section in artifacts.shadow_diff["sections"].items()
                    if section.get("category") == "not_yet_supported"
                ),
                key=str.casefold,
            )
            unsupported_section_counts.update(unsupported_sections)
            bridge_gap_reason_counts.update(unsupported_reason_codes.values())

        case_rows.append(
            {
                "case_id": case.case_id,
                "case_status": case_status,
                "comparison_status": comparison_status,
                "comparison_type": case.comparison_type,
                "intentional_divergence_status": intentional_divergence_status,
                "coverage": coverage,
                "cash_runtime_contract": cash_runtime_contract,
                "portfolio_runtime_contract": portfolio_runtime_contract,
                "ledger_runtime_contract": ledger_runtime_contract,
                "execution_runtime_contract": execution_runtime_contract,
                "control_runtime_contract": control_runtime_contract,
                "runtime_contract": runtime_contract,
                "replace_gate_contract": replace_gate_contract,
                "exact_order_cash_runtime_contract": exact_order_cash_runtime_contract,
                "exact_order_portfolio_runtime_contract": exact_order_portfolio_runtime_contract,
                "exact_order_execution_runtime_contract": exact_order_execution_runtime_contract,
                "exact_order_bridge_contract": exact_order_bridge_contract,
                "exact_order_multi_order_contract": exact_order_multi_order_contract,
                "unexpected_diff_count": unexpected_diff_count,
                "intentional_divergence_reason_code": (
                    case.expectation.reason_code if case.expectation is not None else None
                ),
                "unsupported_sections": unsupported_sections,
                "unsupported_reason_codes": unsupported_reason_codes,
                "unexpected_bug_checks": unexpected_bug_checks,
                "artifacts": {
                    "case_manifest": _relative_manifest_path(
                        artifacts.output_dir / "case_manifest.json",
                        root=output_root,
                    ),
                    "v1_result": (
                        _relative_manifest_path(artifacts.output_dir / "v1_result.json", root=output_root)
                        if artifacts.v1_result is not None
                        else None
                    ),
                    "v2_result": (
                        _relative_manifest_path(artifacts.output_dir / "v2_result.json", root=output_root)
                        if artifacts.v2_result is not None
                        else None
                    ),
                    "shadow_diff": (
                        _relative_manifest_path(artifacts.output_dir / "shadow_diff.json", root=output_root)
                        if artifacts.shadow_diff is not None
                        else None
                    ),
                },
            }
        )

    summary = {
        "case_count": int(len(runs)),
        "case_status_counts": _sorted_counter_dict(case_status_counts),
        "comparison_status_counts": _sorted_counter_dict(comparison_status_counts),
        "comparison_type_counts": _sorted_counter_dict(comparison_type_counts),
        "intentional_divergence_status_counts": _sorted_counter_dict(intentional_divergence_status_counts),
        "intentional_divergence_reason_counts": _sorted_counter_dict(intentional_divergence_reason_counts),
        "bridge_gap_reason_counts": _sorted_counter_dict(bridge_gap_reason_counts),
        "unexpected_diff_total": int(unexpected_diff_total),
        "unexpected_diff_case_count": int(unexpected_diff_case_count),
        "cash_runtime_contract_case_count": int(cash_runtime_contract_case_count),
        "cash_runtime_contract_counts": _sorted_counter_dict(cash_runtime_contract_counts),
        "cash_runtime_contract_focus_counts": _sorted_counter_dict(cash_runtime_contract_focus_counts),
        "portfolio_runtime_contract_case_count": int(portfolio_runtime_contract_case_count),
        "portfolio_runtime_contract_counts": _sorted_counter_dict(portfolio_runtime_contract_counts),
        "portfolio_runtime_contract_focus_counts": _sorted_counter_dict(portfolio_runtime_contract_focus_counts),
        "ledger_runtime_contract_case_count": int(ledger_runtime_contract_case_count),
        "ledger_runtime_contract_counts": _sorted_counter_dict(ledger_runtime_contract_counts),
        "ledger_runtime_contract_focus_counts": _sorted_counter_dict(ledger_runtime_contract_focus_counts),
        "execution_runtime_contract_case_count": int(execution_runtime_contract_case_count),
        "execution_runtime_contract_counts": _sorted_counter_dict(execution_runtime_contract_counts),
        "execution_runtime_contract_focus_counts": _sorted_counter_dict(
            execution_runtime_contract_focus_counts
        ),
        "control_runtime_contract_case_count": int(control_runtime_contract_case_count),
        "control_runtime_contract_counts": _sorted_counter_dict(control_runtime_contract_counts),
        "control_runtime_contract_focus_counts": _sorted_counter_dict(
            control_runtime_contract_focus_counts
        ),
        "runtime_contract_case_count": int(runtime_contract_case_count),
        "runtime_contract_counts": _sorted_counter_dict(runtime_contract_counts),
        "runtime_contract_focus_counts": _sorted_counter_dict(runtime_contract_focus_counts),
        "replace_gate_contract_case_count": int(replace_gate_contract_case_count),
        "replace_gate_contract_counts": _sorted_counter_dict(replace_gate_contract_counts),
        "replace_gate_contract_focus_counts": _sorted_counter_dict(replace_gate_contract_focus_counts),
        "exact_order_cash_runtime_contract_case_count": int(exact_order_cash_runtime_contract_case_count),
        "exact_order_cash_runtime_contract_counts": _sorted_counter_dict(exact_order_cash_runtime_contract_counts),
        "exact_order_cash_runtime_contract_focus_counts": _sorted_counter_dict(
            exact_order_cash_runtime_contract_focus_counts
        ),
        "exact_order_portfolio_runtime_contract_case_count": int(exact_order_portfolio_runtime_contract_case_count),
        "exact_order_portfolio_runtime_contract_counts": _sorted_counter_dict(
            exact_order_portfolio_runtime_contract_counts
        ),
        "exact_order_portfolio_runtime_contract_focus_counts": _sorted_counter_dict(
            exact_order_portfolio_runtime_contract_focus_counts
        ),
        "exact_order_execution_runtime_contract_case_count": int(exact_order_execution_runtime_contract_case_count),
        "exact_order_execution_runtime_contract_counts": _sorted_counter_dict(
            exact_order_execution_runtime_contract_counts
        ),
        "exact_order_execution_runtime_contract_focus_counts": _sorted_counter_dict(
            exact_order_execution_runtime_contract_focus_counts
        ),
        "exact_order_bridge_contract_case_count": int(exact_order_bridge_contract_case_count),
        "exact_order_bridge_contract_counts": _sorted_counter_dict(exact_order_bridge_contract_counts),
        "exact_order_bridge_contract_focus_counts": _sorted_counter_dict(
            exact_order_bridge_contract_focus_counts
        ),
        "exact_order_multi_order_contract_case_count": int(exact_order_multi_order_contract_case_count),
        "exact_order_multi_order_contract_counts": _sorted_counter_dict(exact_order_multi_order_contract_counts),
        "exact_order_multi_order_contract_focus_counts": _sorted_counter_dict(
            exact_order_multi_order_contract_focus_counts
        ),
        "coverage_counts": {
            axis: _sorted_counter_dict(coverage_counts[axis])
            for axis in COVERAGE_AXES
        },
        "unsupported_section_counts": _sorted_counter_dict(unsupported_section_counts),
    }
    gate_assessment = _build_shadow_gate_assessment(
        engine_mode=engine_mode,
        case_ids=case_ids,
        summary=summary,
    )
    return {
        "engine_mode": engine_mode,
        "output_dir": str(output_root),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_case_ids": list(case_ids),
        "summary": summary,
        "gate_assessment": gate_assessment,
        "cases": case_rows,
    }


def _build_suite_case_status(artifacts: ShadowRunArtifacts) -> str:
    if artifacts.engine_mode == "v1":
        return "v1_formal_only"
    if artifacts.engine_mode == "v2":
        return "v2_only"
    if artifacts.shadow_diff is None:
        return "comparison_not_run"
    if int(artifacts.shadow_diff["unexpected_diff_count"]) > 0:
        return "unexpected_diff_detected"
    if artifacts.case.comparison_type == "expected_parity":
        return "expected_parity_verified"
    return "intentional_divergence_verified"


def _build_suite_comparison_status(artifacts: ShadowRunArtifacts) -> str:
    if artifacts.shadow_diff is None:
        return "not_run"
    if int(artifacts.shadow_diff["unexpected_diff_count"]) > 0:
        return "unexpected_diff_detected"
    return "verified"


def _build_suite_intentional_divergence_status(artifacts: ShadowRunArtifacts) -> str:
    if artifacts.case.comparison_type != "intentional_divergence":
        return "not_applicable"
    if artifacts.shadow_diff is None:
        return "not_run"
    explanation = artifacts.shadow_diff.get("intentional_divergence_explanation")
    if not isinstance(explanation, Mapping):
        return "missing"
    return str(explanation.get("status") or "missing")


def _build_suite_unsupported_reason_codes(shadow_diff: Mapping[str, Any] | None) -> dict[str, str]:
    if shadow_diff is None:
        return {}
    sections = shadow_diff.get("sections", {})
    if not isinstance(sections, Mapping):
        return {}
    reasons: dict[str, str] = {}
    for section_name, section in sections.items():
        if not isinstance(section, Mapping):
            continue
        if section.get("category") != "not_yet_supported":
            continue
        reason_code = section.get("reason_code")
        if reason_code is None:
            continue
        reasons[str(section_name)] = str(reason_code)
    return {
        key: reasons[key]
        for key in sorted(reasons, key=str.casefold)
    }


def _build_suite_unexpected_bug_checks(shadow_diff: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if shadow_diff is None:
        return []

    bug_checks: list[dict[str, Any]] = []
    sections = shadow_diff.get("sections", {})
    if isinstance(sections, Mapping):
        for section_name in sorted(sections, key=str.casefold):
            section = sections[section_name]
            if not isinstance(section, Mapping):
                continue
            for check in section.get("checks", ()):
                if not isinstance(check, Mapping):
                    continue
                if check.get("category") != "bug" or check.get("status") != "different":
                    continue
                bug_checks.append(
                    {
                        "source": f"sections.{section_name}",
                        "field": _to_jsonable(check.get("field")),
                    }
                )

    explanation = shadow_diff.get("intentional_divergence_explanation")
    if isinstance(explanation, Mapping):
        for check in explanation.get("checks", ()):
            if not isinstance(check, Mapping):
                continue
            if check.get("category") != "bug" or check.get("status") != "different":
                continue
            bug_checks.append(
                {
                    "source": "intentional_divergence_explanation",
                    "path": _to_jsonable(check.get("path")),
                }
            )
    return bug_checks


def _build_gate_blocker(*, reason_code: str, summary: str) -> dict[str, str]:
    return {
        "reason_code": reason_code,
        "summary": summary,
    }


def _build_gate_entry(
    *,
    status: str,
    summary: str,
    blocking_reasons: Sequence[Mapping[str, Any]],
    evidence: Mapping[str, Any],
    readiness_items: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    return {
        "status": status,
        "summary": summary,
        "blocking_reasons": [_to_jsonable(reason) for reason in blocking_reasons],
        "evidence": _to_jsonable(dict(evidence)),
        "readiness_items": [_to_jsonable(item) for item in readiness_items],
    }


def _build_gate_check_item(
    *,
    item_id: str,
    status: str,
    summary: str,
    evidence: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "status": status,
        "summary": summary,
        "evidence": _to_jsonable(dict(evidence)),
    }


def _build_shadow_gate_assessment(
    *,
    engine_mode: str,
    case_ids: Sequence[str],
    summary: Mapping[str, Any],
) -> dict[str, Any]:
    full_suite_case_ids = list(list_shadow_case_ids())
    full_suite_case_id_set = set(full_suite_case_ids)
    selected_case_id_set = {str(case_id) for case_id in case_ids}
    full_suite_case_count = len(full_suite_case_ids)
    selected_case_count = len(case_ids)
    full_suite_selected = (
        selected_case_count == full_suite_case_count
        and selected_case_id_set == full_suite_case_id_set
    )
    common_context = {
        "engine_mode": engine_mode,
        "selected_case_count": int(selected_case_count),
        "full_suite_case_count": int(full_suite_case_count),
        "full_suite_selected": bool(full_suite_selected),
    }

    if engine_mode != "v2_shadow" or not full_suite_selected:
        blockers: list[dict[str, str]] = []
        if engine_mode != "v2_shadow":
            blockers.append(
                _build_gate_blocker(
                    reason_code="shadow_diff_required",
                    summary=(
                        "Gate maturity is only evaluated on `v2_shadow` comparison runs, because formal `v1` "
                        "or standalone `v2` runs do not carry fixed-slice diff evidence."
                    ),
                )
            )
        if not full_suite_selected:
            blockers.append(
                _build_gate_blocker(
                    reason_code="full_suite_required",
                    summary=(
                        f"Gate maturity is only evaluated on the full 117-case fixed shadow suite, but the "
                        f"current selection only covers {selected_case_count} cases."
                    ),
                )
            )
        shared_summary = (
            "Formal gate maturity is not evaluated on this run because it is not a full-suite `v2_shadow` "
            "comparison."
        )
        entry = _build_gate_entry(
            status="not_evaluated",
            summary=shared_summary,
            blocking_reasons=blockers,
            evidence=common_context,
            readiness_items=(),
        )
        return {
            **common_context,
            "evaluation_scope": "not_evaluated",
            "stage": "not_evaluated",
            "replace_gate": entry,
            "adapter_gate": entry,
            "rollout_gate": entry,
        }

    replace_gate_contract_case_count = int(summary.get("replace_gate_contract_case_count", 0))
    runtime_contract_case_count = int(summary.get("runtime_contract_case_count", 0))
    cash_runtime_contract_case_count = int(summary.get("cash_runtime_contract_case_count", 0))
    portfolio_runtime_contract_case_count = int(summary.get("portfolio_runtime_contract_case_count", 0))
    ledger_runtime_contract_case_count = int(summary.get("ledger_runtime_contract_case_count", 0))
    baseline_parity_floor_case_count = max(0, replace_gate_contract_case_count - runtime_contract_case_count)
    expected_parity_case_count = int(summary.get("comparison_type_counts", {}).get("expected_parity", 0))
    intentional_divergence_case_count = int(summary.get("comparison_type_counts", {}).get("intentional_divergence", 0))

    replace_gate_blockers: list[dict[str, str]] = []
    if int(summary.get("unexpected_diff_total", 0)) != 0:
        replace_gate_blockers.append(
            _build_gate_blocker(
                reason_code="unexpected_diff_detected",
                summary=(
                    "Fixed shadow still reports unexpected diffs, so the top-level replace-gate boundary cannot "
                    "be treated as closed."
                ),
            )
        )
    if replace_gate_contract_case_count != full_suite_case_count:
        replace_gate_blockers.append(
            _build_gate_blocker(
                reason_code="replace_gate_contract_incomplete",
                summary=(
                    "The machine-readable replace-gate contract does not yet cover the full fixed shadow suite."
                ),
            )
        )
    comparison_status_counts = summary.get("comparison_status_counts", {})
    if comparison_status_counts != {"verified": full_suite_case_count}:
        replace_gate_blockers.append(
            _build_gate_blocker(
                reason_code="comparison_status_not_all_verified",
                summary=(
                    "Not every fixed shadow case is currently in the verified state, so replace-gate closure is "
                    "not yet stable."
                ),
            )
        )
    replace_gate_status = "ready" if not replace_gate_blockers else "not_ready"
    replace_gate = _build_gate_entry(
        status=replace_gate_status,
        summary=(
            "The fixed shadow suite is ready as a top-level replace-gate diagnostics boundary: all 117 cases are "
            "covered by `replace_gate_contract` and the suite currently reports zero unexpected diffs."
            if replace_gate_status == "ready"
            else "The fixed shadow suite is not yet stable enough to be treated as a closed replace-gate boundary."
        ),
        blocking_reasons=replace_gate_blockers,
        evidence={
            **common_context,
            "selector": "replace_gate_contract",
            "replace_gate_contract_case_count": replace_gate_contract_case_count,
            "replace_gate_contract_counts": summary.get("replace_gate_contract_counts", {}),
            "replace_gate_contract_focus_counts": summary.get("replace_gate_contract_focus_counts", {}),
            "unexpected_diff_total": int(summary.get("unexpected_diff_total", 0)),
        },
        readiness_items=(
            _build_gate_check_item(
                item_id="replace_gate_contract_closed",
                status="ready" if replace_gate_status == "ready" else "blocked",
                summary=(
                    "The fixed shadow suite itself is frozen as a closed top-level replace-gate boundary."
                    if replace_gate_status == "ready"
                    else "The fixed shadow suite is not yet frozen as a closed top-level replace-gate boundary."
                ),
                evidence={
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                    "unexpected_diff_total": int(summary.get("unexpected_diff_total", 0)),
                },
            ),
        ),
    )

    adapter_gate = _build_gate_entry(
        status="ready" if replace_gate_status == "ready" else "not_ready",
        summary=(
            "Adapter gate is ready: replace-gate diagnostics, V2-internal shadow/runtime adapter contracts, and "
            "the adapter-facing ledger-cash consumer policy are frozen. Rollout remains separately closed."
            if replace_gate_status == "ready"
            else "Adapter gate remains closed until the replace-gate prerequisite is ready."
        ),
        blocking_reasons=[
            *(
                [
                    _build_gate_blocker(
                        reason_code="replace_gate_not_ready",
                        summary=(
                            "Adapter gate cannot open before the fixed shadow replace-gate boundary itself is stable."
                        ),
                    )
                ]
                if replace_gate_status != "ready"
                else []
            ),
        ],
        evidence={
            **common_context,
            "depends_on": "replace_gate",
            "runtime_contract_case_count": runtime_contract_case_count,
            "replace_gate_contract_case_count": replace_gate_contract_case_count,
            "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
            "allowed_shadow_entry_surfaces": [
                "repo_local_cli_v2_shadow",
                "repo_local_python_shadow_adapter",
            ],
            "runtime_entry_boundary": "v2_internal_non_fixed_runtime_adapter",
            "allowed_runtime_entry_surfaces": [
                "v2_internal_non_fixed_runtime_adapter",
            ],
            "runtime_adapter_contract": "RuntimeAdapterRequest_to_RuntimeAdapterResult",
            "ledger_cash_policy": "adapter_consumer_caveat_frozen",
        },
        readiness_items=(
            _build_gate_check_item(
                item_id="replace_gate_boundary_closed",
                status="ready" if replace_gate_status == "ready" else "blocked",
                summary=(
                    "Adapter gate inherits a ready fixed-slice replace-gate boundary as its completed prerequisite."
                    if replace_gate_status == "ready"
                    else "Adapter gate still lacks a stable replace-gate prerequisite."
                ),
                evidence={
                    "replace_gate_status": replace_gate_status,
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                },
            ),
            _build_gate_check_item(
                item_id="fixed_shadow_only_boundary_lifted",
                status="ready",
                summary=(
                    "Adapter-facing runtime maturity is no longer fixed-shadow-only: V2 now has a non-fixed "
                    "`EngineRequest` to `RunResult` adapter contract, while production/default surfaces remain "
                    "outside rollout."
                ),
                evidence={
                    "boundary_contract_status": "non_fixed_runtime_surface_contract_frozen",
                    "evaluation_scope": "full_suite_v2_shadow",
                    "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
                    "adapter_invocation_surface_status": "v2_internal_cli_and_python_adapter_frozen",
                    "allowed_shadow_entry_surfaces": [
                        "repo_local_cli_v2_shadow",
                        "repo_local_python_shadow_adapter",
                    ],
                    "current_boundary_surface": "repo_local_fixed_shadow_suite_plus_v2_internal_runtime_adapter",
                    "runtime_boundary_status": "v2_internal_non_fixed_runtime_adapter_frozen",
                    "runtime_entry_boundary": "v2_internal_non_fixed_runtime_adapter",
                    "runtime_adapter_contract": "RuntimeAdapterRequest_to_RuntimeAdapterResult",
                    "runtime_adapter_entrypoint": "engine_v2.adapters.runtime.run_runtime_adapter",
                    "runtime_adapter_request_object": "RuntimeAdapterRequest",
                    "runtime_adapter_result_object": "RuntimeAdapterResult",
                    "runtime_adapter_underlying_runner": "run_backtest_v2",
                    "boundary_lift_target": "adapter_facing_runtime_boundary",
                    "covered_surfaces": [
                        "repo_local_fixed_shadow_suite",
                        "repo_local_cli_v2_shadow",
                        "repo_local_python_shadow_adapter",
                        "v2_internal_non_fixed_runtime_adapter",
                    ],
                    "uncovered_surfaces": [
                        "production_runtime_surface",
                        "default_entrypoint_surface",
                    ],
                    "surface_lift_matrix": [
                        {
                            "surface": "repo_local_fixed_shadow_suite",
                            "status": "covered",
                            "contract": "replace_gate_contract",
                            "case_count": replace_gate_contract_case_count,
                        },
                        {
                            "surface": "repo_local_cli_v2_shadow",
                            "status": "covered",
                            "contract": "cli_shadow_adapter_contract",
                            "case_count": replace_gate_contract_case_count,
                        },
                        {
                            "surface": "repo_local_python_shadow_adapter",
                            "status": "covered",
                            "contract": "ShadowAdapterRequest_to_ShadowAdapterResult",
                            "case_count": replace_gate_contract_case_count,
                        },
                        {
                            "surface": "non_fixed_input_space",
                            "status": "covered",
                            "contract": "RuntimeAdapterRequest_to_RuntimeAdapterResult",
                            "entrypoint": "engine_v2.adapters.runtime.run_runtime_adapter",
                            "request_object": "RuntimeAdapterRequest",
                            "result_object": "RuntimeAdapterResult",
                        },
                        {
                            "surface": "production_runtime_surface",
                            "status": "blocked",
                            "required_contract": "production_runtime_surface_contract",
                        },
                        {
                            "surface": "default_entrypoint_surface",
                            "status": "blocked",
                            "required_contract": "default_entrypoint_cutover_decision",
                        },
                    ],
                    "required_next_surface": "production_runtime_surface_contract",
                    "lift_decision_status": "non_fixed_runtime_surface_lifted",
                    "full_suite_selector": "all",
                    "replace_gate_selector": "replace_gate_contract",
                    "runtime_contract_selector": "runtime_contract",
                    "fixed_case_count": int(summary.get("case_count", 0)),
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                    "runtime_contract_case_count": runtime_contract_case_count,
                    "baseline_parity_floor_case_count": baseline_parity_floor_case_count,
                    "expected_parity_case_count": expected_parity_case_count,
                    "intentional_divergence_case_count": intentional_divergence_case_count,
                    "non_fixed_input_space": "v2_internal_runtime_adapter_frozen",
                    "production_runtime_surface": "not_frozen",
                    "default_entrypoint_surface": "not_frozen",
                },
            ),
            _build_gate_check_item(
                item_id="non_fixed_runtime_surface_contract_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-fixed runtime surface is frozen around "
                    "`RuntimeAdapterRequest -> RuntimeAdapterResult` and delegates to `run_backtest_v2()`."
                ),
                evidence={
                    "runtime_contract_status": "v2_internal_runtime_adapter_frozen",
                    "runtime_surface": "non_fixed_input_space",
                    "adapter_surface": "v2_internal_non_fixed_runtime_adapter",
                    "request_object": "RuntimeAdapterRequest",
                    "request_payload": "EngineRequest",
                    "result_object": "RuntimeAdapterResult",
                    "run_result_surface": "RuntimeAdapterResult.run_result",
                    "entrypoint": "engine_v2.adapters.runtime.run_runtime_adapter",
                    "underlying_runner": "run_backtest_v2",
                    "result_count_fields": [
                        "order_count",
                        "fill_count",
                        "event_count",
                        "ledger_row_count",
                        "position_count",
                        "rejection_count",
                    ],
                    "diagnostics_surface": "RuntimeAdapterResult.diagnostics",
                    "production_runtime_surface": "not_frozen",
                    "default_entrypoint_surface": "not_frozen",
                },
            ),
            _build_gate_check_item(
                item_id="suite_wide_ledger_cash_policy_decided",
                status="ready",
                summary=(
                    "Adapter-facing ledger-cash consumption policy is frozen: consumers may use contract-scoped "
                    "cash/portfolio/ledger evidence, but must not treat `ledger.cash` as a global expected-parity "
                    "field."
                ),
                evidence={
                    "policy_decision_status": "adapter_consumer_policy_accepted",
                    "suite_wide_cash_policy": "contract_scoped_only",
                    "adapter_gate_policy": "ready_with_ledger_cash_caveat",
                    "consumer_required_behavior": "do_not_assert_global_ledger_cash_parity",
                    "global_ledger_cash_parity_required_for_adapter_gate": False,
                    "relevant_contract_selectors": [
                        "cash_runtime_contract",
                        "portfolio_runtime_contract",
                        "ledger_runtime_contract",
                    ],
                    "cash_runtime_contract_case_count": cash_runtime_contract_case_count,
                    "cash_runtime_contract_counts": summary.get("cash_runtime_contract_counts", {}),
                    "portfolio_runtime_contract_case_count": portfolio_runtime_contract_case_count,
                    "portfolio_runtime_contract_counts": summary.get("portfolio_runtime_contract_counts", {}),
                    "ledger_runtime_contract_case_count": ledger_runtime_contract_case_count,
                    "ledger_runtime_contract_counts": summary.get("ledger_runtime_contract_counts", {}),
                    "replace_gate_contract_case_count": replace_gate_contract_case_count,
                    "runtime_contract_case_count": runtime_contract_case_count,
                    "intermediate_ledger_rows_status": "contains_intentional_divergence_and_later_convergence",
                    "global_expected_parity_contract": "not_frozen",
                    "rollout_implication": "production_consumers_must_still_wait_for_rollout_gate",
                },
            ),
            _build_gate_check_item(
                item_id="adapter_input_contract_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-CLI adapter input contract is frozen around `ShadowAdapterRequest`; "
                    "the repo-local CLI argparse boundary remains a compatibility entrypoint."
                ),
                evidence={
                    "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
                    "input_contract_status": "non_cli_request_object_frozen",
                    "invocation_mode": "python_adapter",
                    "request_object": "ShadowAdapterRequest",
                    "request_entrypoint": "engine_v2.adapters.shadow.run_shadow_adapter",
                    "selector_field": "selector",
                    "selector_argument": "--case",
                    "supported_selectors": list(SHADOW_CASE_SELECTORS),
                    "selector_contract_scope": "repo_local_case_id_or_selector",
                    "full_suite_selector": "all",
                    "partial_selector_support": "enabled",
                    "engine_mode_field": "engine_mode",
                    "engine_argument": "--engine",
                    "supported_engine_modes": list(ENGINE_MODES),
                    "output_root_field": "output_root",
                    "output_directory_argument": "--output-dir",
                    "default_output_root": str(DEFAULT_OUTPUT_ROOT),
                    "list_cases_flag": "--list-cases",
                    "non_cli_request_object": "ShadowAdapterRequest",
                },
            ),
            _build_gate_check_item(
                item_id="adapter_output_contract_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-CLI adapter output contract is frozen around `ShadowAdapterResult`, "
                    "while repo-local JSON artifacts remain the persisted diagnostics surface."
                ),
                evidence={
                    "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
                    "output_contract_status": "non_cli_result_object_frozen",
                    "current_output_surface": "shadow_adapter_result_object",
                    "result_object": "ShadowAdapterResult",
                    "suite_manifest_surface": "ShadowAdapterResult.suite_manifest",
                    "gate_assessment_surface": "ShadowAdapterResult.gate_assessment",
                    "unexpected_diff_total_surface": "ShadowAdapterResult.unexpected_diff_total",
                    "artifact_root_surface": "ShadowAdapterResult.output_root",
                    "suite_level_artifacts": [
                        "shadow_suite_manifest.json",
                    ],
                    "suite_manifest_sections": [
                        "summary",
                        "gate_assessment",
                        "cases",
                    ],
                    "case_level_artifacts": [
                        "case_manifest.json",
                        "v1_result.json",
                        "v2_result.json",
                        "shadow_diff.json",
                    ],
                    "case_artifact_index_surface": "shadow_suite_manifest.cases[].artifacts",
                    "case_artifact_presence_by_engine_mode": {
                        "v1": [
                            "case_manifest.json",
                            "v1_result.json",
                        ],
                        "v2_shadow": [
                            "case_manifest.json",
                            "v1_result.json",
                            "v2_result.json",
                            "shadow_diff.json",
                        ],
                        "v2": [
                            "case_manifest.json",
                            "v2_result.json",
                        ],
                    },
                    "shadow_diff_presence_by_engine_mode": {
                        "v1": "absent",
                        "v2_shadow": "present",
                        "v2": "absent",
                    },
                    "non_cli_output_object": "ShadowAdapterResult",
                },
            ),
            _build_gate_check_item(
                item_id="adapter_consumer_boundary_frozen",
                status="ready",
                summary=(
                    "The V2-internal consumer boundary now allows both repo-local CLI `v2_shadow` and the "
                    "repo-local Python shadow adapter; broader main-project and default-entrypoint surfaces "
                    "remain explicitly blocked."
                ),
                evidence={
                    "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
                    "boundary_contract_status": "v2_internal_adapter_boundary_frozen",
                    "allowed_consumer_surfaces": [
                        "repo_local_cli_v2_shadow",
                        "repo_local_python_shadow_adapter",
                        "v2_internal_non_fixed_runtime_adapter",
                    ],
                    "blocked_consumer_surfaces": [
                        "main_project_cli_entrypoint",
                        "main_project_runtime_chain",
                        "default_engine_entrypoint",
                        "web_surface",
                        "ai_surface",
                    ],
                    "current_consumer_boundary": "v2_internal_shadow_and_runtime_adapters_only",
                    "default_entrypoint_status": "blocked",
                    "main_project_runtime_chain_status": "blocked",
                    "broader_non_cli_callers_status": "v2_internal_shadow_and_runtime_adapters_only",
                },
            ),
            _build_gate_check_item(
                item_id="adapter_invocation_ownership_frozen",
                status="ready",
                summary=(
                    "The V2-internal non-CLI invocation ownership contract is frozen around `run_shadow_adapter`; "
                    "CLI stdout and exit-code behavior remain owned by `main`."
                ),
                evidence={
                    "ownership_contract_status": "v2_internal_adapter_orchestration_frozen",
                    "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
                    "invocation_owner": "run_shadow_adapter",
                    "request_validation_owner": "ShadowAdapterRequest",
                    "case_selection_owner": "run_shadow_adapter",
                    "output_root_owner": "run_shadow_suite",
                    "case_output_directory_owner": "run_shadow_case",
                    "json_persistence_owner": "_write_json",
                    "suite_manifest_write_owner": "run_shadow_suite",
                    "case_manifest_write_owner": "run_shadow_case",
                    "stdout_progress_owner": "main",
                    "list_cases_owner": "main",
                    "unexpected_diff_exit_code_owner": "main",
                    "unexpected_diff_exit_code_rule": "any_unexpected_diff_sets_exit_code_1",
                    "non_cli_orchestrator": "run_shadow_adapter",
                },
            ),
        ),
    )

    rollout_gate = _build_gate_entry(
        status="not_ready",
        summary=(
            "Rollout gate remains closed: V2 is still a mature diagnostics line, not a default replacement for "
            "the V1 main chain."
        ),
        blocking_reasons=[
            *(
                [
                    _build_gate_blocker(
                        reason_code="adapter_gate_not_ready",
                        summary="Rollout gate stays closed until adapter gate opens.",
                    )
                ]
                if adapter_gate["status"] != "ready"
                else []
            ),
            _build_gate_blocker(
                reason_code="production_runtime_surfaces_unclosed",
                summary=(
                    "Margin/short/borrow/house-rule, corporate-action/calendar, and broader production IO "
                    "boundaries are not yet frozen into a rollout contract."
                ),
            ),
            _build_gate_blocker(
                reason_code="default_entrypoint_not_open",
                summary=(
                    "V2 is still not approved to replace V1 default entry points or the main-project runtime chain."
                ),
            ),
        ],
        evidence={
            **common_context,
            "depends_on": "adapter_gate",
            "adapter_gate_status": adapter_gate["status"],
            "replace_gate_status": replace_gate["status"],
        },
        readiness_items=(
            _build_gate_check_item(
                item_id="adapter_gate_open",
                status="ready" if adapter_gate["status"] == "ready" else "blocked",
                summary=(
                    "Adapter gate is open as a V2-internal adapter-facing contract prerequisite."
                    if adapter_gate["status"] == "ready"
                    else "Rollout gate cannot progress until adapter gate opens."
                ),
                evidence={
                    "adapter_gate_status": adapter_gate["status"],
                },
            ),
            _build_gate_check_item(
                item_id="production_runtime_surfaces_closed",
                status="blocked",
                summary=(
                    "Broader production runtime surfaces remain unfrozen, including margin/short/borrow/house-rule "
                    "and production IO boundaries."
                ),
                evidence={
                    "replace_gate_status": replace_gate["status"],
                    "adapter_gate_status": adapter_gate["status"],
                },
            ),
            _build_gate_check_item(
                item_id="default_entrypoint_cutover_approved",
                status="blocked",
                summary=(
                    "V2 is still not approved to replace the V1 default entrypoint or the main-project runtime "
                    "chain."
                ),
                evidence={
                    "adapter_gate_status": adapter_gate["status"],
                },
            ),
        ),
    )

    return {
        **common_context,
        "evaluation_scope": "full_suite_v2_shadow",
        "stage": (
            "adapter_gate_ready_rollout_gate_closed"
            if replace_gate_status == "ready"
            else "replace_gate_not_ready"
        ),
        "replace_gate": replace_gate,
        "adapter_gate": adapter_gate,
        "rollout_gate": rollout_gate,
    }


def _build_intentional_divergence_explanation(
    *,
    case: ShadowCase,
    v2_result: Mapping[str, Any],
) -> dict[str, Any]:
    if case.expectation is None:
        return {}
    checks = [
        _evaluate_evidence_check(v2_result=v2_result, check=check)
        for check in case.expectation.evidence_checks
    ]
    return {
        "reason_code": case.expectation.reason_code,
        "summary": case.expectation.summary,
        "status": "verified" if all(check["status"] == "match" for check in checks) else "failed",
        "checks": checks,
    }


def _evaluate_evidence_check(
    *,
    v2_result: Mapping[str, Any],
    check: ShadowEvidenceExpectation,
) -> dict[str, Any]:
    actual = _resolve_path(v2_result, check.path)
    same = _evidence_matches(actual=actual, expected=check.expected, comparison=check.comparison)
    category = "intentional_divergence" if same else "bug"
    return {
        "path": check.path,
        "comparison": check.comparison,
        "expected": _to_jsonable(check.expected),
        "actual": _to_jsonable(actual) if actual is not _MISSING else "<missing>",
        "status": "match" if same else "different",
        "category": category,
        "explanation": check.explanation,
    }


def _unsupported_section(
    *,
    explanation: str,
    reason_code: str,
    required_v1_payload: Sequence[str],
    available_v2_paths: Sequence[str],
    next_enablement: str,
) -> dict[str, Any]:
    return {
        "category": "not_yet_supported",
        "status": "unsupported",
        "checks": (),
        "reason_code": reason_code,
        "explanation": explanation,
        "bridge_gap": {
            "missing_from": "v1_result",
            "v1_current_payload": ("metrics", "trades", "curve"),
            "required_v1_payload": tuple(required_v1_payload),
            "available_v2_paths": tuple(available_v2_paths),
            "next_enablement": next_enablement,
        },
    }


def _dominant_category(checks: Sequence[Mapping[str, Any]]) -> str:
    for preferred in ("bug", "intentional_divergence", "expected_parity"):
        if any(check.get("category") == preferred for check in checks):
            return preferred
    return "expected_parity"


def _section_status(checks: Sequence[Mapping[str, Any]]) -> str:
    return "different" if any(check.get("status") == "different" for check in checks) else "match"


_MISSING = object()


def _resolve_path(root: Mapping[str, Any] | Sequence[Any] | Any, path: str) -> Any:
    current: Any = root
    for segment in path.split("."):
        if not segment:
            return _MISSING
        name = ""
        index_tokens: list[int] = []
        cursor = 0
        while cursor < len(segment):
            char = segment[cursor]
            if char == "[":
                closing = segment.find("]", cursor)
                if closing == -1:
                    return _MISSING
                token = segment[cursor + 1 : closing]
                if not token.isdigit():
                    return _MISSING
                index_tokens.append(int(token))
                cursor = closing + 1
                continue
            name += char
            cursor += 1
        if name:
            if not isinstance(current, Mapping) or name not in current:
                return _MISSING
            current = current[name]
        for index in index_tokens:
            if not isinstance(current, Sequence) or isinstance(current, (str, bytes)):
                return _MISSING
            if index >= len(current):
                return _MISSING
            current = current[index]
    return current


def _evidence_matches(*, actual: Any, expected: Any, comparison: str) -> bool:
    if actual is _MISSING:
        return False
    if comparison == "equals":
        return _values_match(actual, expected)
    if comparison == "at_least":
        try:
            return float(actual) >= float(expected)
        except (TypeError, ValueError):
            return False
    return False


def _values_match(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if any(math.isnan(float(value)) for value in (left, right)):
            return math.isnan(float(left)) and math.isnan(float(right))
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)
    return left == right


def _serialize_v1_curve(equity_curve: pd.DataFrame) -> list[dict[str, Any]]:
    if equity_curve.empty:
        return []
    normalized = equity_curve.copy()
    if "trade_date" in normalized.columns:
        normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise")
    elif isinstance(normalized.index, pd.DatetimeIndex):
        normalized = normalized.reset_index(names="trade_date")
    else:
        raise ValueError("V1 equity curve must expose trade_date or DatetimeIndex.")
    records = []
    for row in normalized.to_dict(orient="records"):
        records.append(
            {
                "trade_date": _to_jsonable(row.get("trade_date")),
                "equity": _coerce_numeric(row.get("equity")),
                "position": _coerce_numeric(row.get("position")),
                "daily_return": _coerce_numeric(row.get("daily_return")),
            }
        )
    return records


def _frame_to_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    return [_to_jsonable(record) for record in frame.to_dict(orient="records")]


def _ensure_repo_root_on_sys_path() -> None:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))


def _sorted_counter_dict(counter: Mapping[str, int]) -> dict[str, int]:
    return {
        key: int(counter[key])
        for key in sorted(counter, key=str.casefold)
    }


def _relative_manifest_path(path: Path, *, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(_to_jsonable(payload), ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _coerce_numeric(value: Any) -> float | None:
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(numeric) or math.isinf(numeric):
        return None
    return float(numeric)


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


def _to_jsonable(value: Any) -> Any:
    if value is _MISSING:
        return "<missing>"
    if value is None:
        return None
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (datetime, date, pd.Timestamp)):
        timestamp = pd.Timestamp(value)
        if pd.isna(timestamp):
            return None
        return timestamp.strftime("%Y-%m-%d")
    if is_dataclass(value):
        return _to_jsonable(asdict(value))
    if isinstance(value, pd.DataFrame):
        return [_to_jsonable(item) for item in value.to_dict(orient="records")]
    if isinstance(value, pd.Series):
        return _to_jsonable(value.to_dict())
    if isinstance(value, Mapping):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    return value


__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "DIFF_CATEGORIES",
    "ENGINE_MODES",
    "ShadowCase",
    "ShadowEvidenceExpectation",
    "ShadowExpectation",
    "ShadowRunArtifacts",
    "ShadowSuiteArtifacts",
    "build_shadow_case_registry",
    "list_shadow_case_ids",
    "main",
    "run_shadow_case",
    "run_shadow_suite",
]


if __name__ == "__main__":
    raise SystemExit(main())
