from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from tools.check_topn_slice import build_slice_report

ROOT = Path(__file__).resolve().parents[1]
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


def test_full_quality_gate_dry_run_contains_expected_steps() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="quick",
        dry_run=True,
    )
    names = [step["name"] for step in payload["steps"]]

    assert payload["ok"]
    assert "full_release_audit" in names
    assert "ci_constraints_audit" in names
    assert "python_dependency_audit" in names
    assert "research_trust_tests" in names
    assert "llm_authoring_gate" in names
    assert "active_source_lint" in names
    assert "complexity_audit" in names
    assert "llm_authoring_gate" in names
    assert "web_backend_regressions" in names
    assert "offline_smoke" in names
    assert "perf_smoke" not in names
    assert "full_v1_tests" not in names


def test_active_source_lint_excludes_web_runtime_data() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert "web/data" in config["tool"]["ruff"]["extend-exclude"]


def test_full_quality_gate_ci_includes_complete_workspace_checks() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="ci",
        dry_run=True,
    )
    names = [step["name"] for step in payload["steps"]]
    full_v1 = next(step for step in payload["steps"] if step["name"] == "full_v1_tests")

    assert "full_v1_tests" in names
    assert "grouped_coverage_audit" in names
    assert "v1_progressive_type_check" in names
    assert "v1_contract_type_check" in names
    assert "tests" in full_v1["command"]
    assert "web/tests" in full_v1["command"]
    assert "--cov-config=config/coverage-v1.ini" in full_v1["command"]
    assert "--cov=strategies" in full_v1["command"]
    assert "--cov=strategy_library" in full_v1["command"]
    assert "--cov-fail-under=75" in full_v1["command"]
    assert any(arg.startswith("--cov-report=json:") for arg in full_v1["command"])
    coverage_arg = next(arg for arg in full_v1["command"] if arg.startswith("--cov-report=json:"))
    assert coverage_arg.startswith("--cov-report=json:gate-tmp://")
    junit_arg_index = full_v1["command"].index("--junitxml")
    assert full_v1["command"][junit_arg_index + 1].startswith("gate-tmp://")
    assert Path(full_v1["command"][junit_arg_index + 1]).name == "full_v1_tests.xml"
    metrics = next(step for step in payload["steps"] if step["name"] == "test_run_metrics")
    assert metrics["command"][1:4] == [
        "tools/test_run_metrics.py",
        "--junitxml",
        full_v1["command"][junit_arg_index + 1],
    ]
    assert metrics["command"][-2] == "--json-out"
    assert metrics["command"][-1].startswith("gate-tmp://")
    planned_full_v1 = next(
        command
        for command in full_quality_gate.build_gate_commands(profile="ci")
        if command.name == "full_v1_tests"
    )
    planned_coverage_arg = next(
        arg for arg in planned_full_v1.command if arg.startswith("--cov-report=json:")
    )
    coverage_path = Path(planned_coverage_arg.removeprefix("--cov-report=json:"))
    assert not coverage_path.resolve().is_relative_to(ROOT.resolve())
    assert coverage_path.parts[-5:-3] == ("_pytest_tmp", "full_quality_gate")
    assert "web_backend_regressions" not in names
    assert names.index("full_v1_tests") < names.index("grouped_coverage_audit")
    assert names.index("full_v1_tests") < names.index("test_run_metrics")
    assert names.index("test_run_metrics") < names.index("grouped_coverage_audit")
    assert names.index("grouped_coverage_audit") < names.index("v1_progressive_type_check")
    assert names.index("v1_progressive_type_check") < names.index("v1_contract_type_check")
    progressive_type = next(step for step in payload["steps"] if step["name"] == "v1_progressive_type_check")
    assert progressive_type["command"][-2:] == ["--config-file", "config/mypy-v1-progressive.ini"]
    v1_type = next(step for step in payload["steps"] if step["name"] == "v1_contract_type_check")
    assert v1_type["command"][-2:] == ["--config-file", "config/mypy-v1-contracts.ini"]


def test_full_quality_gate_reuses_full_pytest_coverage_json_for_group_audit() -> None:
    commands = full_quality_gate.build_gate_commands(
        profile="ci",
    )
    full_v1 = next(command for command in commands if command.name == "full_v1_tests")
    grouped = next(command for command in commands if command.name == "grouped_coverage_audit")
    report_arg = next(arg for arg in full_v1.command if arg.startswith("--cov-report=json:"))
    coverage_json = report_arg.removeprefix("--cov-report=json:")
    grouped_coverage_arg = grouped.command[grouped.command.index("--coverage-json") + 1]

    assert grouped_coverage_arg == coverage_json
    assert full_v1.env is not None
    assert Path(full_v1.env["COVERAGE_FILE"]).parent == Path(coverage_json).parent
    assert grouped.command[grouped.command.index("--manifest") + 1] == "config/coverage-groups-v1.json"


def test_full_quality_gate_topn_slice_is_opt_in_with_fixed_command() -> None:
    without_topn = full_quality_gate.build_gate_commands(
        profile="ci",
    )
    assert "topn_slice" not in {command.name for command in without_topn}

    payload = full_quality_gate.run_full_quality_gate(
        profile="ci",
        gate_set="additional",
        dry_run=True,
        include_topn_slice=True,
    )
    names = [step["name"] for step in payload["steps"]]
    topn = next(step for step in payload["steps"] if step["name"] == "topn_slice")

    assert topn["command"][1:7] == [
        "tools/check_topn_slice.py",
        "--date",
        "2025-05-16",
        "--top",
        "10",
        "--json-out",
    ]
    topn_json = Path(topn["command"][7])
    assert topn_json.name == "topn-slice.json"
    assert topn["command"][7].startswith("gate-tmp://")
    assert names.index("external_evidence_tests") < names.index("topn_slice")
    assert "web_frontend_dependency_audit" not in names


def _clean_test_identity() -> dict:
    return {
        "git": {
            "collection_ok": True,
            "commit": "abc",
            "branch": "main",
            "dirty": False,
            "status_sha256": "",
            "worktree_sha256": "",
        },
        "python": {
            "executable": PYTHON_TOKEN,
            "executable_sha256": PYTHON_SHA256,
            "executable_size_bytes": PYTHON_SIZE_BYTES,
            "implementation": "CPython",
            "version": "3.12.0",
        },
    }


def _mock_git_run(*, failed_args: tuple[str, ...] | None = None):
    outputs = {
        ("rev-parse", "HEAD"): b"a" * 40 + b"\n",
        ("rev-parse", "--abbrev-ref", "HEAD"): b"main\n",
        ("status", "--porcelain=v1", "--untracked-files=all"): b" M tracked.py\n",
        (
            "diff",
            "--binary",
            "--no-ext-diff",
            "--no-textconv",
            "HEAD",
            "--",
        ): b"diff-content",
        ("ls-files", "--others", "--exclude-standard", "-z"): b"",
    }

    class _Completed:
        def __init__(self, returncode: int, stdout: bytes, stderr: bytes = b"") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def _run(command, **kwargs):
        args = tuple(command[1:])
        if args == failed_args:
            return _Completed(1, b"", b"forced Git failure")
        return _Completed(0, outputs[args])

    return _run


def test_full_quality_gate_identity_preserves_porcelain_status_columns(monkeypatch) -> None:
    monkeypatch.setattr(quality_gate_runtime, "_subprocess_run", _mock_git_run())

    identity = full_quality_gate.collect_run_identity()

    assert identity["git"]["collection_ok"] is True
    assert identity["git"]["dirty"] is True
    assert identity["git"]["status_sha256"] == hashlib.sha256(
        b" M tracked.py"
    ).hexdigest()


@pytest.mark.parametrize(
    "failed_args",
    [
        ("status", "--porcelain=v1", "--untracked-files=all"),
        (
            "diff",
            "--binary",
            "--no-ext-diff",
            "--no-textconv",
            "HEAD",
            "--",
        ),
        ("ls-files", "--others", "--exclude-standard", "-z"),
    ],
)
def test_full_quality_gate_identity_fails_closed_when_git_command_fails(
    monkeypatch,
    failed_args: tuple[str, ...],
) -> None:
    monkeypatch.setattr(
        quality_gate_runtime,
        "_subprocess_run",
        _mock_git_run(failed_args=failed_args),
    )

    identity = full_quality_gate.collect_run_identity()

    assert identity["git"]["collection_ok"] is False
    assert identity["git"]["dirty"] is None
    assert identity["git"]["commit"] == ""
    assert "forced Git failure" in identity["git"]["error"]


def test_full_quality_gate_identity_failure_cannot_pass_stability(monkeypatch) -> None:
    failed_identity = quality_gate_runtime._failed_run_identity(
        RuntimeError("identity unavailable")
    )
    monkeypatch.setattr(
        full_quality_gate,
        "collect_run_identity",
        lambda: failed_identity,
    )

    payload = full_quality_gate.run_full_quality_gate(
        profile="quick",
    )

    assert payload["ok"] is False
    assert payload["failed_step"] == "worktree_stability"
    assert payload["identity_stable"] is False
    assert payload["steps"][-1]["ok"] is False
    assert payload["steps"][-1]["summary"]["start_collection_ok"] is False


def test_full_quality_gate_json_out_preflight_allows_ignored_or_external_paths() -> None:
    ignored = ROOT / "output" / "tools" / "full_quality_gate" / "report.json"
    external = ROOT.parent / "full-gate-external-report.json"

    assert full_quality_gate.json_out_preflight_error(ignored) == ""
    assert full_quality_gate.json_out_preflight_error(external) == ""


def test_full_quality_gate_cli_rejects_unignored_repository_json_out_before_run(
    monkeypatch,
    capsys,
) -> None:
    unsafe = ROOT / "full-gate-unignored-test-report.json"
    monkeypatch.setattr(
        full_quality_gate,
        "run_full_quality_gate",
        lambda **kwargs: pytest.fail("gate must not run before json-out preflight"),
    )

    rc = full_quality_gate.main(["--dry-run", "--json-out", str(unsafe)])

    assert rc == 2
    assert "unsafe_json_out" in capsys.readouterr().out
    assert not unsafe.exists()


def _topn_evidence(input_path: Path, *, input_sha256: str | None = None) -> dict:
    payload = build_slice_report(input_path, "2025-05-16", top=10)
    if input_sha256 is not None:
        payload["input_sha256"] = input_sha256
    return payload


def _write_topn_input(path: Path) -> None:
    rows = [
        f"2025-05-16,300{index:03d}.SZ,{1.0 - index / 100:.2f}"
        for index in range(1, 11)
    ]
    path.write_text(
        "trade_date,stock_code,score\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


@pytest.fixture
def repository_topn_dir(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    directory = ROOT / "output" / "tools" / "test_full_release_topn" / tmp_path.name
    directory.mkdir(parents=True, exist_ok=False)
    request.addfinalizer(lambda: shutil.rmtree(directory, ignore_errors=True))
    return directory


def _run_fake_topn_gate(monkeypatch, json_out: Path) -> dict:
    spec = full_quality_gate.GateCommand(
        "topn_slice",
        (
            sys.executable,
            "tools/check_topn_slice.py",
            "--date",
            "2025-05-16",
            "--top",
            "10",
            "--json-out",
            str(json_out),
        ),
    )

    class _Completed:
        returncode = 0
        stdout = "TopN complete for 2025-05-16: rows=10 top=10\n"
        stderr = ""

    monkeypatch.setattr(full_quality_gate, "collect_run_identity", _clean_test_identity)
    monkeypatch.setattr(full_quality_gate, "build_gate_commands", lambda **kwargs: [spec])
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())
    return full_quality_gate.run_full_quality_gate(profile="quick")


def test_full_quality_gate_embeds_verified_topn_structured_output(
    tmp_path: Path,
    monkeypatch,
    repository_topn_dir: Path,
) -> None:
    input_path = repository_topn_dir / "merged_signals.csv"
    _write_topn_input(input_path)
    json_out = tmp_path / "topn.json"
    json_out.write_text(json.dumps(_topn_evidence(input_path)), encoding="utf-8")
    spec = full_quality_gate.GateCommand(
        "topn_slice",
        (
            sys.executable,
            "tools/check_topn_slice.py",
            "--date",
            "2025-05-16",
            "--top",
            "10",
            "--json-out",
            str(json_out),
        ),
    )

    class _Completed:
        returncode = 0
        stdout = "TopN complete for 2025-05-16: rows=10 top=10\n"
        stderr = ""

    monkeypatch.setattr(full_quality_gate, "collect_run_identity", _clean_test_identity)
    monkeypatch.setattr(full_quality_gate, "build_gate_commands", lambda **kwargs: [spec])
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is True
    assert (
        payload["steps"][0]["summary"]["topn_slice"]["input_sha256"]
        == hashlib.sha256(input_path.read_bytes()).hexdigest()
    )
    assert payload["steps"][0]["summary"]["topn_slice"]["input_ref"].startswith("repo://")
    assert "input_path" not in payload["steps"][0]["summary"]["topn_slice"]


def test_full_quality_gate_rejects_topn_hash_not_matching_input(
    tmp_path: Path,
    monkeypatch,
    repository_topn_dir: Path,
) -> None:
    input_path = repository_topn_dir / "merged_signals.csv"
    _write_topn_input(input_path)
    json_out = tmp_path / "topn.json"
    json_out.write_text(
        json.dumps(_topn_evidence(input_path, input_sha256="0" * 64)),
        encoding="utf-8",
    )
    spec = full_quality_gate.GateCommand(
        "topn_slice",
        (
            sys.executable,
            "tools/check_topn_slice.py",
            "--date",
            "2025-05-16",
            "--top",
            "10",
            "--json-out",
            str(json_out),
        ),
    )

    class _Completed:
        returncode = 0
        stdout = "TopN complete for 2025-05-16: rows=10 top=10\n"
        stderr = ""

    monkeypatch.setattr(full_quality_gate, "collect_run_identity", _clean_test_identity)
    monkeypatch.setattr(full_quality_gate, "build_gate_commands", lambda **kwargs: [spec])
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is False
    assert payload["failed_step"] == "topn_slice"
    assert "does not match" in payload["steps"][0]["error"]


def test_full_quality_gate_rejects_topn_rows_not_matching_canonical_input(
    tmp_path: Path,
    monkeypatch,
    repository_topn_dir: Path,
) -> None:
    input_path = repository_topn_dir / "merged_signals.csv"
    _write_topn_input(input_path)
    evidence = _topn_evidence(input_path)
    evidence["rows"] = 11
    json_out = tmp_path / "forged-rows.json"
    json_out.write_text(json.dumps(evidence), encoding="utf-8")

    payload = _run_fake_topn_gate(monkeypatch, json_out)

    assert payload["ok"] is False
    assert "canonical reconstruction" in payload["steps"][0]["error"]
    assert "rows" in payload["steps"][0]["error"]


def test_full_quality_gate_rejects_topn_preview_not_in_canonical_order(
    tmp_path: Path,
    monkeypatch,
    repository_topn_dir: Path,
) -> None:
    input_path = repository_topn_dir / "merged_signals.csv"
    _write_topn_input(input_path)
    evidence = _topn_evidence(input_path)
    evidence["preview"][0], evidence["preview"][1] = (
        evidence["preview"][1],
        evidence["preview"][0],
    )
    json_out = tmp_path / "forged-preview.json"
    json_out.write_text(json.dumps(evidence), encoding="utf-8")

    payload = _run_fake_topn_gate(monkeypatch, json_out)

    assert payload["ok"] is False
    assert "canonical reconstruction" in payload["steps"][0]["error"]
    assert "preview" in payload["steps"][0]["error"]
