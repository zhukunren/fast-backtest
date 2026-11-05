from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import audit_module_inventory as inventory_module
from tools.audit_module_inventory import DEFAULT_INVENTORY, _validate_experimental_import_boundaries, audit_inventory

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.unit


@pytest.fixture
def inventory_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sources = {
        "core/runtime.py": "value = 1\n",
        "tests/test_runtime.py": "def test_runtime():\n    assert True\n",
        "tools/check.py": 'if __name__ == "__main__":\n    pass\n',
        "web/routes.py": '@app.get("/health")\ndef health():\n    return {}\n',
    }
    for relative, source in sorted(sources.items(), key=lambda item: item[0].casefold()):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    floors = {"statement": 75, "branch": 75, "combined": 75}
    (tmp_path / "coverage.json").write_text(json.dumps({"overall": {"floors": floors}}), encoding="utf-8")
    payload = {
        "schema_version": 1,
        "module_families": [
            {
                "id": "workspace",
                "paths": ["**"],
                "status": "core",
                "owner": "runtime",
                "consumers": ["operator"],
                "tests": ["tests/test_runtime.py"],
            }
        ],
        "tool_entrypoint_policy": {"entries": {"tools/check.py": {"category": "public"}}},
        "public_surface_metrics": {"facade_modules": ["core/runtime.py"], "compatibility_entries": []},
        "quality_sources": {"coverage_manifest": "coverage.json", "coverage_floors": floors},
    }
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(
        inventory_module,
        "_git_python_paths",
        lambda root: sorted((p.relative_to(root).as_posix() for p in root.rglob("*.py")), key=str.casefold),
    )
    return tmp_path, path


def test_module_inventory_matches_current_workspace() -> None:
    payload = audit_inventory(DEFAULT_INVENTORY, root=ROOT)

    assert payload["ok"], payload["failures"]


def test_module_inventory_counts_capabilities_from_each_loaded_owner(inventory_workspace, monkeypatch):
    root, candidate = inventory_workspace
    monkeypatch.syspath_prepend(str(root))
    folder = root / "strategy_library"
    folder.mkdir()
    for name in ("one", "two"):
        (folder / f"{name}.py").write_text("class Strategy: pass\n", encoding="utf-8")
    calls = []

    def load(module, *, reload_module):
        assert reload_module is True
        calls.append(module)
        capabilities = ("time_series_rules", "panel_features") if module.endswith("one") else ("time_series_rules",)
        return SimpleNamespace(
            strategy=SimpleNamespace(STRATEGY_META={"execution_mode": "panel"}),
            requirements=SimpleNamespace(capabilities=capabilities),
        )

    monkeypatch.setattr("strategies.api.load_strategy_descriptor", load)
    counts = audit_inventory(candidate, root=root)["counts"]["strategies"]
    assert calls == ["strategy_library.one", "strategy_library.two"]
    assert counts["loaded_owners"] == counts["panel"] == 2
    assert counts["capabilities"] == {"panel_features": 1, "time_series_rules": 2}


def test_module_inventory_rejects_missing_owner(inventory_workspace) -> None:
    root, candidate = inventory_workspace
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["module_families"][0]["owner"] = ""
    candidate.write_text(json.dumps(payload), encoding="utf-8")

    result = audit_inventory(candidate, root=root)

    assert result["ok"] is False
    assert any("owner" in failure for failure in result["failures"])


@pytest.mark.parametrize("module", ["factor_runtime", "tools.paper_q2_study.analyze_formal"])
def test_module_inventory_rejects_v1_import_of_experimental_surface(tmp_path: Path, module: str) -> None:
    source = tmp_path / "app" / "bad.py"
    source.parent.mkdir()
    source.write_text(f"import {module}\n", encoding="utf-8")

    failures = _validate_experimental_import_boundaries(("app/bad.py",), tmp_path)

    assert failures == [f"app/bad.py: V1 core imports experimental surface ['{module}']"]


def test_module_inventory_rejects_unclassified_tool_entrypoint(inventory_workspace) -> None:
    root, candidate = inventory_workspace
    (root / "tools" / "new.py").write_text('if __name__ == "__main__":\n    pass\n', encoding="utf-8")

    result = audit_inventory(candidate, root=root)

    assert result["ok"] is False
    assert any("missing category" in failure for failure in result["failures"])


@pytest.mark.parametrize(
    "entry,message",
    [
        ({}, "invalid tool category"),
        ({"category": "typo"}, "invalid tool category"),
        ({"category": None}, "invalid tool category"),
        ({"category": ["public"]}, "invalid tool category"),
        ({"category": {"name": "public"}}, "invalid tool category"),
        ([], "invalid tool category"),
        ({"category": "public", "maintainability_exempt": "true"}, "must be a boolean"),
        ({"category": "public", "maintainability_exempt": 1}, "must be a boolean"),
        ({"category": "public", "maintainability_exempt": None}, "must be a boolean"),
        ({"category": "public", "change_rule": " "}, "must be a non-empty string"),
        ({"category": "public", "change_rule": ["authoring_surface"]}, "must be a non-empty string"),
        ({"category": "public", "change_rule": True}, "must be a non-empty string"),
        ({"category": "public", "maintainability_excempt": True}, "unknown tool registry fields"),
    ],
)
def test_invalid_tool_record_produces_a_failed_audit_report(inventory_workspace, monkeypatch, entry, message):
    root, candidate = inventory_workspace
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["tool_entrypoint_policy"]["entries"]["tools/check.py"] = entry
    candidate.write_text(json.dumps(payload), encoding="utf-8")
    report = root / "audit.json"
    monkeypatch.setattr(inventory_module, "ROOT", root)

    assert inventory_module.main(["--inventory", str(candidate), "--json-out", str(report), "--quiet"]) == 1
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["ok"] is False
    assert any(message in failure for failure in result["failures"])


@pytest.mark.parametrize(
    "path", ["core/runtime.py", "tools/../core/runtime.py", "tools\\check.py", "/tools/check.py", "tools/check.md"]
)
def test_invalid_tool_path_cannot_create_a_registry_entry(inventory_workspace, path):
    root, candidate = inventory_workspace
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["tool_entrypoint_policy"]["entries"] = {path: {"category": "public", "maintainability_exempt": True}}
    candidate.write_text(json.dumps(payload), encoding="utf-8")
    result = audit_inventory(candidate, root=root)
    assert result["ok"] is False
    assert any("invalid tool path" in failure for failure in result["failures"])


def test_tool_registry_drives_authoring_routes_and_exemptions() -> None:
    from tools.maintainability_scope import is_codex_strategy_production_path
    from tools.module_inventory import load_tool_entries
    from tools.verify_changed import build_plan

    for path, entry in load_tool_entries().items():
        if entry.get("change_rule") == "authoring_surface":
            assert "authoring" in build_plan([path]).local_gates
        if entry.get("maintainability_exempt"):
            assert is_codex_strategy_production_path(path)


def test_tool_registry_rejects_stale_internal_modules(inventory_workspace) -> None:
    root, candidate = inventory_workspace
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["tool_entrypoint_policy"]["entries"]["tools/gone.py"] = {"category": "internal"}
    candidate.write_text(json.dumps(payload), encoding="utf-8")
    result = audit_inventory(candidate, root=root)
    assert not result["ok"]
    assert any("missing modules" in failure for failure in result["failures"])


def test_module_inventory_reports_added_tests_and_routes_without_manual_counts(inventory_workspace) -> None:
    root, candidate = inventory_workspace
    before = audit_inventory(candidate, root=root)
    (root / "tests" / "test_added.py").write_text("def test_added():\n    assert True\n", encoding="utf-8")
    (root / "web" / "more_routes.py").write_text('@app.post("/run")\ndef run():\n    return {}\n', encoding="utf-8")
    after = audit_inventory(candidate, root=root)

    assert before["ok"] and after["ok"], (before["failures"], after["failures"])
    assert before["counts"]["tests"]["python_files"] == 1
    assert after["counts"]["tests"]["python_files"] == 2
    assert before["public_surface_metrics"]["route_declaration_count"] == 1
    assert after["public_surface_metrics"]["route_declaration_count"] == 2


def test_module_inventory_rejects_missing_declared_surface(inventory_workspace) -> None:
    root, candidate = inventory_workspace
    (root / "core" / "runtime.py").unlink()
    result = audit_inventory(candidate, root=root)

    assert result["ok"] is False
    assert any("facade modules references missing file" in failure for failure in result["failures"])


@pytest.mark.parametrize("field", ["facade_modules", "compatibility_entries"])
def test_module_inventory_rejects_malformed_surface_lists(inventory_workspace, field: str) -> None:
    root, candidate = inventory_workspace
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    payload["public_surface_metrics"][field] = "core/runtime.py"
    candidate.write_text(json.dumps(payload), encoding="utf-8")

    result = audit_inventory(candidate, root=root)

    assert result["ok"] is False
    assert f"public_surface_metrics.{field} must be a list" in result["failures"]


def test_module_inventory_command_writes_generated_statistics(inventory_workspace, monkeypatch) -> None:
    root, candidate = inventory_workspace
    output = root / "report.json"
    monkeypatch.setattr(inventory_module, "ROOT", root)

    assert inventory_module.main(["--inventory", str(candidate), "--json-out", str(output)]) == 0
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["counts"]["tools"] == {"python_files": 1, "direct_entrypoints": 1, "internal_modules": 0}
    assert result["counts"]["tests"] == {"python_files": 1, "root_tests": 1, "web_tests": 0}
    assert result["public_surface_metrics"]["route_declaration_count"] == 1


def test_module_inventory_ignores_deleted_cached_python_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kept = tmp_path / "core" / "kept.py"
    kept.parent.mkdir()
    kept.write_text("value = 1\n", encoding="utf-8")

    monkeypatch.setattr(
        inventory_module.subprocess,
        "run",
        lambda *args, **kwargs: type(
            "Completed", (), {"stdout": b"core/deleted.py\0core/kept.py\0", "returncode": 0}
        )(),
    )

    assert inventory_module._git_python_paths(tmp_path) == ["core/kept.py"]
