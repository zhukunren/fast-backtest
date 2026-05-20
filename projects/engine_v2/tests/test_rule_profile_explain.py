from __future__ import annotations

import pytest

from engine_v2.rules.catalog import get_builtin_rule_template
from engine_v2.rules.explain import diff_rule_profiles, summarize_rule_profile


pytestmark = pytest.mark.unit


def test_rule_profile_summary_reports_runtime_flags() -> None:
    spec = get_builtin_rule_template("cn_a_share_margin_short_v1")

    summary = summarize_rule_profile(spec)

    assert summary["template_id"] == "cn_a_share_margin_short_v1"
    assert summary["runtime_scope"] == "long_short"
    assert summary["portfolio_policy"] == "topn_equal_weight"
    assert summary["portfolio_top_n"] == 4
    assert summary["portfolio_max_positions"] == 4
    assert summary["portfolio_entry_capacity_mode"] == "fixed_slots"
    assert summary["portfolio_replacement_policy"] == "exit_releases_slot"
    assert summary["margin_enabled"] is True
    assert summary["short_borrow_enabled"] is True
    assert "market" in summary["supported_order_types"]


def test_rule_profile_diff_highlights_changed_sections() -> None:
    base = get_builtin_rule_template("cn_a_share_cash_v1")
    derived = get_builtin_rule_template("cn_a_share_margin_short_v1")

    diff = diff_rule_profiles(base, derived)

    assert diff["base_template_id"] == "cn_a_share_cash_v1"
    assert diff["candidate_template_id"] == "cn_a_share_margin_short_v1"
    assert "margin" in diff["changed_sections"]
    assert "short_borrow" in diff["changed_sections"]
    assert diff["section_diffs"]["margin"]["changed"]["enabled"] == {"from": False, "to": True}
    assert (
        diff["section_diffs"]["short_borrow"]["changed"]["short_borrow_available_col"]
        == {"from": None, "to": "short_borrow_available"}
    )


def test_rule_profile_diff_highlights_portfolio_changes() -> None:
    base = get_builtin_rule_template("cn_a_share_cash_v1")
    candidate = type(base)(
        metadata=base.metadata,
        market=base.market,
        portfolio={**dict(base.portfolio), "top_n": 3, "max_positions": 3},
        execution=base.execution,
        tradability=base.tradability,
        fees_taxes=base.fees_taxes,
        settlement=base.settlement,
        margin=base.margin,
        short_borrow=base.short_borrow,
        order_controls=base.order_controls,
        liquidity=base.liquidity,
        observability=base.observability,
        compatibility=base.compatibility,
    )

    diff = diff_rule_profiles(base, candidate)

    assert "portfolio" in diff["changed_sections"]
    assert diff["section_diffs"]["portfolio"]["changed"]["top_n"] == {"from": 4, "to": 3}
    assert diff["section_diffs"]["portfolio"]["changed"]["max_positions"] == {"from": 4, "to": 3}
