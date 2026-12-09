"""Mapping, validation, and lease operations for hot panel views."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from dataclasses import replace
from types import MappingProxyType
from typing import Any
from uuid import uuid4

import numpy as np

from core.exceptions import DataValidationError
from core.panel_native import PricePanel
from core.panel_snapshot import snapshot_file_sha256

from .panel_hot_file_identity import file_revision
from .panel_hot_store_support import (
    _INDEX_ARRAY_NAMES,
    _INDEX_DTYPES,
    _REQUIRED_COLUMNS,
    HOT_CURRENT_NAME,
    HOT_MANIFEST_NAME,
    HOT_PANEL_ARTIFACT_TYPE,
    HOT_PANEL_CURRENT_TYPE,
    HOT_PANEL_PROTOCOL_VERSION,
    HOT_PANEL_READY_TYPE,
    HOT_READY_NAME,
    HOT_VERSIONS_DIR,
    PanelHotLease,
    PanelHotSnapshot,
    PanelHotStoreError,
    _load_json,
    _MappedView,
    _safe_child,
    _validate_hex_id,
)


class PanelHotStoreMappingMixin:
    def _resolve_current(self, view_id: str, identity: Mapping[str, Any]) -> PanelHotSnapshot:
        pointer = _load_json(self.views_root / view_id / HOT_CURRENT_NAME, label="hot current pointer")
        if pointer.get("artifact_type") != HOT_PANEL_CURRENT_TYPE:
            raise PanelHotStoreError("hot current pointer has an invalid artifact_type")
        if int(pointer.get("protocol_version", -1)) != HOT_PANEL_PROTOCOL_VERSION:
            raise PanelHotStoreError("hot current pointer protocol version is unsupported")
        if str(pointer.get("view_id")) != view_id:
            raise PanelHotStoreError("hot current pointer view identity mismatch")
        snapshot = self._resolve_version(view_id, str(pointer.get("version_id")), verify_content=False)
        if str(pointer.get("manifest_sha256")) != snapshot.ready.get("manifest_sha256"):
            raise PanelHotStoreError("hot current pointer manifest hash mismatch")
        if snapshot.manifest.get("source", {}).get("dataset_id") != identity["source_dataset_id"]:
            raise PanelHotStoreError("hot current source dataset identity mismatch")
        if snapshot.manifest.get("source", {}).get("stat_signature") != identity.get("source_stat_signature", {}):
            raise PanelHotStoreError("hot current source mutation marker mismatch")
        if snapshot.manifest.get("view") != identity["view"]:
            raise PanelHotStoreError("hot current window/universe identity mismatch")
        if snapshot.manifest.get("pit_identity") != identity["pit_identity"]:
            raise PanelHotStoreError("hot current PIT identity mismatch")
        if snapshot.manifest.get("sidecar_identity") != identity["sidecar_identity"]:
            raise PanelHotStoreError("hot current sidecar identity mismatch")
        return snapshot

    def _resolve_version(self, view_id: str, version_id: str, *, verify_content: bool) -> PanelHotSnapshot:
        version_id = _validate_hex_id(version_id, label="hot version_id")
        version_dir = _safe_child(
            self.root, self.views_root / view_id / HOT_VERSIONS_DIR / version_id, label="hot version"
        )
        manifest_path = version_dir / HOT_MANIFEST_NAME
        ready_path = version_dir / HOT_READY_NAME
        if not manifest_path.is_file() or not ready_path.is_file():
            raise PanelHotStoreError(f"hot panel version is incomplete: {version_dir}")
        manifest = _load_json(manifest_path, label="hot manifest")
        ready = _load_json(ready_path, label="hot READY marker")
        self._validate_manifest(manifest, view_id=view_id, version_id=version_id)
        if (
            ready.get("artifact_type") != HOT_PANEL_READY_TYPE
            or int(ready.get("protocol_version", -1)) != HOT_PANEL_PROTOCOL_VERSION
        ):
            raise PanelHotStoreError("hot READY marker is invalid")
        if str(ready.get("view_id")) != view_id or str(ready.get("version_id")) != version_id:
            raise PanelHotStoreError("hot READY identity mismatch")
        manifest_sha256 = snapshot_file_sha256(manifest_path)
        if manifest_sha256 != str(ready.get("manifest_sha256") or ""):
            raise PanelHotStoreError("hot manifest hash mismatch")
        key = (view_id, version_id)
        files = []
        for name in sorted(manifest["arrays"], key=str.casefold):
            entry = manifest["arrays"][name]
            path = _safe_child(version_dir, version_dir / entry["file"], label="hot array")
            if not path.is_file():
                raise PanelHotStoreError(f"hot array is incomplete: {path}")
            status = path.stat()
            if int(status.st_size) != int(entry["file_size_bytes"]):
                raise PanelHotStoreError(f"hot array is incomplete: {path}")
            files.append((name, path, entry, not (status.st_mode & 0o222)))
        revisions = tuple(file_revision(path) for _, path, _, _ in files)
        receipt = (manifest_sha256, revisions)
        reusable = all(revision is not None for revision in revisions)
        published_revisions = ready.get("readonly_file_revisions")
        readonly_publication = (
            self._trust_readonly_publication
            and reusable
            and isinstance(published_revisions, dict)
            and len(published_revisions) == len(files)
            and all(
                readonly and revision is not None and published_revisions.get(name) == list(revision)
                for (name, _, _, readonly), revision in zip(files, revisions, strict=True)
            )
        )
        should_verify = (
            verify_content
            or not reusable
            or (not readonly_publication and self._validated_versions.get(key) != receipt)
        )
        if should_verify:
            self._validated_versions.pop(key, None)
            for (name, path, entry, _), revision in zip(files, revisions, strict=True):
                if snapshot_file_sha256(path) != str(entry["sha256"]):
                    raise PanelHotStoreError(f"hot array content hash mismatch: {name}")
                if revision is not None and file_revision(path) != revision:
                    raise PanelHotStoreError(f"hot array changed during content validation: {name}")
            if reusable:
                self._validated_versions[key] = receipt
                if len(self._validated_versions) > 32:
                    self._validated_versions.popitem(last=False)
        elif key in self._validated_versions:
            self._validated_versions.move_to_end(key)
        return PanelHotSnapshot(
            root=self.root,
            view_id=view_id,
            version_id=version_id,
            view_dir=self.views_root / view_id,
            version_dir=version_dir,
            manifest_path=manifest_path,
            ready_path=ready_path,
            manifest=manifest,
            ready=ready,
            content_verified=should_verify,
        )

    @staticmethod
    def _validate_manifest(manifest: Mapping[str, Any], *, view_id: str, version_id: str) -> None:
        if manifest.get("artifact_type") != HOT_PANEL_ARTIFACT_TYPE:
            raise PanelHotStoreError("hot manifest has an invalid artifact_type")
        if int(manifest.get("protocol_version", -1)) != HOT_PANEL_PROTOCOL_VERSION:
            raise PanelHotStoreError("hot manifest protocol version is unsupported")
        if manifest.get("view_id") != view_id or manifest.get("version_id") != version_id:
            raise PanelHotStoreError("hot manifest identity mismatch")
        source = manifest.get("source")
        if not isinstance(source, Mapping):
            raise PanelHotStoreError("hot manifest source identity is missing")
        _validate_hex_id(source.get("dataset_id"), label="hot source dataset_id")
        row_space = manifest.get("row_space")
        if not isinstance(row_space, Mapping) or row_space.get("kind") != "stock_major":
            raise PanelHotStoreError("hot manifest row space is invalid")
        row_count = int(row_space.get("row_count", -1))
        stock_count = int(row_space.get("stock_count", -1))
        if row_count < 0 or stock_count < 0:
            raise PanelHotStoreError("hot manifest row counts are invalid")
        columns = manifest.get("columns")
        if not isinstance(columns, list) or any(not isinstance(name, str) for name in columns):
            raise PanelHotStoreError("hot manifest columns are invalid")
        missing = sorted(set(_REQUIRED_COLUMNS) - set(columns), key=str.casefold)
        if missing:
            raise PanelHotStoreError(f"hot manifest missing required columns: {missing}")
        arrays = manifest.get("arrays")
        if not isinstance(arrays, Mapping):
            raise PanelHotStoreError("hot manifest arrays are missing")
        required_arrays = set(columns) | set(_INDEX_ARRAY_NAMES)
        missing_arrays = sorted(required_arrays - set(arrays), key=str.casefold)
        if missing_arrays:
            raise PanelHotStoreError(f"hot manifest missing arrays: {missing_arrays}")
        if len(row_space.get("stock_codes", [])) != stock_count:
            raise PanelHotStoreError("hot manifest stock boundary count is invalid")
        for name, entry in arrays.items():
            if not isinstance(entry, Mapping):
                raise PanelHotStoreError(f"hot array metadata is invalid: {name}")
            if entry.get("name") != name or not str(entry.get("file") or ""):
                raise PanelHotStoreError(f"hot array metadata is incomplete: {name}")
            if list(entry.get("shape", [])) != [row_count] and name not in _INDEX_ARRAY_NAMES:
                raise PanelHotStoreError(f"hot array shape is invalid: {name}")
            if name in _INDEX_ARRAY_NAMES and not isinstance(entry.get("dtype"), str):
                raise PanelHotStoreError(f"hot index dtype is missing: {name}")

        if not isinstance(manifest.get("object_stock_codes", False), bool):
            raise PanelHotStoreError("hot object stock-code flag is invalid")
        dictionaries = manifest.get("text_dictionaries", {})
        if not isinstance(dictionaries, dict):
            raise PanelHotStoreError("hot text dictionaries are invalid")
        for name, labels in dictionaries.items():
            if name not in columns or name in {"stock_code", "trade_date"} or not isinstance(labels, list):
                raise PanelHotStoreError("hot text dictionary column is invalid")
            if not labels or any(label is not None and not isinstance(label, str) for label in labels):
                raise PanelHotStoreError(f"hot text dictionary is invalid: {name}")

    def _lease(self, snapshot: PanelHotSnapshot) -> PanelHotLease:
        key = (snapshot.view_id, snapshot.version_id)
        mapped = self._mapped.get(key)
        if mapped is None:
            arrays = self._map_arrays(snapshot)
            try:
                panel = self._panel_from_arrays(snapshot, arrays)
            except DataValidationError as exc:
                raise PanelHotStoreError("hot arrays do not match the sealed panel layout") from exc
            mapped = _MappedView(snapshot=snapshot, arrays=arrays, panel=panel)
            self._mapped[key] = mapped
        lease_dir = snapshot.version_dir / ".leases"
        lease_dir.mkdir(parents=True, exist_ok=True)
        lease_path = lease_dir / f"{os.getpid()}-{uuid4().hex}.lease"
        lease_path.write_text(str(time.time_ns()), encoding="ascii")
        mapped.leases += 1
        self._leases[snapshot.version_dir] = self._leases.get(snapshot.version_dir, 0) + 1
        return PanelHotLease(self, mapped, lease_path)

    def _map_arrays(self, snapshot: PanelHotSnapshot) -> dict[str, np.ndarray]:
        arrays: dict[str, np.ndarray] = {}
        for name, entry in snapshot.manifest["arrays"].items():
            path = _safe_child(snapshot.version_dir, snapshot.version_dir / entry["file"], label="hot array")
            try:
                array = np.load(path, mmap_mode="r", allow_pickle=False)
            except Exception as exc:
                raise PanelHotStoreError(f"cannot mmap hot array {name}: {path}: {exc}") from exc
            if not isinstance(array, np.memmap):
                raise PanelHotStoreError(f"hot array is not memory mapped: {name}")
            if array.dtype.kind == "O" or array.ndim != 1:
                raise PanelHotStoreError(f"hot array has invalid dtype/shape: {name}")
            if str(array.dtype) != str(entry["dtype"]) or list(array.shape) != list(entry["shape"]):
                raise PanelHotStoreError(f"hot array dtype/shape mismatch: {name}")
            expected_dtype = _INDEX_DTYPES.get(name)
            if expected_dtype is not None and array.dtype != expected_dtype:
                raise PanelHotStoreError(
                    f"hot index dtype mismatch: {name} expected={expected_dtype} actual={array.dtype}"
                )
            array.setflags(write=False)
            arrays[name] = array
        return arrays

    @staticmethod
    def _panel_from_arrays(snapshot: PanelHotSnapshot, arrays: Mapping[str, np.ndarray]) -> PricePanel:
        columns = {name: arrays[name] for name in snapshot.manifest["columns"]}
        for name, labels in snapshot.manifest.get("text_dictionaries", {}).items():
            ids = columns[name]
            if ids.dtype != np.dtype(np.int32) or (len(ids) and (ids.min() < 0 or ids.max() >= len(labels))):
                raise PanelHotStoreError(f"hot text dictionary indices are invalid: {name}")
            values = np.asarray(labels, dtype=object)[ids]
            values.setflags(write=False)
            columns[name] = values
        row_space = snapshot.manifest["row_space"]
        panel = PricePanel.from_mapped_arrays(
            columns,
            stock_codes=row_space["stock_codes"],
            stock_id_by_row=arrays["stock_id_by_row"],
            stock_offsets=arrays["stock_offsets"],
            date_id_by_row=arrays["date_id_by_row"],
            rows_by_date=arrays["rows_by_date"],
            date_offsets=arrays["date_offsets"],
            next_row_by_row=arrays["next_row_by_row"],
        )
        if snapshot.manifest.get("object_stock_codes", False):
            codes = np.asarray(panel.index.stock_codes, dtype=object)[panel.index.stock_id_by_row]
            codes.setflags(write=False)
            panel = replace(
                panel, stock_code_by_row=codes, columns=MappingProxyType({**panel.columns, "stock_code": codes})
            )
        return panel

    def _release(self, lease: PanelHotLease) -> None:
        try:
            lease._lease_path.unlink()
        except FileNotFoundError:
            pass
        mapped = lease._mapped
        mapped.leases = max(mapped.leases - 1, 0)
        version_dir = mapped.snapshot.version_dir
        self._leases[version_dir] = max(self._leases.get(version_dir, 1) - 1, 0)
        if self._leases[version_dir] == 0:
            self._leases.pop(version_dir, None)
        if mapped.leases == 0:
            self._mapped.pop((mapped.snapshot.view_id, mapped.snapshot.version_id), None)
            self._close_mapped(mapped)

    @staticmethod
    def _close_mapped(mapped: _MappedView) -> None:
        # Borrowed NumPy/pandas views retain their own base buffers. Closing
        # those mappings explicitly can invalidate a result still being read.
        # Dropping the store's references lets NumPy close them at last use.
        mapped.arrays.clear()
        mapped.panel = None  # type: ignore[assignment]
