from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.strategy_migration_identity_map import IDENTITY_FIELDS, build_template


def _inventory(*owners: str) -> dict:
    return {
        "schema_version": 1,
        "kind": "strategy_migration_matrix",
        "owner_set_sha256": "a" * 64,
        "owners": [{"owner": owner} for owner in owners],
    }


def test_template_is_sorted_explicit_and_incomplete(tmp_path: Path) -> None:
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps(_inventory("z.py", "a.py")), encoding="utf-8")

    template = build_template(inventory)

    assert template["kind"] == "strategy_run_identity_map"
    assert template["owner_count"] == 2
    assert list(template["owners"]) == ["a.py", "z.py"]
    assert template["owners"]["a.py"] == {field: None for field in IDENTITY_FIELDS}


def test_template_rejects_duplicate_owner(tmp_path: Path) -> None:
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps(_inventory("a.py", "a.py")), encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate"):
        build_template(inventory)
