from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_COMMIT = "a" * 40


def _load_tool(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_load_tool("full_quality_gate")
validator = _load_tool("validate_full_gate_report")


def _valid_report(*, require_topn_slice: bool = False) -> dict:
    git_identity = {
        "commit": EXPECTED_COMMIT,
        "branch": "main",
        "dirty": False,
        "status_sha256": "",
        "worktree_sha256": "",
    }
    required_steps = validator.required_step_names(
        profile="ci",
        require_web_build=True,
        require_topn_slice=require_topn_slice,
    )
    return {
        "ok": True,
        "status": "completed",
        "profile": "ci",
        "identity": {"git": dict(git_identity)},
        "identity_end": {"git": dict(git_identity)},
        "identity_stable": True,
        "steps": [
            {"name": name, "ok": True, "returncode": 0}
            for name in required_steps
        ],
    }


def _error_codes(result: dict) -> set[str]:
    return {str(error["code"]) for error in result["errors"]}


def _validate(report: dict, *, require_topn_slice: bool = False) -> dict:
    return validator.validate_full_gate_report(
        report,
        expected_profile="ci",
        expected_commit=EXPECTED_COMMIT,
        require_web_build=True,
        require_topn_slice=require_topn_slice,
    )


def test_validate_full_gate_report_accepts_clean_current_evidence() -> None:
    result = _validate(_valid_report())

    assert result["ok"] is True
    assert result["errors"] == []
    assert "web_frontend_build" in result["required_steps"]
    assert "web_frontend_unit_tests" in result["required_steps"]
    assert "worktree_stability" in result["required_steps"]
    assert {
        "grouped_coverage_audit",
        "strategy_snapshot_publication",
        "v1_progressive_type_check",
    }.issubset(result["required_steps"])


def test_validate_full_gate_report_rejects_wrong_profile() -> None:
    report = _valid_report()
    report["profile"] = "quick"

    assert "profile_mismatch" in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_wrong_sha() -> None:
    report = _valid_report()
    report["identity"]["git"]["commit"] = "b" * 40
    report["identity_end"]["git"]["commit"] = "b" * 40

    codes = _error_codes(_validate(report))

    assert "start_commit_mismatch" in codes
    assert "end_commit_mismatch" in codes


@pytest.mark.parametrize(
    ("identity_key", "expected_code"),
    (("identity", "start_identity_dirty"), ("identity_end", "end_identity_dirty")),
)
def test_validate_full_gate_report_rejects_dirty_identity(
    identity_key: str,
    expected_code: str,
) -> None:
    report = _valid_report()
    report[identity_key]["git"]["dirty"] = True

    assert expected_code in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_missing_required_step() -> None:
    report = _valid_report()
    report["steps"] = [
        step for step in report["steps"] if step["name"] != "full_v1_tests"
    ]

    result = _validate(report)

    assert "missing_required_step" in _error_codes(result)
    assert "full_v1_tests" in result["missing_steps"]


def test_validate_full_gate_report_rejects_missing_required_topn_slice() -> None:
    result = _validate(_valid_report(), require_topn_slice=True)

    assert "missing_required_step" in _error_codes(result)
    assert "topn_slice" in result["missing_steps"]


def test_validate_full_gate_report_rejects_failed_step() -> None:
    report = _valid_report()
    failed = next(step for step in report["steps"] if step["name"] == "full_v1_tests")
    failed["ok"] = False
    failed["returncode"] = 1

    result = _validate(report)

    assert "failed_step" in _error_codes(result)
    assert "full_v1_tests" in result["failed_steps"]


def test_validate_full_gate_report_rejects_unstable_identity() -> None:
    report = _valid_report()
    report["identity_stable"] = False

    assert "identity_unstable" in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_inconsistent_identity_payload() -> None:
    report = _valid_report()
    report["identity_end"]["git"]["branch"] = "other"

    assert "git_identity_mismatch" in _error_codes(_validate(report))


def test_validate_full_gate_report_cli_accepts_valid_report(tmp_path: Path) -> None:
    report_path = tmp_path / "ci-expected.json"
    report_path.write_text(json.dumps(_valid_report()), encoding="utf-8")

    rc = validator.main(
        [
            str(report_path),
            "--expected-profile",
            "ci",
            "--expected-commit",
            EXPECTED_COMMIT,
            "--require-web-build",
        ]
    )

    assert rc == 0


def test_validate_full_gate_report_cli_accepts_required_topn_slice(tmp_path: Path) -> None:
    report_path = tmp_path / "ci-topn.json"
    report_path.write_text(
        json.dumps(_valid_report(require_topn_slice=True)),
        encoding="utf-8",
    )

    rc = validator.main(
        [
            str(report_path),
            "--expected-profile",
            "ci",
            "--expected-commit",
            EXPECTED_COMMIT,
            "--require-web-build",
            "--require-topn-slice",
        ]
    )

    assert rc == 0


def test_validate_full_gate_report_cli_rejects_missing_required_topn_slice(
    tmp_path: Path,
    capsys,
) -> None:
    report_path = tmp_path / "ci-missing-topn.json"
    report_path.write_text(json.dumps(_valid_report()), encoding="utf-8")

    rc = validator.main(
        [
            str(report_path),
            "--expected-profile",
            "ci",
            "--expected-commit",
            EXPECTED_COMMIT,
            "--require-web-build",
            "--require-topn-slice",
        ]
    )
    output = capsys.readouterr().out

    assert rc == 1
    assert "missing_required_step" in output
    assert "topn_slice" in output


def test_validate_full_gate_report_cli_rejects_wrong_sha(tmp_path: Path) -> None:
    report_path = tmp_path / "ci-wrong-sha.json"
    report_path.write_text(json.dumps(_valid_report()), encoding="utf-8")

    rc = validator.main(
        [
            str(report_path),
            "--expected-profile",
            "ci",
            "--expected-commit",
            "b" * 40,
            "--require-web-build",
        ]
    )

    assert rc == 1


def test_validate_full_gate_report_cli_rejects_latest_name(tmp_path: Path) -> None:
    report_path = tmp_path / "latest.json"
    report_path.write_text(json.dumps(_valid_report()), encoding="utf-8")

    rc = validator.main(
        [
            str(report_path),
            "--expected-profile",
            "ci",
            "--expected-commit",
            EXPECTED_COMMIT,
            "--require-web-build",
        ]
    )

    assert rc == 1


def test_full_ci_validates_sha_bound_report_before_upload() -> None:
    workflow = (ROOT / ".github" / "workflows" / "full-ci.yml").read_text(encoding="utf-8")
    validation = workflow.index("python tools/validate_full_gate_report.py")
    upload = workflow.index("actions/upload-artifact@v4")

    assert "--expected-profile ci" in workflow
    assert "--expected-commit ${{ github.sha }}" in workflow
    assert "--require-web-build" in workflow
    assert validation < upload
