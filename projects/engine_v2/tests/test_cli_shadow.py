from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v2.adapters.cli import (
    ShadowRunArtifacts,
    _build_shadow_diff,
    _build_shadow_suite_manifest,
    build_shadow_case_registry,
    get_cached_shadow_case_registry,
    list_shadow_case_ids,
    run_shadow_case,
)
from engine_v2.adapters.shadow import ShadowAdapterRequest, run_shadow_adapter
from engine_v2.adapters.shadow_runner import _shadow_case_cache_key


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


def test_shadow_case_registry_returns_mapping_copy() -> None:
    registry = build_shadow_case_registry()
    registry.pop("legacy_next_open_hold")

    assert "legacy_next_open_hold" in build_shadow_case_registry()


def test_cached_shadow_case_registry_exposes_public_mapping_copy() -> None:
    registry = get_cached_shadow_case_registry()
    registry.pop("legacy_next_open_hold")

    assert "legacy_next_open_hold" in get_cached_shadow_case_registry()


def test_shadow_case_cache_key_includes_case_input_fingerprint() -> None:
    registry = build_shadow_case_registry()
    base_case = registry["legacy_next_open_hold"]
    changed_frame_case = type(base_case)(
        case_id=base_case.case_id,
        title=base_case.title,
        description=base_case.description,
        comparison_type=base_case.comparison_type,
        frame=base_case.frame.assign(score=base_case.frame["score"] + 1),
        expectation=base_case.expectation,
        symbol=base_case.symbol,
        top_n=base_case.top_n,
        initial_capital=base_case.initial_capital,
        run_spec_start_date=base_case.run_spec_start_date,
        run_spec_end_date=base_case.run_spec_end_date,
        legacy_surface=base_case.legacy_surface,
        portfolio_shape=base_case.portfolio_shape,
        trade_pattern=base_case.trade_pattern,
        orderbook_shape=base_case.orderbook_shape,
        cash_shape=base_case.cash_shape,
        portfolio_policy_mode=base_case.portfolio_policy_mode,
        v1_bridge_mode=base_case.v1_bridge_mode,
        fixed_orders=base_case.fixed_orders,
        legacy_trade_function=base_case.legacy_trade_function,
        max_volume_fraction=base_case.max_volume_fraction,
        sell_cash_settlement_lag=base_case.sell_cash_settlement_lag,
    )

    assert _shadow_case_cache_key(base_case) != _shadow_case_cache_key(changed_frame_case)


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


def test_v2_shadow_case_cache_keeps_output_manifests_independent(tmp_path) -> None:
    first = run_shadow_case(
        case_id="legacy_next_open_hold",
        engine_mode="v2_shadow",
        output_root=tmp_path / "first",
    )
    second = run_shadow_case(
        case_id="legacy_next_open_hold",
        engine_mode="v2_shadow",
        output_root=tmp_path / "second",
    )

    first_manifest = json.loads((first.output_dir / "case_manifest.json").read_text(encoding="utf-8"))
    second_manifest = json.loads((second.output_dir / "case_manifest.json").read_text(encoding="utf-8"))
    assert first.output_dir != second.output_dir
    assert first_manifest["output_dir"] == str(first.output_dir)
    assert second_manifest["output_dir"] == str(second.output_dir)
    assert first.v1_result == second.v1_result
    assert first.v2_result == second.v2_result
    assert first.shadow_diff == second.shadow_diff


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
