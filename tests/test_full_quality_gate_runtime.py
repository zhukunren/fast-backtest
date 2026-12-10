from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PYTHON_SHA256 = "1" * 64
PYTHON_SIZE_BYTES = 123
PYTHON_TOKEN = f"python-sha256:{PYTHON_SHA256}:{PYTHON_SIZE_BYTES}"


def _python_identity() -> dict[str, object]:
    return {
        "executable": PYTHON_TOKEN,
        "executable_sha256": PYTHON_SHA256,
        "executable_size_bytes": PYTHON_SIZE_BYTES,
        "implementation": "CPython",
        "version": "3.12.0",
    }


from tools import full_quality_gate
from tools._support.validation import quality_gate_runtime


def test_full_quality_gate_separates_required_and_additional_steps() -> None:
    required = full_quality_gate.run_full_quality_gate(profile="ci", dry_run=True)
    additional = full_quality_gate.run_full_quality_gate(profile="ci", gate_set="additional", dry_run=True)
    required_names = [step["name"] for step in required["steps"]]
    additional_names = [step["name"] for step in additional["steps"]]

    assert required["gate_set"] == "required"
    assert additional["gate_set"] == "additional"
    assert "full_v1_tests" in required_names
    assert "perf_smoke" not in required_names
    assert additional_names == ["perf_smoke", "hotpath_smoke", "external_evidence_tests"]
    evidence_step = next(step for step in additional["steps"] if step["name"] == "external_evidence_tests")
    assert evidence_step["command"][2:5] == ["pytest", "tests", "web/tests"]


def test_full_quality_gate_quick_collects_complete_web_suite() -> None:
    payload = full_quality_gate.run_full_quality_gate(profile="quick", dry_run=True)
    web_step = next(step for step in payload["steps"] if step["name"] == "web_backend_regressions")

    assert web_step["command"][-2:] == ["web/tests", "-q"]


def test_full_quality_gate_worktree_hash_disables_git_textconv(monkeypatch) -> None:
    calls: list[tuple[str, ...]] = []

    def _fake_git_bytes(*args: str) -> bytes:
        calls.append(args)
        return b""

    monkeypatch.setattr(quality_gate_runtime, "_git_bytes", _fake_git_bytes)

    quality_gate_runtime._dirty_worktree_sha256()

    assert calls[0] == ("diff", "--binary", "--no-ext-diff", "--no-textconv", "HEAD", "--")


def test_full_quality_gate_records_identity_duration_and_test_summary(monkeypatch, capsys) -> None:
    class _Completed:
        returncode = 0
        stdout = "86 passed in 1.23s\n"
        stderr = ""

    monkeypatch.setattr(
        full_quality_gate,
        "collect_run_identity",
        lambda: {
            "git": {
                "collection_ok": True,
                "commit": "abc",
                "branch": "main",
                "dirty": False,
                "status_sha256": "",
                "worktree_sha256": "",
            },
            "python": _python_identity(),
        },
    )
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_quality_gate.GateCommand("tests", ("python", "-m", "pytest"))],
    )
    monkeypatch.setattr(full_quality_gate, "run_live_command", lambda *args, **kwargs: _Completed())

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is True
    assert payload["identity"]["git"]["commit"] == "abc"
    assert payload["identity_end"]["git"]["commit"] == "abc"
    assert payload["identity_stable"] is True
    assert payload["started_at"]
    assert payload["finished_at"]
    assert payload["duration_sec"] >= 0
    assert payload["steps"][0]["duration_sec"] >= 0
    assert payload["steps"][0]["summary"] == {"pytest": {"passed": 86}}
    assert payload["steps"][-1]["name"] == "worktree_stability"
    assert payload["steps"][-1]["ok"] is True
    console = capsys.readouterr().out
    assert "[required-gate 1/1 tests]" in console
    assert "[OK] 1/1 tests; elapsed=" in console
    assert "[GATE] completed; elapsed=" in console
    assert "[TIME] tests:" in console


def test_full_quality_gate_fails_when_worktree_changes_during_run(monkeypatch) -> None:
    class _Completed:
        returncode = 0
        stdout = "1 passed in 0.01s\n"
        stderr = ""

    identities = iter(
        [
            {
                "git": {
                    "collection_ok": True,
                    "commit": "abc",
                    "branch": "main",
                    "dirty": True,
                    "status_sha256": "status-a",
                    "worktree_sha256": "worktree-a",
                },
                "python": _python_identity(),
            },
            {
                "git": {
                    "collection_ok": True,
                    "commit": "abc",
                    "branch": "main",
                    "dirty": True,
                    "status_sha256": "status-a",
                    "worktree_sha256": "worktree-b",
                },
                "python": _python_identity(),
            },
        ]
    )
    monkeypatch.setattr(full_quality_gate, "collect_run_identity", lambda: next(identities))
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_quality_gate.GateCommand("tests", ("python", "-m", "pytest"))],
    )
    monkeypatch.setattr(full_quality_gate, "run_live_command", lambda *args, **kwargs: _Completed())

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is False
    assert payload["status"] == "failed"
    assert payload["failed_step"] == "worktree_stability"
    assert payload["identity_stable"] is False
    stability = payload["steps"][-1]
    assert stability["name"] == "worktree_stability"
    assert stability["returncode"] == 1
    assert stability["summary"]["start_worktree_sha256"] == "worktree-a"
    assert stability["summary"]["end_worktree_sha256"] == "worktree-b"


def test_full_gate_live_output_is_not_replayed_and_keeps_raw_summary(monkeypatch, capsys):
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [
            full_quality_gate.GateCommand("sample", (sys.executable, "-c", "print('2 passed in 0.01s')"))
        ],
    )
    payload = full_quality_gate.run_full_quality_gate(profile="quick", heartbeat_seconds=0.05)
    assert payload["ok"] is True
    assert payload["steps"][0]["summary"] == {"pytest": {"passed": 2}}
    assert capsys.readouterr().out.splitlines().count("2 passed in 0.01s") == 1


@pytest.mark.parametrize("executable", (r"C:\runtime\pypy3.exe", "/opt/runtime/custom-interpreter"))
def test_portable_command_replaces_current_python_with_nonstandard_basename(executable: str, monkeypatch) -> None:
    monkeypatch.setattr(quality_gate_runtime.sys, "executable", executable)

    command = quality_gate_runtime.portable_command((executable, "-m", "pytest"), python_token=PYTHON_TOKEN)

    assert command == [PYTHON_TOKEN, "-m", "pytest"]


@pytest.mark.parametrize("missing_part", ("collection_ok", "python"))
def test_identity_collection_requires_explicit_git_and_python_success(missing_part: str) -> None:
    identity = {
        "git": {
            "collection_ok": True,
            "commit": "a" * 40,
            "branch": "main",
            "dirty": False,
            "status_sha256": "",
            "worktree_sha256": "",
        },
        "python": _python_identity(),
    }
    if missing_part == "collection_ok":
        identity["git"].pop("collection_ok")
    else:
        identity.pop("python")

    assert quality_gate_runtime.identity_collection_ok(identity) is False


def test_full_quality_gate_reads_coverage_json(tmp_path: Path) -> None:
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps({"totals": {"percent_covered": 80.0}}), encoding="utf-8")
    spec = quality_gate_runtime.GateCommand("full_v1_tests", ("pytest", f"--cov-report=json:{report}"))
    summary, error = full_quality_gate.summarize_gate_step(
        spec, returncode=0, stdout="1373 passed, 4 skipped in 10.0s\nTOTAL 100 1 99%\n", stderr=""
    )

    assert not error
    assert summary == {"pytest": {"passed": 1373, "skipped": 4}, "coverage_percent": 80.0}
    failed, error = full_quality_gate.summarize_gate_step(spec, returncode=1, stdout="1 failed", stderr="")
    assert not error
    assert failed == {"pytest": {"failed": 1}, "coverage_percent": 80.0}
    report.unlink()
    _, error = full_quality_gate.summarize_gate_step(spec, returncode=0, stdout="", stderr="")
    assert "invalid structured coverage evidence" in error


def test_full_quality_gate_reads_grouped_coverage_json(tmp_path: Path) -> None:
    expected = {
        "overall": {
            "file_count": 10,
            "statement": {"covered": 80, "total": 100, "percent": 80.0},
            "branch": {"covered": 35, "total": 50, "percent": 70.0},
            "combined": {"covered": 115, "total": 150, "percent": 76.67},
        },
        "data_cache": {
            "file_count": 2,
            "statement": {"covered": 18, "total": 20, "percent": 90.0},
            "branch": {"covered": 7, "total": 10, "percent": 70.0},
            "combined": {"covered": 25, "total": 30, "percent": 83.33},
        },
    }

    def scope(name: str) -> dict:
        metrics = dict(expected[name])
        return {"file_count": metrics.pop("file_count"), "metrics": metrics}

    report = tmp_path / "grouped-coverage.json"
    report.write_text(
        json.dumps(
            {
                "ok": True,
                "schema_version": 1,
                "overall": scope("overall"),
                "groups": [{"name": "data_cache", **scope("data_cache"), "files": ["data/file.py"]}],
            }
        ),
        encoding="utf-8",
    )
    spec = quality_gate_runtime.GateCommand("grouped_coverage_audit", ("audit", "--json-out", str(report)))
    summary, error = full_quality_gate.summarize_gate_step(spec, returncode=0, stdout="", stderr="")

    assert not error
    assert summary == {"grouped_coverage": expected}


def test_full_quality_gate_summary_extracts_elapsed_and_process_tree_rss() -> None:
    summary = full_quality_gate.summarize_command_output(
        "\n".join(
            [
                "[OK] perf_smoke elapsed=1.419s compare=0.051s rss=90.1MiB source=median_sample",
                "[OK] within tolerance: compare=0.051s baseline=0.054s tol=20.0%",
                "[OK] RSS within tolerance: compare=90.1MiB baseline=90.1MiB tol=5.0%",
            ]
        )
    )

    assert summary == {
        "performance": {
            "elapsed_sec": 1.419,
            "comparison_elapsed_sec": 0.051,
            "peak_rss_mib": 90.1,
            "elapsed_baseline_sec": 0.054,
            "elapsed_tolerance_pct": 20.0,
            "rss_baseline_mib": 90.1,
            "rss_tolerance_pct": 5.0,
        }
    }


def test_full_quality_gate_emits_non_console_characters_safely(capsys) -> None:
    full_quality_gate.write_console("replacement: \ufffd")

    assert "replacement:" in capsys.readouterr().out


def test_full_quality_gate_uses_platform_npm_shim() -> None:
    payload = full_quality_gate.run_full_quality_gate(profile="quick", dry_run=True, include_web_build=True)
    test_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_unit_tests")
    format_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_format")
    python_format_step = next(step for step in payload["steps"] if step["name"] == "active_source_format")
    dependency_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_dependency_audit")
    all_source_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_all_source_coverage")
    web_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_build")
    bundle_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_bundle_audit")
    expected = "npm.cmd" if full_quality_gate.os.name == "nt" else "npm"

    assert format_step["command"] == [expected, "run", "format:check"]
    assert format_step["cwd"] == "web/frontend"
    assert python_format_step["command"][1:5] == ["-m", "ruff", "format", "--check"]
    assert test_step["command"] == [expected, "run", "test:unit"]
    assert test_step["cwd"] == "web/frontend"
    assert all_source_step["command"] == [expected, "run", "test:coverage:all"]
    assert all_source_step["cwd"] == "web/frontend"
    assert web_step["command"] == [expected, "run", "build"]
    assert web_step["cwd"] == "web/frontend"
    names = [step["name"] for step in payload["steps"]]
    assert dependency_step["command"][1:3] == ["tools/audit_frontend_dependencies.py", "--json-out"]
    assert names.index("web_frontend_dependency_audit") < names.index("web_frontend_unit_tests")
    assert names.index("web_frontend_format") < names.index("web_frontend_unit_tests")
    assert names.index("web_frontend_unit_tests") < names.index("web_frontend_all_source_coverage")
    assert names.index("web_frontend_all_source_coverage") < names.index("web_frontend_build")
    assert names.index("web_frontend_build") < names.index("web_frontend_bundle_audit")
    assert bundle_step["command"][-1] == "tools/audit_frontend_bundle.py"


def test_full_quality_gate_reports_missing_executable(monkeypatch) -> None:
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_quality_gate.GateCommand("missing", ("missing-command",))],
    )
    monkeypatch.setattr(
        full_quality_gate,
        "run_live_command",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("missing-command")),
    )

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is False
    assert payload["failed_step"] == "missing"
    assert payload["steps"][0]["returncode"] is None
    assert "FileNotFoundError" in payload["steps"][0]["error"]


def test_full_quality_gate_dry_run_serializes_portable_python_and_temp_paths() -> None:
    payload = full_quality_gate.run_full_quality_gate(profile="ci", dry_run=True)
    python_token = payload["identity"]["python"]["executable"]
    commands = [step["command"] for step in payload["steps"]]

    assert payload["schema_version"] == 2
    assert quality_gate_runtime.python_executable_identity(python_token) == python_token
    assert all(command[0] == python_token for command in commands if command and command[0] != "npm.cmd")
    serialized = json.dumps(payload, ensure_ascii=False)
    assert str(ROOT) not in serialized
    assert sys.executable not in serialized
    assert "gate-tmp://" in serialized


def test_full_ci_runs_static_checks_once_through_required_gate() -> None:
    workflow = (ROOT / ".github" / "workflows" / "full-ci.yml").read_text(encoding="utf-8")

    assert 'python -m pip install --no-build-isolation -e ".[dev]" -c constraints-ci.txt' in workflow
    assert "python -m ruff check" not in workflow
    assert "python -m ruff format --check" not in workflow
    assert "python tools/audit_full_release.py" not in workflow
    assert workflow.count("python tools/full_quality_gate.py") == 1
    commands = full_quality_gate.build_gate_commands(profile="ci", gate_set="required", include_web_build=True)
    for name in ("full_release_audit", "active_source_lint", "active_source_format"):
        matching = [spec for spec in commands if spec.name == name]
        assert len(matching) == 1 and matching[0].required
        if name != "full_release_audit":
            assert "strategy_library" in matching[0].command
    assert "npm ci" in workflow
    assert "--gate-set required" in workflow
    assert "--expected-gate-set required" in workflow
    assert "--include-web-build" in workflow
    assert "--json-out output/tools/full_quality_gate/ci-${{ github.sha }}.json" in workflow
    assert "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02" in workflow
    assert "TUSHARE_TOKEN: ${{ secrets.TUSHARE_TOKEN }}" not in workflow
    assert "engine-v2" not in workflow
    assert "engine-v3" not in workflow
    assert "working-directory: projects/engine_" not in workflow


def test_additional_gates_are_decoupled_from_product_push_and_pr_ci() -> None:
    workflow = (ROOT / ".github" / "workflows" / "additional-quality-gates.yml").read_text(encoding="utf-8")

    assert "schedule:" in workflow
    assert "workflow_dispatch:" in workflow
    assert "push:" not in workflow
    assert "pull_request:" not in workflow
    assert "--gate-set additional" in workflow
    assert "--expected-gate-set additional" in workflow
    assert "--include-web-build" not in workflow


def test_dependabot_covers_all_dependency_surfaces() -> None:
    config = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")

    assert 'directory: "/"' in config
    assert 'directory: "/projects/engine_v2"' not in config
    assert 'directory: "/projects/engine_v3"' not in config
    assert 'package-ecosystem: "npm"' in config
    assert 'directory: "/web/frontend"' in config


def test_frontend_all_source_coverage_gate_is_fail_closed() -> None:
    package = json.loads((ROOT / "web" / "frontend" / "package.json").read_text(encoding="utf-8"))
    config = (ROOT / "web" / "frontend" / "vitest.all.config.ts").read_text(encoding="utf-8")

    assert package["scripts"]["test:coverage:all"] == ("vitest run --config vitest.all.config.ts --coverage")
    assert "include: ['src/**/*.{ts,vue}']" in config
    assert "statements: 70" in config
    assert "branches: 60" in config
    assert "functions: 65" in config
    assert "lines: 70" in config
    for product_root in ("src/api/**", "src/components/**", "src/features/**", "src/utils/**"):
        assert product_root not in config


def test_managed_workspace_workflows_use_ci_constraints() -> None:
    workflow_paths = (
        ROOT / ".github" / "workflows" / "full-ci.yml",
        ROOT / ".github" / "workflows" / "additional-quality-gates.yml",
        ROOT / ".github" / "workflows" / "nightly-long-window.yml",
    )

    for path in workflow_paths:
        workflow = path.read_text(encoding="utf-8")
        install_lines = [
            line.strip() for line in workflow.splitlines() if "pip install" in line and "--upgrade" not in line
        ]
        assert install_lines, path
        assert all("constraints-ci.txt" in line for line in install_lines), (path, install_lines)


def test_workflow_actions_are_immutable_and_token_permissions_are_minimal() -> None:
    workflow_paths = tuple(sorted((ROOT / ".github" / "workflows").glob("*.yml")))

    for path in workflow_paths:
        workflow = path.read_text(encoding="utf-8")
        assert "permissions:\n  contents: read" in workflow, path
        action_lines = [line.strip() for line in workflow.splitlines() if "uses: actions/" in line]
        assert action_lines, path
        for line in action_lines:
            ref = line.split("@", 1)[1].split()[0]
            assert len(ref) == 40 and all(char in "0123456789abcdef" for char in ref), (path, line)
        assert workflow.count("persist-credentials: false") == workflow.count("uses: actions/checkout@"), path


def test_full_public_workflow_validates_the_exported_workspace() -> None:
    workflow = (ROOT / ".github" / "workflows" / "full-public-ci.yml").read_text(encoding="utf-8")

    export_step = workflow.index("python tools/export_full_repo.py --target output/full_public_ci")
    assert export_step < workflow.index("python tools/audit_full_public_surface.py")
    assert export_step < workflow.index("Install Python dependencies")
    assert "python tools/audit_full_public_surface.py" in workflow
    assert "python tools/smoke_full_public_repo.py" in workflow
    for name in ("Audit public surface", "Install Python dependencies", "Run offline and Web smoke"):
        step = workflow.split(f"- name: {name}\n", 1)[1].split("\n      - ", 1)[0]
        assert "working-directory: output/full_public_ci" in step
    assert "TUSHARE_TOKEN: ${{ secrets.TUSHARE_TOKEN }}" not in workflow


def test_nightly_verifies_panel_content_before_long_window() -> None:
    workflow = (ROOT / ".github" / "workflows" / "nightly-long-window.yml").read_text(encoding="utf-8")
    manifest_step = workflow.index("--target panel-manifest")
    long_window_step = workflow.index("python tools/run_long_window_validation.py")

    assert "--input data/panel_cache/stock_daily.parquet" in workflow
    assert "panel_manifest_audit.json" in workflow
    assert manifest_step < long_window_step


@pytest.mark.parametrize(
    "host_line",
    [
        r"D:\checkout\tests\test_example.py:10",
        "/tmp/checkout/test_example.py:10",
        r"\\server\share\test.py",
        "file:///tmp/test.py",
        "AssertionError: /",
    ],
)
def test_failure_tail_keeps_diagnostics_without_host_paths(host_line):
    from tools._support.validation.quality_gate_output import portable_failure_tail

    tail = portable_failure_tail("FAILED tests/test_example.py::test_example\n" + host_line, "assert 503 == 200")
    assert quality_gate_runtime.host_path_locations(tail) == []
    assert "FAILED tests/test_example.py::test_example" in tail
    assert "assert 503 == 200" in tail
    assert "see command log" in tail


def test_failed_command_report_keeps_portable_diagnostics(monkeypatch):
    from types import SimpleNamespace

    spec = full_quality_gate.GateCommand("active_source_lint", (sys.executable, "-m", "ruff", "check", "."))
    monkeypatch.setattr(full_quality_gate, "build_gate_commands", lambda **kwargs: [spec])
    monkeypatch.setattr(
        full_quality_gate,
        "run_live_command",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1, stdout="FAILED tests/test_example.py::test_example\nAssertionError: /", stderr=""
        ),
    )
    payload = full_quality_gate.run_full_quality_gate(profile="ci")
    assert payload["ok"] is False
    assert payload["failed_step"] == "active_source_lint"
    assert payload["steps"][0]["returncode"] == 1
    assert "FAILED tests/test_example.py::test_example" in payload["steps"][0]["output_tail"]
    assert quality_gate_runtime.host_path_locations(payload) == []
