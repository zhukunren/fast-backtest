from __future__ import annotations

import json

import pytest

from engine_v2.api.errors import InvalidEngineRequestError
from engine_v2.rules import (
    append_rule_approval_event,
    build_rule_profile_approval_event,
    get_builtin_rule_template,
    get_latest_rule_version,
    init_rule_repository,
    load_rule_profile,
    load_rule_profile_events,
    write_rule_release,
)


pytestmark = pytest.mark.unit


def test_init_rule_repository_creates_root(tmp_path) -> None:
    target = tmp_path / "rules_repo"

    created = init_rule_repository(target)

    assert created == target
    assert created.exists()
    assert created.is_dir()


def test_write_rule_release_persists_profile_snapshot_and_event(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")

    layout = write_rule_release(
        tmp_path,
        spec,
        actor="reviewer",
        actor_role="rule_reviewer",
        note="initial release",
    )

    assert layout["rule_profile"].exists()
    assert layout["snapshot"].exists()
    assert layout["event_path"].exists()
    loaded = load_rule_profile(layout["rule_profile"])
    assert loaded.to_manifest() == spec.to_manifest()
    payload = json.loads(layout["event_path"].read_text(encoding="utf-8"))
    assert payload["event_type"] == "release_written"
    assert payload["actor_role"] == "rule_reviewer"
    assert payload["metadata"]["actor_role"] == "rule_reviewer"


def test_write_rule_release_rejects_duplicate_version_without_overwrite(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    write_rule_release(tmp_path, spec, actor="reviewer", actor_role="rule_reviewer", note="initial release")

    with pytest.raises(InvalidEngineRequestError, match="already exists"):
        write_rule_release(
            tmp_path,
            spec,
            actor="reviewer",
            actor_role="rule_reviewer",
            note="duplicate release",
        )


def test_append_rule_approval_event_uses_incrementing_file_names(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    layout = write_rule_release(tmp_path, spec, actor="reviewer", actor_role="rule_reviewer", note="initial release")

    second = append_rule_approval_event(
        tmp_path,
        spec,
        build_rule_profile_approval_event(
            spec,
            event_type="reviewed",
            actor="reviewer",
            note="reviewed after release",
        ),
        actor="reviewer",
        actor_role="rule_reviewer",
    )
    events = load_rule_profile_events(layout["approval_events_dir"])

    assert second.name.startswith("0002_")
    assert len(events) == 2
    assert events[-1]["event_type"] == "reviewed"
    assert events[-1]["actor_role"] == "rule_reviewer"


def test_write_rule_release_requires_release_role(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")

    with pytest.raises(PermissionError, match="cannot release"):
        write_rule_release(
            tmp_path,
            spec,
            actor="author",
            actor_role="rule_author",
            note="author cannot release",
        )


def test_write_rule_release_requires_approved_profile(tmp_path) -> None:
    from engine_v2.rules import build_draft_rule_profile

    draft = build_draft_rule_profile(template_id="cn_a_share_cash_v1", owner="codex_author")

    with pytest.raises(PermissionError, match="must be approved"):
        write_rule_release(
            tmp_path,
            draft,
            actor="reviewer",
            actor_role="rule_reviewer",
            note="draft cannot release",
        )


def test_append_rule_approval_event_requires_event_role(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    write_rule_release(tmp_path, spec, actor="reviewer", actor_role="rule_reviewer", note="initial release")

    with pytest.raises(PermissionError, match="cannot append"):
        append_rule_approval_event(
            tmp_path,
            spec,
            build_rule_profile_approval_event(
                spec,
                event_type="viewed",
                actor="viewer",
                note="viewer cannot append",
            ),
            actor="viewer",
            actor_role="rule_viewer",
        )


def test_get_latest_rule_version_reports_written_latest_version(tmp_path) -> None:
    spec = get_builtin_rule_template("cn_a_share_cash_v1")
    from dataclasses import replace

    write_rule_release(tmp_path, spec, actor="reviewer", actor_role="rule_reviewer", note="v1")
    write_rule_release(
        tmp_path,
        replace(spec, metadata=replace(spec.metadata, template_version=2)),
        actor="reviewer",
        actor_role="rule_reviewer",
        note="v2",
    )

    assert get_latest_rule_version(tmp_path, "cn_a_share_cash_v1") == 2
