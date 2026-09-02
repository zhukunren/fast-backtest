from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.audit_module_inventory import DEFAULT_INVENTORY, audit_inventory


ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.unit


def test_module_inventory_matches_current_workspace() -> None:
    payload = audit_inventory(DEFAULT_INVENTORY, root=ROOT)

    assert payload["ok"], payload["failures"]
    assert payload["counts"]["tools"]["python_files"] == 101
    assert payload["counts"]["strategies"]["loaded_owners"] == 75
    assert payload["counts"]["tests"]["python_files"] == 305


def test_module_inventory_rejects_missing_owner(tmp_path: Path) -> None:
    payload = json.loads(DEFAULT_INVENTORY.read_text(encoding="utf-8"))
    payload["module_families"][0]["owner"] = ""
    candidate = tmp_path / "module_inventory.json"
    candidate.write_text(json.dumps(payload), encoding="utf-8")

    result = audit_inventory(candidate, root=ROOT)

    assert result["ok"] is False
    assert any("owner" in failure for failure in result["failures"])
