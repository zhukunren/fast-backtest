"""Human-readable summary and diff helpers for Engine V2 rule profiles."""
from __future__ import annotations

from typing import Any

from engine_v2.rules.models import RuleProfileSpec


def summarize_rule_profile(spec: RuleProfileSpec) -> dict[str, Any]:
    return {
        "template_id": spec.metadata.template_id,
        "template_version": spec.metadata.template_version,
        "runtime_scope": spec.metadata.runtime_scope,
        "market_scope": spec.metadata.market_scope,
        "portfolio_policy": str(spec.portfolio.get("policy", "")),
        "portfolio_top_n": int(spec.portfolio.get("top_n", 0)),
        "portfolio_max_positions": int(spec.portfolio.get("max_positions", 0)),
        "portfolio_entry_capacity_mode": str(spec.portfolio.get("entry_capacity_mode", "")),
        "portfolio_replacement_policy": str(spec.portfolio.get("replacement_policy", "")),
        "margin_enabled": bool(spec.margin.get("enabled", False)),
        "short_borrow_enabled": bool(spec.short_borrow.get("enabled", False)),
        "supported_order_types": list(spec.execution.get("supported_order_types", ())),
        "supported_tif": list(spec.execution.get("supported_tif", ())),
        "observability_flags": sorted(
            (
                str(key)
                for key, value in spec.observability.items()
                if bool(value)
            ),
            key=str.casefold,
        ),
    }


def diff_rule_profiles(base: RuleProfileSpec, candidate: RuleProfileSpec) -> dict[str, Any]:
    sections = (
        "market",
        "portfolio",
        "execution",
        "tradability",
        "fees_taxes",
        "settlement",
        "margin",
        "short_borrow",
        "order_controls",
        "liquidity",
        "observability",
        "compatibility",
    )
    diff: dict[str, Any] = {
        "base_template_id": base.metadata.template_id,
        "candidate_template_id": candidate.metadata.template_id,
        "changed_sections": [],
        "section_diffs": {},
    }
    for section_name in sections:
        base_payload = dict(getattr(base, section_name))
        candidate_payload = dict(getattr(candidate, section_name))
        section_diff = _diff_mapping(base_payload, candidate_payload)
        if any(section_diff.values()):
            diff["changed_sections"].append(section_name)
            diff["section_diffs"][section_name] = section_diff
    return diff


def _diff_mapping(base: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    added = {key: candidate[key] for key in candidate.keys() - base.keys()}
    removed = {key: base[key] for key in base.keys() - candidate.keys()}
    changed = {
        key: {
            "from": base[key],
            "to": candidate[key],
        }
        for key in base.keys() & candidate.keys()
        if base[key] != candidate[key]
    }
    return {
        "added": added,
        "removed": removed,
        "changed": changed,
    }


__all__ = ["diff_rule_profiles", "summarize_rule_profile"]
