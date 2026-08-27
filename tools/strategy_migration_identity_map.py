"""Scaffold explicit per-owner S8 run identity maps."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
IDENTITY_FIELDS = (
    "data_identity",
    "window",
    "calendar_identity",
    "universe_identity",
    "sort_spec",
    "thresholds",
    "signal_timing",
    "engine",
)


def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("inventory must be a JSON object")
    if value.get("schema_version") != SCHEMA_VERSION or value.get("kind") != "strategy_migration_matrix":
        raise ValueError("unsupported migration inventory")
    if not isinstance(value.get("owners"), list) or not value["owners"]:
        raise ValueError("inventory owners must be a non-empty list")
    return value


def build_template(inventory_path: Path) -> dict[str, Any]:
    inventory = _read(inventory_path)
    owners: dict[str, dict[str, None]] = {}
    for item in inventory["owners"]:
        if not isinstance(item, dict) or not str(item.get("owner") or "").strip():
            raise ValueError("inventory owner must contain a non-empty owner")
        owner = str(item["owner"]).replace("\\", "/")
        if owner in owners:
            raise ValueError(f"duplicate inventory owner: {owner}")
        owners[owner] = {field: None for field in IDENTITY_FIELDS}
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "strategy_run_identity_map",
        "owner_count": len(owners),
        "owner_set_sha256": inventory.get("owner_set_sha256"),
        "owners": dict(sorted(owners.items(), key=lambda item: item[0].casefold())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create an explicit per-owner S8 identity-map template.")
    parser.add_argument("--inventory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        payload = build_template(args.inventory)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({"owner_count": payload["owner_count"], "complete": False}, sort_keys=True))
        return 0
    except (OSError, TypeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_template", "main"]
