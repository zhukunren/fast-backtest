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
    assert "offline_smoke" in names
    assert "perf_smoke" not in names
