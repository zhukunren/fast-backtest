"""Immutable, memory-mappable stock-major panel snapshots.

Parquet remains the authoritative input format.  This module owns the
derived runtime representation used after the first cold load: one request
view is sealed as contiguous ``.npy`` arrays, its positional indexes are
stored alongside the data, and later requests map those arrays without
decoding or sorting the Parquet input again.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

import numpy as np
import pandas as pd

from core.exceptions import DataValidationError
from core.invariants import PANEL_SORTED_ATTR
from core.panel_identity import DataIdentityError, canonical_manifest_hash, validate_manifest_identity_contract
from core.panel_native import PricePanel
from core.panel_snapshot import PanelSnapshotError, resolve_panel_snapshot
from core.research_identity import stable_hash

HOT_PANEL_PROTOCOL_VERSION = 1
HOT_PANEL_ARTIFACT_TYPE = "panel_hot_snapshot"
HOT_PANEL_READY_TYPE = "panel_hot_snapshot_ready"
HOT_PANEL_CURRENT_TYPE = "panel_hot_snapshot_current"
HOT_MANIFEST_NAME = "manifest.json"
HOT_READY_NAME = "READY.json"
HOT_CURRENT_NAME = "current.json"
HOT_ARRAY_DIR = "arrays"
HOT_VIEWS_DIR = "views"
HOT_VERSIONS_DIR = "versions"

_DATASET_ID_RE = re.compile(r"[0-9a-f]{64}\Z")
_REQUIRED_COLUMNS = ("trade_date", "stock_code", "open", "high", "low", "close", "volume")
_INDEX_ARRAY_NAMES = (
    "stock_id_by_row",
    "stock_offsets",
    "trade_dates",
    "date_id_by_row",
    "rows_by_date",
    "date_offsets",
    "next_row_by_row",
)
_INDEX_DTYPES = {
    "stock_id_by_row": np.dtype(np.int32),
    "stock_offsets": np.dtype(np.int64),
    "trade_dates": np.dtype("datetime64[ns]"),
    "date_id_by_row": np.dtype(np.int32),
    "rows_by_date": np.dtype(np.int64),
    "date_offsets": np.dtype(np.int64),
    "next_row_by_row": np.dtype(np.int64),
}


class PanelHotStoreError(RuntimeError):
    """Raised when a hot panel version cannot be built, mapped, or reclaimed."""


class PanelHotViewLimit(PanelHotStoreError):
    """A new hot-view request would exceed the number of retained shapes."""


@dataclass(frozen=True, slots=True)
class PanelHotSnapshot:
    root: Path
    view_id: str
    version_id: str
    view_dir: Path
    version_dir: Path
    manifest_path: Path
    ready_path: Path
    manifest: dict[str, Any]
    ready: dict[str, Any]
    content_verified: bool

    @property
    def dataset_id(self) -> str:
        """Stable source dataset identity retained for cache diagnostics."""

        return str(self.manifest["source"]["dataset_id"])


@dataclass
class _MappedView:
    snapshot: PanelHotSnapshot
    arrays: dict[str, np.ndarray]
    panel: PricePanel
    leases: int = 0


@dataclass
class PanelHotLease:
    """A lease over one mapped panel view.

    The lease is intentionally explicit.  A mapped array is not eligible for
    Windows reclamation until ``close`` (or the context manager) releases the
    lease and its memory map.
    """

    _store: Any
    _mapped: _MappedView
    _lease_path: Path
    _closed: bool = False
    built_view: bool = False

    @property
    def panel(self) -> PricePanel:
        if self._closed:
            raise PanelHotStoreError("panel hot lease is closed")
        return self._mapped.panel

    @property
    def snapshot(self) -> PanelHotSnapshot:
        return self._mapped.snapshot

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._store._release(self)

    def __enter__(self) -> "PanelHotLease":
        if self._closed:
            raise PanelHotStoreError("panel hot lease is closed")
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def __getattr__(self, name: str) -> Any:
        # Keep the common ``with store.open(...) as panel: panel.row_count``
        # spelling useful without returning a bare object that can outlive its
        # lease accidentally.
        return getattr(self.panel, name)


def _json_bytes(payload: Mapping[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(_json_bytes(payload))
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _load_json(path: Path, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PanelHotStoreError(f"cannot read {label}: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PanelHotStoreError(f"{label} must be a JSON object: {path}")
    return payload


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_hex_id(value: object, *, label: str) -> str:
    normalized = str(value or "").strip().casefold()
    if not _DATASET_ID_RE.fullmatch(normalized):
        raise PanelHotStoreError(f"invalid {label}: {value!r}")
    return normalized


def _safe_child(root: Path, child: Path, *, label: str) -> Path:
    resolved_root = root.resolve()
    resolved_child = child.resolve()
    try:
        resolved_child.relative_to(resolved_root)
    except ValueError:
        raise PanelHotStoreError(f"{label} escapes managed root: {resolved_child}") from None
    return resolved_child


def _canonical_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _canonical_value(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return [_canonical_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_canonical_value(item) for item in value), key=lambda item: repr(item).casefold())
    if isinstance(value, (pd.Timestamp, datetime, date, np.datetime64)):
        return str(pd.Timestamp(value).isoformat())
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.generic):
        return _canonical_value(value.item())
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _canonical_json(value: Any) -> str:
    return json.dumps(_canonical_value(value), ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _normalise_stock_codes(stock_codes: Any) -> list[str]:
    if stock_codes is None:
        return []
    result = {str(code or "").strip().upper() for code in stock_codes}
    result.discard("")
    return sorted(result, key=str.casefold)


def _normalise_pit_identity(value: Any, cfg: Any) -> dict[str, Any]:
    if value is not None:
        normalized = _canonical_value(value)
        return normalized if isinstance(normalized, dict) else {"value": normalized}
    panel_cfg = getattr(cfg, "panel", None) if cfg is not None else None
    fields = {
        "snapshot_root": str(getattr(panel_cfg, "pit_snapshot_root", "") or "").strip(),
        "snapshot_id": str(getattr(panel_cfg, "pit_snapshot_id", "") or "").strip(),
        "snapshot_version": str(getattr(panel_cfg, "pit_snapshot_version", "") or "").strip(),
    }
    return {key: value for key, value in fields.items() if value}


def _normalise_sidecar_identity(value: Any, manifest: Mapping[str, Any]) -> Any:
    if value is not None:
        return _canonical_value(value)
    return _canonical_value(manifest.get("sidecars", {}))


def _manifest_path_for_panel(panel_path: Path) -> Path:
    if panel_path.suffix.casefold() == ".parquet":
        return panel_path.with_suffix(".manifest.json")
    return panel_path.with_name(f"{panel_path.name}.manifest.json")


def _source_content_hash(path: Path) -> str:
    """Hash a file or a partitioned Parquet directory deterministically."""

    if path.is_file():
        return _sha256_file(path)
    if not path.is_dir():
        raise PanelHotStoreError(f"source panel does not exist: {path}")
    digest = hashlib.sha256()
    files = sorted(
        (candidate for candidate in path.rglob("*") if candidate.is_file()),
        key=lambda candidate: str(candidate.relative_to(path)).casefold(),
    )
    for candidate in files:
        relative = str(candidate.relative_to(path)).replace("\\", "/")
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        with candidate.open("rb") as handle:
            for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def _source_stat_signature(path: Path) -> dict[str, Any]:
    """Return a cheap mutation marker without hashing or sorting the source."""

    try:
        stat = path.stat()
    except OSError as exc:
        raise PanelHotStoreError(f"cannot stat source panel: {path}: {exc}") from exc
    return {
        "path_kind": "directory" if path.is_dir() else "file",
        "size_bytes": int(stat.st_size),
        "mtime_ns": int(stat.st_mtime_ns),
    }


def _source_identity(panel_path: str | Path) -> tuple[Path, Path, dict[str, Any], dict[str, Any]]:
    configured = Path(panel_path).resolve()
    if configured.is_dir() and (configured / "current.json").is_file():
        try:
            snapshot = resolve_panel_snapshot(configured, verify_content=False)
        except PanelSnapshotError as exc:
            raise PanelHotStoreError(str(exc)) from exc
        return (
            snapshot.panel_path,
            snapshot.manifest_path,
            snapshot.manifest,
            {
                "dataset_id": snapshot.dataset_id,
                "manifest_sha256": str(snapshot.ready["canonical_manifest_sha256"]),
                "content_sha256": str(snapshot.ready["content_sha256"]),
                "verified": True,
                "snapshot_root": str(configured),
                "stat_signature": _source_stat_signature(snapshot.panel_path),
            },
        )

    manifest_path = _manifest_path_for_panel(configured)
    if not manifest_path.is_file():
        raise PanelHotStoreError(f"source panel manifest does not exist: {manifest_path}")
    manifest = _load_json(manifest_path, label="source panel manifest")
    try:
        validate_manifest_identity_contract(manifest)
    except DataIdentityError:
        # Small/offline fixtures from the legacy reader do not all carry the
        # strict schema-v3 identity.  They remain usable as a cold source, but
        # their hot identity is conservative and includes a one-time content
        # hash instead of pretending that the old manifest was immutable.
        content_sha256 = _source_content_hash(configured)
        manifest_sha256 = _sha256_file(manifest_path)
        dataset_id = stable_hash(
            {
                "content_sha256": content_sha256,
                "manifest_sha256": manifest_sha256,
                "path_kind": "file" if configured.is_file() else "directory",
            }
        )
        return (
            configured,
            manifest_path,
            manifest,
            {
                "dataset_id": dataset_id,
                "manifest_sha256": manifest_sha256,
                "content_sha256": content_sha256,
                "verified": False,
                "snapshot_root": "",
                "stat_signature": _source_stat_signature(configured),
            },
        )
    return (
        configured,
        manifest_path,
        manifest,
        {
            "dataset_id": _validate_hex_id(manifest["dataset_id"], label="source dataset_id"),
            "manifest_sha256": canonical_manifest_hash(manifest),
            "content_sha256": str(manifest["file_sha256"]).strip().casefold(),
            "verified": True,
            "snapshot_root": "",
            "stat_signature": _source_stat_signature(configured),
        },
    )


def _verify_source_content(panel_path: Path, source: Mapping[str, Any]) -> None:
    declared = str(source.get("content_sha256") or "").strip().casefold()
    if not declared:
        raise PanelHotStoreError("source panel has no content identity")
    actual = _source_content_hash(panel_path)
    if actual != declared:
        raise PanelHotStoreError(f"source panel content hash mismatch: expected={declared} actual={actual}")


def _requested_columns(columns: Any) -> list[str]:
    from data.panel_contract import PANEL_CONTRACT

    return PANEL_CONTRACT.normalize_requested_columns(columns)


def _view_identity(
    *,
    source: Mapping[str, Any],
    columns: list[str],
    stock_codes: list[str],
    start_date: str | None,
    end_date: str | None,
    window_key: Any,
    universe_key: Any,
    pit_identity: Any,
    sidecar_identity: Any,
) -> tuple[str, dict[str, Any]]:
    view = {
        "window_key": _canonical_value(window_key),
        "universe_key": _canonical_value(universe_key),
        "start_date": str(start_date or "").strip(),
        "end_date": str(end_date or "").strip(),
        "stock_codes": stock_codes,
        "columns": list(columns),
    }
    identity = {
        "protocol_version": HOT_PANEL_PROTOCOL_VERSION,
        "source_dataset_id": str(source["dataset_id"]),
        "source_manifest_sha256": str(source["manifest_sha256"]),
        "source_content_sha256": str(source["content_sha256"]),
        "source_stat_signature": _canonical_value(source.get("stat_signature", {})),
        "view": view,
        "pit_identity": _canonical_value(pit_identity),
        "sidecar_identity": _canonical_value(sidecar_identity),
    }
    # A view is the reusable request shape.  Source identity belongs to the
    # sealed version below it so that a new Parquet/PIT version can replace
    # ``current`` while an older mapped version remains lease-protected.
    view_id = stable_hash(
        {
            "protocol_version": HOT_PANEL_PROTOCOL_VERSION,
            "view": view,
            "pit_identity": identity["pit_identity"],
            "sidecar_identity": identity["sidecar_identity"],
        }
    )
    return view_id, identity


def _safe_array_name(name: str) -> str:
    return hashlib.sha256(name.encode("utf-8")).hexdigest()[:24] + ".npy"


def _as_storage_array(name: str, values: Any) -> np.ndarray:
    array = np.asarray(values)
    if array.ndim != 1:
        raise PanelHotStoreError(f"panel column {name!r} must be one-dimensional")
    if array.dtype.kind == "O":
        values_list = array.tolist()
        if all(value is None or isinstance(value, str) for value in values_list):
            text = np.asarray(["" if value is None else str(value) for value in values_list])
            width = max((len(value) for value in text.tolist()), default=1)
            array = np.asarray(text, dtype=f"<U{max(width, 1)}")
        else:
            raise PanelHotStoreError(f"panel column {name!r} has object dtype and cannot be memory mapped")
    if array.dtype.kind not in {"b", "i", "u", "f", "c", "m", "M", "S", "U"}:
        raise PanelHotStoreError(f"panel column {name!r} has unsupported dtype {array.dtype}")
    return np.ascontiguousarray(array)


def _array_manifest_entry(name: str, array: np.ndarray, path: Path, relative: str) -> dict[str, Any]:
    return {
        "name": name,
        "file": relative,
        "dtype": str(array.dtype),
        "shape": list(array.shape),
        "size_bytes": int(array.nbytes),
        "file_size_bytes": int(path.stat().st_size),
        "sha256": _sha256_file(path),
    }


def _panel_to_frame(panel: PricePanel, columns: list[str]) -> pd.DataFrame:
    data: dict[str, Any] = {}
    for name in columns:
        values = panel.columns.get(name)
        if values is None:
            raise DataValidationError(f"mapped panel is missing requested column: {name}")
        if values.dtype.kind == "S":
            data[name] = np.char.decode(values, "utf-8")
        else:
            data[name] = values
    frame = pd.DataFrame(data)
    frame.attrs[PANEL_SORTED_ATTR] = True
    return frame
