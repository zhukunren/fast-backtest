"""Built-in rule template catalog for Engine V2."""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.rules.models import RuleProfileSpec, TemplateMetadata
from engine_v2.rules.templates import (
    build_cn_a_share_cash_v1_template,
    build_cn_a_share_grid_v1_template,
    build_cn_a_share_margin_short_v1_template,
    build_cn_a_share_margin_v1_template,
)


def build_builtin_rule_template_catalog() -> dict[str, RuleProfileSpec]:
    templates = (
        build_cn_a_share_cash_v1_template(),
        build_cn_a_share_grid_v1_template(),
        build_cn_a_share_margin_v1_template(),
        build_cn_a_share_margin_short_v1_template(),
    )
    return {
        template.metadata.template_id: template
        for template in sorted(templates, key=lambda item: item.metadata.template_id.casefold())
    }


def get_builtin_rule_template(template_id: str) -> RuleProfileSpec:
    catalog = build_builtin_rule_template_catalog()
    try:
        return catalog[template_id]
    except KeyError as exc:
        raise InvalidEngineRequestError(f"Unknown rule template_id={template_id!r}.") from exc


def list_builtin_rule_templates() -> tuple[RuleProfileSpec, ...]:
    catalog = build_builtin_rule_template_catalog()
    return tuple(catalog[key] for key in sorted(catalog, key=str.casefold))


def list_builtin_rule_templates_by_status(*, approval_status: str) -> tuple[RuleProfileSpec, ...]:
    return tuple(
        template
        for template in list_builtin_rule_templates()
        if template.metadata.approval_status == approval_status
    )


def list_publishable_rule_templates() -> tuple[RuleProfileSpec, ...]:
    return list_builtin_rule_templates_by_status(approval_status="approved")


def resolve_rule_profile_spec(
    *,
    template_id: str,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
) -> RuleProfileSpec:
    base = get_builtin_rule_template(template_id)
    if not overrides:
        return base
    return replace(
        base,
        market=_merge_section(base.market, overrides.get("market")),
        portfolio=_merge_section(base.portfolio, overrides.get("portfolio")),
        execution=_merge_section(base.execution, overrides.get("execution")),
        tradability=_merge_section(base.tradability, overrides.get("tradability")),
        fees_taxes=_merge_section(base.fees_taxes, overrides.get("fees_taxes")),
        settlement=_merge_section(base.settlement, overrides.get("settlement")),
        margin=_merge_section(base.margin, overrides.get("margin")),
        short_borrow=_merge_section(base.short_borrow, overrides.get("short_borrow")),
        order_controls=_merge_section(base.order_controls, overrides.get("order_controls")),
        liquidity=_merge_section(base.liquidity, overrides.get("liquidity")),
        observability=_merge_section(base.observability, overrides.get("observability")),
        compatibility=_merge_section(base.compatibility, overrides.get("compatibility")),
    )


def build_ai_draft_rule_profile(
    *,
    template_id: str,
    owner: str,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
) -> RuleProfileSpec:
    base = resolve_rule_profile_spec(template_id=template_id, overrides=overrides)
    return replace(
        base,
        metadata=replace(
            base.metadata,
            owner=owner,
            approval_status="draft",
            approved_by=None,
            approval_note=None,
        ),
    )


def approve_rule_profile(
    spec: RuleProfileSpec,
    *,
    approved_by: str,
    note: str,
) -> RuleProfileSpec:
    approver = str(approved_by).strip()
    approval_note = str(note).strip()
    if not approver:
        raise InvalidEngineRequestError("approved_by must be non-empty.")
    if not approval_note:
        raise InvalidEngineRequestError("note must be non-empty.")
    if spec.metadata.approval_status == "deprecated":
        raise InvalidEngineRequestError(
            f"Deprecated rule profile {spec.metadata.template_id!r} cannot be approved again; bump version instead."
        )
    return replace(
        spec,
        metadata=replace(
            spec.metadata,
            approval_status="approved",
            approved_by=approver,
            approval_note=approval_note,
        ),
    )


def deprecate_rule_profile(
    spec: RuleProfileSpec,
    *,
    approved_by: str,
    note: str,
) -> RuleProfileSpec:
    approver = str(approved_by).strip()
    approval_note = str(note).strip()
    if not approver:
        raise InvalidEngineRequestError("approved_by must be non-empty.")
    if not approval_note:
        raise InvalidEngineRequestError("note must be non-empty.")
    if spec.metadata.approval_status != "approved":
        raise InvalidEngineRequestError(
            f"Only approved rule profiles can be deprecated; current status={spec.metadata.approval_status!r}."
        )
    return replace(
        spec,
        metadata=replace(
            spec.metadata,
            approval_status="deprecated",
            approved_by=approver,
            approval_note=approval_note,
        ),
    )


def bump_rule_profile_version(
    spec: RuleProfileSpec,
    *,
    note: str,
    owner: str | None = None,
) -> RuleProfileSpec:
    bump_note = str(note).strip()
    if not bump_note:
        raise InvalidEngineRequestError("note must be non-empty.")
    next_owner = spec.metadata.owner if owner is None else str(owner).strip()
    if not next_owner:
        raise InvalidEngineRequestError("owner must be non-empty.")
    return replace(
        spec,
        metadata=replace(
            spec.metadata,
            template_version=int(spec.metadata.template_version) + 1,
            owner=next_owner,
            approval_status="draft",
            approved_by=None,
            approval_note=None,
        ),
    )


def _merge_section(
    base: Mapping[str, Any],
    overrides: Mapping[str, Any] | None,
) -> Mapping[str, Any]:
    if not overrides:
        return dict(base)
    return {
        **dict(base),
        **dict(overrides),
    }


__all__ = [
    "approve_rule_profile",
    "build_ai_draft_rule_profile",
    "build_builtin_rule_template_catalog",
    "bump_rule_profile_version",
    "deprecate_rule_profile",
    "get_builtin_rule_template",
    "list_builtin_rule_templates",
    "list_builtin_rule_templates_by_status",
    "list_publishable_rule_templates",
    "resolve_rule_profile_spec",
]
