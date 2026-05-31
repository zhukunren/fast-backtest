from __future__ import annotations

from dataclasses import replace

import pytest

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.rules import (
    build_ai_draft_rule_profile,
    build_ai_rule_authoring_contract,
    build_rule_capability_registry,
    compile_rule_profile,
    get_builtin_rule_template,
)
from engine_v2.rules.validators import validate_rule_profile_schema


pytestmark = pytest.mark.unit


def test_ai_contract_output_is_schema_valid_when_left_in_draft() -> None:
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides={"observability": {"emit_trade_log": False}},
    )

    result = validate_rule_profile_schema(draft)

    assert result["status"] == "ok"
    assert draft.metadata.approval_status == "draft"
    assert draft.metadata.approved_by is None
    assert draft.metadata.approval_note is None


def test_ai_rule_authoring_contract_exposes_portfolio_rule_families() -> None:
    contract = build_ai_rule_authoring_contract()
    registry = build_rule_capability_registry()

    assert contract["artifact_type"] == "engine_v2_ai_rule_authoring_contract"
    assert contract["capability_registry"]["artifact_type"] == "engine_v2_rule_capability_registry"
    assert contract["current_default_template_id"] == "cn_a_share_cash_v1"
    assert contract["current_default_portfolio_family"] == "topn_equal_weight"
    assert contract["portfolio_rule_families"] == registry["portfolio_rule_families"]
    assert contract["sections"] == registry["sections"]
    assert contract["portfolio_rule_families"]["topn_equal_weight"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["score_weighted_topn"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["sequential_entry"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["grid_rebalance"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["pyramid_add"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["rebalance_to_target"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["risk_overlay_reduce"]["status"] == "implemented"
    assert "buy_timing" in contract["sections"]["execution"]["implemented_fields"]
    assert "sell_timing" in contract["sections"]["execution"]["implemented_fields"]
    assert contract["sections"]["portfolio"]["fields"]["managed_exit_mode"]["status"] == "implemented"
    assert contract["sections"]["portfolio"]["fields"]["trailing_stop_pct"]["status"] == "implemented"
    assert contract["sections"]["portfolio"]["fields"]["cooldown_after_exit_days"]["status"] == "implemented"
    assert contract["sections"]["portfolio"]["fields"]["pyramid_step_pct"]["status"] == "implemented"
    assert contract["sections"]["portfolio"]["fields"]["rebalance_tolerance_pct"]["status"] == "implemented"
    assert contract["sections"]["portfolio"]["fields"]["risk_drawdown_pct"]["status"] == "implemented"
    assert "metadata" in contract["output_contract"]["forbidden_top_level_sections"]
    assert contract["pyramid_add_profile_example"]["portfolio"]["policy"] == "pyramid_add"


def test_rule_capability_registry_is_independent_copy() -> None:
    first = build_rule_capability_registry()
    second = build_rule_capability_registry()

    first["sections"]["portfolio"]["fields"]["policy"]["status"] = "mutated"

    assert second["sections"]["portfolio"]["fields"]["policy"]["status"] == "implemented"
    assert "trailing_stop_pct" in second["sections"]["portfolio"]["fields"]
    assert "cooldown_after_exit_days" in second["sections"]["portfolio"]["fields"]
    assert "risk_reduce_pct" in second["sections"]["portfolio"]["fields"]


def test_ai_rule_authoring_contract_implemented_example_is_compilable() -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract["implemented_profile_example"]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides=example,
    )

    validate_rule_profile_schema(draft)
    approved = replace(
        draft,
        metadata=replace(
            draft.metadata,
            approval_status="approved",
            approved_by="rule_reviewer",
            approval_note="test approval",
        ),
    )
    bundle = compile_rule_profile(approved, runtime_mode="long_only")

    assert bundle.execution_policy.sell_timing == "signal_close"
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "batch_topn"
    assert bundle.audit_manifest["portfolio_policy"]["add_position_mode"] == "disabled"
    assert bundle.audit_manifest["portfolio_policy"]["rebalance_mode"] == "disabled"


def test_ai_rule_authoring_contract_sequential_example_is_compilable() -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract["sequential_entry_profile_example"]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides={"portfolio": example["portfolio"]},
    )

    result = validate_rule_profile_schema(draft)

    assert result["status"] == "ok"
    assert draft.metadata.approval_status == "draft"
    bundle = compile_rule_profile(draft, runtime_mode="long_only")
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "sequential_entry"
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "sequential_entry"


def test_ai_rule_authoring_contract_grid_example_is_compilable() -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract["grid_rebalance_profile_example"]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides={"portfolio": example["portfolio"]},
    )

    result = validate_rule_profile_schema(draft)

    assert result["status"] == "ok"
    bundle = compile_rule_profile(draft, runtime_mode="long_only")
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "grid_rebalance"
    assert bundle.audit_manifest["portfolio_policy"]["entry_mode"] == "grid_rebalance"
    assert bundle.audit_manifest["portfolio_policy"]["grid_step_pct"] == pytest.approx(0.05)


def test_ai_rule_authoring_contract_score_weighted_example_is_compilable() -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract["score_weighted_topn_profile_example"]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides=example,
    )

    result = validate_rule_profile_schema(draft)
    bundle = compile_rule_profile(draft, runtime_mode="long_only")

    assert result["status"] == "ok"
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "score_weighted_topn"


def test_ai_rule_authoring_contract_managed_exit_example_is_compilable() -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract["managed_exit_profile_example"]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides=example,
    )

    result = validate_rule_profile_schema(draft)
    bundle = compile_rule_profile(draft, runtime_mode="long_only")

    assert result["status"] == "ok"
    assert bundle.audit_manifest["portfolio_policy"]["managed_exit_mode"] == (
        "hold_n_days_or_take_profit_stop_loss"
    )


def test_ai_rule_authoring_contract_trailing_stop_cooldown_example_is_compilable() -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract["trailing_stop_cooldown_profile_example"]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides=example,
    )

    result = validate_rule_profile_schema(draft)
    bundle = compile_rule_profile(draft, runtime_mode="long_only")

    assert result["status"] == "ok"
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == "score_weighted_topn"
    assert bundle.audit_manifest["portfolio_policy"]["trailing_stop_pct"] == pytest.approx(0.10)
    assert bundle.audit_manifest["portfolio_policy"]["cooldown_after_exit_days"] == 3


@pytest.mark.parametrize(
    ("example_key", "expected_policy"),
    (
        ("pyramid_add_profile_example", "pyramid_add"),
        ("rebalance_to_target_profile_example", "rebalance_to_target"),
        ("risk_overlay_reduce_profile_example", "risk_overlay_reduce"),
    ),
)
def test_ai_rule_authoring_contract_new_rule_examples_are_compilable(
    example_key: str,
    expected_policy: str,
) -> None:
    contract = build_ai_rule_authoring_contract()
    example = contract[example_key]
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides=example,
    )

    result = validate_rule_profile_schema(draft)
    bundle = compile_rule_profile(draft, runtime_mode="long_only")

    assert result["status"] == "ok"
    assert bundle.audit_manifest["portfolio_policy"]["policy"] == expected_policy


def test_ai_contract_can_override_portfolio_rules_with_template_constraints() -> None:
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
        overrides={
            "portfolio": {
                "top_n": 3,
                "max_positions": 3,
            }
        },
    )

    result = validate_rule_profile_schema(draft)

    assert result["status"] == "ok"
    assert draft.metadata.approval_status == "draft"
    assert draft.portfolio["top_n"] == 3
    assert draft.portfolio["max_positions"] == 3
    assert draft.portfolio["entry_capacity_mode"] == "fixed_slots"


def test_ai_contract_cannot_bypass_draft_state_with_local_override() -> None:
    draft = build_ai_draft_rule_profile(
        template_id="cn_a_share_cash_v1",
        owner="ai_generator",
    )
    invalid = replace(
        draft,
        metadata=replace(
            draft.metadata,
            approval_status="approved",
            approved_by=None,
        ),
    )

    with pytest.raises(InvalidEngineRequestError, match="approved_by"):
        validate_rule_profile_schema(invalid)


def test_schema_rejects_non_positive_template_version() -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    invalid = replace(
        spec,
        metadata=replace(spec.metadata, template_version=0),
    )

    with pytest.raises(InvalidEngineRequestError, match="template_version"):
        validate_rule_profile_schema(invalid)
