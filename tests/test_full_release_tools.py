from __future__ import annotations

import importlib.util
import sys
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
    assert audit_full_release._is_excluded(Path("output/run.json"))
    assert audit_full_release._is_excluded(Path("docs/archive/old.md"))
    assert audit_full_release._is_excluded(Path("web/strategy_library/demo/run_meta/meta.json"))
    assert not audit_full_release._is_excluded(Path("docs/full/README.md"))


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
    assert "research_trust_tests" in names
    assert "active_source_lint" in names
    assert "complexity_audit" in names
    assert "web_backend_regressions" in names
    assert "offline_smoke" in names
    assert "perf_smoke" not in names
    assert "full_v1_tests" not in names


def test_full_quality_gate_ci_includes_complete_v1_and_type_check() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="ci",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
    )
    names = [step["name"] for step in payload["steps"]]

    assert "full_v1_tests" in names
    assert "public_type_check" in names


def test_full_quality_gate_uses_platform_npm_shim() -> None:
    payload = full_quality_gate.run_full_quality_gate(
        profile="quick",
        dry_run=True,
        skip_perf=True,
        skip_hotpath=True,
        include_web_build=True,
    )
    web_step = next(step for step in payload["steps"] if step["name"] == "web_frontend_build")
    expected = "npm.cmd" if full_quality_gate.os.name == "nt" else "npm"

    assert web_step["command"] == [expected, "run", "build"]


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
