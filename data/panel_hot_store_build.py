"""Build and lifecycle operations for the memory-mapped panel store."""

from __future__ import annotations

import os
import shutil
import stat
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import pandas as pd

from core.frames.invariants import PANEL_SORTED_ATTR
from core.panel.snapshot import snapshot_file_sha256
from core.panel_native import PricePanel
from core.research_identity import stable_hash
from core.runtime.output import canonical_json_bytes, write_json_atomic

from .panel_hot_file_identity import file_revision
from .panel_hot_store_support import (
    HOT_ARRAY_DIR,
    HOT_CURRENT_NAME,
    HOT_MANIFEST_NAME,
    HOT_PANEL_ARTIFACT_TYPE,
    HOT_PANEL_CURRENT_TYPE,
    HOT_PANEL_PROTOCOL_VERSION,
    HOT_PANEL_READY_TYPE,
    HOT_READY_NAME,
    HOT_VERSIONS_DIR,
    HOT_VIEWS_DIR,
    PanelHotLease,
    PanelHotSnapshot,
    PanelHotStoreError,
    PanelHotViewLimit,
    _array_manifest_entry,
    _as_storage_array,
    _load_json,
    _MappedView,
    _normalise_pit_identity,
    _normalise_sidecar_identity,
    _normalise_stock_codes,
    _requested_columns,
    _safe_array_name,
    _safe_child,
    _source_identity,
    _verify_source_content,
    _view_identity,
)
from .price_adjustment import adjustment_read_columns, apply_price_adjustment, price_adjustment_mode


class PanelHotStoreBuildMixin:
    """Build and lease immutable hot views under one managed root."""

    def __init__(self, root: str | Path, *, trust_readonly_publication: bool = False) -> None:
        self.root = Path(root).resolve()
        self._trust_readonly_publication = bool(trust_readonly_publication)
        self.views_root = self.root / HOT_VIEWS_DIR
        self._mapped: dict[tuple[str, str], _MappedView] = {}
        self._validated_versions: OrderedDict[tuple[str, str], tuple[str, tuple[tuple[int, ...] | None, ...]]] = (
            OrderedDict()
        )
        self._leases: dict[Path, int] = {}

    def open(
        self,
        panel_path: str | Path,
        *,
        cfg: Any = None,
        stock_codes: Any = None,
        start_date: str | None = None,
        end_date: str | None = None,
        columns: Any = None,
        window_key: Any = None,
        universe_key: Any = None,
        pit_identity: Any = None,
        sidecar_identity: Any = None,
        panel_frame: pd.DataFrame | None = None,
        build: bool = True,
        input_stamp: str | None = None,
        max_disk_views: int | None = None,
        max_mapped_bytes: int | None = None,
        preserve_text: bool = False,
    ) -> PanelHotLease:
        source_panel, _manifest_path, source_manifest, source = _source_identity(panel_path)
        if input_stamp is not None:
            source["stat_signature"] = {**source["stat_signature"], "batch_inputs": input_stamp}
        from data.panel_contract import PANEL_CONTRACT

        requested = adjustment_read_columns(
            PANEL_CONTRACT.execution_read_columns(
                _requested_columns(columns), cfg=cfg, available=source_manifest.get("columns", ())
            ),
            cfg=cfg,
        )
        adjustment = price_adjustment_mode(cfg)
        if adjustment != "none":
            window_key = {"request": window_key, "price_adjustment": adjustment}
        if preserve_text:
            window_key = {"request": window_key, "text_encoding": "dictionary-v1"}
        if self._trust_readonly_publication:
            window_key = {"request": window_key, "readonly_publication": "v1"}
        codes = _normalise_stock_codes(stock_codes)
        pit = _normalise_pit_identity(pit_identity, cfg)
        sidecars = _normalise_sidecar_identity(sidecar_identity, source_manifest)
        view_id, identity = _view_identity(
            source=source,
            columns=requested,
            stock_codes=codes,
            start_date=start_date,
            end_date=end_date,
            window_key=window_key,
            universe_key=universe_key,
            pit_identity=pit,
            sidecar_identity=sidecars,
        )
        current_path = self.views_root / view_id / HOT_CURRENT_NAME
        if current_path.is_file():
            try:
                snapshot = self._resolve_current(view_id, identity)
                if max_mapped_bytes is not None and snapshot.mapped_size_bytes > max_mapped_bytes:
                    raise PanelHotViewLimit("market view exceeds the mapped input budget")
                return self._lease(snapshot)
            except PanelHotViewLimit:
                raise
            except PanelHotStoreError:
                if not build:
                    raise
        elif (
            max_disk_views is not None
            and len(sorted(self.views_root.glob(f"*/{HOT_CURRENT_NAME}"), key=lambda path: str(path).casefold()))
            >= max_disk_views
        ):
            raise PanelHotViewLimit("batch market cache view limit reached")

        if not build:
            raise PanelHotStoreError(f"panel hot view is not available: {view_id}")
        snapshot = self._build(
            view_id=view_id,
            identity=identity,
            source_panel=source_panel,
            source_manifest=source_manifest,
            source=source,
            cfg=cfg,
            stock_codes=codes,
            start_date=start_date,
            end_date=end_date,
            columns=requested,
            panel_frame=panel_frame,
            preserve_text=preserve_text,
        )
        if max_mapped_bytes is not None and snapshot.mapped_size_bytes > max_mapped_bytes:
            raise PanelHotViewLimit("market view exceeds the mapped input budget")
        lease = self._lease(snapshot)
        lease.built_view = True
        return lease

    def build(self, *args: Any, **kwargs: Any) -> PanelHotSnapshot:
        """Build a view and release its temporary mapping before returning."""

        lease = self.open(*args, **kwargs)
        snapshot = lease.snapshot
        lease.close()
        return snapshot

    def close(self) -> None:
        for key, mapped in list(self._mapped.items()):
            if mapped.leases:
                continue
            self._mapped.pop(key, None)
            self._close_mapped(mapped)
        self._leases = {path: count for path, count in self._leases.items() if count > 0}

    def collect(self) -> list[Path]:
        """Remove obsolete versions that have no active lease."""

        removed: list[Path] = []
        if not self.views_root.is_dir():
            return removed
        for view_dir in sorted(
            (path for path in self.views_root.iterdir() if path.is_dir()), key=lambda path: path.name.casefold()
        ):
            current_id = ""
            current_path = view_dir / HOT_CURRENT_NAME
            if current_path.is_file():
                try:
                    current_id = str(_load_json(current_path, label="hot current pointer")["version_id"])
                except (KeyError, PanelHotStoreError):
                    current_id = ""
            versions_dir = view_dir / HOT_VERSIONS_DIR
            if not versions_dir.is_dir():
                continue
            for version_dir in sorted(
                (path for path in versions_dir.iterdir() if path.is_dir()), key=lambda path: path.name.casefold()
            ):
                if version_dir.name == current_id:
                    continue
                if self._leases.get(version_dir, 0) > 0 or any(
                    path.is_file() for path in (version_dir / ".leases").glob("*")
                ):
                    continue
                _safe_child(self.root, version_dir, label="hot version")
                if os.name == "nt":
                    for path in sorted((version_dir / HOT_ARRAY_DIR).glob("*.npy"), key=lambda p: p.name.casefold()):
                        array_path = _safe_child(version_dir, path, label="retired hot array")
                        mode = array_path.stat().st_mode
                        if stat.S_ISREG(mode) and not mode & stat.S_IWRITE:
                            array_path.chmod(stat.S_IREAD | stat.S_IWRITE)
                shutil.rmtree(version_dir)
                self._validated_versions.pop((view_dir.name, version_dir.name), None)
                removed.append(version_dir)
        return removed

    def _build(
        self,
        *,
        view_id: str,
        identity: Mapping[str, Any],
        source_panel: Path,
        source_manifest: Mapping[str, Any],
        source: Mapping[str, Any],
        cfg: Any,
        stock_codes: list[str],
        start_date: str | None,
        end_date: str | None,
        columns: list[str],
        panel_frame: pd.DataFrame | None,
        preserve_text: bool = False,
    ) -> PanelHotSnapshot:
        if source.get("verified"):
            # Strict immutable snapshots are fully checked once at publication
            # or the first hot conversion.  A later hit only uses the sealed
            # source identity above.
            _verify_source_content(source_panel, source)
        frame = panel_frame
        if frame is None:
            frame = self._read_cold_frame(
                source_panel,
                cfg=cfg,
                stock_codes=stock_codes,
                start_date=start_date,
                end_date=end_date,
                columns=columns,
            )
        else:
            from data.panel_contract import PANEL_CONTRACT

            frame = PANEL_CONTRACT.normalize_frame(frame, copy_frame=False)
            frame = PANEL_CONTRACT.filter_frame(
                frame, stock_codes=stock_codes, start_date=start_date, end_date=end_date
            )
            frame = frame.reset_index(drop=True)
            frame = apply_price_adjustment(frame, cfg=cfg, copy_frame=False)
        if not isinstance(frame, pd.DataFrame):
            raise PanelHotStoreError("cold panel reader did not return a DataFrame")
        missing = sorted(set(columns) - set(frame.columns), key=str.casefold)
        if missing:
            raise PanelHotStoreError(f"cold panel is missing requested columns: {missing}")
        frame = frame.loc[:, columns].copy()
        frame.attrs[PANEL_SORTED_ATTR] = True
        panel = PricePanel.from_frame(frame)
        arrays, text_dictionaries = self._storage_arrays(panel, columns, preserve_text=preserve_text)
        version_id = stable_hash(
            {
                "view_id": view_id,
                "source": source,
                "rows": panel.row_count,
                "columns": columns,
                "array_dtypes": {name: str(array.dtype) for name, array in arrays.items()},
            }
        )
        view_dir = self.views_root / view_id
        versions_dir = view_dir / HOT_VERSIONS_DIR
        staging = view_dir / ".staging" / uuid4().hex
        version_dir = versions_dir / version_id
        try:
            (staging / HOT_ARRAY_DIR).mkdir(parents=True, exist_ok=True)
            array_entries: dict[str, dict[str, Any]] = {}
            for name, array in arrays.items():
                relative = f"{HOT_ARRAY_DIR}/{_safe_array_name(name)}"
                destination = staging / relative
                np.save(destination, array, allow_pickle=False)
                array_entries[name] = _array_manifest_entry(name, array, destination, relative)

            stock_history = []
            for stock_id, code in enumerate(panel.index.stock_codes):
                stock_slice = panel.index.stock_slice(stock_id)
                stock_history.append(
                    {
                        "stock_code": code,
                        "row_start": int(stock_slice.start or 0),
                        "row_stop": int(stock_slice.stop or 0),
                        "first_trade_date": str(panel.index.trade_dates[stock_slice][0])[:10],
                        "last_trade_date": str(panel.index.trade_dates[stock_slice][-1])[:10],
                    }
                )
            manifest: dict[str, Any] = {
                "artifact_type": HOT_PANEL_ARTIFACT_TYPE,
                "protocol_version": HOT_PANEL_PROTOCOL_VERSION,
                "view_id": view_id,
                "version_id": version_id,
                "source": {
                    "dataset_id": str(source["dataset_id"]),
                    "manifest_sha256": str(source["manifest_sha256"]),
                    "content_sha256": str(source["content_sha256"]),
                    "path": str(source_panel),
                    "verified": bool(source.get("verified")),
                    "stat_signature": source.get("stat_signature", {}),
                },
                "view": identity["view"],
                "pit_identity": identity["pit_identity"],
                "sidecar_identity": identity["sidecar_identity"],
                "row_space": {
                    "kind": "stock_major",
                    "canonical_row_id": "stock_major",
                    "row_count": panel.row_count,
                    "stock_count": len(panel.index.stock_codes),
                    "stock_codes": list(panel.index.stock_codes),
                    "stock_history": stock_history,
                },
                "date_mapping": {
                    "date_count": len(panel.index.unique_trade_dates),
                    "unique_trade_dates": [str(value)[:10] for value in panel.index.unique_trade_dates],
                },
                "columns": list(columns),
                "arrays": array_entries,
                **(
                    {
                        "text_dictionaries": text_dictionaries,
                        "object_stock_codes": panel.stock_code_by_row.dtype.kind == "O",
                    }
                    if preserve_text
                    else {}
                ),
                "created_at_ns": time.time_ns(),
            }
            manifest_path = staging / HOT_MANIFEST_NAME
            manifest_path.write_bytes(canonical_json_bytes(manifest))
            ready = {
                "artifact_type": HOT_PANEL_READY_TYPE,
                "protocol_version": HOT_PANEL_PROTOCOL_VERSION,
                "view_id": view_id,
                "version_id": version_id,
                "manifest_sha256": snapshot_file_sha256(manifest_path),
                "array_sha256": {
                    name: entry["sha256"]
                    for name, entry in sorted(array_entries.items(), key=lambda item: item[0].casefold())
                },
                "ready_at_ns": time.time_ns(),
            }
            ready_path = staging / HOT_READY_NAME
            ready_path.write_bytes(canonical_json_bytes(ready))
            if version_dir.exists():
                snapshot = self._resolve_version(view_id, version_id, verify_content=True)
                if (
                    snapshot.manifest.get("source") != manifest["source"]
                    or snapshot.manifest.get("view") != manifest["view"]
                ):
                    raise PanelHotStoreError(f"hot panel version collision: {version_id}")
            else:
                version_dir.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staging, version_dir)
                snapshot = self._resolve_version(view_id, version_id, verify_content=True)
            if self._trust_readonly_publication:
                snapshot = self._record_readonly_publication(snapshot)
            pointer = {
                "artifact_type": HOT_PANEL_CURRENT_TYPE,
                "protocol_version": HOT_PANEL_PROTOCOL_VERSION,
                "view_id": view_id,
                "version_id": version_id,
                "manifest_sha256": snapshot.ready["manifest_sha256"],
                "activated_at_ns": time.time_ns(),
            }
            write_json_atomic(view_dir / HOT_CURRENT_NAME, pointer)
            return snapshot
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _record_readonly_publication(self, snapshot: PanelHotSnapshot) -> PanelHotSnapshot:
        revisions = {}
        for name, entry in sorted(snapshot.manifest["arrays"].items(), key=lambda item: item[0].casefold()):
            path = _safe_child(snapshot.version_dir, snapshot.version_dir / entry["file"], label="published hot array")
            mode = path.stat().st_mode
            if mode & 0o222:
                path.chmod(mode & ~0o222)
            revision = file_revision(path)
            if revision is None:
                return snapshot
            if snapshot_file_sha256(path) != str(entry["sha256"]) or file_revision(path) != revision:
                raise PanelHotStoreError(f"published hot array changed while being sealed: {name}")
            revisions[name] = list(revision)
        ready = {**snapshot.ready, "readonly_file_revisions": revisions}
        write_json_atomic(snapshot.ready_path, ready)
        return replace(snapshot, ready=ready)

    @staticmethod
    def _storage_arrays(
        panel: PricePanel, columns: list[str], *, preserve_text: bool = False
    ) -> tuple[dict[str, np.ndarray], dict[str, list[str | None]]]:
        arrays: dict[str, np.ndarray] = {}
        text_dictionaries: dict[str, list[str | None]] = {}
        for name in columns:
            values = panel.columns[name]
            if preserve_text and name != "stock_code" and values.dtype.kind == "O":
                if any(value is not None and type(value) is not str for value in values):
                    raise PanelHotStoreError(f"panel column {name!r} cannot use the lossless text codec")
                ids, labels = pd.factorize(values)
                arrays[name] = (ids + 1).astype(np.int32, copy=False)
                text_dictionaries[name] = [None, *labels.tolist()]
            else:
                arrays[name] = _as_storage_array(name, values)
        arrays.update(
            {
                "stock_id_by_row": _as_storage_array("stock_id_by_row", panel.index.stock_id_by_row),
                "stock_offsets": _as_storage_array("stock_offsets", panel.index.stock_offsets),
                "trade_dates": _as_storage_array("trade_dates", panel.index.trade_dates),
                "date_id_by_row": _as_storage_array("date_id_by_row", panel.index.date_id_by_row),
                "rows_by_date": _as_storage_array("rows_by_date", panel.index.rows_by_date),
                "date_offsets": _as_storage_array("date_offsets", panel.index.date_offsets),
                "next_row_by_row": _as_storage_array("next_row_by_row", panel.index.next_row_by_row),
            }
        )
        return arrays, text_dictionaries
