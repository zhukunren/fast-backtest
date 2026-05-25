from __future__ import annotations

import pytest

from engine_v2.rules.catalog import (
    approve_rule_profile,
    build_builtin_rule_template_catalog,
    bump_rule_profile_version,
    deprecate_rule_profile,
    get_builtin_rule_template,
    list_builtin_rule_templates,
    resolve_rule_profile_spec,
    list_publishable_rule_templates,
)


pytestmark = pytest.mark.unit


def test_rule_profile_catalog_exposes_builtin_templates() -> None:
    catalog = build_builtin_rule_template_catalog()

    assert sorted(catalog) == [
        "cn_a_share_cash_v1",
        "cn_a_share_grid_v1",
        "cn_a_share_margin_short_v1",
        "cn_a_share_margin_v1",
    ]


def test_rule_profile_catalog_returns_margin_template_with_base_reference() -> None:
    template = get_builtin_rule_template("cn_a_share_margin_v1")

    assert template.metadata.base_template == "cn_a_share_cash_v1"
    assert template.margin["enabled"] is True
    assert template.margin["max_margin_loan"] == pytest.approx(1000000.0)


def test_rule_profile_catalog_resolves_overrides_without_mutating_base() -> None:
    resolved = resolve_rule_profile_spec(
        template_id="cn_a_share_cash_v1",
        overrides={
            "fees_taxes": {"commission_rate": 0.0005},
            "observability": {"emit_trade_log": False},
        },
    )
    base = get_builtin_rule_template("cn_a_share_cash_v1")

    assert resolved.fees_taxes["commission_rate"] == pytest.approx(0.0005)
    assert resolved.observability["emit_trade_log"] is False
    assert base.fees_taxes["commission_rate"] == pytest.approx(0.0003)
    assert base.observability["emit_trade_log"] is True


def test_list_builtin_rule_templates_returns_sorted_templates() -> None:
    templates = list_builtin_rule_templates()

    assert [template.metadata.template_id for template in templates] == [
        "cn_a_share_cash_v1",
        "cn_a_share_grid_v1",
        "cn_a_share_margin_short_v1",
        "cn_a_share_margin_v1",
    ]


def test_publishable_rule_templates_only_include_approved() -> None:
    templates = list_publishable_rule_templates()

    assert [template.metadata.approval_status for template in templates] == [
        "approved",
        "approved",
        "approved",
        "approved",
    ]
    assert [template.metadata.template_id for template in templates] == [
        "cn_a_share_cash_v1",
        "cn_a_share_grid_v1",
        "cn_a_share_margin_short_v1",
        "cn_a_share_margin_v1",
    ]


def test_approve_deprecate_and_version_bump_follow_state_machine() -> None:
    base = resolve_rule_profile_spec(template_id="cn_a_share_cash_v1")
    draft = bump_rule_profile_version(base, note="new draft", owner="rules_owner")

    assert draft.metadata.template_version == base.metadata.template_version + 1
    assert draft.metadata.approval_status == "draft"
    assert draft.metadata.approved_by is None
    assert draft.metadata.approval_note is None
    assert draft.metadata.owner == "rules_owner"

    approved = approve_rule_profile(draft, approved_by="reviewer", note="approved for rollout")

    assert approved.metadata.approval_status == "approved"
    assert approved.metadata.approved_by == "reviewer"
    assert approved.metadata.approval_note == "approved for rollout"

    deprecated = deprecate_rule_profile(approved, approved_by="reviewer", note="replaced by v3")

    assert deprecated.metadata.approval_status == "deprecated"
    assert deprecated.metadata.approved_by == "reviewer"
    assert deprecated.metadata.approval_note == "replaced by v3"


def test_deprecate_requires_approved_source_state() -> None:
    base = resolve_rule_profile_spec(template_id="cn_a_share_cash_v1")
    draft = bump_rule_profile_version(base, note="new draft")

    with pytest.raises(Exception, match="Only approved"):
        deprecate_rule_profile(draft, approved_by="reviewer", note="not allowed")
