from __future__ import annotations

from pathlib import Path

import pytest

from engine_v2.rules import (
    approve_rule_profile,
    build_rule_approval_timeline,
    build_rule_profile_approval_event,
    build_rule_profile_snapshot,
    build_rule_storage_layout,
    build_rule_registry_index,
    get_builtin_rule_template,
    list_rule_versions,
    load_rule_profile_event,
    load_rule_profile_events,
    load_rule_profile_snapshot,
    save_rule_profile,
    save_rule_profile_event,
    save_rule_profile_snapshot,
)


pytestmark = pytest.mark.unit


def _seed_rule_version(root: Path, *, template_id: str, version: int, approval_status: str = "approved") -> None:
    spec = get_builtin_rule_template(template_id)
    if version != spec.metadata.template_version:
        from dataclasses import replace

        spec = replace(spec, metadata=replace(spec.metadata, template_version=version))
    if approval_status != spec.metadata.approval_status:
        spec = approve_rule_profile(spec, approved_by="reviewer", note="approved for seed")
    layout = build_rule_storage_layout(root=root, template_id=template_id, template_version=version)
    save_rule_profile(layout["rule_profile"], spec)
    save_rule_profile_snapshot(layout["snapshot"], build_rule_profile_snapshot(spec))
    save_rule_profile_event(
        layout["approval_events_dir"] / "0001_approved.json",
        build_rule_profile_approval_event(
            spec,
            event_type="approved",
            actor="reviewer",
            note="approved for seed",
        ),
    )


def test_list_rule_versions_reads_version_directories(tmp_path) -> None:
    root = tmp_path / "rule_versions"
    _seed_rule_version(root, template_id="cn_a_share_cash_v1", version=1)
    _seed_rule_version(root, template_id="cn_a_share_cash_v1", version=2)

    versions = list_rule_versions(root, "cn_a_share_cash_v1")

    assert versions == (1, 2)


def test_load_rule_profile_snapshot_and_events_round_trip(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    layout = build_rule_storage_layout(root=tmp_path, template_id=spec.metadata.template_id, template_version=1)
    snapshot = build_rule_profile_snapshot(spec)
    event = build_rule_profile_approval_event(
        spec,
        event_type="approved",
        actor="reviewer",
        note="approved for rollout",
    )
    snapshot_path = layout["snapshot"]
    event_path = layout["approval_events_dir"] / "0001_approved.json"

    save_rule_profile_snapshot(snapshot_path, snapshot)
    save_rule_profile_event(event_path, event)

    loaded_snapshot = load_rule_profile_snapshot(snapshot_path)
    loaded_event = load_rule_profile_event(event_path)
    timeline = build_rule_approval_timeline(load_rule_profile_events(layout["approval_events_dir"]))

    assert loaded_snapshot["record_type"] == "rule_profile_snapshot"
    assert loaded_event["record_type"] == "rule_profile_approval_event"
    assert timeline == (
        {
            "sequence": 1,
            "event_type": "approved",
            "template_id": "cn_a_share_cash_v1",
            "template_version": 1,
            "approval_status": "approved",
            "actor": "reviewer",
            "actor_role": "",
            "note": "approved for rollout",
        },
    )


def test_build_rule_registry_index_reports_latest_versions(tmp_path) -> None:
    _seed_rule_version(tmp_path, template_id="cn_a_share_cash_v1", version=1)
    _seed_rule_version(tmp_path, template_id="cn_a_share_cash_v1", version=2)
    _seed_rule_version(tmp_path, template_id="cn_a_share_margin_v1", version=1)

    index = build_rule_registry_index(tmp_path)

    assert index["root"] == str(tmp_path)
    templates = {entry["template_id"]: entry for entry in index["templates"]}
    assert templates["cn_a_share_cash_v1"]["latest_version"] == 2
    assert templates["cn_a_share_cash_v1"]["latest_approval_status"] == "approved"
    assert templates["cn_a_share_margin_v1"]["latest_version"] == 1
    assert templates["cn_a_share_cash_v1"]["versions"][-1]["approval_event_count"] == 1
