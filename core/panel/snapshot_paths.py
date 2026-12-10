"""Low-level paths for immutable panel snapshots."""

from __future__ import annotations

import json
import re
from pathlib import Path

PANEL_SNAPSHOT_PROTOCOL_VERSION = 1
_DATASET_ID_RE = re.compile(r"[0-9a-f]{64}\Z")
_CURRENT_NAME = "current.json"
_PANEL_NAME = "stock_daily.parquet"


class PanelSnapshotPathError(RuntimeError):
    """Raised when a snapshot pointer cannot resolve to a panel file."""


def _validate_dataset_id(value: object) -> str:
    dataset_id = str(value or "").strip().casefold()
    if not _DATASET_ID_RE.fullmatch(dataset_id):
        raise PanelSnapshotPathError(f"invalid panel dataset_id: {value!r}")
    return dataset_id


def panel_manifest_path(panel_path: Path) -> Path:
    if panel_path.suffix.casefold() == ".parquet":
        return panel_path.with_suffix(".manifest.json")
    return panel_path.with_name(f"{panel_path.name}.manifest.json")


def current_pointer_path(root: str | Path) -> Path:
    return Path(root) / _CURRENT_NAME


def version_path(root: str | Path, dataset_id: str) -> Path:
    return Path(root) / "versions" / _validate_dataset_id(dataset_id)


def resolve_current_panel_path(root: Path) -> Path:
    """Resolve an active snapshot root without importing snapshot validation."""

    pointer_path = current_pointer_path(root)
    if not root.is_dir() or not pointer_path.is_file():
        return root
    try:
        payload = json.loads(pointer_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PanelSnapshotPathError(f"panel snapshot current pointer is invalid: {root}: {exc}") from None
    if not isinstance(payload, dict):
        raise PanelSnapshotPathError("panel current pointer must be an object")
    if payload.get("artifact_type") != "panel_snapshot_current":
        raise PanelSnapshotPathError("panel current pointer has an invalid artifact_type")
    if payload.get("protocol_version") != PANEL_SNAPSHOT_PROTOCOL_VERSION:
        raise PanelSnapshotPathError("panel current pointer protocol version is unsupported")
    dataset_id = _validate_dataset_id(payload.get("dataset_id"))
    panel_path = version_path(root, dataset_id) / _PANEL_NAME
    if not panel_path.is_file():
        raise PanelSnapshotPathError(f"panel snapshot current version is incomplete: {panel_path.parent}")
    return panel_path


__all__ = [
    "PANEL_SNAPSHOT_PROTOCOL_VERSION",
    "PanelSnapshotPathError",
    "current_pointer_path",
    "panel_manifest_path",
    "resolve_current_panel_path",
    "version_path",
]
