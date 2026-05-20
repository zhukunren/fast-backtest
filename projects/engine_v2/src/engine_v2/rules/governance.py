"""Governance rules for rule repository operations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.rules.models import RuleProfileSpec


@dataclass(frozen=True, slots=True)
class RuleRepositoryActor:
    name: str
    role: str


RULE_REPOSITORY_ROLES: tuple[str, ...] = (
    "rule_viewer",
    "rule_author",
    "rule_reviewer",
    "rule_admin",
)

RULE_RELEASE_ROLES: tuple[str, ...] = (
    "rule_reviewer",
    "rule_admin",
)

RULE_EVENT_ROLES: tuple[str, ...] = (
    "rule_author",
    "rule_reviewer",
    "rule_admin",
)


def build_rule_repository_actor(*, name: str, role: str) -> RuleRepositoryActor:
    actor_name = str(name).strip()
    actor_role = str(role).strip()
    if not actor_name:
        raise InvalidEngineRequestError("actor must be non-empty.")
    if actor_role not in RULE_REPOSITORY_ROLES:
        raise InvalidEngineRequestError(
            f"actor_role must be one of {RULE_REPOSITORY_ROLES}; got {actor_role!r}."
        )
    return RuleRepositoryActor(name=actor_name, role=actor_role)


def require_rule_release_allowed(
    spec: RuleProfileSpec,
    *,
    actor: RuleRepositoryActor,
) -> None:
    if actor.role not in RULE_RELEASE_ROLES:
        raise PermissionError(
            f"actor_role={actor.role!r} cannot release rule profiles; "
            f"allowed roles={RULE_RELEASE_ROLES}."
        )
    if spec.metadata.approval_status != "approved":
        raise PermissionError(
            f"Rule profile {spec.metadata.template_id!r} v{spec.metadata.template_version} "
            f"must be approved before release; current status={spec.metadata.approval_status!r}."
        )


def require_rule_event_allowed(
    *,
    actor: RuleRepositoryActor,
) -> None:
    if actor.role not in RULE_EVENT_ROLES:
        raise PermissionError(
            f"actor_role={actor.role!r} cannot append rule approval events; "
            f"allowed roles={RULE_EVENT_ROLES}."
        )


def with_rule_event_actor_role(
    event: Mapping[str, Any],
    *,
    actor: RuleRepositoryActor,
) -> dict[str, Any]:
    enriched = dict(event)
    metadata = dict(enriched.get("metadata") or {})
    metadata["actor_role"] = actor.role
    enriched["metadata"] = metadata
    enriched["actor_role"] = actor.role
    return enriched


__all__ = [
    "RULE_EVENT_ROLES",
    "RULE_RELEASE_ROLES",
    "RULE_REPOSITORY_ROLES",
    "RuleRepositoryActor",
    "build_rule_repository_actor",
    "require_rule_event_allowed",
    "require_rule_release_allowed",
    "with_rule_event_actor_role",
]
