from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.audit_module_inventory import (
    DEFAULT_INVENTORY,
    _validate_experimental_import_boundaries,
    audit_inventory,
)


ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.unit


def test_module_inventory_matches_current_workspace() -> None:
    payload = audit_inventory(DEFAULT_INVENTORY, root=ROOT)

    assert payload["ok"], payload["failures"]
    assert payload["counts"]["tools"]["python_files"] == 123
    assert payload["counts"]["tools"]["direct_entrypoints"] == 67
    assert payload["counts"]["tools"]["internal_modules"] == 56
    assert payload["counts"]["strategies"]["loaded_owners"] == 75
    assert payload["counts"]["tests"]["python_files"] == 340


def test_module_inventory_rejects_missing_owner(tmp_path: Path) -> None:
    payload = json.loads(DEFAULT_INVENTORY.read_text(encoding="utf-8"))
    payload["module_families"][0]["owner"] = ""
    candidate = tmp_path / "module_inventory.json"
    candidate.write_text(json.dumps(payload), encoding="utf-8")

    result = audit_inventory(candidate, root=ROOT)

    assert result["ok"] is False
    assert any("owner" in failure for failure in result["failures"])


def test_module_inventory_rejects_v1_import_of_experimental_surface(tmp_path: Path) -> None:
    source = tmp_path / "app" / "bad.py"
    source.parent.mkdir()
    source.write_text("from factor_runtime import FactorRuntime\n", encoding="utf-8")

    failures = _validate_experimental_import_boundaries(("app/bad.py",), tmp_path)

    assert failures == ["app/bad.py: V1 core imports experimental surface ['factor_runtime']"]


def test_module_inventory_rejects_unclassified_tool_entrypoint(tmp_path: Path) -> None:
    payload = json.loads(DEFAULT_INVENTORY.read_text(encoding="utf-8"))
    payload["tool_entrypoint_policy"]["categories"]["worker"] = []
    candidate = tmp_path / "module_inventory.json"
    candidate.write_text(json.dumps(payload), encoding="utf-8")

    result = audit_inventory(candidate, root=ROOT)

    assert result["ok"] is False
    assert any("missing category" in failure for failure in result["failures"])


def test_module_inventory_rejects_public_surface_drift(tmp_path: Path) -> None:
    payload = json.loads(DEFAULT_INVENTORY.read_text(encoding="utf-8"))
    payload["public_surface_metrics"]["route_declaration_count"] += 1
    candidate = tmp_path / "module_inventory.json"
    candidate.write_text(json.dumps(payload), encoding="utf-8")

    result = audit_inventory(candidate, root=ROOT)

    assert result["ok"] is False
    assert any("public_surface_metrics.route_declaration_count" in failure for failure in result["failures"])


def test_module_inventory_ignores_deleted_cached_python_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kept = tmp_path / "core" / "kept.py"
    kept.parent.mkdir()
    kept.write_text("value = 1\n", encoding="utf-8")

    from tools import audit_module_inventory as inventory_module

    monkeypatch.setattr(
        inventory_module.subprocess,
        "run",
        lambda *args, **kwargs: type(
            "Completed",
            (),
            {"stdout": b"core/deleted.py\0core/kept.py\0", "returncode": 0},
        )(),
    )

    assert inventory_module._git_python_paths(tmp_path) == ["core/kept.py"]
