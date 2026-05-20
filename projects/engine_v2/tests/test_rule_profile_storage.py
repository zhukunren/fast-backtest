from __future__ import annotations

import json

import pytest

from engine_v2.rules import (
    build_rule_profile_approval_event,
    build_rule_profile_snapshot,
    build_rule_storage_layout,
    get_builtin_rule_template,
    load_rule_profile,
    save_rule_profile,
    save_rule_profile_event,
    save_rule_profile_snapshot,
)


pytestmark = pytest.mark.unit


def test_rule_profile_can_be_saved_and_loaded_from_json(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    target = tmp_path / "rule_profile.json"

    saved = save_rule_profile(target, spec)
    loaded = load_rule_profile(saved)

    assert saved == target
    assert loaded.to_manifest() == spec.to_manifest()


def test_rule_profile_snapshot_and_event_can_be_saved(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    snapshot = build_rule_profile_snapshot(spec)
    event = build_rule_profile_approval_event(
        spec,
        event_type="approved",
        actor="reviewer",
        note="approved for rollout",
    )
    snapshot_path = tmp_path / "snapshot.json"
    event_path = tmp_path / "event.json"

    save_rule_profile_snapshot(snapshot_path, snapshot)
    save_rule_profile_event(event_path, event)

    assert json.loads(snapshot_path.read_text(encoding="utf-8"))["record_type"] == "rule_profile_snapshot"
    assert json.loads(event_path.read_text(encoding="utf-8"))["record_type"] == "rule_profile_approval_event"


def test_rule_storage_layout_builds_stable_paths() -> None:
    layout = build_rule_storage_layout(
        root="D:/tmp/rules",
        template_id="cn_a_share_cash_v1",
        template_version=2,
    )

    assert layout["base_dir"].as_posix().endswith("cn_a_share_cash_v1/v2")
    assert layout["rule_profile"].name == "rule_profile.json"
    assert layout["snapshot"].name == "snapshot.json"
    assert layout["approval_events_dir"].name == "approval_events"
