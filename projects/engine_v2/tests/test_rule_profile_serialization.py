from __future__ import annotations

import pytest

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.rules import (
    build_rule_profile_approval_event,
    build_rule_profile_snapshot,
    deserialize_rule_profile,
    get_builtin_rule_template,
    serialize_rule_profile,
)


pytestmark = pytest.mark.unit


def test_rule_profile_can_round_trip_through_serialization() -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")

    payload = serialize_rule_profile(spec)
    restored = deserialize_rule_profile(payload)

    assert restored.to_manifest() == spec.to_manifest()


def test_rule_profile_snapshot_contains_payload_and_status() -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")

    snapshot = build_rule_profile_snapshot(spec)

    assert snapshot["record_type"] == "rule_profile_snapshot"
    assert snapshot["template_id"] == "cn_a_share_cash_v1"
    assert snapshot["template_version"] == 1
    assert snapshot["approval_status"] == "approved"
    assert snapshot["payload"]["metadata"]["template_id"] == "cn_a_share_cash_v1"


def test_rule_profile_approval_event_contains_actor_note_and_metadata() -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")

    event = build_rule_profile_approval_event(
        spec,
        event_type="approved",
        actor="reviewer",
        note="approved for rollout",
    )

    assert event["record_type"] == "rule_profile_approval_event"
    assert event["event_type"] == "approved"
    assert event["actor"] == "reviewer"
    assert event["note"] == "approved for rollout"
    assert event["metadata"]["template_id"] == "cn_a_share_cash_v1"


def test_deserialize_rule_profile_rejects_missing_metadata() -> None:
    with pytest.raises(InvalidEngineRequestError, match="metadata"):
        deserialize_rule_profile({"execution": {}})
