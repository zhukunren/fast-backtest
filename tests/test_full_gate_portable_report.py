from __future__ import annotations

import importlib.util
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


def _valid_report() -> dict:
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
    specs = validator.required_step_specs(profile="ci", require_web_build=False)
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
        for spec in specs
    ]
    return {
        "schema_version": 2,
        "ok": True,
        "status": "completed",
        "profile": "ci",
        "gate_set": "required",
        "identity": {"git": dict(git_identity), "python": dict(python_identity)},
        "identity_end": {"git": dict(git_identity), "python": dict(python_identity)},
        "identity_stable": True,
        "steps": steps,
    }


def _error_codes(report: dict) -> set[str]:
    result = validator.validate_full_gate_report(
        report,
        expected_profile="ci",
        expected_commit=EXPECTED_COMMIT,
        require_web_build=False,
    )
    return {str(error["code"]) for error in result["errors"]}


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    (
        ("executable_sha256", "2" * 64, "invalid_identity_python_sha256"),
        ("executable_size_bytes", 456, "invalid_identity_python_size"),
    ),
)
def test_portable_report_rejects_python_token_metadata_mismatch(
    field: str,
    value: object,
    expected_code: str,
) -> None:
    report = _valid_report()
    report["identity"]["python"][field] = value

    assert expected_code in _error_codes(report)


@pytest.mark.parametrize(
    "host_path",
    (
        "C:" + r"\Users\alice\Python312\python.exe",
        r"D:\private\repo\evidence.json",
        "/home/alice/repo/evidence.json",
        r"\\server\share\evidence.json",
        "//server/share/evidence.json",
        "see(/home/alice/repo/evidence.json)",
    ),
)
def test_portable_report_rejects_host_paths_anywhere(host_path: str) -> None:
    report = _valid_report()
    report["platform"] = host_path

    assert quality_gate_runtime.host_path_locations(report)
    assert "host_path_in_report" in _error_codes(report)


@pytest.mark.parametrize(
    "host_path",
    (r"\\server\share\evidence.json", "/home/alice/repo/evidence.json"),
)
def test_portable_report_rejects_host_paths_in_mapping_keys(host_path: str) -> None:
    report = _valid_report()
    report["metadata"] = {host_path: "redacted"}

    assert quality_gate_runtime.host_path_locations(report)
    assert "host_path_in_report" in _error_codes(report)


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("branch", ""),
        ("status_sha256", "1" * 64),
        ("worktree_sha256", "2" * 64),
        ("error", "Git identity collection failed"),
    ),
)
def test_portable_report_rejects_noncanonical_clean_git_identity(
    field: str,
    value: object,
) -> None:
    report = _valid_report()
    for identity_key in ("identity", "identity_end"):
        report[identity_key]["git"][field] = value

    assert _error_codes(report)


def test_portable_report_rejects_raw_absolute_gate_tmp_path() -> None:
    report = _valid_report()
    step = next(step for step in report["steps"] if step["name"] == "full_v1_tests")
    report_arg = next(arg for arg in step["command"] if arg.startswith("--cov-report=json:"))
    portable_path = report_arg.removeprefix("--cov-report=json:gate-tmp://")
    run_id, suffix = portable_path.split("/", 1)
    step["command"][step["command"].index(report_arg)] = (
        f"--cov-report=json:C:/repo/_pytest_tmp/full_quality_gate/{run_id}/{suffix}"
    )

    codes = _error_codes(report)
    assert "nonportable_gate_tmp_path" in codes
    assert "host_path_in_report" in codes
