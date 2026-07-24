from __future__ import annotations

import json

import pytest

from engine_v2.adapters.cli import list_shadow_case_ids, main


pytestmark = pytest.mark.unit


def test_cli_selector_supports_v1_and_v2_modes(tmp_path) -> None:
    output_root = tmp_path / "selector"

    exit_code_v1 = main(
        [
            "--case",
            "legacy_next_open_hold",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )
    assert exit_code_v1 == 0
    case_dir = output_root / "legacy_next_open_hold"
    assert (case_dir / "case_manifest.json").exists()
    assert (output_root / "shadow_suite_manifest.json").exists()
    assert (case_dir / "v1_result.json").exists()
    assert not (case_dir / "v2_result.json").exists()
    assert not (case_dir / "shadow_diff.json").exists()

    suite_manifest_v1 = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    assert suite_manifest_v1["engine_mode"] == "v1"
    assert suite_manifest_v1["selected_case_ids"] == ["legacy_next_open_hold"]
    assert suite_manifest_v1["summary"]["case_status_counts"] == {"v1_formal_only": 1}
    assert suite_manifest_v1["summary"]["comparison_status_counts"] == {"not_run": 1}
    assert suite_manifest_v1["summary"]["intentional_divergence_status_counts"] == {"not_applicable": 1}
    assert suite_manifest_v1["gate_assessment"]["evaluation_scope"] == "not_evaluated"
    assert suite_manifest_v1["gate_assessment"]["replace_gate"]["status"] == "not_evaluated"
    assert suite_manifest_v1["gate_assessment"]["replace_gate"]["readiness_items"] == []
    assert suite_manifest_v1["cases"][0]["artifacts"]["v1_result"] == "legacy_next_open_hold/v1_result.json"
    assert suite_manifest_v1["cases"][0]["artifacts"]["v2_result"] is None
    assert suite_manifest_v1["cases"][0]["artifacts"]["shadow_diff"] is None
    assert suite_manifest_v1["cases"][0]["case_status"] == "v1_formal_only"
    assert suite_manifest_v1["cases"][0]["comparison_status"] == "not_run"
    assert suite_manifest_v1["cases"][0]["intentional_divergence_status"] == "not_applicable"

    exit_code_v2 = main(
        [
            "--case",
            "legacy_next_open_hold",
            "--engine",
            "v2",
            "--output-dir",
            str(output_root),
        ]
    )
    assert exit_code_v2 == 0
    assert (case_dir / "v2_result.json").exists()
    suite_manifest_v2 = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    assert suite_manifest_v2["engine_mode"] == "v2"
    assert suite_manifest_v2["selected_case_ids"] == ["legacy_next_open_hold"]
    assert suite_manifest_v2["summary"]["case_status_counts"] == {"v2_only": 1}
    assert suite_manifest_v2["summary"]["comparison_status_counts"] == {"not_run": 1}
    assert suite_manifest_v2["gate_assessment"]["evaluation_scope"] == "not_evaluated"
    assert suite_manifest_v2["gate_assessment"]["replace_gate"]["status"] == "not_evaluated"
    assert suite_manifest_v2["gate_assessment"]["replace_gate"]["readiness_items"] == []
    assert suite_manifest_v2["cases"][0]["artifacts"]["v1_result"] is None
    assert suite_manifest_v2["cases"][0]["artifacts"]["v2_result"] == "legacy_next_open_hold/v2_result.json"
    assert suite_manifest_v2["cases"][0]["case_status"] == "v2_only"
    assert suite_manifest_v2["cases"][0]["comparison_status"] == "not_run"


def test_cli_selector_supports_cash_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "cash_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "cash_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    assert suite_manifest["engine_mode"] == "v1"
    assert suite_manifest["selected_case_ids"] == [
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
        "legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_settlement_lag_two_day_carry_divergence",
        "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
    ]
    assert suite_manifest["summary"]["case_count"] == 25
    assert suite_manifest["gate_assessment"]["evaluation_scope"] == "not_evaluated"
    assert suite_manifest["gate_assessment"]["replace_gate"]["status"] == "not_evaluated"
    assert suite_manifest["gate_assessment"]["replace_gate"]["readiness_items"] == []
    assert suite_manifest["summary"]["cash_runtime_contract_case_count"] == 25
    assert suite_manifest["summary"]["cash_runtime_contract_counts"] == {
        "benign_parity": 3,
        "divergence_only": 5,
        "divergence_then_convergence": 17,
    }


def test_cli_selector_supports_portfolio_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "portfolio_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "portfolio_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_multi_order_same_day_funding_chain_divergence",
        "legacy_next_open_multi_symbol_rank_competition_round_trip_parity",
        "legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence",
        "legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity",
        "legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence",
        "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 10
    assert suite_manifest["summary"]["portfolio_runtime_contract_case_count"] == 10
    assert suite_manifest["summary"]["portfolio_runtime_contract_counts"] == {
        "benign_parity": 5,
        "divergence_then_convergence": 5,
    }


def test_cli_selector_supports_execution_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "execution_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "execution_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_bid_ask_round_trip_divergence",
        "legacy_next_open_depth_vwap_hold_divergence",
        "legacy_next_open_fok_insufficient_depth_divergence",
        "legacy_next_open_limit_day_buy_not_marketable_divergence",
        "legacy_next_open_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_limit_ioc_sell_not_marketable_divergence",
        "legacy_next_open_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_sell_position_limit_round_trip_parity",
        "legacy_next_open_sell_volume_cap_round_trip_divergence",
        "legacy_next_open_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_shared_bar_liquidity_queue_parity",
        "legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_trade_function_bid_ask_round_trip_divergence",
        "legacy_next_open_trade_function_depth_vwap_hold_divergence",
        "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
        "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
        "legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
        "legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence",
        "legacy_next_open_trade_function_fok_insufficient_depth_divergence",
        "legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence",
        "legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_trade_function_volume_cap_hold_divergence",
        "legacy_next_open_trade_function_zero_volume_hold_divergence",
        "legacy_next_open_volume_cap_hold_divergence",
        "legacy_next_open_zero_volume_hold_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 42
    assert suite_manifest["summary"]["execution_runtime_contract_case_count"] == 42
    assert suite_manifest["summary"]["execution_runtime_contract_counts"] == {
        "benign_parity": 4,
        "divergence_only": 38,
    }


def test_cli_selector_supports_control_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "control_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "control_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_gtc_cancel_acknowledged_parity",
        "legacy_next_open_gtc_modify_in_place_parity",
        "legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
        "legacy_next_open_gtc_modify_then_replace_same_day_parity",
        "legacy_next_open_gtc_multi_modify_then_cancel_parity",
        "legacy_next_open_gtc_multi_replace_chain_parity",
        "legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
        "legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity",
        "legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity",
        "legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
        "legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity",
        "legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity",
        "legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity",
        "legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity",
        "legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity",
        "legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
        "legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
        "legacy_next_open_gtc_replace_modify_cancel_residual_parity",
        "legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity",
        "legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity",
        "legacy_next_open_gtc_replace_modify_residual_parity",
        "legacy_next_open_gtc_replace_priority_reset_parity",
        "legacy_next_open_gtc_replace_then_cancel_new_leaf_parity",
        "legacy_next_open_gtc_resting_priority_queue_parity",
        "legacy_next_open_gtc_stale_cancel_ignored_parity",
        "legacy_next_open_gtc_stale_competing_replace_ignored_parity",
        "legacy_next_open_gtc_stale_modify_ignored_parity",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 34
    assert suite_manifest["summary"]["control_runtime_contract_case_count"] == 34
    assert suite_manifest["summary"]["control_runtime_contract_counts"] == {
        "benign_parity": 34,
    }
    assert suite_manifest["summary"]["control_runtime_contract_focus_counts"] == {
        "control_event_acknowledgement": 2,
        "mixed_cancel_terminal_branch": 3,
        "mixed_lineage_runtime": 4,
        "post_cancel_target_resolution": 2,
        "queue_priority_lineage_semantics": 2,
        "stale_lineage_ignore": 3,
        "terminal_higher_order_multibranch": 6,
        "terminal_target_boundary": 2,
        "terminal_target_kind_action_matrix": 6,
        "terminal_target_precedence": 4,
    }


def test_cli_selector_supports_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    excluded_case_ids = {
        "legacy_next_open_hold",
        "legacy_next_open_neutral_orderbook_round_trip_parity",
        "legacy_next_open_round_trip",
        "legacy_next_open_trade_function_hold_parity",
        "legacy_next_open_trade_function_neutral_orderbook_round_trip_parity",
        "legacy_next_open_trade_function_round_trip_parity",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id not in excluded_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 111
    assert suite_manifest["summary"]["runtime_contract_case_count"] == 111
    assert suite_manifest["summary"]["runtime_contract_counts"] == {
        "benign_parity": 46,
        "divergence_only": 43,
        "divergence_then_convergence": 22,
    }
    assert suite_manifest["summary"]["runtime_contract_focus_counts"] == {
        "control_event_acknowledgement": 2,
        "minimum_order_intent_runtime": 6,
        "mixed_cancel_terminal_branch": 3,
        "mixed_lineage_runtime": 4,
        "open_only_liquidity_guardrail": 12,
        "post_cancel_target_resolution": 2,
        "pure_orderbook_price_path": 12,
        "queue_priority_lineage_semantics": 2,
        "rank_competition_candidate_filter": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "sell_side_position_limit_guardrail": 1,
        "settlement_lag_two_day_carry": 2,
        "shared_bar_liquidity_queue": 1,
        "side_specific_limit_marketability": 10,
        "stale_lineage_ignore": 3,
        "terminal_higher_order_multibranch": 6,
        "terminal_target_boundary": 2,
        "terminal_target_kind_action_matrix": 6,
        "terminal_target_precedence": 4,
        "topn_same_day_multi_order_funding_chain": 3,
    }


def test_cli_selector_supports_replace_gate_contract_group(tmp_path) -> None:
    output_root = tmp_path / "replace_gate_contract_selector"

    exit_code = main(
        [
            "--case",
            "replace_gate_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    assert suite_manifest["selected_case_ids"] == list(list_shadow_case_ids())
    assert suite_manifest["summary"]["case_count"] == 117
    assert suite_manifest["summary"]["replace_gate_contract_case_count"] == 117
    assert suite_manifest["summary"]["replace_gate_contract_counts"] == {
        "benign_parity": 52,
        "divergence_only": 43,
        "divergence_then_convergence": 22,
    }
    assert suite_manifest["summary"]["replace_gate_contract_focus_counts"] == {
        "baseline_parity_floor": 6,
        "control_event_acknowledgement": 2,
        "minimum_order_intent_runtime": 6,
        "mixed_cancel_terminal_branch": 3,
        "mixed_lineage_runtime": 4,
        "open_only_liquidity_guardrail": 12,
        "post_cancel_target_resolution": 2,
        "pure_orderbook_price_path": 12,
        "queue_priority_lineage_semantics": 2,
        "rank_competition_candidate_filter": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "sell_side_position_limit_guardrail": 1,
        "settlement_lag_two_day_carry": 2,
        "shared_bar_liquidity_queue": 1,
        "side_specific_limit_marketability": 10,
        "stale_lineage_ignore": 3,
        "terminal_higher_order_multibranch": 6,
        "terminal_target_boundary": 2,
        "terminal_target_kind_action_matrix": 6,
        "terminal_target_precedence": 4,
        "topn_same_day_multi_order_funding_chain": 3,
    }


def test_cli_selector_supports_ledger_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "ledger_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "ledger_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_multi_order_same_day_funding_chain_divergence",
        "legacy_next_open_multi_symbol_rank_competition_round_trip_parity",
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
        "legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence",
        "legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence",
        "legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_settlement_lag_two_day_carry_divergence",
        "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
        "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 35
    assert suite_manifest["summary"]["ledger_runtime_contract_case_count"] == 35
    assert suite_manifest["summary"]["ledger_runtime_contract_counts"] == {
        "benign_parity": 8,
        "divergence_only": 5,
        "divergence_then_convergence": 22,
    }
    assert suite_manifest["summary"]["ledger_runtime_contract_focus_counts"] == {
        "rank_competition_candidate_filter": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }


def test_cli_selector_supports_exact_order_cash_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "exact_order_cash_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "exact_order_cash_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 9
    assert suite_manifest["summary"]["exact_order_cash_runtime_contract_case_count"] == 9
    assert suite_manifest["summary"]["exact_order_cash_runtime_contract_counts"] == {
        "benign_parity": 1,
        "divergence_only": 2,
        "divergence_then_convergence": 6,
    }


def test_cli_selector_supports_exact_order_portfolio_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "exact_order_portfolio_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "exact_order_portfolio_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 4
    assert suite_manifest["summary"]["exact_order_portfolio_runtime_contract_case_count"] == 4
    assert suite_manifest["summary"]["exact_order_portfolio_runtime_contract_counts"] == {
        "benign_parity": 2,
        "divergence_then_convergence": 2,
    }


def test_cli_selector_supports_exact_order_execution_runtime_contract_group(tmp_path) -> None:
    output_root = tmp_path / "exact_order_execution_runtime_contract_selector"

    exit_code = main(
        [
            "--case",
            "exact_order_execution_runtime_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
        "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
        "legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
        "legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 14
    assert suite_manifest["summary"]["exact_order_execution_runtime_contract_case_count"] == 14
    assert suite_manifest["summary"]["exact_order_execution_runtime_contract_counts"] == {
        "benign_parity": 2,
        "divergence_only": 12,
    }


def test_cli_selector_supports_exact_order_bridge_contract_group(tmp_path) -> None:
    output_root = tmp_path / "exact_order_bridge_contract_selector"

    exit_code = main(
        [
            "--case",
            "exact_order_bridge_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
        "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
        "legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        "legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        "legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity",
        "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
        "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
        "legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence",
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 27
    assert suite_manifest["summary"]["exact_order_bridge_contract_case_count"] == 27
    assert suite_manifest["summary"]["exact_order_bridge_contract_counts"] == {
        "benign_parity": 5,
        "divergence_only": 14,
        "divergence_then_convergence": 8,
    }


def test_cli_selector_supports_exact_order_multi_order_contract_group(tmp_path) -> None:
    output_root = tmp_path / "exact_order_multi_order_contract_selector"

    exit_code = main(
        [
            "--case",
            "exact_order_multi_order_contract",
            "--engine",
            "v1",
            "--output-dir",
            str(output_root),
        ]
    )

    assert exit_code == 0
    suite_manifest = json.loads((output_root / "shadow_suite_manifest.json").read_text(encoding="utf-8"))
    expected_case_ids = {
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
    }
    assert suite_manifest["selected_case_ids"] == [
        case_id for case_id in list_shadow_case_ids() if case_id in expected_case_ids
    ]
    assert suite_manifest["summary"]["case_count"] == 2
    assert suite_manifest["summary"]["exact_order_multi_order_contract_case_count"] == 2
    assert suite_manifest["summary"]["exact_order_multi_order_contract_counts"] == {
        "benign_parity": 1,
        "divergence_then_convergence": 1,
    }
