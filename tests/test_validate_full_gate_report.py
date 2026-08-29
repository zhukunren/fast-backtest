from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_COMMIT = "a" * 40
PYTHON_SHA256 = "1" * 64
PYTHON_SIZE_BYTES = 123
PYTHON_TOKEN = f"python-sha256:{PYTHON_SHA256}:{PYTHON_SIZE_BYTES}"


def _load_tool(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


full_quality_gate = _load_tool("full_quality_gate")
quality_gate_runtime = sys.modules[full_quality_gate.collect_run_identity.__module__]
validator = _load_tool("validate_full_gate_report")


def _valid_report(*, require_topn_slice: bool = False) -> dict:
    gate_set = "all" if require_topn_slice else "required"
    git_identity = {
        "collection_ok": True,
        "commit": EXPECTED_COMMIT,
        "branch": "main",
        "dirty": False,
        "status_sha256": "",
        "worktree_sha256": "",
    }
    python_identity = {
        "executable": PYTHON_TOKEN,
        "executable_sha256": PYTHON_SHA256,
        "executable_size_bytes": PYTHON_SIZE_BYTES,
        "implementation": "CPython",
        "version": "3.12.0",
    }
    required_specs = validator.required_step_specs(
        profile="ci",
        gate_set=gate_set,
        require_web_build=True,
        require_topn_slice=require_topn_slice,
    )
    steps = [
        {
            "name": spec.name,
            "command": quality_gate_runtime.portable_command(
                spec.command,
                python_token=PYTHON_TOKEN,
            ),
            "cwd": spec.cwd or ".",
            "ok": True,
            "returncode": 0,
        }
        for spec in required_specs
    ]
    if require_topn_slice:
        topn = next(step for step in steps if step["name"] == "topn_slice")
        topn["summary"] = {
            "topn_slice": {
                "schema_version": 1,
                "ok": True,
                "status": "topn_slice_ok",
                "trade_date": "2025-05-16",
                "top": 10,
                "input_ref": "repo://output/merged_signals.csv",
                "input_sha256": "1" * 64,
                "input_size_bytes": 123,
                "rows": 10,
                "preview": [
                    {
                        "trade_date": "2025-05-16",
                        "stock_code": f"300{index:03d}.SZ",
                    }
                    for index in range(1, 11)
                ],
            }
        }
    return {
        "schema_version": 2,
        "ok": True,
        "status": "completed",
        "profile": "ci",
        "gate_set": gate_set,
        "identity": {"git": dict(git_identity), "python": dict(python_identity)},
        "identity_end": {"git": dict(git_identity), "python": dict(python_identity)},
        "identity_stable": True,
        "steps": steps,
    }


def _error_codes(result: dict) -> set[str]:
    return {str(error["code"]) for error in result["errors"]}


def _validate(report: dict, *, require_topn_slice: bool = False) -> dict:
    return validator.validate_full_gate_report(
        report,
        expected_profile="ci",
        expected_gate_set="all" if require_topn_slice else "required",
        expected_commit=EXPECTED_COMMIT,
        require_web_build=True,
        require_topn_slice=require_topn_slice,
    )


def test_validate_full_gate_report_accepts_clean_current_evidence() -> None:
    result = _validate(_valid_report())

    assert result["ok"] is True
    assert result["errors"] == []
    assert "web_frontend_build" in result["required_steps"]
    assert "python_dependency_audit" in result["required_steps"]
    assert "web_frontend_dependency_audit" in result["required_steps"]
    assert "web_frontend_unit_tests" in result["required_steps"]
    assert "web_frontend_all_source_coverage" in result["required_steps"]
    assert "worktree_stability" in result["required_steps"]
    assert {
        "grouped_coverage_audit",
        "llm_authoring_gate",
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
    report["steps"] = [step for step in report["steps"] if step["name"] != "full_v1_tests"]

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


@pytest.mark.parametrize("returncode", [True, 0.0])
def test_validate_full_gate_report_rejects_non_integer_zero_returncode(returncode) -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "full_v1_tests")
    step["returncode"] = returncode

    result = _validate(report)

    assert "invalid_step_returncode" in _error_codes(result)
    assert "full_v1_tests" in result["failed_steps"]


def test_validate_full_gate_report_rejects_reordered_steps() -> None:
    report = _valid_report()
    report["steps"][0], report["steps"][1] = report["steps"][1], report["steps"][0]

    assert "noncanonical_step_order" in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_command_change_despite_report_fingerprint() -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "full_v1_tests")
    step["command"] = [sys.executable, "-c", "raise SystemExit(0)"]
    step["command_fingerprint"] = "self-reported-valid"

    assert "step_command_mismatch" in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_wrong_cwd() -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "web_frontend_build")
    step["cwd"] = "."

    assert "step_cwd_mismatch" in _error_codes(_validate(report))


def test_validate_full_gate_report_accepts_cross_platform_npm_and_cwd_separators() -> None:
    report = _valid_report()
    for step in report["steps"]:
        command = step["command"]
        if command and str(command[0]).casefold() in {"npm", "npm.cmd"}:
            command[0] = "npm"
        step["cwd"] = str(step["cwd"]).replace("/", "\\")

    assert _validate(report)["ok"] is True


@pytest.mark.parametrize(
    "replacement_run_id",
    (
        "not-a-uuid",
        "0" * 32,
        "11111111111111118111111111111111",
        "11111111111141110111111111111111",
    ),
)
def test_validate_full_gate_report_rejects_non_uuid4_gate_temp_root(replacement_run_id: str) -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "full_v1_tests")
    report_arg = next(arg for arg in step["command"] if str(arg).startswith("--cov-report=json:"))
    original_run_id = report_arg.removeprefix("--cov-report=json:gate-tmp://").split("/", 1)[0]
    step["command"][step["command"].index(report_arg)] = report_arg.replace(
        original_run_id,
        replacement_run_id,
    )

    assert "step_command_mismatch" in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_different_valid_gate_temp_roots() -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "grouped_coverage_audit")
    coverage_path = step["command"][step["command"].index("--coverage-json") + 1]
    original_run_id = coverage_path.removeprefix("gate-tmp://").split("/", 1)[0]
    replacement_run_id = "22222222222242228222222222222222"
    step["command"] = [
        str(value).replace(original_run_id, replacement_run_id) for value in step["command"]
    ]

    codes = _error_codes(_validate(report))

    assert "inconsistent_gate_tmp_root" in codes
    assert "step_command_mismatch" not in codes


def test_validate_full_gate_report_rejects_inconsistent_python_fingerprints() -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "full_v1_tests")
    step["command"][0] = f"python-sha256:{'2' * 64}:456"

    codes = _error_codes(_validate(report))

    assert "inconsistent_python_executable" in codes
    assert "step_python_executable_mismatch" in codes
    assert "step_command_mismatch" not in codes


def test_validate_full_gate_report_rejects_consistent_untrusted_python_fingerprint() -> None:
    report = _valid_report()
    for step in report["steps"]:
        command = step["command"]
        if command and str(command[0]).startswith("python-sha256:"):
            command[0] = f"python-sha256:{'2' * 64}:456"

    codes = _error_codes(_validate(report))

    assert "step_python_executable_mismatch" in codes
    assert "inconsistent_python_executable" not in codes


@pytest.mark.parametrize("identity_key", ("identity", "identity_end"))
def test_validate_full_gate_report_rejects_missing_python_identity(identity_key: str) -> None:
    report = _valid_report()
    report[identity_key].pop("python")

    assert f"missing_{identity_key}_python" in _error_codes(_validate(report))


@pytest.mark.parametrize("identity_key", ("identity", "identity_end"))
def test_validate_full_gate_report_rejects_relative_python_identity(identity_key: str) -> None:
    report = _valid_report()
    report[identity_key]["python"]["executable"] = "python.exe"

    assert f"invalid_{identity_key}_python_executable" in _error_codes(_validate(report))


def test_validate_full_gate_report_rejects_python_identity_change() -> None:
    report = _valid_report()
    report["identity_end"]["python"].update(
        {
            "executable": f"python-sha256:{'2' * 64}:456",
            "executable_sha256": "2" * 64,
            "executable_size_bytes": 456,
        }
    )

    assert "python_identity_mismatch" in _error_codes(_validate(report))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", True),
        ("trade_date", "2025-05-15"),
        ("top", True),
        ("input_ref", "relative/merged_signals.csv"),
        ("input_sha256", "not-a-sha"),
        ("rows", 0),
        ("preview", []),
    ],
)
def test_validate_full_gate_report_rejects_invalid_topn_provenance(field, value) -> None:
    report = _valid_report(require_topn_slice=True)
    topn = next(step for step in report["steps"] if step["name"] == "topn_slice")
    topn["summary"]["topn_slice"][field] = value

    assert "invalid_topn_evidence" in _error_codes(_validate(report, require_topn_slice=True))


def test_validate_full_gate_report_rejects_name_only_topn_step() -> None:
    report = _valid_report(require_topn_slice=True)
    topn = next(step for step in report["steps"] if step["name"] == "topn_slice")
    topn.clear()
    topn.update({"name": "topn_slice", "ok": True, "returncode": 0})

    codes = _error_codes(_validate(report, require_topn_slice=True))

    assert "step_command_mismatch" in codes
    assert "step_cwd_mismatch" in codes
    assert "missing_topn_evidence" in codes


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
            "--expected-gate-set",
            "all",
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
            "--expected-gate-set",
            "all",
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
    upload = workflow.index(
        "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"
    )

    assert "--expected-profile ci" in workflow
    assert "--expected-commit ${{ github.sha }}" in workflow
    assert "--require-web-build" in workflow
    assert validation < upload
