from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_tool(name: str):
    path = ROOT / "tools" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


audit_full_release = _load_tool("audit_full_release")
full_quality_gate = _load_tool("full_quality_gate")


def test_full_release_audit_text_detects_private_values() -> None:
    text = "\n".join(
        [
            "db = 'mysql://user:password@example.test/db'",
            "path = 'C:\\Users\\alice\\secret'",
            "api_key = 'abc123abc123abc123'",
        ]
    )

    failures = audit_full_release.check_text(text, "sample.txt")

    assert any("database url with credentials" in failure for failure in failures)
    assert any("windows user path" in failure for failure in failures)
    assert any("generic secret assignment" in failure for failure in failures)


def test_full_release_audit_excludes_runtime_artifacts() -> None:
    assert audit_full_release._is_excluded(Path(".coverage"))
    assert audit_full_release._is_excluded(Path(".coverage.worker-1"))
    assert audit_full_release._is_excluded(Path("output/run.json"))
    assert audit_full_release._is_excluded(Path("docs/archive/old.md"))
    assert audit_full_release._is_excluded(Path("web/strategy_library/demo/run_meta/meta.json"))
    assert not audit_full_release._is_excluded(Path("docs/full/README.md"))


def test_full_release_audit_rejects_tracked_generated_build_artifacts(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    artifact = tmp_path / "dist" / "package.whl"
    artifact.parent.mkdir()
    artifact.write_bytes(b"wheel")

    class _Completed:
        stdout = b"dist/package.whl\0src/jshs/__init__.py\0"

    monkeypatch.setattr(audit_full_release.subprocess, "run", lambda *args, **kwargs: _Completed())

    assert audit_full_release.check_tracked_build_artifacts(tmp_path) == [
        "tracked generated build artifact: dist/package.whl"
    ]


def test_full_release_audit_passes_current_candidate() -> None:
    payload = audit_full_release.audit_full_release(ROOT)

    assert payload["ok"], payload["failures"]
    assert payload["files_checked"] > 0


def test_full_quality_gate_dry_run_contains_expected_steps() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="quick",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
    )
    names = [step["name"] for step in payload["steps"]]

    assert payload["ok"]
    assert "full_release_audit" in names
    assert "ci_constraints_audit" in names
    assert "research_trust_tests" in names
    assert "active_source_lint" in names
    assert "complexity_audit" in names
    assert "strategy_snapshot_publication" in names
    assert "web_backend_regressions" in names
    assert "offline_smoke" in names
    assert "perf_smoke" not in names
    assert "full_v1_tests" not in names


def test_active_source_lint_excludes_web_runtime_data() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert "web/data" in config["tool"]["ruff"]["extend-exclude"]


def test_full_quality_gate_ci_includes_complete_v1_and_type_check() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="ci",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
    )
    names = [step["name"] for step in payload["steps"]]
    full_v1 = next(step for step in payload["steps"] if step["name"] == "full_v1_tests")

    assert "full_v1_tests" in names
    assert "grouped_coverage_audit" in names
    assert "strategy_snapshot_publication" in names
    assert "v1_progressive_type_check" in names
    assert "v1_contract_type_check" in names
    assert "public_type_check" in names
    assert "tests" in full_v1["command"]
    assert "web/tests" in full_v1["command"]
    assert "--cov-config=config/coverage-v1.ini" in full_v1["command"]
    assert "--cov=src/jshs" in full_v1["command"]
    assert "--cov=strategies" in full_v1["command"]
    assert "--cov=strategy_library" in full_v1["command"]
    assert "--cov-fail-under=75" in full_v1["command"]
    assert any(arg.startswith("--cov-report=json:") for arg in full_v1["command"])
    assert "web_backend_regressions" not in names
    publication = next(
        step for step in payload["steps"] if step["name"] == "strategy_snapshot_publication"
    )
    assert publication["command"][-2:] == ["tools/publish_web_strategy_snapshots.py", "--check"]
    assert names.index("full_v1_tests") < names.index("grouped_coverage_audit")
    assert names.index("grouped_coverage_audit") < names.index("v1_progressive_type_check")
    assert names.index("v1_progressive_type_check") < names.index("v1_contract_type_check")
    progressive_type = next(
        step for step in payload["steps"] if step["name"] == "v1_progressive_type_check"
    )
    assert progressive_type["command"][-2:] == ["--config-file", "mypy-v1-progressive.ini"]
    v1_type = next(step for step in payload["steps"] if step["name"] == "v1_contract_type_check")
    assert v1_type["command"][-2:] == ["--config-file", "mypy-v1-contracts.ini"]


def test_full_quality_gate_reuses_full_pytest_coverage_json_for_group_audit() -> None:
    commands = full_quality_gate.build_gate_commands(
        profile="ci",
        skip_perf=True,
        skip_hotpath=True,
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
        skip_perf=True,
        skip_hotpath=True,
    )
    assert "topn_slice" not in {command.name for command in without_topn}

    payload = full_quality_gate.run_full_quality_gate(
        profile="ci",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
        include_topn_slice=True,
        include_web_build=True,
    )
    names = [step["name"] for step in payload["steps"]]
    topn = next(step for step in payload["steps"] if step["name"] == "topn_slice")

    assert topn["command"][1:] == [
        "tools/check_topn_slice.py",
        "--date",
        "2025-05-16",
        "--top",
        "10",
    ]
    assert names.index("public_type_check") < names.index("topn_slice")
    assert names.index("topn_slice") < names.index("web_frontend_unit_tests")


def test_full_quality_gate_runs_microbenchmarks_before_test_suites() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="ci",
        dry_run=True,
    )
    names = [step["name"] for step in payload["steps"]]

    assert names.index("perf_smoke") < names.index("boundary_tests")
    assert names.index("hotpath_smoke") < names.index("boundary_tests")
    assert names.index("perf_smoke") < names.index("full_v1_tests")


def test_full_quality_gate_quick_collects_complete_web_suite() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="quick",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
    )
    web_step = next(step for step in payload["steps"] if step["name"] == "web_backend_regressions")

    assert web_step["command"][-2:] == ["web/tests", "-q"]


def test_full_quality_gate_worktree_hash_disables_git_textconv(monkeypatch) -> None:
    calls: list[tuple[str, ...]] = []

    def _fake_git_bytes(*args: str) -> bytes:
        calls.append(args)
        return b""

    monkeypatch.setattr(full_quality_gate, "_git_bytes", _fake_git_bytes)

    full_quality_gate._dirty_worktree_sha256()

    assert calls[0] == (
        "diff",
        "--binary",
        "--no-ext-diff",
        "--no-textconv",
        "HEAD",
        "--",
    )


def test_full_quality_gate_records_identity_duration_and_test_summary(monkeypatch) -> None:
    class _Completed:
        returncode = 0
        stdout = "86 passed in 1.23s\n"
        stderr = ""

    monkeypatch.setattr(
        full_quality_gate,
        "collect_run_identity",
        lambda: {
            "git": {
                "commit": "abc",
                "branch": "main",
                "dirty": False,
                "worktree_sha256": "",
            }
        },
    )
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_quality_gate.GateCommand("tests", ("python", "-m", "pytest"))],
    )
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())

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


def test_full_quality_gate_fails_when_worktree_changes_during_run(monkeypatch) -> None:
    class _Completed:
        returncode = 0
        stdout = "1 passed in 0.01s\n"
        stderr = ""

    identities = iter(
        [
            {
                "git": {
                    "commit": "abc",
                    "branch": "main",
                    "dirty": True,
                    "status_sha256": "status-a",
                    "worktree_sha256": "worktree-a",
                }
            },
            {
                "git": {
                    "commit": "abc",
                    "branch": "main",
                    "dirty": True,
                    "status_sha256": "status-a",
                    "worktree_sha256": "worktree-b",
                }
            },
        ]
    )
    monkeypatch.setattr(full_quality_gate, "collect_run_identity", lambda: next(identities))
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_quality_gate.GateCommand("tests", ("python", "-m", "pytest"))],
    )
    monkeypatch.setattr(full_quality_gate.subprocess, "run", lambda *args, **kwargs: _Completed())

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


def test_full_quality_gate_summary_extracts_coverage_and_multiple_pytest_states() -> None:
    summary = full_quality_gate.summarize_command_output(
        "2 failed, 1373 passed, 4 skipped in 10.0s\nTOTAL 100 20 80%\n"
    )

    assert summary == {
        "pytest": {"failed": 2, "passed": 1373, "skipped": 4},
        "coverage_percent": 80.0,
    }


def test_full_quality_gate_summary_extracts_grouped_raw_coverage_counts() -> None:
    summary = full_quality_gate.summarize_command_output(
        "\n".join(
            [
                "[OK] grouped coverage: group=overall files=10 statement=80/100 (80.00%) branch=35/50 (70.00%) combined=115/150 (76.67%)",
                "[OK] grouped coverage: group=data_cache files=2 statement=18/20 (90.00%) branch=7/10 (70.00%) combined=25/30 (83.33%)",
            ]
        )
    )

    assert summary["grouped_coverage"] == {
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
    full_quality_gate._emit_process_output("replacement: \ufffd", "")

    assert "replacement:" in capsys.readouterr().out


def test_full_quality_gate_uses_platform_npm_shim() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="quick",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
        include_web_build=True,
    )
    test_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_unit_tests")
    web_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_build")
    bundle_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_bundle_audit")
    expected = "npm.cmd" if full_quality_gate.os.name == "nt" else "npm"

    assert test_step["command"] == [expected, "run", "test:unit"]
    assert test_step["cwd"] == "web/frontend"
    assert web_step["command"] == [expected, "run", "build"]
    assert web_step["cwd"] == "web/frontend"
    names = [step["name"] for step in payload["steps"]]
    assert names.index("web_frontend_unit_tests") < names.index("web_frontend_build")
    assert names.index("web_frontend_build") < names.index("web_frontend_bundle_audit")
    assert bundle_step["command"][-1] == "tools/audit_frontend_bundle.py"


def test_full_quality_gate_reports_missing_executable(monkeypatch) -> None:
    monkeypatch.setattr(
        full_quality_gate,
        "build_gate_commands",
        lambda **kwargs: [full_quality_gate.GateCommand("missing", ("missing-command",))],
    )
    monkeypatch.setattr(
        full_quality_gate.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("missing-command")),
    )

    payload = full_quality_gate.run_full_quality_gate(profile="quick")

    assert payload["ok"] is False
    assert payload["failed_step"] == "missing"
    assert payload["steps"][0]["returncode"] is None
    assert "FileNotFoundError" in payload["steps"][0]["error"]


def test_full_ci_installs_dev_tools_and_runs_scoped_static_checks() -> None:
    workflow = (ROOT / ".github" / "workflows" / "full-ci.yml").read_text(encoding="utf-8")

    assert 'python -m pip install -e ".[dev]" -c constraints-ci.txt' in workflow
    assert "python -m ruff check" in workflow
    assert "strategy_library" in workflow
    assert "python -m mypy src/jshs" in workflow
    assert "npm ci" in workflow
    assert "--include-web-build" in workflow
    assert "--json-out output/tools/full_quality_gate/ci-${{ github.sha }}.json" in workflow
    assert "actions/upload-artifact@v4" in workflow
    assert "engine-v2" in workflow
    assert "engine-v3" in workflow


def test_all_dependency_install_workflows_use_ci_constraints() -> None:
    workflow_paths = (
        ROOT / ".github" / "workflows" / "full-ci.yml",
        ROOT / ".github" / "workflows" / "public-ci.yml",
        ROOT / ".github" / "workflows" / "release-artifacts.yml",
        ROOT / ".github" / "workflows" / "nightly-long-window.yml",
    )

    for path in workflow_paths:
        workflow = path.read_text(encoding="utf-8")
        install_lines = [line.strip() for line in workflow.splitlines() if "pip install" in line and "--upgrade" not in line]
        assert install_lines, path
        assert all("constraints-ci.txt" in line for line in install_lines), (path, install_lines)


def test_nightly_verifies_panel_content_before_long_window() -> None:
    workflow = (ROOT / ".github" / "workflows" / "nightly-long-window.yml").read_text(encoding="utf-8")
    manifest_step = workflow.index("--target panel-manifest")
    long_window_step = workflow.index("python tools/run_long_window_validation.py")

    assert "--input data/panel_cache/stock_daily.parquet" in workflow
    assert "panel_manifest_audit.json" in workflow
    assert manifest_step < long_window_step
