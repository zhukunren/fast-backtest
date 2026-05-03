from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v2.adapters.cli import (
    ShadowRunArtifacts,
    _build_shadow_diff,
    _build_shadow_suite_manifest,
    list_shadow_case_ids,
    main,
    run_shadow_case,
    run_shadow_suite,
)
from engine_v2.adapters.shadow import ShadowAdapterRequest, run_shadow_adapter


pytestmark = pytest.mark.unit


def test_shadow_adapter_runs_single_case_without_cli_argparse(tmp_path) -> None:
    result = run_shadow_adapter(
        ShadowAdapterRequest(
            selector="legacy_next_open_hold",
            engine_mode="v2_shadow",
            output_root=tmp_path,
        )
    )

    assert result.selector == "legacy_next_open_hold"
    assert result.engine_mode == "v2_shadow"
    assert result.case_ids == ("legacy_next_open_hold",)
    assert result.output_root == tmp_path
    assert result.unexpected_diff_total == 0
    assert result.suite_manifest["summary"]["case_count"] == 1
    assert result.gate_assessment["evaluation_scope"] == "not_evaluated"
    assert (tmp_path / "shadow_suite_manifest.json").exists()
    assert (tmp_path / "legacy_next_open_hold" / "case_manifest.json").exists()
    assert (tmp_path / "legacy_next_open_hold" / "shadow_diff.json").exists()


def test_shadow_case_registry_is_stable() -> None:
    assert list_shadow_case_ids() == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_bid_ask_round_trip_divergence",
        "legacy_next_open_depth_vwap_hold_divergence",
        "legacy_next_open_fok_insufficient_depth_divergence",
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
        "legacy_next_open_hold",
        "legacy_next_open_limit_day_buy_not_marketable_divergence",
        "legacy_next_open_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_limit_ioc_sell_not_marketable_divergence",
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
        "legacy_next_open_neutral_orderbook_round_trip_parity",
        "legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
        "legacy_next_open_round_trip",
        "legacy_next_open_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_sell_position_limit_round_trip_parity",
        "legacy_next_open_sell_volume_cap_round_trip_divergence",
        "legacy_next_open_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_settlement_lag_two_day_carry_divergence",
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
        "legacy_next_open_trade_function_fok_insufficient_depth_divergence",
        "legacy_next_open_trade_function_hold_parity",
        "legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence",
        "legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence",
        "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
        "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
        "legacy_next_open_trade_function_neutral_orderbook_round_trip_parity",
        "legacy_next_open_trade_function_round_trip_parity",
        "legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence",
        "legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_trade_function_volume_cap_hold_divergence",
        "legacy_next_open_trade_function_zero_volume_hold_divergence",
        "legacy_next_open_volume_cap_hold_divergence",
        "legacy_next_open_zero_volume_hold_divergence",
    )


@pytest.mark.parametrize(
    "case_id",
    (
        "legacy_next_open_hold",
        "legacy_next_open_neutral_orderbook_round_trip_parity",
        "legacy_next_open_round_trip",
    ),
)
def test_v2_shadow_case_writes_expected_artifacts(tmp_path, case_id: str) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    case_dir = tmp_path / case_id
    assert artifacts.output_dir == case_dir
    assert (case_dir / "case_manifest.json").exists()
    assert (case_dir / "v1_result.json").exists()
    assert (case_dir / "v2_result.json").exists()
    assert (case_dir / "shadow_diff.json").exists()

    diff = json.loads((case_dir / "shadow_diff.json").read_text(encoding="utf-8"))
    manifest = json.loads((case_dir / "case_manifest.json").read_text(encoding="utf-8"))
    v1_result = json.loads((case_dir / "v1_result.json").read_text(encoding="utf-8"))
    v2_result = json.loads((case_dir / "v2_result.json").read_text(encoding="utf-8"))
    assert diff["case_id"] == case_id
    assert manifest["coverage"]["legacy_surface"] == "legacy_next_open_long_only"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["trade_pattern"] in {"hold", "round_trip"}
    assert isinstance(v1_result["orders"], list)
    assert isinstance(v1_result["fills"], list)
    assert isinstance(v1_result["events"], list)
    assert isinstance(v1_result["rejections"], list)
    assert isinstance(v1_result["ledger"], list)
    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["category"] == "expected_parity"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "expected_parity"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "expected_parity"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "expected_parity"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["category"] == "expected_parity"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["category"] == "expected_parity"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "expected_parity"
    assert diff["sections"]["ledger"]["status"] == "match"
    assert diff["intentional_divergence_explanation"] is None
    assert "execution_replay" in v2_result
    assert "broker_report" in v2_result
    assert len(v2_result["execution_replay"]) >= 1
    assert len(v2_result["broker_report"]) >= 1


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_settlement_lag_two_day_carry_divergence",
            "divergence_then_convergence",
            "settlement_lag_two_day_carry",
        ),
        (
            "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
            "divergence_then_convergence",
            "settlement_lag_two_day_carry",
        ),
    ),
)
def test_case_manifest_freezes_cash_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["cash_runtime_contract"]["kind"] == expected_kind
    assert manifest["cash_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["cash_runtime_contract"]["summary"], str)
    assert manifest["cash_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_multi_order_cash_chain_partial_fill_parity",
            "benign_parity",
            "same_day_cash_chain_partial_fill",
        ),
        (
            "legacy_next_open_multi_symbol_rank_competition_round_trip_parity",
            "benign_parity",
            "rank_competition_candidate_filter",
        ),
        (
            "legacy_next_open_multi_order_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "same_day_multi_order_funding_chain",
        ),
        (
            "legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "topn_same_day_multi_order_funding_chain",
        ),
        (
            "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "topn_same_day_multi_order_funding_chain",
        ),
    ),
)
def test_case_manifest_freezes_portfolio_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["portfolio_runtime_contract"]["kind"] == expected_kind
    assert manifest["portfolio_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["portfolio_runtime_contract"]["summary"], str)
    assert manifest["portfolio_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
            "divergence_then_convergence",
            "same_day_proceeds_pending_bucket_order",
        ),
        (
            "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
            "benign_parity",
            "same_day_cash_chain_partial_fill",
        ),
        (
            "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
            "benign_parity",
            "rank_competition_candidate_filter",
        ),
        (
            "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "same_day_multi_order_funding_chain",
        ),
        (
            "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "topn_same_day_multi_order_funding_chain",
        ),
    ),
)
def test_case_manifest_freezes_ledger_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["ledger_runtime_contract"]["kind"] == expected_kind
    assert manifest["ledger_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["ledger_runtime_contract"]["summary"], str)
    assert manifest["ledger_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_shared_bar_liquidity_queue_parity",
            "benign_parity",
            "shared_bar_liquidity_queue",
        ),
        (
            "legacy_next_open_sell_position_limit_round_trip_parity",
            "benign_parity",
            "sell_side_position_limit_guardrail",
        ),
        (
            "legacy_next_open_fok_insufficient_depth_divergence",
            "divergence_only",
            "minimum_order_intent_runtime",
        ),
        (
            "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
            "divergence_only",
            "side_specific_limit_marketability",
        ),
        (
            "legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
            "divergence_only",
            "pure_orderbook_price_path",
        ),
        (
            "legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence",
            "divergence_only",
            "open_only_liquidity_guardrail",
        ),
    ),
)
def test_case_manifest_freezes_execution_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["execution_runtime_contract"]["kind"] == expected_kind
    assert manifest["execution_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["execution_runtime_contract"]["summary"], str)
    assert manifest["execution_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_gtc_resting_priority_queue_parity",
            "benign_parity",
            "queue_priority_lineage_semantics",
        ),
        (
            "legacy_next_open_gtc_cancel_acknowledged_parity",
            "benign_parity",
            "control_event_acknowledgement",
        ),
        (
            "legacy_next_open_gtc_modify_then_replace_same_day_parity",
            "benign_parity",
            "mixed_lineage_runtime",
        ),
        (
            "legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
            "benign_parity",
            "mixed_cancel_terminal_branch",
        ),
        (
            "legacy_next_open_gtc_stale_modify_ignored_parity",
            "benign_parity",
            "stale_lineage_ignore",
        ),
        (
            "legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
            "benign_parity",
            "post_cancel_target_resolution",
        ),
        (
            "legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
            "benign_parity",
            "terminal_target_boundary",
        ),
        (
            "legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
            "benign_parity",
            "terminal_target_precedence",
        ),
        (
            "legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
            "benign_parity",
            "terminal_target_kind_action_matrix",
        ),
        (
            "legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
            "benign_parity",
            "terminal_higher_order_multibranch",
        ),
    ),
)
def test_case_manifest_freezes_control_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["control_runtime_contract"]["kind"] == expected_kind
    assert manifest["control_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["control_runtime_contract"]["summary"], str)
    assert manifest["control_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
            "divergence_only",
            "side_specific_limit_marketability",
        ),
        (
            "legacy_next_open_gtc_resting_priority_queue_parity",
            "benign_parity",
            "queue_priority_lineage_semantics",
        ),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
            "divergence_then_convergence",
            "same_day_proceeds_pending_bucket_order",
        ),
    ),
)
def test_case_manifest_freezes_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["runtime_contract"]["kind"] == expected_kind
    assert manifest["runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["runtime_contract"]["summary"], str)
    assert manifest["runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "benign_parity", "baseline_parity_floor"),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
            "divergence_only",
            "side_specific_limit_marketability",
        ),
        (
            "legacy_next_open_gtc_resting_priority_queue_parity",
            "benign_parity",
            "queue_priority_lineage_semantics",
        ),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
            "divergence_then_convergence",
            "same_day_proceeds_pending_bucket_order",
        ),
        (
            "legacy_next_open_trade_function_round_trip_parity",
            "benign_parity",
            "baseline_parity_floor",
        ),
    ),
)
def test_case_manifest_freezes_replace_gate_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["replace_gate_contract"]["kind"] == expected_kind
    assert manifest["replace_gate_contract"]["focus"] == expected_focus
    assert isinstance(manifest["replace_gate_contract"]["summary"], str)
    assert manifest["replace_gate_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
            "divergence_then_convergence",
            "same_day_proceeds_pending_bucket_order",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_cash_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_cash_runtime_contract"]["kind"] == expected_kind
    assert manifest["exact_order_cash_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_cash_runtime_contract"]["summary"], str)
    assert manifest["exact_order_cash_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
            "benign_parity",
            "same_day_cash_chain_partial_fill",
        ),
        (
            "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
            "benign_parity",
            "rank_competition_candidate_filter",
        ),
        (
            "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "same_day_multi_order_funding_chain",
        ),
        (
            "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "topn_same_day_multi_order_funding_chain",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_portfolio_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_portfolio_runtime_contract"]["kind"] == expected_kind
    assert manifest["exact_order_portfolio_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_portfolio_runtime_contract"]["summary"], str)
    assert manifest["exact_order_portfolio_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
            "divergence_only",
            "minimum_order_intent_runtime",
        ),
        (
            "legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
            "divergence_only",
            "side_specific_limit_marketability",
        ),
        (
            "legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
            "divergence_only",
            "pure_orderbook_price_path",
        ),
        (
            "legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
            "benign_parity",
            "open_only_liquidity_guardrail",
        ),
        (
            "legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
            "divergence_only",
            "open_only_liquidity_guardrail",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_execution_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_execution_runtime_contract"]["kind"] == expected_kind
    assert manifest["exact_order_execution_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_execution_runtime_contract"]["summary"], str)
    assert manifest["exact_order_execution_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "cash_runtime_bridge",
        ),
        (
            "legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
            "benign_parity",
            "portfolio_runtime_bridge",
        ),
        (
            "legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
            "divergence_only",
            "execution_runtime_bridge",
        ),
        (
            "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
            "divergence_then_convergence",
            "cash_runtime_bridge",
        ),
        (
            "legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "portfolio_runtime_bridge",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_bridge_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_bridge_contract"]["kind"] == expected_kind
    assert manifest["exact_order_bridge_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_bridge_contract"]["summary"], str)
    assert manifest["exact_order_bridge_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
            "benign_parity",
            "same_day_cash_chain_partial_fill",
        ),
        (
            "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "same_day_multi_order_funding_chain",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_multi_order_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_multi_order_contract"]["kind"] == expected_kind
    assert manifest["exact_order_multi_order_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_multi_order_contract"]["summary"], str)
    assert manifest["exact_order_multi_order_contract"]["summary"]


def test_shadow_suite_manifest_summarizes_coverage_contract(tmp_path) -> None:
    artifacts = run_shadow_suite(
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest_path = tmp_path / "shadow_suite_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert artifacts.case_ids == list_shadow_case_ids()
    assert manifest["selected_case_ids"] == list(list_shadow_case_ids())
    assert manifest["summary"]["case_count"] == 117
    assert manifest["summary"]["case_status_counts"] == {
        "expected_parity_verified": 52,
        "intentional_divergence_verified": 65,
    }
    assert manifest["summary"]["comparison_status_counts"] == {
        "verified": 117,
    }
    assert manifest["summary"]["comparison_type_counts"] == {
        "expected_parity": 52,
        "intentional_divergence": 65,
    }
    assert manifest["summary"]["intentional_divergence_status_counts"] == {
        "not_applicable": 52,
        "verified": 65,
    }
    assert manifest["summary"]["intentional_divergence_reason_counts"] == {
        "ask_spread_cash_limit": 3,
        "bid_ask_round_trip_spread": 3,
        "day_buy_limit_not_marketable": 2,
        "day_sell_limit_not_marketable": 3,
        "fok_insufficient_depth": 3,
        "ioc_buy_limit_not_marketable": 3,
        "ioc_sell_limit_not_marketable": 2,
        "later_bar_gtc_limit_cross": 3,
        "open_only_volume_cap": 2,
        "orderbook_depth_vwap": 3,
        "run_end_pending_proceeds_carry": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "sell_bid_depth_vwap": 3,
        "sell_open_only_volume_cap": 2,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
        "sell_zero_volume_rejection": 3,
        "zero_volume_rejection": 3,
    }
    assert manifest["summary"]["bridge_gap_reason_counts"] == {}
    assert manifest["summary"]["unexpected_diff_total"] == 0
    assert manifest["summary"]["unexpected_diff_case_count"] == 0
    assert manifest["gate_assessment"]["evaluation_scope"] == "full_suite_v2_shadow"
    assert manifest["gate_assessment"]["stage"] == "adapter_gate_ready_rollout_gate_closed"
    assert manifest["gate_assessment"]["replace_gate"]["status"] == "ready"
    assert manifest["gate_assessment"]["replace_gate"]["blocking_reasons"] == []
    assert manifest["gate_assessment"]["replace_gate"]["evidence"]["replace_gate_contract_case_count"] == 117
    assert [item["item_id"] for item in manifest["gate_assessment"]["replace_gate"]["readiness_items"]] == [
        "replace_gate_contract_closed",
    ]
    assert [item["status"] for item in manifest["gate_assessment"]["replace_gate"]["readiness_items"]] == [
        "ready",
    ]
    assert manifest["gate_assessment"]["adapter_gate"]["status"] == "ready"
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["shadow_entry_boundary"] == (
        "repo_local_cli_and_python_adapter"
    )
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["allowed_shadow_entry_surfaces"] == [
        "repo_local_cli_v2_shadow",
        "repo_local_python_shadow_adapter",
    ]
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["runtime_entry_boundary"] == (
        "v2_internal_non_fixed_runtime_adapter"
    )
    assert manifest["gate_assessment"]["adapter_gate"]["evidence"]["allowed_runtime_entry_surfaces"] == [
        "v2_internal_non_fixed_runtime_adapter",
    ]
    assert (
        manifest["gate_assessment"]["adapter_gate"]["evidence"]["runtime_adapter_contract"]
        == "RuntimeAdapterRequest_to_RuntimeAdapterResult"
    )
    assert (
        manifest["gate_assessment"]["adapter_gate"]["evidence"]["ledger_cash_policy"]
        == "adapter_consumer_caveat_frozen"
    )
    assert manifest["gate_assessment"]["adapter_gate"]["blocking_reasons"] == []
    assert [item["item_id"] for item in manifest["gate_assessment"]["adapter_gate"]["readiness_items"]] == [
        "replace_gate_boundary_closed",
        "fixed_shadow_only_boundary_lifted",
        "non_fixed_runtime_surface_contract_frozen",
        "suite_wide_ledger_cash_policy_decided",
        "adapter_input_contract_frozen",
        "adapter_output_contract_frozen",
        "adapter_consumer_boundary_frozen",
        "adapter_invocation_ownership_frozen",
    ]
    assert [item["status"] for item in manifest["gate_assessment"]["adapter_gate"]["readiness_items"]] == [
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
    ]
    fixed_boundary_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][1]
    assert fixed_boundary_item["item_id"] == "fixed_shadow_only_boundary_lifted"
    assert fixed_boundary_item["evidence"] == {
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
                "case_count": 117,
            },
            {
                "surface": "repo_local_cli_v2_shadow",
                "status": "covered",
                "contract": "cli_shadow_adapter_contract",
                "case_count": 117,
            },
            {
                "surface": "repo_local_python_shadow_adapter",
                "status": "covered",
                "contract": "ShadowAdapterRequest_to_ShadowAdapterResult",
                "case_count": 117,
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
                "status": "contract_frozen_rollout_blocked",
                "contract": "production_runtime_surface_contract",
                "maturity": "production_runtime_surface_contract_frozen_rollout_closed",
                "callable_entrypoint": "not_open",
            },
            {
                "surface": "default_entrypoint_surface",
                "status": "blocked",
                "required_contract": "default_entrypoint_cutover_decision",
            },
        ],
        "required_next_surface": "production_runtime_surface_implementation_and_rollout_approval",
        "lift_decision_status": "non_fixed_runtime_surface_lifted",
        "full_suite_selector": "all",
        "replace_gate_selector": "replace_gate_contract",
        "runtime_contract_selector": "runtime_contract",
        "fixed_case_count": 117,
        "replace_gate_contract_case_count": 117,
        "runtime_contract_case_count": 111,
        "baseline_parity_floor_case_count": 6,
        "expected_parity_case_count": 52,
        "intentional_divergence_case_count": 65,
        "non_fixed_input_space": "v2_internal_runtime_adapter_frozen",
        "production_runtime_surface": "contract_frozen_not_open",
        "production_runtime_surface_contract": "production_runtime_surface_contract",
        "production_runtime_surface_maturity": "production_runtime_surface_contract_frozen_rollout_closed",
        "production_runtime_callable_entrypoint": "not_open",
        "production_runtime_implementation_boundary_contract": (
            "production_runtime_implementation_boundary_contract"
        ),
        "production_io_adapter_contract": "production_io_adapter_contract",
        "production_io_adapter_maturity": "production_io_adapter_contract_frozen_not_implemented",
        "production_io_implementation_plan_contract": "production_io_implementation_plan_contract",
        "production_io_implementation_plan_maturity": (
            "production_io_implementation_plan_contract_frozen_not_executed"
        ),
        "production_io_implementation_plan_status": "not_executed",
        "production_io_implementation_execution_approval_contract": (
            "production_io_implementation_execution_approval_contract"
        ),
        "production_io_implementation_execution_approval_maturity": (
            "production_io_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_io_implementation_execution_approval_status": "not_approved",
        "production_calendar_corporate_action_adapter_contract": (
            "production_calendar_corporate_action_adapter_contract"
        ),
        "production_calendar_corporate_action_adapter_maturity": (
            "production_calendar_corporate_action_adapter_contract_frozen_not_implemented"
        ),
        "production_calendar_corporate_action_implementation_plan_contract": (
            "production_calendar_corporate_action_implementation_plan_contract"
        ),
        "production_calendar_corporate_action_implementation_plan_maturity": (
            "production_calendar_corporate_action_implementation_plan_contract_frozen_not_executed"
        ),
        "production_calendar_corporate_action_implementation_plan_status": "not_executed",
        "production_calendar_corporate_action_implementation_execution_approval_contract": (
            "production_calendar_corporate_action_implementation_execution_approval_contract"
        ),
        "production_calendar_corporate_action_implementation_execution_approval_maturity": (
            "production_calendar_corporate_action_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_calendar_corporate_action_implementation_execution_approval_status": "not_approved",
        "production_broker_rule_profile_contract": "production_broker_rule_profile_contract",
        "production_broker_rule_profile_maturity": (
            "production_broker_rule_profile_contract_frozen_not_implemented"
        ),
        "production_broker_rule_profile_implementation_plan_contract": (
            "production_broker_rule_profile_implementation_plan_contract"
        ),
        "production_broker_rule_profile_implementation_plan_maturity": (
            "production_broker_rule_profile_implementation_plan_contract_frozen_not_executed"
        ),
        "production_broker_rule_profile_implementation_plan_status": "not_executed",
        "production_broker_rule_profile_implementation_execution_approval_contract": (
            "production_broker_rule_profile_implementation_execution_approval_contract"
        ),
        "production_broker_rule_profile_implementation_execution_approval_maturity": (
            "production_broker_rule_profile_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_broker_rule_profile_implementation_execution_approval_status": "not_approved",
        "production_rollout_observability_contract": "production_rollout_observability_contract",
        "production_rollout_observability_maturity": (
            "production_rollout_observability_contract_frozen_not_implemented"
        ),
        "production_rollout_observability_implementation_plan_contract": (
            "production_rollout_observability_implementation_plan_contract"
        ),
        "production_rollout_observability_implementation_plan_maturity": (
            "production_rollout_observability_implementation_plan_contract_frozen_not_executed"
        ),
        "production_rollout_observability_implementation_plan_status": "not_executed",
        "production_rollout_observability_implementation_execution_approval_contract": (
            "production_rollout_observability_implementation_execution_approval_contract"
        ),
        "production_rollout_observability_implementation_execution_approval_maturity": (
            "production_rollout_observability_implementation_execution_approval_contract_frozen_not_approved"
        ),
        "production_rollout_observability_implementation_execution_approval_status": "not_approved",
        "production_runtime_consumer_ownership_contract": "production_runtime_consumer_ownership_contract",
        "production_runtime_frozen_child_contracts": [
            "production_runtime_implementation_boundary_contract",
            "production_runtime_consumer_ownership_contract",
        ],
        "production_runtime_required_boundaries": [
            "production_io_boundary",
            "calendar_corporate_action_boundary",
            "margin_short_borrow_house_rule_boundary",
            "global_expected_parity_scope_decision",
            "main_project_consumer_ownership_boundary",
            "rollout_approval_boundary",
        ],
        "default_entrypoint_surface": "not_frozen",
    }
    non_fixed_runtime_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][2]
    assert non_fixed_runtime_item["item_id"] == "non_fixed_runtime_surface_contract_frozen"
    assert non_fixed_runtime_item["evidence"] == {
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
        "production_runtime_surface": "contract_frozen_not_open",
        "production_runtime_surface_contract": "production_runtime_surface_contract",
        "production_runtime_implementation_boundary_contract": (
            "production_runtime_implementation_boundary_contract"
        ),
        "production_io_adapter_contract": "production_io_adapter_contract",
        "production_io_implementation_plan_contract": "production_io_implementation_plan_contract",
        "production_io_implementation_execution_approval_contract": (
            "production_io_implementation_execution_approval_contract"
        ),
        "production_calendar_corporate_action_adapter_contract": (
            "production_calendar_corporate_action_adapter_contract"
        ),
        "production_calendar_corporate_action_implementation_plan_contract": (
            "production_calendar_corporate_action_implementation_plan_contract"
        ),
        "production_calendar_corporate_action_implementation_execution_approval_contract": (
            "production_calendar_corporate_action_implementation_execution_approval_contract"
        ),
        "production_broker_rule_profile_contract": "production_broker_rule_profile_contract",
        "production_broker_rule_profile_implementation_plan_contract": (
            "production_broker_rule_profile_implementation_plan_contract"
        ),
        "production_broker_rule_profile_implementation_execution_approval_contract": (
            "production_broker_rule_profile_implementation_execution_approval_contract"
        ),
        "production_rollout_observability_contract": "production_rollout_observability_contract",
        "production_rollout_observability_implementation_plan_contract": (
            "production_rollout_observability_implementation_plan_contract"
        ),
        "production_rollout_observability_implementation_execution_approval_contract": (
            "production_rollout_observability_implementation_execution_approval_contract"
        ),
        "production_runtime_consumer_ownership_contract": "production_runtime_consumer_ownership_contract",
        "default_entrypoint_surface": "not_frozen",
    }
    ledger_cash_policy_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][3]
    assert ledger_cash_policy_item["item_id"] == "suite_wide_ledger_cash_policy_decided"
    assert ledger_cash_policy_item["evidence"] == {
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
        "cash_runtime_contract_case_count": 25,
        "cash_runtime_contract_counts": {
            "benign_parity": 3,
            "divergence_only": 5,
            "divergence_then_convergence": 17,
        },
        "portfolio_runtime_contract_case_count": 10,
        "portfolio_runtime_contract_counts": {
            "benign_parity": 5,
            "divergence_then_convergence": 5,
        },
        "ledger_runtime_contract_case_count": 35,
        "ledger_runtime_contract_counts": {
            "benign_parity": 8,
            "divergence_only": 5,
            "divergence_then_convergence": 22,
        },
        "replace_gate_contract_case_count": 117,
        "runtime_contract_case_count": 111,
        "intermediate_ledger_rows_status": "contains_intentional_divergence_and_later_convergence",
        "global_expected_parity_contract": "not_frozen",
        "rollout_implication": "production_consumers_must_still_wait_for_rollout_gate",
    }
    input_contract_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][4]
    assert input_contract_item["item_id"] == "adapter_input_contract_frozen"
    assert input_contract_item["evidence"] == {
        "shadow_entry_boundary": "repo_local_cli_and_python_adapter",
        "input_contract_status": "non_cli_request_object_frozen",
        "invocation_mode": "python_adapter",
        "request_object": "ShadowAdapterRequest",
        "request_entrypoint": "engine_v2.adapters.shadow.run_shadow_adapter",
        "selector_field": "selector",
        "selector_argument": "--case",
        "supported_selectors": [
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
        ],
        "selector_contract_scope": "repo_local_case_id_or_selector",
        "full_suite_selector": "all",
        "partial_selector_support": "enabled",
        "engine_mode_field": "engine_mode",
        "engine_argument": "--engine",
        "supported_engine_modes": ["v1", "v2_shadow", "v2"],
        "output_root_field": "output_root",
        "output_directory_argument": "--output-dir",
        "default_output_root": "D:\\项目\\急速回测_重构版\\projects\\engine_v2\\out\\v2_shadow",
        "list_cases_flag": "--list-cases",
        "non_cli_request_object": "ShadowAdapterRequest",
    }
    output_contract_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][5]
    assert output_contract_item["item_id"] == "adapter_output_contract_frozen"
    assert output_contract_item["evidence"] == {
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
    }
    consumer_boundary_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][6]
    assert consumer_boundary_item["item_id"] == "adapter_consumer_boundary_frozen"
    assert consumer_boundary_item["evidence"] == {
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
    }
    invocation_ownership_item = manifest["gate_assessment"]["adapter_gate"]["readiness_items"][7]
    assert invocation_ownership_item["item_id"] == "adapter_invocation_ownership_frozen"
    assert invocation_ownership_item["evidence"] == {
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
    }
    assert manifest["gate_assessment"]["rollout_gate"]["status"] == "not_ready"
    assert [reason["reason_code"] for reason in manifest["gate_assessment"]["rollout_gate"]["blocking_reasons"]] == [
        "production_runtime_surfaces_unclosed",
        "default_entrypoint_not_open",
    ]
    assert [item["item_id"] for item in manifest["gate_assessment"]["rollout_gate"]["readiness_items"]] == [
        "adapter_gate_open",
        "production_runtime_surface_contract_frozen",
        "production_runtime_implementation_boundary_frozen",
        "production_runtime_consumer_ownership_frozen",
        "production_io_adapter_contract_frozen",
        "production_io_implementation_plan_contract_frozen",
        "production_io_implementation_execution_approval_contract_frozen",
        "production_calendar_corporate_action_adapter_contract_frozen",
        "production_calendar_corporate_action_implementation_plan_contract_frozen",
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen",
        "production_broker_rule_profile_contract_frozen",
        "production_broker_rule_profile_implementation_plan_contract_frozen",
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen",
        "production_rollout_observability_contract_frozen",
        "production_rollout_observability_implementation_plan_contract_frozen",
        "production_rollout_observability_implementation_execution_approval_contract_frozen",
        "production_runtime_surfaces_closed",
        "default_entrypoint_cutover_approved",
    ]
    assert [item["status"] for item in manifest["gate_assessment"]["rollout_gate"]["readiness_items"]] == [
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "ready",
        "blocked",
        "blocked",
    ]
    production_runtime_contract_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][1]
    assert production_runtime_contract_item["item_id"] == "production_runtime_surface_contract_frozen"
    assert production_runtime_contract_item["evidence"]["surface"] == "production_runtime_surface"
    assert production_runtime_contract_item["evidence"]["contract"] == "production_runtime_surface_contract"
    assert production_runtime_contract_item["evidence"]["maturity"] == (
        "production_runtime_surface_contract_frozen_rollout_closed"
    )
    assert production_runtime_contract_item["evidence"]["callable_entrypoint"] == "not_open"
    assert production_runtime_contract_item["evidence"]["frozen_child_contracts"] == [
        "production_runtime_implementation_boundary_contract",
        "production_runtime_consumer_ownership_contract",
    ]
    production_runtime_implementation_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][2]
    assert production_runtime_implementation_item["item_id"] == (
        "production_runtime_implementation_boundary_frozen"
    )
    assert production_runtime_implementation_item["evidence"]["contract"] == (
        "production_runtime_implementation_boundary_contract"
    )
    assert production_runtime_implementation_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_runtime_implementation_item["evidence"]["callable_entrypoint"] == "not_open"
    assert production_runtime_implementation_item["evidence"]["production_io_adapter_contract"] == (
        "production_io_adapter_contract"
    )
    assert production_runtime_implementation_item["evidence"]["production_io_implementation_plan_contract"] == (
        "production_io_implementation_plan_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_io_implementation_execution_approval_contract"
    ] == "production_io_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_calendar_corporate_action_adapter_contract"
    ] == "production_calendar_corporate_action_adapter_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_calendar_corporate_action_implementation_plan_contract"
    ] == "production_calendar_corporate_action_implementation_plan_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    ] == "production_calendar_corporate_action_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"]["production_broker_rule_profile_contract"] == (
        "production_broker_rule_profile_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_broker_rule_profile_implementation_plan_contract"
    ] == "production_broker_rule_profile_implementation_plan_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_broker_rule_profile_implementation_execution_approval_contract"
    ] == "production_broker_rule_profile_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"]["production_rollout_observability_contract"] == (
        "production_rollout_observability_contract"
    )
    assert production_runtime_implementation_item["evidence"][
        "production_rollout_observability_implementation_plan_contract"
    ] == "production_rollout_observability_implementation_plan_contract"
    assert production_runtime_implementation_item["evidence"][
        "production_rollout_observability_implementation_execution_approval_contract"
    ] == "production_rollout_observability_implementation_execution_approval_contract"
    assert production_runtime_implementation_item["evidence"]["frozen_child_contracts"] == [
        "production_io_adapter_contract",
        "production_io_implementation_plan_contract",
        "production_io_implementation_execution_approval_contract",
        "production_calendar_corporate_action_adapter_contract",
        "production_calendar_corporate_action_implementation_plan_contract",
        "production_calendar_corporate_action_implementation_execution_approval_contract",
        "production_broker_rule_profile_contract",
        "production_broker_rule_profile_implementation_plan_contract",
        "production_broker_rule_profile_implementation_execution_approval_contract",
        "production_rollout_observability_contract",
        "production_rollout_observability_implementation_plan_contract",
        "production_rollout_observability_implementation_execution_approval_contract",
    ]
    assert "production_io_adapter_not_implemented" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_io_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_calendar_corporate_action_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_calendar_corporate_action_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_broker_rule_profile_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_broker_rule_profile_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_rollout_observability_implementation_plan_not_executed" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    assert "production_rollout_observability_implementation_execution_approval_not_granted" in (
        production_runtime_implementation_item["evidence"]["open_implementation_items"]
    )
    production_runtime_ownership_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][3]
    assert production_runtime_ownership_item["item_id"] == "production_runtime_consumer_ownership_frozen"
    assert production_runtime_ownership_item["evidence"]["contract"] == (
        "production_runtime_consumer_ownership_contract"
    )
    assert production_runtime_ownership_item["evidence"]["consumer_policy"] == "pre_rollout_descriptor_only"
    assert "main_project_runtime_chain" in production_runtime_ownership_item["evidence"]["blocked_consumers"]
    production_io_adapter_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][4]
    assert production_io_adapter_item["item_id"] == "production_io_adapter_contract_frozen"
    assert production_io_adapter_item["evidence"]["surface"] == "production_io_adapter"
    assert production_io_adapter_item["evidence"]["contract"] == "production_io_adapter_contract"
    assert production_io_adapter_item["evidence"]["implementation_plan_contract"] == (
        "production_io_implementation_plan_contract"
    )
    assert production_io_adapter_item["evidence"]["adapter_entrypoint"] == "not_implemented"
    assert production_io_adapter_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "market_data_source" in production_io_adapter_item["evidence"]["input_channels"]
    assert "diagnostics_audit_sink" in production_io_adapter_item["evidence"]["output_channels"]
    assert "sorted_file_lists_by_casefold" in production_io_adapter_item["evidence"]["determinism_requirements"]
    production_io_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][5]
    assert production_io_plan_item["item_id"] == "production_io_implementation_plan_contract_frozen"
    assert production_io_plan_item["evidence"]["surface"] == "production_io_implementation_plan"
    assert production_io_plan_item["evidence"]["contract"] == "production_io_implementation_plan_contract"
    assert production_io_plan_item["evidence"]["maturity"] == (
        "production_io_implementation_plan_contract_frozen_not_executed"
    )
    assert production_io_plan_item["evidence"]["execution_approval_contract"] == (
        "production_io_implementation_execution_approval_contract"
    )
    assert production_io_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_io_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_io_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "source_contract_binding_phase" in production_io_plan_item["evidence"]["implementation_phases"]
    assert "implement_run_result_and_diagnostics_sinks" in production_io_plan_item["evidence"][
        "required_work_items"
    ]
    assert "trade_date_sorting_guardrails_verified" in production_io_plan_item["evidence"]["validation_gates"]
    assert "do_not_open_default_entrypoint_before_rollout_approval" in production_io_plan_item["evidence"][
        "rollback_constraints"
    ]
    production_io_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][6]
    assert production_io_approval_item["item_id"] == (
        "production_io_implementation_execution_approval_contract_frozen"
    )
    assert production_io_approval_item["evidence"]["surface"] == (
        "production_io_implementation_execution_approval"
    )
    assert production_io_approval_item["evidence"]["contract"] == (
        "production_io_implementation_execution_approval_contract"
    )
    assert production_io_approval_item["evidence"]["maturity"] == (
        "production_io_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_io_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_io_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_io_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_io_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_io_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "source_sink_contract_inventory_defined" in (
        production_io_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "implementation_plan_manifest_snapshot" in (
        production_io_approval_item["evidence"]["evidence_requirements"]
    )
    assert "no_secret_material_in_audit_artifacts" in (
        production_io_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_open_default_entrypoint" in (
        production_io_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_io_approval_item["evidence"]["non_goals"]
    production_calendar_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][7]
    assert production_calendar_item["item_id"] == "production_calendar_corporate_action_adapter_contract_frozen"
    assert production_calendar_item["evidence"]["surface"] == "production_calendar_corporate_action_adapter"
    assert production_calendar_item["evidence"]["contract"] == (
        "production_calendar_corporate_action_adapter_contract"
    )
    assert production_calendar_item["evidence"]["implementation_plan_contract"] == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert production_calendar_item["evidence"]["adapter_entrypoint"] == "not_implemented"
    assert production_calendar_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "trading_calendar_source" in production_calendar_item["evidence"]["input_channels"]
    assert "corporate_action_events_surface" in (
        production_calendar_item["evidence"]["normalized_output_surfaces"]
    )
    assert "explicit_adjustment_policy" in production_calendar_item["evidence"]["determinism_requirements"]
    production_calendar_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][8]
    assert production_calendar_plan_item["item_id"] == (
        "production_calendar_corporate_action_implementation_plan_contract_frozen"
    )
    assert production_calendar_plan_item["evidence"]["surface"] == (
        "production_calendar_corporate_action_implementation_plan"
    )
    assert production_calendar_plan_item["evidence"]["contract"] == (
        "production_calendar_corporate_action_implementation_plan_contract"
    )
    assert production_calendar_plan_item["evidence"]["maturity"] == (
        "production_calendar_corporate_action_implementation_plan_contract_frozen_not_executed"
    )
    assert production_calendar_plan_item["evidence"]["execution_approval_contract"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert production_calendar_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_calendar_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_calendar_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "calendar_provider_contract_binding_phase" in (
        production_calendar_plan_item["evidence"]["implementation_phases"]
    )
    assert "bind_adjustment_factor_and_corporate_action_sources" in (
        production_calendar_plan_item["evidence"]["required_work_items"]
    )
    assert "corporate_action_effective_date_order_snapshot_passes" in (
        production_calendar_plan_item["evidence"]["validation_gates"]
    )
    assert "retain_last_known_adjustment_policy_reference" in (
        production_calendar_plan_item["evidence"]["rollback_constraints"]
    )
    production_calendar_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][9]
    assert production_calendar_approval_item["item_id"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen"
    )
    assert production_calendar_approval_item["evidence"]["surface"] == (
        "production_calendar_corporate_action_implementation_execution_approval"
    )
    assert production_calendar_approval_item["evidence"]["contract"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract"
    )
    assert production_calendar_approval_item["evidence"]["maturity"] == (
        "production_calendar_corporate_action_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_calendar_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_calendar_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_calendar_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_calendar_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_calendar_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "calendar_provider_contract_inventory_defined" in (
        production_calendar_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "corporate_action_effective_date_order_review" in (
        production_calendar_approval_item["evidence"]["evidence_requirements"]
    )
    assert "adjustment_policy_fixture_snapshot_passes" in (
        production_calendar_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_bind_real_calendar_or_corporate_action_providers" in (
        production_calendar_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_calendar_approval_item["evidence"]["non_goals"]
    production_broker_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][10]
    assert production_broker_item["item_id"] == "production_broker_rule_profile_contract_frozen"
    assert production_broker_item["evidence"]["surface"] == "production_broker_rule_profile"
    assert production_broker_item["evidence"]["contract"] == "production_broker_rule_profile_contract"
    assert production_broker_item["evidence"]["implementation_plan_contract"] == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert production_broker_item["evidence"]["provider_entrypoint"] == "not_implemented"
    assert production_broker_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "margin_rate_source" in production_broker_item["evidence"]["input_channels"]
    assert "short_borrow_policy_surface" in production_broker_item["evidence"]["normalized_rule_surfaces"]
    assert "explicit_rounding_policy" in production_broker_item["evidence"]["determinism_requirements"]
    production_broker_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][11]
    assert production_broker_plan_item["item_id"] == (
        "production_broker_rule_profile_implementation_plan_contract_frozen"
    )
    assert production_broker_plan_item["evidence"]["surface"] == (
        "production_broker_rule_profile_implementation_plan"
    )
    assert production_broker_plan_item["evidence"]["contract"] == (
        "production_broker_rule_profile_implementation_plan_contract"
    )
    assert production_broker_plan_item["evidence"]["maturity"] == (
        "production_broker_rule_profile_implementation_plan_contract_frozen_not_executed"
    )
    assert production_broker_plan_item["evidence"]["execution_approval_contract"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert production_broker_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_broker_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_broker_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "broker_rule_provider_contract_binding_phase" in (
        production_broker_plan_item["evidence"]["implementation_phases"]
    )
    assert "bind_fee_tax_margin_and_borrow_sources" in (
        production_broker_plan_item["evidence"]["required_work_items"]
    )
    assert "rule_effective_date_order_snapshot_passes" in (
        production_broker_plan_item["evidence"]["validation_gates"]
    )
    assert "retain_last_known_fee_tax_schedule_reference" in (
        production_broker_plan_item["evidence"]["rollback_constraints"]
    )
    production_broker_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][12]
    assert production_broker_approval_item["item_id"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen"
    )
    assert production_broker_approval_item["evidence"]["surface"] == (
        "production_broker_rule_profile_implementation_execution_approval"
    )
    assert production_broker_approval_item["evidence"]["contract"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract"
    )
    assert production_broker_approval_item["evidence"]["maturity"] == (
        "production_broker_rule_profile_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_broker_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_broker_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_broker_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_broker_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_broker_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "broker_rule_provider_contract_inventory_defined" in (
        production_broker_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "rule_effective_date_order_review" in (
        production_broker_approval_item["evidence"]["evidence_requirements"]
    )
    assert "broker_rule_schema_contract_tests_pass" in (
        production_broker_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_bind_real_broker_rule_providers" in (
        production_broker_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_broker_approval_item["evidence"]["non_goals"]
    production_observability_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][13]
    assert production_observability_item["item_id"] == "production_rollout_observability_contract_frozen"
    assert production_observability_item["evidence"]["surface"] == "production_rollout_observability"
    assert production_observability_item["evidence"]["contract"] == "production_rollout_observability_contract"
    assert production_observability_item["evidence"]["implementation_plan_contract"] == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert production_observability_item["evidence"]["pipeline_entrypoint"] == "not_implemented"
    assert production_observability_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "parity_drift_signal" in production_observability_item["evidence"]["signal_channels"]
    assert "rollback_decision_log_artifact" in production_observability_item["evidence"]["audit_artifacts"]
    assert "rollback_required_alert" in production_observability_item["evidence"]["alert_surfaces"]
    assert "rollback_owner_acknowledgement" in production_observability_item["evidence"]["rollback_evidence"]
    production_observability_plan_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][14]
    assert production_observability_plan_item["item_id"] == (
        "production_rollout_observability_implementation_plan_contract_frozen"
    )
    assert production_observability_plan_item["evidence"]["surface"] == (
        "production_rollout_observability_implementation_plan"
    )
    assert production_observability_plan_item["evidence"]["contract"] == (
        "production_rollout_observability_implementation_plan_contract"
    )
    assert production_observability_plan_item["evidence"]["maturity"] == (
        "production_rollout_observability_implementation_plan_contract_frozen_not_executed"
    )
    assert production_observability_plan_item["evidence"]["execution_approval_contract"] == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert production_observability_plan_item["evidence"]["implementation_status"] == "not_executed"
    assert production_observability_plan_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_observability_plan_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "signal_pipeline_contract_binding_phase" in (
        production_observability_plan_item["evidence"]["implementation_phases"]
    )
    assert "implement_rollback_evidence_store_contract" in (
        production_observability_plan_item["evidence"]["required_work_items"]
    )
    assert "alert_threshold_fixture_snapshot_passes" in (
        production_observability_plan_item["evidence"]["validation_gates"]
    )
    assert "retain_last_known_rollout_decision_log_reference" in (
        production_observability_plan_item["evidence"]["rollback_constraints"]
    )
    production_observability_approval_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][15]
    assert production_observability_approval_item["item_id"] == (
        "production_rollout_observability_implementation_execution_approval_contract_frozen"
    )
    assert production_observability_approval_item["evidence"]["surface"] == (
        "production_rollout_observability_implementation_execution_approval"
    )
    assert production_observability_approval_item["evidence"]["contract"] == (
        "production_rollout_observability_implementation_execution_approval_contract"
    )
    assert production_observability_approval_item["evidence"]["maturity"] == (
        "production_rollout_observability_implementation_execution_approval_contract_frozen_not_approved"
    )
    assert production_observability_approval_item["evidence"]["approval_status"] == "not_approved"
    assert production_observability_approval_item["evidence"]["execution_status"] == "not_started"
    assert production_observability_approval_item["evidence"]["implementation_status"] == "not_executed"
    assert production_observability_approval_item["evidence"]["implementation_entrypoint"] == "not_implemented"
    assert production_observability_approval_item["evidence"]["callable_entrypoint"] == "not_open"
    assert "observability_signal_contract_inventory_defined" in (
        production_observability_approval_item["evidence"]["approval_prerequisites"]
    )
    assert "rollback_evidence_store_contract_snapshot" in (
        production_observability_approval_item["evidence"]["evidence_requirements"]
    )
    assert "approval_evidence_manifest_complete" in (
        production_observability_approval_item["evidence"]["validation_gates"]
    )
    assert "approval_does_not_bind_real_monitoring_or_alerting_systems" in (
        production_observability_approval_item["evidence"]["rollback_guardrails"]
    )
    assert "no_execution_approval_granted" in production_observability_approval_item["evidence"]["non_goals"]
    production_runtime_surfaces_closed_item = manifest["gate_assessment"]["rollout_gate"]["readiness_items"][16]
    assert production_runtime_surfaces_closed_item["item_id"] == "production_runtime_surfaces_closed"
    assert production_runtime_surfaces_closed_item["status"] == "blocked"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_rollout_observability_implementation_execution_approval_contract"
    ] == "production_rollout_observability_implementation_execution_approval_contract"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_rollout_observability_implementation_execution_approval_status"
    ] == "not_approved"
    assert production_runtime_surfaces_closed_item["evidence"][
        "production_rollout_observability_implementation_execution_status"
    ] == "not_started"
    assert "observability_schema_contract_tests_pass" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_rollout_observability_implementation_execution_approval_validation_gates"
        ]
    )
    assert "rollback_evidence_store_contract_snapshot" in (
        production_runtime_surfaces_closed_item["evidence"][
            "production_rollout_observability_implementation_execution_approval_evidence_requirements"
        ]
    )
    assert manifest["summary"]["cash_runtime_contract_case_count"] == 25
    assert manifest["summary"]["cash_runtime_contract_counts"] == {
        "benign_parity": 3,
        "divergence_only": 5,
        "divergence_then_convergence": 17,
    }
    assert manifest["summary"]["cash_runtime_contract_focus_counts"] == {
        "run_end_pending_proceeds_carry": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_reuse": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
    }
    assert manifest["summary"]["portfolio_runtime_contract_case_count"] == 10
    assert manifest["summary"]["portfolio_runtime_contract_counts"] == {
        "benign_parity": 5,
        "divergence_then_convergence": 5,
    }
    assert manifest["summary"]["portfolio_runtime_contract_focus_counts"] == {
        "rank_competition_candidate_filter": 3,
        "same_day_cash_chain_partial_fill": 2,
        "same_day_multi_order_funding_chain": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["ledger_runtime_contract_case_count"] == 35
    assert manifest["summary"]["ledger_runtime_contract_counts"] == {
        "benign_parity": 8,
        "divergence_only": 5,
        "divergence_then_convergence": 22,
    }
    assert manifest["summary"]["ledger_runtime_contract_focus_counts"] == {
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
    assert manifest["summary"]["execution_runtime_contract_case_count"] == 42
    assert manifest["summary"]["execution_runtime_contract_counts"] == {
        "benign_parity": 4,
        "divergence_only": 38,
    }
    assert manifest["summary"]["execution_runtime_contract_focus_counts"] == {
        "minimum_order_intent_runtime": 6,
        "open_only_liquidity_guardrail": 12,
        "pure_orderbook_price_path": 12,
        "sell_side_position_limit_guardrail": 1,
        "shared_bar_liquidity_queue": 1,
        "side_specific_limit_marketability": 10,
    }
    assert manifest["summary"]["control_runtime_contract_case_count"] == 34
    assert manifest["summary"]["control_runtime_contract_counts"] == {
        "benign_parity": 34,
    }
    assert manifest["summary"]["control_runtime_contract_focus_counts"] == {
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
    assert manifest["summary"]["runtime_contract_case_count"] == 111
    assert manifest["summary"]["runtime_contract_counts"] == {
        "benign_parity": 46,
        "divergence_only": 43,
        "divergence_then_convergence": 22,
    }
    assert manifest["summary"]["runtime_contract_focus_counts"] == {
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
    assert manifest["summary"]["replace_gate_contract_case_count"] == 117
    assert manifest["summary"]["replace_gate_contract_counts"] == {
        "benign_parity": 52,
        "divergence_only": 43,
        "divergence_then_convergence": 22,
    }
    assert manifest["summary"]["replace_gate_contract_focus_counts"] == {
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
    assert manifest["summary"]["exact_order_cash_runtime_contract_case_count"] == 9
    assert manifest["summary"]["exact_order_cash_runtime_contract_counts"] == {
        "benign_parity": 1,
        "divergence_only": 2,
        "divergence_then_convergence": 6,
    }
    assert manifest["summary"]["exact_order_cash_runtime_contract_focus_counts"] == {
        "run_end_pending_proceeds_carry": 1,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 1,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 1,
        "same_day_proceeds_partial_reuse_settlement_mix": 1,
        "same_day_proceeds_pending_bucket_order": 1,
        "same_day_proceeds_reuse": 1,
        "same_day_proceeds_run_end_carry": 1,
        "same_day_proceeds_settlement_lag_runtime": 1,
        "settlement_lag_two_day_carry": 1,
    }
    assert manifest["summary"]["exact_order_portfolio_runtime_contract_case_count"] == 4
    assert manifest["summary"]["exact_order_portfolio_runtime_contract_counts"] == {
        "benign_parity": 2,
        "divergence_then_convergence": 2,
    }
    assert manifest["summary"]["exact_order_portfolio_runtime_contract_focus_counts"] == {
        "rank_competition_candidate_filter": 1,
        "same_day_cash_chain_partial_fill": 1,
        "same_day_multi_order_funding_chain": 1,
        "topn_same_day_multi_order_funding_chain": 1,
    }
    assert manifest["summary"]["exact_order_execution_runtime_contract_case_count"] == 14
    assert manifest["summary"]["exact_order_execution_runtime_contract_counts"] == {
        "benign_parity": 2,
        "divergence_only": 12,
    }
    assert manifest["summary"]["exact_order_execution_runtime_contract_focus_counts"] == {
        "minimum_order_intent_runtime": 2,
        "open_only_liquidity_guardrail": 4,
        "pure_orderbook_price_path": 4,
        "side_specific_limit_marketability": 4,
    }
    assert manifest["summary"]["exact_order_bridge_contract_case_count"] == 27
    assert manifest["summary"]["exact_order_bridge_contract_counts"] == {
        "benign_parity": 5,
        "divergence_only": 14,
        "divergence_then_convergence": 8,
    }
    assert manifest["summary"]["exact_order_bridge_contract_focus_counts"] == {
        "cash_runtime_bridge": 9,
        "execution_runtime_bridge": 14,
        "portfolio_runtime_bridge": 4,
    }
    assert manifest["summary"]["exact_order_multi_order_contract_case_count"] == 2
    assert manifest["summary"]["exact_order_multi_order_contract_counts"] == {
        "benign_parity": 1,
        "divergence_then_convergence": 1,
    }
    assert manifest["summary"]["exact_order_multi_order_contract_focus_counts"] == {
        "same_day_cash_chain_partial_fill": 1,
        "same_day_multi_order_funding_chain": 1,
    }
    assert manifest["summary"]["coverage_counts"]["portfolio_shape"] == {
        "multi_order_same_day_cash_chain": 2,
        "multi_order_same_day_funding_chain": 2,
        "multi_order_shared_bar_liquidity_queue": 1,
        "multi_symbol_exact_order_rank_competition": 1,
        "multi_symbol_exact_order_rotation": 7,
        "multi_symbol_rank_competition": 2,
        "multi_symbol_topn_rotation": 14,
        "multi_symbol_topn_same_day_funding_chain": 3,
        "single_symbol": 32,
        "single_symbol_fok_insufficient_depth": 3,
        "single_symbol_gtc_cancel_ack": 1,
        "single_symbol_gtc_modify_ack": 1,
        "single_symbol_gtc_modify_replace_cancel_same_day": 1,
        "single_symbol_gtc_modify_replace_crossover": 1,
        "single_symbol_gtc_multi_modify_cancel": 1,
        "single_symbol_gtc_multi_replace_chain": 1,
        "single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_future_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_future_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_future_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_missing_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_missing_target_replace_rejected": 1,
        "single_symbol_gtc_post_cancel_missing_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected": 1,
        "single_symbol_gtc_post_cancel_unsupported_target_modify_rejected": 1,
        "single_symbol_gtc_post_cancel_unsupported_target_replace_rejected": 1,
        "single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected": 1,
        "single_symbol_gtc_replace_cancel_stale_root_rejected": 1,
        "single_symbol_gtc_replace_cancel_stale_root_replace_rejected": 1,
        "single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected": 1,
        "single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected": 1,
        "single_symbol_gtc_queue_priority": 1,
        "single_symbol_gtc_replace_modify_cancel_residual": 1,
        "single_symbol_gtc_replace_modify_residual": 1,
        "single_symbol_gtc_replace_cancel_leaf": 1,
        "single_symbol_gtc_replace_priority_reset": 1,
        "single_symbol_gtc_stale_cancel_ignore": 1,
        "single_symbol_gtc_stale_competing_replace": 1,
        "single_symbol_gtc_stale_modify_ignore": 1,
        "single_symbol_limit_day_buy_not_marketable": 2,
        "single_symbol_limit_day_sell_not_marketable": 3,
        "single_symbol_limit_gtc_later_bar_cross": 3,
        "single_symbol_limit_ioc_buy_not_marketable": 3,
        "single_symbol_limit_ioc_sell_not_marketable": 2,
        "single_symbol_pending_proceeds_run_end": 1,
        "single_symbol_position_limit_guardrail": 1,
        "single_symbol_settlement_lag_runtime": 1,
    }
    assert manifest["summary"]["coverage_counts"]["trade_pattern"] == {
        "limit_day_buy_not_marketable": 2,
        "limit_day_sell_not_marketable": 3,
        "fok_insufficient_depth": 3,
        "gtc_cancel_ack": 1,
        "gtc_modify_in_place": 1,
        "gtc_modify_replace_cancel_same_day": 1,
        "gtc_modify_then_replace_same_day": 1,
        "gtc_multi_modify_then_cancel": 1,
        "gtc_multi_replace_chain": 1,
        "gtc_post_cancel_future_incompatible_target_modify_rejected": 1,
        "gtc_post_cancel_future_incompatible_target_replace_rejected": 1,
        "gtc_post_cancel_future_target_cancel_rejected": 1,
        "gtc_post_cancel_future_target_modify_rejected": 1,
        "gtc_post_cancel_future_target_replace_rejected": 1,
        "gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected": 1,
        "gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected": 1,
        "gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected": 1,
        "gtc_post_cancel_future_unsupported_target_cancel_rejected": 1,
        "gtc_post_cancel_missing_target_cancel_rejected": 1,
        "gtc_post_cancel_missing_target_replace_rejected": 1,
        "gtc_post_cancel_missing_target_modify_rejected": 1,
        "gtc_post_cancel_unsupported_target_cancel_rejected": 1,
        "gtc_post_cancel_unsupported_target_modify_rejected": 1,
        "gtc_post_cancel_unsupported_target_replace_rejected": 1,
        "gtc_replace_cancel_incompatible_stale_root_replace_rejected": 1,
        "gtc_replace_cancel_stale_root_rejected": 1,
        "gtc_replace_cancel_stale_root_replace_rejected": 1,
        "gtc_replace_modify_cancel_inactive_leaf_rejected": 1,
        "gtc_replace_modify_cancel_inactive_leaf_replace_rejected": 1,
        "gtc_replace_modify_cancel_residual": 1,
        "gtc_replace_modify_residual": 1,
        "gtc_replace_priority_reset": 1,
        "gtc_replace_then_cancel_new_leaf": 1,
        "gtc_resting_queue": 1,
        "gtc_stale_cancel_ignored": 1,
        "gtc_stale_competing_replace_ignored": 1,
        "gtc_stale_modify_ignored": 1,
        "hold": 17,
        "limit_gtc_later_bar_cross": 3,
        "limit_ioc_buy_not_marketable": 3,
        "limit_ioc_sell_not_marketable": 2,
        "round_trip": 23,
        "run_end_pending_proceeds_carry": 2,
        "same_day_multi_order_funding_chain": 2,
        "same_day_proceeds_partial_reuse_mixed_source_reentry": 3,
        "same_day_proceeds_partial_reuse_settled_cash_precedence": 3,
        "same_day_proceeds_partial_reuse_settlement_mix": 3,
        "same_day_proceeds_pending_bucket_order": 3,
        "same_day_proceeds_run_end_carry": 3,
        "same_day_proceeds_settlement_lag_runtime": 3,
        "settlement_lag_two_day_carry": 2,
        "topn_same_day_multi_order_funding_chain": 3,
    }
    assert manifest["summary"]["coverage_counts"]["cash_shape"] == {
        "cash_limit_partial_fill": 3,
        "day_single_bar_expiry": 5,
        "fok_full_or_kill": 3,
        "full_fill": 69,
        "ioc_immediate_cancel": 5,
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
    assert manifest["summary"]["coverage_counts"]["orderbook_shape"] == {
        "ask_spread": 3,
        "bid_ask_spread": 3,
        "day_ask_above_limit": 2,
        "day_bid_below_limit": 3,
        "fok_multi_level_ask_depth": 3,
        "ioc_ask_above_limit": 3,
        "ioc_bid_below_limit": 2,
        "later_bar_limit_cross": 3,
        "multi_level_ask_depth_vwap": 3,
        "neutral_bid_ask": 2,
        "open_only": 66,
        "open_only_volume_cap": 12,
        "sell_bid_depth_vwap": 3,
        "sell_open_only_volume_cap": 3,
        "sell_zero_volume_open_only": 3,
        "zero_volume_open_only": 3,
    }
    assert manifest["summary"]["unsupported_section_counts"] == {}
    first_case = manifest["cases"][0]
    assert first_case["case_id"] == "legacy_next_open_ask_spread_cash_limit_hold_divergence"
    assert first_case["case_status"] == "intentional_divergence_verified"
    assert first_case["comparison_status"] == "verified"
    assert first_case["intentional_divergence_status"] == "verified"
    assert first_case["coverage"]["cash_shape"] == "cash_limit_partial_fill"
    assert first_case["cash_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["cash_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["portfolio_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["portfolio_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["ledger_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["ledger_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["execution_runtime_contract"]["kind"] == "divergence_only"
    assert first_case["execution_runtime_contract"]["focus"] == "pure_orderbook_price_path"
    assert first_case["control_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["control_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["runtime_contract"]["kind"] == "divergence_only"
    assert first_case["runtime_contract"]["focus"] == "pure_orderbook_price_path"
    assert first_case["replace_gate_contract"]["kind"] == "divergence_only"
    assert first_case["replace_gate_contract"]["focus"] == "pure_orderbook_price_path"
    assert first_case["exact_order_cash_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_cash_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_portfolio_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_portfolio_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_execution_runtime_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_execution_runtime_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_bridge_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_bridge_contract"]["focus"] == "not_applicable"
    assert first_case["exact_order_multi_order_contract"]["kind"] == "not_applicable"
    assert first_case["exact_order_multi_order_contract"]["focus"] == "not_applicable"
    assert first_case["unsupported_reason_codes"] == {}
    assert first_case["unexpected_bug_checks"] == []
    assert first_case["artifacts"]["case_manifest"] == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence/case_manifest.json"
    )
    assert first_case["artifacts"]["shadow_diff"] == (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence/shadow_diff.json"
    )


def test_multi_symbol_same_day_proceeds_case_freezes_portfolio_parity_and_pending_proceeds_evidence(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_reuse"
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)


def test_multi_symbol_trade_function_same_day_proceeds_round_trip_parity_freezes_adapter_generated_broker_bridge_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_reuse"
    assert manifest["coverage"]["orderbook_shape"] == "open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell", "buy", "sell"]
    assert len(v1_result["fills"]) == 4
    assert len(v2_result["fills"]) == 4
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence_freezes_hidden_funding_path_before_later_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v1_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"



def test_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence_freezes_partial_mixed_source_consumption_priority(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(490.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(600.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_order_same_day_funding_chain_divergence_freezes_same_day_chain_continuity_after_partial_mixed_source_buy(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_order_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is True
    assert manifest["input_summary"]["fixed_order_count"] == 8
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert [row["symbol"] for row in v1_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert [row["side"] for row in v1_result["fills"]] == [
        "buy",
        "sell",
        "buy",
        "sell",
        "buy",
        "buy",
        "sell",
        "sell",
    ]
    assert [row["symbol"] for row in v2_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert [row["side"] for row in v2_result["fills"]] == [
        "buy",
        "sell",
        "buy",
        "sell",
        "buy",
        "buy",
        "sell",
        "sell",
    ]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["fills"][6]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][6]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][6]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["fills"][7]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][7]["metadata"]["pending_proceeds_before"] == pytest.approx(600.0)
    assert v2_result["fills"][7]["metadata"]["buying_power_before"] == pytest.approx(690.0)
    assert v2_result["fills"][7]["metadata"]["pending_proceeds_after"] == pytest.approx(1_000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(90.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_topn_same_day_funding_chain_divergence_freezes_policy_generated_same_day_chain_continuity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert manifest["input_summary"]["top_n"] == 2
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_topn_same_day_funding_chain_divergence_freezes_adapter_generated_chain_continuity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 8
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert manifest["input_summary"]["top_n"] == 2
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_topn_same_day_funding_chain_divergence_freezes_exact_order_topn_chain_continuity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 8
    assert manifest["input_summary"]["requested_order_sequence_count"] == 8
    assert manifest["input_summary"]["requested_quantity_count"] == 8
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert manifest["input_summary"]["top_n"] == 2
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [row["metadata"]["requested_order_sequence"] for row in v2_result["orders"]] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert [row["metadata"]["requested_quantity"] for row in v2_result["orders"]] == [10.0, 10.0, 3.0, 3.0, 1.0, 5.0, 1.0, 5.0]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence_freezes_adapter_generated_release_order(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1000.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence_freezes_adapter_generated_source_priority(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(490.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(600.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence_freezes_adapter_generated_mixed_runtime_row(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(100.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(100.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(990.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence_freezes_adapter_generated_hidden_funding_path_before_later_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v1_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence_freezes_adapter_generated_terminal_cash_split(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_run_end_carry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_run_end_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(1200.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence_freezes_adapter_generated_cash_carry_and_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence_freezes_exact_order_release_order(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["requested_quantity_count"] == 6
    assert manifest["input_summary"]["requested_order_sequence_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][5]["metadata"]["requested_order_sequence"] == 6
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1000.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_round_trip_parity_freezes_exact_order_benign_same_day_proceeds_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_reuse"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_exact_order_rank_competition_round_trip_parity_keeps_only_winner_candidate_stream(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_rank_competition_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rank_competition"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert all(row["symbol"] != "BBB.SZ" for row in v1_result["fills"])
    assert all(row["symbol"] != "BBB.SZ" for row in v2_result["fills"])
    assert [row["symbol"] for row in v2_result["orders"]] == ["AAA.SZ", "AAA.SZ"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_exact_order_ask_spread_cash_limit_hold_divergence_freezes_exact_order_buy_side_price_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_ask_spread_cash_limit_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "cash_limit_partial_fill"
    assert manifest["coverage"]["orderbook_shape"] == "ask_spread"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["orders"]) == 1
    assert len(v2_result["fills"]) == 1
    assert len(v2_result["rejections"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["orders"][0]["order_type"] == "market"
    assert v2_result["orders"][0]["tif"] == "day"
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(4.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.1)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "ask_depth"
    assert v2_result["fills"][0]["metadata"]["available_cash_before"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["metadata"]["unfilled_quantity"] == pytest.approx(1.0)
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_cash_limit"
    assert v2_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(4.0)
    assert v2_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(1.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(6.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(5.4)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_exact_order_bid_ask_round_trip_divergence_freezes_exact_order_symmetric_price_reference_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_bid_ask_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "bid_ask_spread"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["orders"]) == 2
    assert len(v2_result["fills"]) == 2
    assert v2_result["rejections"] == []
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert v1_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["quantity"] == pytest.approx(5.0)
    assert v1_result["fills"][1]["price"] == pytest.approx(1.2)
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "market"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "day"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.05)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "ask_depth"
    assert v2_result["fills"][0]["metadata"]["available_cash_before"] == pytest.approx(5.25)
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][1]["price"] == pytest.approx(1.15)
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "bid_price_1"
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "bid_depth"
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(5.75)
    assert v1_result["summary"]["end_equity"] == pytest.approx(6.25)
    assert v2_result["summary"]["end_equity"] == pytest.approx(5.75)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_trade_function_exact_order_depth_vwap_hold_divergence_freezes_exact_order_multi_level_depth_walk(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_depth_vwap_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "multi_level_ask_depth_vwap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["orders"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v2_result["rejections"] == []
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(6.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["orders"][0]["order_type"] == "market"
    assert v2_result["orders"][0]["tif"] == "day"
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(6.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.0666666666666667)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "ask_depth"
    assert v2_result["fills"][0]["metadata"]["depth_level_count_consumed"] >= 2
    assert len(v2_result["fills"][0]["metadata"]["depth_levels_consumed"]) == 2
    assert v2_result["fills"][0]["metadata"]["depth_levels_consumed"][1]["price_source"] == "ask_price_2"
    assert v1_result["summary"]["end_equity"] == pytest.approx(7.6)
    assert v2_result["summary"]["end_equity"] == pytest.approx(7.2)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_trade_function_exact_order_fok_insufficient_depth_divergence_freezes_exact_order_runtime_rejection(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_fok_insufficient_depth_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_fok_insufficient_depth"
    assert manifest["coverage"]["trade_pattern"] == "fok_insufficient_depth"
    assert manifest["coverage"]["cash_shape"] == "fok_full_or_kill"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"fok": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["quantity"] == 5.0
    assert [row["side"] for row in v2_result["fills"]] == []
    assert len(v2_result["orders"]) == 1
    assert v2_result["orders"][0]["order_type"] == "market"
    assert v2_result["orders"][0]["tif"] == "fok"
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "fok"
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "fok_expired"
    assert v2_result["rejections"][0]["metadata"]["time_in_force"] == "fok"
    assert v2_result["rejections"][0]["metadata"]["max_fillable_quantity"] == pytest.approx(4.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_exact_order_limit_gtc_later_bar_cross_divergence_freezes_exact_order_resting_runtime(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_limit_gtc_later_bar_cross_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_limit_gtc_later_bar_cross"
    assert manifest["coverage"]["trade_pattern"] == "limit_gtc_later_bar_cross"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"gtc": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["trade_date"] == "2024-01-03"
    assert v2_result["fills"][0]["trade_date"] == "2024-01-04"
    assert len(v2_result["orders"]) == 1
    assert v2_result["orders"][0]["order_type"] == "limit"
    assert v2_result["orders"][0]["tif"] == "gtc"
    assert v2_result["orders"][0]["limit_price"] == pytest.approx(10.0)
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "limit"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "gtc"
    assert v2_result["orders"][0]["metadata"]["requested_limit_price"] == pytest.approx(10.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(9.5)
    assert v2_result["fills"][0]["metadata"]["is_resting_order"] is True
    assert v2_result["fills"][0]["metadata"]["execution_attempt_count"] == 2
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"


def test_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence_freezes_exact_order_ask_side_expiry(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_limit_ioc_buy_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_limit_ioc_buy_not_marketable"
    assert manifest["coverage"]["trade_pattern"] == "limit_ioc_buy_not_marketable"
    assert manifest["coverage"]["cash_shape"] == "ioc_immediate_cancel"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"ioc": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"] == []
    assert len(v2_result["orders"]) == 1
    assert v2_result["orders"][0]["order_type"] == "limit"
    assert v2_result["orders"][0]["tif"] == "ioc"
    assert v2_result["orders"][0]["limit_price"] == pytest.approx(10.0)
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "limit"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "ioc"
    assert v2_result["orders"][0]["metadata"]["requested_limit_price"] == pytest.approx(10.0)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "ioc_expired"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(10.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_exact_order_limit_day_buy_not_marketable_divergence_freezes_exact_order_ask_side_single_bar_expiry(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_limit_day_buy_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_limit_day_buy_not_marketable"
    assert manifest["coverage"]["trade_pattern"] == "limit_day_buy_not_marketable"
    assert manifest["coverage"]["cash_shape"] == "day_single_bar_expiry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"] == []
    assert len(v2_result["orders"]) == 1
    assert v2_result["orders"][0]["order_type"] == "limit"
    assert v2_result["orders"][0]["tif"] == "day"
    assert v2_result["orders"][0]["limit_price"] == pytest.approx(10.0)
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "limit"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["orders"][0]["metadata"]["requested_limit_price"] == pytest.approx(10.0)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "limit_not_reached"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(10.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_exact_order_limit_day_sell_not_marketable_divergence_freezes_exact_order_bid_side_expiry(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_limit_day_sell_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_limit_day_sell_not_marketable"
    assert manifest["coverage"]["trade_pattern"] == "limit_day_sell_not_marketable"
    assert manifest["coverage"]["cash_shape"] == "day_single_bar_expiry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1, "market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy"]
    assert len(v2_result["rejections"]) == 1
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "limit"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "day"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["orders"][1]["metadata"]["requested_order_type"] == "limit"
    assert v2_result["orders"][1]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["orders"][1]["metadata"]["requested_limit_price"] == pytest.approx(10.0)
    assert v2_result["orders"][1]["limit_price"] == pytest.approx(10.0)
    assert v2_result["rejections"][0]["reason_code"] == "limit_not_reached"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "bid_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(9.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence_freezes_exact_order_bid_side_immediate_expiry(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_limit_ioc_sell_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_limit_ioc_sell_not_marketable"
    assert manifest["coverage"]["trade_pattern"] == "limit_ioc_sell_not_marketable"
    assert manifest["coverage"]["cash_shape"] == "ioc_immediate_cancel"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1, "market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 1, "ioc": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy"]
    assert len(v2_result["rejections"]) == 1
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "limit"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "ioc"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["orders"][1]["metadata"]["requested_order_type"] == "limit"
    assert v2_result["orders"][1]["metadata"]["requested_time_in_force"] == "ioc"
    assert v2_result["orders"][1]["metadata"]["requested_limit_price"] == pytest.approx(10.0)
    assert v2_result["orders"][1]["limit_price"] == pytest.approx(10.0)
    assert v2_result["rejections"][0]["reason_code"] == "ioc_expired"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "bid_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(9.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_exact_order_sell_bid_depth_round_trip_divergence_freezes_exact_order_sell_side_price_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_sell_bid_depth_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "sell_bid_depth_vwap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["orders"]) == 2
    assert len(v2_result["fills"]) == 2
    assert v2_result["rejections"] == []
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["price"] == pytest.approx(2.0)
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "market"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "day"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == pytest.approx(10.0)
    assert v2_result["fills"][1]["price"] == pytest.approx(1.88)
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "bid_price_1"
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "bid_depth"
    assert v2_result["fills"][1]["metadata"]["depth_level_count_consumed"] >= 2
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(18.8)
    assert v1_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(18.8)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_trade_function_exact_order_sell_volume_cap_round_trip_parity_freezes_exact_order_partial_exit_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_sell_volume_cap_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "expected_parity"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "sell_open_only_volume_cap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["orders"]) == 2
    assert len(v2_result["fills"]) == 2
    assert len(v2_result["rejections"]) == 1
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["price"] == pytest.approx(2.0)
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "market"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "day"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][1]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["orders"][1]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][1]["price"] == pytest.approx(2.0)
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "open"
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "volume"
    assert v2_result["fills"][1]["metadata"]["bar_liquidity_before"] == pytest.approx(5.0)
    assert v1_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v1_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(5.0)
    assert v1_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(5.0)
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v2_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(5.0)
    assert v2_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(5.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(20.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_exact_order_sell_zero_volume_round_trip_divergence_freezes_exact_order_sell_side_hard_rejection(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_sell_zero_volume_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "sell_zero_volume_open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["orders"]) == 2
    assert len(v2_result["fills"]) == 1
    assert len(v2_result["rejections"]) == 1
    assert [row["side"] for row in v1_result["fills"]] == ["buy"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy"]
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "market"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "day"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][1]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["orders"][1]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(10.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v1_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(0.0)
    assert v1_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(10.0)
    assert v2_result["rejections"][0]["reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "open"
    assert v2_result["rejections"][0]["metadata"]["next_bar_trade_date"] == "2024-01-05"
    assert v2_result["rejections"][0]["metadata"]["blocking_reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["lineage_remaining_quantity_before"] == pytest.approx(10.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_exact_order_volume_cap_hold_parity_freezes_exact_order_partial_fill_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_volume_cap_hold_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "expected_parity"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["orders"]) == 1
    assert len(v2_result["fills"]) == 1
    assert len(v2_result["rejections"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["orders"][0]["order_type"] == "market"
    assert v2_result["orders"][0]["tif"] == "day"
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "open"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "volume"
    assert v2_result["fills"][0]["metadata"]["bar_liquidity_before"] == pytest.approx(5.0)
    assert v1_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v1_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(5.0)
    assert v1_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(5.0)
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v2_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(5.0)
    assert v2_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(5.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(15.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(15.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_exact_order_zero_volume_hold_divergence_freezes_exact_order_hard_rejection_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_zero_volume_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "zero_volume_open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_quantity_count"] == 1
    assert manifest["input_summary"]["requested_order_sequence_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert v1_result["fills"] == []
    assert len(v2_result["orders"]) == 1
    assert v2_result["fills"] == []
    assert len(v1_result["rejections"]) == 1
    assert len(v2_result["rejections"]) == 1
    assert v2_result["orders"][0]["order_type"] == "market"
    assert v2_result["orders"][0]["tif"] == "day"
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][0]["metadata"]["requested_order_type"] == "market"
    assert v2_result["orders"][0]["metadata"]["requested_time_in_force"] == "day"
    assert v1_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v1_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(0.0)
    assert v1_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(1.0)
    assert v2_result["rejections"][0]["reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "open"
    assert v2_result["rejections"][0]["metadata"]["next_bar_trade_date"] == "2024-01-03"
    assert v2_result["rejections"][0]["metadata"]["blocking_reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["lineage_remaining_quantity_before"] == pytest.approx(1.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence_freezes_exact_order_mixed_source_consumption(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["requested_quantity_count"] == 6
    assert manifest["input_summary"]["requested_order_sequence_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][5]["metadata"]["requested_order_sequence"] == 6
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v1_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence_freezes_exact_order_source_priority(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["requested_quantity_count"] == 6
    assert manifest["input_summary"]["requested_order_sequence_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][5]["metadata"]["requested_order_sequence"] == 6
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(490.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(600.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence_freezes_exact_order_mixed_runtime_row(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(100.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(100.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(990.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence_freezes_exact_order_terminal_cash_split(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_run_end_carry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_run_end_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(1200.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence_freezes_exact_order_cash_carry_and_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_pending_bucket_order_divergence_freezes_release_date_consumption_order(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1000.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence_freezes_mixed_cash_and_pending_runtime_row(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(100.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(100.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(990.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_run_end_carry_divergence_freezes_portfolio_cash_split_without_breaking_execution_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_run_end_carry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_run_end_carry"
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(1200.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence_freezes_single_symbol_terminal_cash_split(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "run_end_pending_proceeds_carry"
    assert manifest["coverage"]["cash_shape"] == "run_end_pending_proceeds_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert len(v2_result["orders"]) == 2
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(120.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(120.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_settlement_lag_two_day_carry_divergence_freezes_single_symbol_cash_carry_and_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "settlement_lag_two_day_carry"
    assert manifest["coverage"]["cash_shape"] == "settlement_lag_two_day_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert len(v2_result["orders"]) == 2
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(120.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["buying_power"] == pytest.approx(120.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_settlement_lag_two_day_carry_divergence_freezes_multi_day_pending_proceeds_and_later_settlement_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_settlement_lag_two_day_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_settlement_lag_runtime"
    assert manifest["coverage"]["trade_pattern"] == "settlement_lag_two_day_carry"
    assert manifest["coverage"]["cash_shape"] == "settlement_lag_two_day_carry"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["buying_power"] == pytest.approx(120.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence_freezes_intermediate_portfolio_cash_split_before_final_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_multi_order_same_day_funding_chain_divergence_freezes_adapter_generated_exact_order_runtime(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 8
    assert manifest["input_summary"]["requested_quantity_count"] == 8
    assert [row["symbol"] for row in v1_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert [row["symbol"] for row in v2_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(490.0)
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_order_cash_chain_partial_fill_case_freezes_partial_fill_parity_and_rejection(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_order_cash_chain_partial_fill_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_cash_chain"
    assert manifest["coverage"]["cash_shape"] == "same_day_cash_chain_partial_fill"
    assert manifest["input_summary"]["uses_fixed_orders"] is True
    assert manifest["input_summary"]["fixed_order_count"] == 2
    assert manifest["input_summary"]["signal_count"] == 0
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 8.0),
        ("BBB.SZ", "buy", 2.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 8.0),
        ("BBB.SZ", "buy", 2.0),
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_cash_limit"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_cash_limit"]
    assert v2_result["fills"][1]["metadata"]["buying_power_before"] == pytest.approx(20.0)
    assert v2_result["fills"][1]["metadata"]["buying_power_after"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(100.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(100.0)


def test_trade_function_multi_order_cash_chain_partial_fill_case_freezes_adapter_generated_exact_order_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_cash_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "BBB.SZ"]
    assert [row["quantity"] for row in v1_result["fills"]] == [8.0, 2.0]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "BBB.SZ"]
    assert [row["quantity"] for row in v2_result["fills"]] == [8.0, 2.0]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_cash_limit"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_cash_limit"]
    assert v2_result["orders"][0]["metadata"]["requested_quantity"] == pytest.approx(8.0)
    assert v2_result["orders"][1]["metadata"]["requested_quantity"] == pytest.approx(8.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(100.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(100.0)


def test_multi_symbol_rank_competition_case_freezes_topn_slot_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_rank_competition_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_rank_competition"
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert all(row["symbol"] != "BBB.SZ" for row in v1_result["fills"])
    assert all(row["symbol"] != "BBB.SZ" for row in v2_result["fills"])
    assert v1_result["rejections"] == []
    assert v2_result["rejections"] == []
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)


def test_multi_symbol_trade_function_rank_competition_round_trip_parity_freezes_adapter_generated_topn_slot_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_rank_competition_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_rank_competition"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 3
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "buy", "sell"]
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert all(row["symbol"] != "BBB.SZ" for row in v1_result["fills"])
    assert all(row["symbol"] != "BBB.SZ" for row in v2_result["fills"])
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_shared_bar_liquidity_queue_case_freezes_queue_partial_fill_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_shared_bar_liquidity_queue_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_shared_bar_liquidity_queue"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["uses_fixed_orders"] is True
    assert manifest["input_summary"]["fixed_order_count"] == 2
    assert manifest["input_summary"]["max_volume_fraction"] == pytest.approx(0.5)
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 3.0),
        ("AAA.SZ", "buy", 2.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 3.0),
        ("AAA.SZ", "buy", 2.0),
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_volume_cap"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_volume_cap"]
    assert v2_result["fills"][1]["metadata"]["bar_liquidity_before"] == pytest.approx(2.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(100.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(100.0)


def test_gtc_resting_priority_case_freezes_resting_queue_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_resting_priority_queue_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_queue_priority"
    assert manifest["coverage"]["trade_pattern"] == "gtc_resting_queue"
    assert manifest["input_summary"]["gtc_order_count"] == 1
    assert manifest["input_summary"]["control_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["max_volume_fraction"] == pytest.approx(0.5)
    assert [row["order_id"] for row in v1_result["fills"]] == ["buy-gtc-resting", "buy-day-new"]
    assert [row["order_id"] for row in v2_result["fills"]] == ["buy-gtc-resting", "buy-day-new"]
    assert [row["quantity"] for row in v1_result["fills"]] == [4.0, 1.0]
    assert [row["quantity"] for row in v2_result["fills"]] == [4.0, 1.0]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_volume_cap"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_volume_cap"]
    assert v2_result["fills"][0]["metadata"]["priority_trade_date"] == "2024-01-02"
    assert v2_result["fills"][1]["metadata"]["bar_liquidity_before"] == pytest.approx(1.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_priority_reset_case_freezes_control_order_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_priority_reset_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_priority_reset"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_priority_reset"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 1
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert v1_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-root"
    assert v2_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-root"
    assert [row["order_id"] for row in v1_result["fills"]] == ["buy-gtc-resting-old", "buy-gtc-leaf"]
    assert [row["order_id"] for row in v2_result["fills"]] == ["buy-gtc-resting-old", "buy-gtc-leaf"]
    assert [row["quantity"] for row in v1_result["fills"]] == [4.0, 2.0]
    assert [row["quantity"] for row in v2_result["fills"]] == [4.0, 2.0]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["gtc_expired", "order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["gtc_expired", "order_replaced"]
    assert v2_result["fills"][0]["metadata"]["priority_trade_date"] == "2024-01-01"
    assert v2_result["fills"][1]["metadata"]["priority_trade_date"] == "2024-01-02"
    assert v2_result["fills"][1]["metadata"]["lineage_root_order_id"] == "buy-gtc-root"
    assert v2_result["rejections"][1]["metadata"]["replacement_order_id"] == "buy-gtc-leaf"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_cancel_acknowledged_case_freezes_control_event_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_cancel_acknowledged_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_cancel_ack"
    assert manifest["coverage"]["trade_pattern"] == "gtc_cancel_ack"
    assert manifest["input_summary"]["gtc_order_count"] == 1
    assert manifest["input_summary"]["control_request_count"] == 1
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["cancel_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["cancel_acknowledged"]
    assert v1_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-cancelled"
    assert v2_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-cancelled"
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_cancelled"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_cancelled"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_modify_in_place_case_freezes_control_event_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_modify_in_place_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_modify_ack"
    assert manifest["coverage"]["trade_pattern"] == "gtc_modify_in_place"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 1
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == ["modify_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["modify_acknowledged"]
    assert v1_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-target"
    assert v2_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-target"
    assert v1_result["events"][0]["metadata"]["new_requested_quantity"] == pytest.approx(8.0)
    assert v2_result["events"][0]["metadata"]["new_requested_quantity"] == pytest.approx(8.0)
    assert v1_result["events"][0]["metadata"]["new_limit_price"] == pytest.approx(10.2)
    assert v2_result["events"][0]["metadata"]["new_limit_price"] == pytest.approx(10.2)
    assert v1_result["events"][0]["metadata"]["modify_priority_preserved"] is True
    assert v2_result["events"][0]["metadata"]["modify_priority_preserved"] is True
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 5.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 5.0),
    ]
    assert v1_result["rejections"] == []
    assert v2_result["rejections"] == []
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_modify_then_replace_same_day_case_freezes_mixed_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_modify_then_replace_same_day_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_modify_replace_crossover"
    assert manifest["coverage"]["trade_pattern"] == "gtc_modify_then_replace_same_day"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-replacement", 7.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-replacement", 7.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_modify_replace_cancel_same_day_case_freezes_mixed_cancel_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_modify_replace_cancel_same_day"
    assert manifest["coverage"]["trade_pattern"] == "gtc_modify_replace_cancel_same_day"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
        "buy-gtc-replacement",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
        "buy-gtc-replacement",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_multi_modify_then_cancel_case_freezes_control_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_multi_modify_then_cancel_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_multi_modify_cancel"
    assert manifest["coverage"]["trade_pattern"] == "gtc_multi_modify_then_cancel"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["modify_request_count"] == 2
    assert [row["event_type"] for row in v1_result["events"]] == [
        "modify_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "modify_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("new_requested_quantity") for row in v1_result["events"][:2]] == [11.0, 9.0]
    assert [row["metadata"].get("new_requested_quantity") for row in v2_result["events"][:2]] == [11.0, 9.0]
    assert [row["metadata"].get("new_limit_price") for row in v1_result["events"][:2]] == [10.2, 10.3]
    assert [row["metadata"].get("new_limit_price") for row in v2_result["events"][:2]] == [10.2, 10.3]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-target",
        "buy-gtc-target",
        "buy-gtc-target",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-target",
        "buy-gtc-target",
        "buy-gtc-target",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-target", 4.0),
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 1.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-target", 4.0),
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 1.0),
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_cancelled"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_cancelled"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(202.5)
    assert v2_result["summary"]["end_equity"] == pytest.approx(202.5)


def test_gtc_replace_then_cancel_new_leaf_case_freezes_control_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_then_cancel_new_leaf_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_cancel_leaf"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_then_cancel_new_leaf"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_stale_cancel_ignored_case_freezes_stale_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_stale_cancel_ignored_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_stale_cancel_ignore"
    assert manifest["coverage"]["trade_pattern"] == "gtc_stale_cancel_ignored"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == ["buy-gtc-root"]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == ["buy-gtc-root"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_stale_modify_ignored_case_freezes_stale_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_stale_modify_ignored_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_stale_modify_ignore"
    assert manifest["coverage"]["trade_pattern"] == "gtc_stale_modify_ignored"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_stale_competing_replace_ignored_case_freezes_stale_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_stale_competing_replace_ignored_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_stale_competing_replace"
    assert manifest["coverage"]["trade_pattern"] == "gtc_stale_competing_replace_ignored"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert [row["order_id"] for row in v1_result["events"]] == ["buy-gtc-mid"]
    assert [row["order_id"] for row in v2_result["events"]] == ["buy-gtc-mid"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-mid", 9.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-mid", 9.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_multi_replace_chain_case_freezes_lineage_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_multi_replace_chain_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_multi_replace_chain"
    assert manifest["coverage"]["trade_pattern"] == "gtc_multi_replace_chain"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["order_id"] for row in v1_result["events"]] == ["buy-gtc-mid", "buy-gtc-leaf"]
    assert [row["order_id"] for row in v2_result["events"]] == ["buy-gtc-mid", "buy-gtc-leaf"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == [
        "order_replaced",
        "order_replaced",
    ]
    assert [row["reason_code"] for row in v2_result["rejections"]] == [
        "order_replaced",
        "order_replaced",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-leaf", 8.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-leaf", 8.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_residual_case_freezes_mixed_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_residual_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_modify_residual"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_residual"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
        ("buy-gtc-leaf", 3.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
        ("buy-gtc-leaf", 3.0),
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_cancel_residual_case_freezes_mixed_cancel_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_cancel_residual_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_modify_cancel_residual"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_cancel_residual"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("new_requested_quantity") for row in v1_result["events"][1:2]] == [8.0]
    assert [row["metadata"].get("new_requested_quantity") for row in v2_result["events"][1:2]] == [8.0]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_cancel_then_stale_root_rejected_case_freezes_post_cancel_target_resolution_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_cancel_stale_root_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_cancel_stale_root_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-stale-root-after-terminal"
    assert invalid_v2["order_id"] == "cancel-stale-root-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_case_freezes_terminal_precedence_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_cancel_incompatible_stale_root_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "incompatible_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "incompatible_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "incompatible_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "incompatible_control_target")
    assert invalid_v1["order_id"] == "replace-stale-root-wrong-side-after-terminal"
    assert invalid_v2["order_id"] == "replace-stale-root-wrong-side-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "incompatible_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "incompatible_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_cancel_then_stale_root_replace_rejected_case_freezes_terminal_target_boundary_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_cancel_stale_root_replace_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_cancel_stale_root_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-stale-root-after-terminal"
    assert invalid_v2["order_id"] == "replace-stale-root-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_target_cancel_rejected_case_freezes_terminal_precedence_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_post_cancel_future_target_cancel_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-future-resting-order"
    assert invalid_v2["order_id"] == "cancel-future-resting-order"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_target_modify_rejected_case_freezes_future_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-future-resting-order"
    assert invalid_v2["order_id"] == "modify-future-resting-order"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_target_replace_rejected_case_freezes_future_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-future-resting-order"
    assert invalid_v2["order_id"] == "replace-future-resting-order"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_incompatible_target_replace_rejected_case_freezes_terminal_crossover_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_incompatible_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-future-incompatible-target"
    assert invalid_v2["order_id"] == "replace-future-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_target_cancel_rejected_case_freezes_terminal_crossover_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_unsupported_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-future-unsupported-target"
    assert invalid_v2["order_id"] == "cancel-future-unsupported-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_case_freezes_terminal_multibranch_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected"
    )
    assert (
        manifest["coverage"]["trade_pattern"]
        == "gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected"
    )
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-future-unsupported-incompatible-target"
    assert invalid_v2["order_id"] == "cancel-future-unsupported-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_case_freezes_terminal_multibranch_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected"
    )
    assert (
        manifest["coverage"]["trade_pattern"]
        == "gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected"
    )
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-future-unsupported-incompatible-target"
    assert invalid_v2["order_id"] == "modify-future-unsupported-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_incompatible_target_modify_rejected_case_freezes_terminal_multibranch_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_incompatible_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-future-incompatible-target"
    assert invalid_v2["order_id"] == "modify-future-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_case_freezes_terminal_multibranch_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected"
    )
    assert (
        manifest["coverage"]["trade_pattern"]
        == "gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected"
    )
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-future-unsupported-incompatible-target"
    assert invalid_v2["order_id"] == "replace-future-unsupported-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_missing_target_cancel_rejected_case_freezes_target_kind_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_post_cancel_missing_target_cancel_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_missing_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-missing-target-after-terminal"
    assert invalid_v2["order_id"] == "cancel-missing-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_missing_target_replace_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_missing_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_missing_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-missing-target-after-terminal"
    assert invalid_v2["order_id"] == "replace-missing-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_missing_target_modify_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_missing_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_missing_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-missing-target-after-terminal"
    assert invalid_v2["order_id"] == "modify-missing-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_unsupported_target_cancel_rejected_case_freezes_target_kind_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_unsupported_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-unsupported-target-after-terminal"
    assert invalid_v2["order_id"] == "cancel-unsupported-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_unsupported_target_modify_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_unsupported_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_unsupported_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-unsupported-target-after-terminal"
    assert invalid_v2["order_id"] == "modify-unsupported-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_unsupported_target_replace_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_unsupported_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_unsupported_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-unsupported-target-after-terminal"
    assert invalid_v2["order_id"] == "replace-unsupported-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_cancel_then_inactive_leaf_rejected_case_freezes_post_cancel_target_resolution_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_cancel_inactive_leaf_rejected"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 4
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 2
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-cancelled-leaf"
    assert invalid_v2["order_id"] == "modify-cancelled-leaf"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_case_freezes_terminal_target_boundary_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_cancel_inactive_leaf_replace_rejected"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 4
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-cancelled-leaf"
    assert invalid_v2["order_id"] == "replace-cancelled-leaf"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_sell_position_limit_case_freezes_partial_exit_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_sell_position_limit_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_position_limit_guardrail"
    assert manifest["input_summary"]["uses_fixed_orders"] is True
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_position_limit"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_position_limit"]
    assert v2_result["fills"][1]["metadata"]["position_quantity_before"] == pytest.approx(10.0)
    assert v2_result["fills"][1]["metadata"]["position_quantity_after"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(100.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(100.0)


@pytest.mark.parametrize(
    "case_id",
    (
        "legacy_next_open_ask_spread_cash_limit_hold_divergence",
        "legacy_next_open_bid_ask_round_trip_divergence",
        "legacy_next_open_depth_vwap_hold_divergence",
        "legacy_next_open_sell_bid_depth_round_trip_divergence",
        "legacy_next_open_sell_volume_cap_round_trip_divergence",
        "legacy_next_open_sell_zero_volume_round_trip_divergence",
        "legacy_next_open_trade_function_bid_ask_round_trip_divergence",
        "legacy_next_open_trade_function_depth_vwap_hold_divergence",
        "legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence",
        "legacy_next_open_volume_cap_hold_divergence",
    ),
)
def test_intentional_divergence_cases_are_not_counted_as_unexpected_diffs(tmp_path, case_id: str) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    case_dir = tmp_path / case_id
    diff = json.loads((case_dir / "shadow_diff.json").read_text(encoding="utf-8"))
    v2_result = json.loads((case_dir / "v2_result.json").read_text(encoding="utf-8"))
    assert artifacts.manifest["expectation"] is not None

    assert diff["unexpected_diff_count"] == 0
    assert diff["comparison_type"] == "intentional_divergence"
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert all(
        check["status"] == "match"
        for check in diff["intentional_divergence_explanation"]["checks"]
    )
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"

    replay_fill = next(row for row in v2_result["execution_replay"] if row["record_type"] == "fill")
    broker_fill = next(row for row in v2_result["broker_report"] if row["record_type"] == "fill")
    assert replay_fill["reference_price_source"] is not None
    assert replay_fill["liquidity_pool"] in {"ask_depth", "bid_depth", "volume"}
    assert broker_fill["depth_level_count_consumed"] >= 1
    assert broker_fill["bar_liquidity_before"] is not None


def test_trade_function_ask_spread_cash_limit_hold_divergence_freezes_adapter_generated_execution_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_ask_spread_cash_limit_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "cash_limit_partial_fill"
    assert manifest["coverage"]["orderbook_shape"] == "ask_spread"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy"]
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(4.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.1)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "ask_depth"
    assert v2_result["fills"][0]["metadata"]["available_cash_before"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["metadata"]["settled_cash_before"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][0]["metadata"]["buying_power_before"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["metadata"]["unfilled_quantity"] == pytest.approx(1.0)
    assert v2_result["fills"][0]["metadata"]["settled_cash_after"] == pytest.approx(0.6)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_cash_limit"
    assert v2_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(4.0)
    assert v2_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(1.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(6.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(5.4)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_hold_parity_freezes_adapter_generated_benign_single_symbol_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_hold_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy"]
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["side"] == "buy"
    assert v1_result["summary"]["end_equity"] == pytest.approx(1.3)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1.3)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_neutral_orderbook_round_trip_parity_freezes_adapter_generated_reference_price_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_neutral_orderbook_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "neutral_bid_ask"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 2
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "bid_price_1"
    assert v1_result["summary"]["end_equity"] == pytest.approx(6.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(6.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_round_trip_parity_freezes_adapter_generated_open_only_single_symbol_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 2
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(1.2)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1.2)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_bid_ask_round_trip_divergence_freezes_adapter_generated_price_reference_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_bid_ask_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "bid_ask_spread"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 2
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(5.25)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["side"] == "sell"
    assert v1_result["fills"][1]["quantity"] == pytest.approx(5.25)
    assert v1_result["fills"][1]["price"] == pytest.approx(1.2)
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.05)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "ask_depth"
    assert v2_result["fills"][0]["metadata"]["available_cash_before"] == pytest.approx(5.25)
    assert v2_result["fills"][0]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][1]["price"] == pytest.approx(1.15)
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "bid_price_1"
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "bid_depth"
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(5.75)
    assert len(v2_result["rejections"]) == 0
    assert v1_result["summary"]["end_equity"] == pytest.approx(6.3)
    assert v2_result["summary"]["end_equity"] == pytest.approx(5.75)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_trade_function_depth_vwap_hold_divergence_freezes_adapter_generated_depth_walk_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_depth_vwap_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "multi_level_ask_depth_vwap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy"]
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(6.4)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(6.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.0666666666666667)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price_1"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "ask_depth"
    assert v2_result["fills"][0]["metadata"]["depth_level_count_consumed"] >= 2
    assert len(v2_result["fills"][0]["metadata"]["depth_levels_consumed"]) == 2
    assert v2_result["fills"][0]["metadata"]["depth_levels_consumed"][1]["price_source"] == "ask_price_2"
    assert len(v2_result["rejections"]) == 0
    assert v1_result["summary"]["end_equity"] == pytest.approx(7.68)
    assert v2_result["summary"]["end_equity"] == pytest.approx(7.2)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_trade_function_sell_bid_depth_round_trip_divergence_freezes_adapter_generated_exit_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_sell_bid_depth_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "sell_bid_depth_vwap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 2
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["side"] == "sell"
    assert v1_result["fills"][1]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][1]["price"] == pytest.approx(1.5)
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == pytest.approx(10.0)
    assert v2_result["fills"][1]["price"] == pytest.approx(1.88)
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "bid_depth"
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "bid_price_1"
    assert v2_result["fills"][1]["metadata"]["depth_level_count_consumed"] >= 2
    assert len(v2_result["rejections"]) == 0
    assert v1_result["summary"]["end_equity"] == pytest.approx(15.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(18.8)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_trade_function_sell_volume_cap_round_trip_divergence_freezes_adapter_generated_partial_exit_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_sell_volume_cap_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "sell_open_only_volume_cap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 2
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["side"] == "sell"
    assert v1_result["fills"][1]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][1]["price"] == pytest.approx(1.5)
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][1]["price"] == pytest.approx(2.0)
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "open"
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "volume"
    assert v2_result["fills"][1]["metadata"]["bar_liquidity_before"] == pytest.approx(5.0)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v2_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(5.0)
    assert v2_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(5.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(15.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_sell_zero_volume_round_trip_divergence_freezes_adapter_generated_hard_rejection_path(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_sell_zero_volume_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "sell_zero_volume_open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell"]
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v1_result["fills"][1]["side"] == "sell"
    assert v1_result["fills"][1]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][1]["price"] == pytest.approx(1.5)
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(10.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.0)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "open"
    assert v2_result["rejections"][0]["metadata"]["next_bar_trade_date"] == "2024-01-05"
    assert v2_result["rejections"][0]["metadata"]["blocking_reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["lineage_remaining_quantity_before"] == pytest.approx(10.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(15.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_volume_cap_hold_divergence_freezes_adapter_generated_partial_fill_path(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_volume_cap_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy"]
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(10.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"][0]["quantity"] == pytest.approx(5.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(1.0)
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "open"
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "volume"
    assert v2_result["fills"][0]["metadata"]["bar_liquidity_before"] == pytest.approx(5.0)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert v2_result["rejections"][0]["metadata"]["filled_quantity"] == pytest.approx(5.0)
    assert v2_result["rejections"][0]["metadata"]["unfilled_quantity"] == pytest.approx(5.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(20.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(15.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_trade_function_zero_volume_hold_divergence_freezes_adapter_generated_rejection_path(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_zero_volume_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "hold"
    assert manifest["coverage"]["cash_shape"] == "full_fill"
    assert manifest["coverage"]["orderbook_shape"] == "zero_volume_open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy"]
    assert len(v1_result["fills"]) == 1
    assert v2_result["fills"] == []
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == pytest.approx(1.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(1.0)
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "open"
    assert v2_result["rejections"][0]["metadata"]["next_bar_trade_date"] == "2024-01-03"
    assert v2_result["rejections"][0]["metadata"]["blocking_reason_code"] == "no_volume"
    assert v2_result["rejections"][0]["metadata"]["lineage_remaining_quantity_before"] == pytest.approx(1.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "different"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_zero_volume_divergence_surfaces_rejection_without_v2_fill(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_zero_volume_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"] == []
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "no_volume"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "different"


def test_sell_side_volume_cap_divergence_freezes_partial_exit_evidence(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_sell_volume_cap_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert v1_result["fills"][1]["side"] == "sell"
    assert v1_result["fills"][1]["quantity"] == 10.0
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["quantity"] == 5.0
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "volume"
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_sell_side_bid_depth_divergence_freezes_vwap_exit_evidence(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_sell_bid_depth_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert v1_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["side"] == "sell"
    assert v2_result["fills"][1]["metadata"]["liquidity_pool"] == "bid_depth"
    assert v2_result["fills"][1]["metadata"]["reference_price_source"] == "bid_price_1"
    assert v2_result["fills"][1]["metadata"]["depth_level_count_consumed"] >= 2
    assert v2_result["fills"][1]["price"] == pytest.approx(1.88)
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["status"] == "match"


def test_sell_side_zero_volume_divergence_rejects_exit_and_keeps_buy_fill(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_sell_zero_volume_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 2
    assert len(v2_result["fills"]) == 1
    assert v2_result["fills"][0]["side"] == "buy"
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "no_volume"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_volume_cap_divergence_freezes_open_only_partial_fill_evidence(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_volume_cap_hold_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert v1_result["fills"][0]["quantity"] == 10.0
    assert v2_result["fills"][0]["quantity"] == 5.0
    assert v2_result["fills"][0]["metadata"]["liquidity_pool"] == "volume"
    assert v2_result["rejections"][0]["reason_code"] == "partial_fill_volume_cap"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_fok_insufficient_depth_divergence_freezes_runtime_rejection_without_curve_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_fok_insufficient_depth_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["quantity"] == 5.0
    assert v2_result["fills"] == []
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "fok_expired"
    assert v2_result["rejections"][0]["metadata"]["time_in_force"] == "fok"
    assert v2_result["rejections"][0]["metadata"]["max_fillable_quantity"] == pytest.approx(4.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_fok_insufficient_depth_divergence_freezes_adapter_generated_runtime_rejection(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_fok_insufficient_depth_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"fok": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["quantity"] == 5.0
    assert v2_result["fills"] == []
    assert len(v2_result["rejections"]) == 1
    assert v2_result["orders"][0]["order_type"] == "market"
    assert v2_result["orders"][0]["tif"] == "fok"
    assert v2_result["rejections"][0]["reason_code"] == "fok_expired"
    assert v2_result["rejections"][0]["metadata"]["time_in_force"] == "fok"
    assert v2_result["rejections"][0]["metadata"]["max_fillable_quantity"] == pytest.approx(4.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_limit_gtc_later_bar_cross_divergence_freezes_resting_runtime_evidence(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_limit_gtc_later_bar_cross_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["trade_date"] == "2024-01-03"
    assert v2_result["fills"][0]["trade_date"] == "2024-01-04"
    assert v1_result["fills"][0]["price"] == pytest.approx(10.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(9.5)
    assert v2_result["fills"][0]["metadata"]["is_resting_order"] is True
    assert v2_result["fills"][0]["metadata"]["execution_attempt_count"] == 2
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"


def test_trade_function_limit_gtc_later_bar_cross_divergence_freezes_adapter_generated_resting_runtime_evidence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_limit_gtc_later_bar_cross_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"gtc": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert len(v1_result["fills"]) == 1
    assert len(v2_result["fills"]) == 1
    assert v1_result["fills"][0]["trade_date"] == "2024-01-03"
    assert v2_result["fills"][0]["trade_date"] == "2024-01-04"
    assert v2_result["orders"][0]["order_type"] == "limit"
    assert v2_result["orders"][0]["tif"] == "gtc"
    assert v2_result["orders"][0]["limit_price"] == pytest.approx(10.0)
    assert v1_result["fills"][0]["price"] == pytest.approx(10.0)
    assert v2_result["fills"][0]["price"] == pytest.approx(9.5)
    assert v2_result["fills"][0]["metadata"]["is_resting_order"] is True
    assert v2_result["fills"][0]["metadata"]["execution_attempt_count"] == 2
    assert v2_result["fills"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "different"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "different"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"


def test_limit_ioc_buy_not_marketable_divergence_freezes_ask_side_expiry_without_curve_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_limit_ioc_buy_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"] == []
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "ioc_expired"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(10.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_limit_ioc_buy_not_marketable_divergence_freezes_adapter_generated_ask_side_expiry(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_limit_ioc_buy_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 1
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"ioc": 1}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"] == []
    assert len(v2_result["rejections"]) == 1
    assert v2_result["orders"][0]["order_type"] == "limit"
    assert v2_result["orders"][0]["tif"] == "ioc"
    assert v2_result["orders"][0]["limit_price"] == pytest.approx(10.0)
    assert v2_result["rejections"][0]["reason_code"] == "ioc_expired"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(10.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_limit_ioc_sell_not_marketable_divergence_freezes_bid_side_expiry_without_curve_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_limit_ioc_sell_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 2
    assert v1_result["fills"][1]["side"] == "sell"
    assert len(v2_result["fills"]) == 1
    assert v2_result["fills"][0]["side"] == "buy"
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "ioc_expired"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "bid_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(9.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_limit_day_buy_not_marketable_divergence_freezes_ask_side_expiry_without_curve_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_limit_day_buy_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 1
    assert v1_result["fills"][0]["side"] == "buy"
    assert v2_result["fills"] == []
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "limit_not_reached"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "ask_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(10.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_limit_day_sell_not_marketable_divergence_freezes_bid_side_expiry_without_curve_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_limit_day_sell_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert len(v1_result["fills"]) == 2
    assert v1_result["fills"][1]["side"] == "sell"
    assert len(v2_result["fills"]) == 1
    assert v2_result["fills"][0]["side"] == "buy"
    assert len(v2_result["rejections"]) == 1
    assert v2_result["rejections"][0]["reason_code"] == "limit_not_reached"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "bid_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(9.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_trade_function_limit_day_sell_not_marketable_divergence_freezes_adapter_generated_bid_side_expiry(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_limit_day_sell_not_marketable_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"limit": 1, "market": 1}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 1
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy"]
    assert len(v2_result["rejections"]) == 1
    assert [row["order_type"] for row in v2_result["orders"]] == ["market", "limit"]
    assert [row["tif"] for row in v2_result["orders"]] == ["day", "day"]
    assert v2_result["orders"][1]["limit_price"] == pytest.approx(10.0)
    assert v2_result["rejections"][0]["reason_code"] == "limit_not_reached"
    assert v2_result["rejections"][0]["metadata"]["reference_price_source"] == "bid_price"
    assert v2_result["rejections"][0]["metadata"]["observed_price"] == pytest.approx(9.5)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["rejections"]["category"] == "intentional_divergence"


def test_pending_proceeds_carry_at_run_end_divergence_freezes_cash_runtime_without_equity_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(120.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_shadow_diff_structured_v1_bridge_replaces_unsupported_sections(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_hold",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    diff = artifacts.shadow_diff
    v1_result = artifacts.v1_result

    for section_name in ("orders", "fills", "events", "rejections", "ledger"):
        section = diff["sections"][section_name]
        assert section["category"] == "expected_parity"
        assert section["status"] == "match"
        assert "bridge_gap" not in section

    assert len(v1_result["orders"]) == 1
    assert len(v1_result["fills"]) == 1
    assert v1_result["events"] == []
    assert v1_result["rejections"] == []
    assert len(v1_result["ledger"]) == 3
    assert v1_result["fills"][0]["side"] == "buy"
    assert v1_result["fills"][0]["quantity"] == 1.0
    assert v1_result["orders"][0]["quantity"] == 1.0
    assert v1_result["orders"][0]["requested_quantity"] == 1.0
    assert v1_result["orders"][0]["filled_quantity"] == 1.0
    assert v1_result["orders"][0]["status"] == "filled"


def test_intentional_divergence_explanation_fails_when_expected_evidence_is_missing(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_bid_ask_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    tampered_v2 = dict(artifacts.v2_result)
    tampered_fills = [dict(fill) for fill in tampered_v2["fills"]]
    tampered_fills[1] = dict(tampered_fills[1])
    tampered_fills[1]["metadata"] = dict(tampered_fills[1]["metadata"])
    tampered_fills[1]["metadata"]["reference_price_source"] = "ask_price_1"
    tampered_v2["fills"] = tampered_fills

    diff = artifacts.shadow_diff
    rebuilt = _build_shadow_diff(
        case=artifacts.case,
        v1_result=artifacts.v1_result,
        v2_result=tampered_v2,
    )

    assert diff["unexpected_diff_count"] == 0
    assert rebuilt["unexpected_diff_count"] >= 1
    assert rebuilt["intentional_divergence_explanation"]["status"] == "failed"
    failed_check = next(
        check
        for check in rebuilt["intentional_divergence_explanation"]["checks"]
        if check["status"] == "different"
    )
    assert failed_check["category"] == "bug"


def test_shadow_suite_manifest_surfaces_unexpected_bug_checks(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_bid_ask_round_trip_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    tampered_v2 = dict(artifacts.v2_result)
    tampered_fills = [dict(fill) for fill in tampered_v2["fills"]]
    tampered_fills[1] = dict(tampered_fills[1])
    tampered_fills[1]["metadata"] = dict(tampered_fills[1]["metadata"])
    tampered_fills[1]["metadata"]["reference_price_source"] = "ask_price_1"
    tampered_v2["fills"] = tampered_fills

    tampered_artifacts = ShadowRunArtifacts(
        case=artifacts.case,
        engine_mode=artifacts.engine_mode,
        output_dir=artifacts.output_dir,
        manifest=artifacts.manifest,
        v1_result=artifacts.v1_result,
        v2_result=tampered_v2,
        shadow_diff=_build_shadow_diff(
            case=artifacts.case,
            v1_result=artifacts.v1_result,
            v2_result=tampered_v2,
        ),
    )

    manifest = _build_shadow_suite_manifest(
        case_ids=(artifacts.case.case_id,),
        engine_mode="v2_shadow",
        output_root=Path(tmp_path),
        runs=(tampered_artifacts,),
    )

    assert manifest["summary"]["case_status_counts"] == {"unexpected_diff_detected": 1}
    assert manifest["summary"]["comparison_status_counts"] == {"unexpected_diff_detected": 1}
    assert manifest["summary"]["intentional_divergence_status_counts"] == {"failed": 1}
    assert manifest["summary"]["unexpected_diff_total"] >= 1
    case_row = manifest["cases"][0]
    assert case_row["case_status"] == "unexpected_diff_detected"
    assert case_row["comparison_status"] == "unexpected_diff_detected"
    assert case_row["intentional_divergence_status"] == "failed"
    assert case_row["unexpected_bug_checks"] == [
        {
            "source": "intentional_divergence_explanation",
            "path": "fills[1].metadata.reference_price_source",
        }
    ]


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
