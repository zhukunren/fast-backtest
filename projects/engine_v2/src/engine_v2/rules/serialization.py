"""Serialization and audit-record helpers for Engine V2 rule profiles."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any, Mapping

from engine_v2.core.errors import InvalidEngineRequestError
from engine_v2.rules.models import RuleProfileSpec, TemplateMetadata


def serialize_rule_profile(spec: RuleProfileSpec) -> dict[str, Any]:
    return spec.to_manifest()


def deserialize_rule_profile(payload: Mapping[str, Any]) -> RuleProfileSpec:
    metadata_payload = payload.get("metadata")
    if not isinstance(metadata_payload, Mapping):
        raise InvalidEngineRequestError("Rule profile payload must include a metadata mapping.")

    metadata = TemplateMetadata(
        template_id=_require_text(metadata_payload, "template_id"),
        template_version=_require_int(metadata_payload, "template_version"),
        name=_require_text(metadata_payload, "name"),
        description=_require_text(metadata_payload, "description"),
        market_scope=_require_text(metadata_payload, "market_scope"),
        asset_scope=_require_text(metadata_payload, "asset_scope"),
        runtime_scope=_require_text(metadata_payload, "runtime_scope"),
        risk_level=_require_text(metadata_payload, "risk_level"),
        owner=_require_text(metadata_payload, "owner"),
        approval_status=_require_text(metadata_payload, "approval_status"),
        base_template=_optional_text(metadata_payload.get("base_template")),
        tags=tuple(str(item) for item in metadata_payload.get("tags", ())),
        approved_by=_optional_text(metadata_payload.get("approved_by")),
        approval_note=_optional_text(metadata_payload.get("approval_note")),
    )

    return RuleProfileSpec(
        metadata=metadata,
        market=_mapping(payload, "market"),
        portfolio=_mapping(payload, "portfolio"),
        execution=_normalize_sequence_fields(
            _mapping(payload, "execution"),
            sequence_keys=("supported_order_types", "supported_tif"),
        ),
        tradability=_mapping(payload, "tradability"),
        fees_taxes=_mapping(payload, "fees_taxes"),
        settlement=_mapping(payload, "settlement"),
        margin=_mapping(payload, "margin"),
        short_borrow=_normalize_sequence_fields(
            _mapping(payload, "short_borrow"),
            sequence_keys=("borrow_rate_tiers",),
        ),
        order_controls=_mapping(payload, "order_controls"),
        liquidity=_mapping(payload, "liquidity"),
        observability=_mapping(payload, "observability"),
        compatibility=_normalize_sequence_fields(
            _mapping(payload, "compatibility"),
            sequence_keys=(
                "required_price_columns",
                "required_calendar_fields",
                "required_corporate_action_fields",
                "required_borrow_fields",
            ),
        ),
    )


def build_rule_profile_snapshot(spec: RuleProfileSpec) -> dict[str, Any]:
    return {
        "record_type": "rule_profile_snapshot",
        "template_id": spec.metadata.template_id,
        "template_version": spec.metadata.template_version,
        "approval_status": spec.metadata.approval_status,
        "owner": spec.metadata.owner,
        "base_template": spec.metadata.base_template,
        "payload": serialize_rule_profile(spec),
    }


def build_rule_profile_approval_event(
    spec: RuleProfileSpec,
    *,
    event_type: str,
    actor: str,
    note: str,
) -> dict[str, Any]:
    event_actor = str(actor).strip()
    event_note = str(note).strip()
    event_kind = str(event_type).strip()
    if not event_actor:
        raise InvalidEngineRequestError("actor must be non-empty.")
    if not event_note:
        raise InvalidEngineRequestError("note must be non-empty.")
    if not event_kind:
        raise InvalidEngineRequestError("event_type must be non-empty.")
    return {
        "record_type": "rule_profile_approval_event",
        "event_type": event_kind,
        "template_id": spec.metadata.template_id,
        "template_version": spec.metadata.template_version,
        "approval_status": spec.metadata.approval_status,
        "actor": event_actor,
        "note": event_note,
        "metadata": asdict(spec.metadata),
    }


def save_rule_profile(path: str | Path, spec: RuleProfileSpec) -> Path:
    target = Path(path)
    _ensure_parent(target)
    target.write_text(
        json.dumps(serialize_rule_profile(spec), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return target


def load_rule_profile(path: str | Path) -> RuleProfileSpec:
    target = Path(path)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InvalidEngineRequestError(f"Rule profile file not found: {target}") from exc
    except json.JSONDecodeError as exc:
        raise InvalidEngineRequestError(f"Rule profile file is not valid JSON: {target}") from exc
    if not isinstance(payload, Mapping):
        raise InvalidEngineRequestError(f"Rule profile file must contain a JSON object: {target}")
    return deserialize_rule_profile(payload)


def save_rule_profile_snapshot(path: str | Path, snapshot: Mapping[str, Any]) -> Path:
    target = Path(path)
    _ensure_parent(target)
    target.write_text(
        json.dumps(dict(snapshot), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return target


def save_rule_profile_event(path: str | Path, event: Mapping[str, Any]) -> Path:
    target = Path(path)
    _ensure_parent(target)
    target.write_text(
        json.dumps(dict(event), ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return target


def build_rule_storage_layout(*, root: str | Path, template_id: str, template_version: int) -> dict[str, Path]:
    base = Path(root) / template_id / f"v{template_version}"
    return {
        "base_dir": base,
        "rule_profile": base / "rule_profile.json",
        "snapshot": base / "snapshot.json",
        "approval_events_dir": base / "approval_events",
    }


def _mapping(payload: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = payload.get(key, {})
    if not isinstance(value, Mapping):
        raise InvalidEngineRequestError(f"Rule profile payload field {key!r} must be a mapping.")
    return dict(value)


def _normalize_sequence_fields(
    payload: Mapping[str, Any],
    *,
    sequence_keys: tuple[str, ...],
) -> Mapping[str, Any]:
    normalized = dict(payload)
    for key in sequence_keys:
        if key in normalized and isinstance(normalized[key], list):
            normalized[key] = tuple(normalized[key])
    return normalized


def _require_text(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if value is None or not str(value).strip():
        raise InvalidEngineRequestError(f"Rule profile metadata.{key} must be non-empty.")
    return str(value).strip()


def _require_int(payload: Mapping[str, Any], key: str) -> int:
    value = payload.get(key)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidEngineRequestError(f"Rule profile metadata.{key} must be an integer.") from exc


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


__all__ = [
    "build_rule_storage_layout",
    "build_rule_profile_approval_event",
    "build_rule_profile_snapshot",
    "deserialize_rule_profile",
    "load_rule_profile",
    "save_rule_profile",
    "save_rule_profile_event",
    "save_rule_profile_snapshot",
    "serialize_rule_profile",
]
