"""Filesystem-backed registry helpers for Engine V2 rule profiles."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.rules.models import RuleProfileSpec
from engine_v2.rules.governance import (
    build_rule_repository_actor,
    require_rule_event_allowed,
    require_rule_release_allowed,
    with_rule_event_actor_role,
)
from engine_v2.rules.serialization import (
    build_rule_profile_approval_event,
    build_rule_profile_snapshot,
    build_rule_storage_layout,
    load_rule_profile,
    save_rule_profile,
    save_rule_profile_event,
    save_rule_profile_snapshot,
)


def init_rule_repository(root: str | Path) -> Path:
    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    return base


def list_rule_versions(root: str | Path, template_id: str) -> tuple[int, ...]:
    template_dir = Path(root) / template_id
    if not template_dir.exists():
        return ()
    versions: list[int] = []
    for child in template_dir.iterdir():
        if not child.is_dir():
            continue
        if not child.name.startswith("v"):
            continue
        try:
            versions.append(int(child.name[1:]))
        except ValueError:
            continue
    return tuple(sorted(versions))


def get_latest_rule_version(root: str | Path, template_id: str) -> int | None:
    versions = list_rule_versions(root, template_id)
    return None if not versions else versions[-1]


def load_rule_profile_snapshot(path: str | Path) -> dict[str, Any]:
    payload = _load_json_object(path)
    if payload.get("record_type") != "rule_profile_snapshot":
        raise InvalidEngineRequestError(f"Snapshot file must contain record_type='rule_profile_snapshot': {path}")
    return payload


def load_rule_profile_event(path: str | Path) -> dict[str, Any]:
    payload = _load_json_object(path)
    if payload.get("record_type") != "rule_profile_approval_event":
        raise InvalidEngineRequestError(
            f"Approval event file must contain record_type='rule_profile_approval_event': {path}"
        )
    return payload


def load_rule_profile_events(events_dir: str | Path) -> tuple[dict[str, Any], ...]:
    directory = Path(events_dir)
    if not directory.exists():
        return ()
    if not directory.is_dir():
        raise InvalidEngineRequestError(f"Approval events path must be a directory: {directory}")
    return tuple(
        load_rule_profile_event(path)
        for path in sorted(directory.glob("*.json"), key=lambda item: item.name.casefold())
    )


def build_rule_approval_timeline(events: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "sequence": index,
            "event_type": str(event.get("event_type", "")),
            "template_id": str(event.get("template_id", "")),
            "template_version": int(event.get("template_version", 0)),
            "approval_status": str(event.get("approval_status", "")),
            "actor": str(event.get("actor", "")),
            "actor_role": str(event.get("actor_role", "")),
            "note": str(event.get("note", "")),
        }
        for index, event in enumerate(events, start=1)
    )


def build_rule_registry_index(root: str | Path) -> dict[str, Any]:
    base = Path(root)
    if not base.exists():
        return {"root": str(base), "templates": []}

    templates: list[dict[str, Any]] = []
    for template_dir in sorted((item for item in base.iterdir() if item.is_dir()), key=lambda item: item.name.casefold()):
        template_id = template_dir.name
        versions = list_rule_versions(base, template_id)
        version_entries: list[dict[str, Any]] = []
        for version in versions:
            layout = build_rule_storage_layout(root=base, template_id=template_id, template_version=version)
            profile = load_rule_profile(layout["rule_profile"])
            event_count = len(load_rule_profile_events(layout["approval_events_dir"]))
            version_entries.append(
                {
                    "template_version": version,
                    "approval_status": profile.metadata.approval_status,
                    "owner": profile.metadata.owner,
                    "rule_profile_path": str(layout["rule_profile"]),
                    "snapshot_path": str(layout["snapshot"]),
                    "approval_events_dir": str(layout["approval_events_dir"]),
                    "approval_event_count": event_count,
                }
            )
        latest = version_entries[-1] if version_entries else None
        templates.append(
            {
                "template_id": template_id,
                "versions": version_entries,
                "latest_version": None if latest is None else latest["template_version"],
                "latest_approval_status": None if latest is None else latest["approval_status"],
            }
        )
    return {"root": str(base), "templates": templates}


def append_rule_approval_event(
    root: str | Path,
    spec: RuleProfileSpec,
    event: Mapping[str, Any],
    *,
    actor: str,
    actor_role: str,
) -> Path:
    base = init_rule_repository(root)
    repository_actor = build_rule_repository_actor(name=actor, role=actor_role)
    require_rule_event_allowed(actor=repository_actor)
    event_payload: Mapping[str, Any] = with_rule_event_actor_role(event, actor=repository_actor)
    layout = build_rule_storage_layout(
        root=base,
        template_id=spec.metadata.template_id,
        template_version=spec.metadata.template_version,
    )
    layout["approval_events_dir"].mkdir(parents=True, exist_ok=True)
    next_index = len(tuple(layout["approval_events_dir"].glob("*.json"))) + 1
    event_type = str(event.get("event_type", "event")).strip().lower().replace(" ", "_")
    filename = f"{next_index:04d}_{event_type or 'event'}.json"
    target = layout["approval_events_dir"] / filename
    return save_rule_profile_event(target, event_payload)


def write_rule_release(
    root: str | Path,
    spec: RuleProfileSpec,
    *,
    actor: str,
    actor_role: str,
    note: str,
    overwrite: bool = False,
) -> dict[str, Path]:
    repository_actor = build_rule_repository_actor(name=actor, role=actor_role)
    require_rule_release_allowed(spec, actor=repository_actor)
    base = init_rule_repository(root)
    layout = build_rule_storage_layout(
        root=base,
        template_id=spec.metadata.template_id,
        template_version=spec.metadata.template_version,
    )
    if not overwrite and (layout["rule_profile"].exists() or layout["snapshot"].exists()):
        raise InvalidEngineRequestError(
            f"Rule release already exists for {spec.metadata.template_id!r} v{spec.metadata.template_version}."
        )

    save_rule_profile(layout["rule_profile"], spec)
    save_rule_profile_snapshot(layout["snapshot"], build_rule_profile_snapshot(spec))
    event_path = append_rule_approval_event(
        base,
        spec,
        build_rule_profile_approval_event(
            spec,
            event_type="release_written",
            actor=repository_actor.name,
            note=note,
        ),
        actor=repository_actor.name,
        actor_role=repository_actor.role,
    )
    return {
        **layout,
        "event_path": event_path,
    }


def _load_json_object(path: str | Path) -> dict[str, Any]:
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InvalidEngineRequestError(f"Rule registry file not found: {target}") from exc
    except json.JSONDecodeError as exc:
        raise InvalidEngineRequestError(f"Rule registry file is not valid JSON: {target}") from exc
    if not isinstance(payload, dict):
        raise InvalidEngineRequestError(f"Rule registry file must contain a JSON object: {target}")
    return payload


__all__ = [
    "append_rule_approval_event",
    "build_rule_approval_timeline",
    "build_rule_registry_index",
    "get_latest_rule_version",
    "init_rule_repository",
    "list_rule_versions",
    "load_rule_profile_event",
    "load_rule_profile_events",
    "load_rule_profile_snapshot",
    "write_rule_release",
]
