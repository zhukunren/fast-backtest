from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine_v2.rules.cli import main


pytestmark = pytest.mark.unit


def test_rules_cli_init_repo_creates_directory(tmp_path, capsys) -> None:
    root = tmp_path / "rules_repo"

    exit_code = main(["init-repo", "--root", str(root)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert root.exists()
    assert str(root) in captured.out


def test_rules_cli_release_and_list_rules(tmp_path, capsys) -> None:
    root = tmp_path / "rules_repo"

    assert main(["init-repo", "--root", str(root)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "release-rule",
                "--root",
                str(root),
                "--template-id",
                "cn_a_share_cash_v1",
                "--actor",
                "reviewer",
                "--actor-role",
                "rule_reviewer",
                "--note",
                "release via cli",
            ]
        )
        == 0
    )
    release_output = capsys.readouterr().out
    payload = json.loads(release_output)
    assert payload["rule_profile"].endswith("rule_profile.json")

    assert main(["list-rules", "--root", str(root)]) == 0
    index = json.loads(capsys.readouterr().out)
    assert index["templates"][0]["template_id"] == "cn_a_share_cash_v1"


def test_rules_cli_show_timeline_uses_latest_version(tmp_path, capsys) -> None:
    root = tmp_path / "rules_repo"

    assert main(["init-repo", "--root", str(root)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "release-rule",
                "--root",
                str(root),
                "--template-id",
                "cn_a_share_cash_v1",
                "--actor",
                "reviewer",
                "--actor-role",
                "rule_admin",
                "--note",
                "release via cli",
            ]
        )
        == 0
    )
    capsys.readouterr()

    assert main(["show-timeline", "--root", str(root), "--template-id", "cn_a_share_cash_v1"]) == 0
    timeline = json.loads(capsys.readouterr().out)
    assert timeline[0]["event_type"] == "release_written"
    assert timeline[0]["actor"] == "reviewer"


def test_rules_cli_show_authoring_contract(capsys) -> None:
    assert main(["show-authoring-contract"]) == 0

    contract = json.loads(capsys.readouterr().out)

    assert contract["artifact_type"] == "engine_v2_ai_rule_authoring_contract"
    assert contract["portfolio_rule_families"]["topn_equal_weight"]["status"] == "implemented"
    assert contract["portfolio_rule_families"]["sequential_entry"]["status"] == "implemented"


def test_rules_cli_release_rejects_non_release_role(tmp_path) -> None:
    root = tmp_path / "rules_repo"
    assert main(["init-repo", "--root", str(root)]) == 0

    with pytest.raises(SystemExit):
        main(
            [
                "release-rule",
                "--root",
                str(root),
                "--template-id",
                "cn_a_share_cash_v1",
                "--actor",
                "viewer",
                "--actor-role",
                "rule_viewer",
                "--note",
                "viewer cannot release",
            ]
        )


def test_rules_cli_release_requires_actor_role(tmp_path) -> None:
    root = tmp_path / "rules_repo"
    assert main(["init-repo", "--root", str(root)]) == 0

    with pytest.raises(SystemExit):
        main(
            [
                "release-rule",
                "--root",
                str(root),
                "--template-id",
                "cn_a_share_cash_v1",
                "--actor",
                "reviewer",
                "--note",
                "missing role",
            ]
        )
