"""Materialized snapshot manifest contract and preflight helpers."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping


class InvalidSnapshotManifestError(ValueError):
    """Raised when a materialized snapshot manifest is malformed."""


SUPPORTED_SNAPSHOT_FORMATS = {"csv", "parquet", "arrow"}


def _require_text(field_name: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise InvalidSnapshotManifestError(f"{field_name} must be non-empty.")
    return text


def _optional_text(value: Any) -> str:
    return str(value or "").strip()


def _require_mapping(field_name: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise InvalidSnapshotManifestError(f"{field_name} must be a mapping.")
    return dict(value)


def _require_int(field_name: str, value: Any) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidSnapshotManifestError(f"{field_name} must be an integer.") from exc
    if result < 0:
        raise InvalidSnapshotManifestError(f"{field_name} must be non-negative.")
    return result


def _require_text_list(field_name: str, value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise InvalidSnapshotManifestError(f"{field_name} must be a list.")
    items = tuple(_optional_text(item) for item in value if _optional_text(item))
    if not items:
        raise InvalidSnapshotManifestError(f"{field_name} must contain at least one value.")
    if len(items) != len(set(items)):
        raise InvalidSnapshotManifestError(f"{field_name} must not contain duplicates.")
    return items


def _normalize_format(value: Any) -> str:
    snapshot_format = _require_text("snapshot_format", value).lower()
    if snapshot_format not in SUPPORTED_SNAPSHOT_FORMATS:
        raise InvalidSnapshotManifestError(f"unsupported snapshot_format: {snapshot_format}")
    return snapshot_format


def _normalize_date_text(value: Any) -> str:
    return _optional_text(value).replace("-", "").replace("/", "")


def _resolve_partition_path(raw_path: str, *, manifest_dir: Path) -> Path:
    path = Path(_require_text("partition.path", raw_path))
    if path.is_absolute():
        return path.resolve()
    return (manifest_dir / path).resolve()


@dataclass(frozen=True, slots=True)
class SnapshotColumn:
    name: str
    dtype: str
    role: str = ""

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "SnapshotColumn":
        return cls(
            name=_require_text("column.name", payload.get("name")),
            dtype=_require_text("column.dtype", payload.get("dtype")),
            role=_optional_text(payload.get("role")),
        )

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if not self.role:
            payload.pop("role")
        return payload


@dataclass(frozen=True, slots=True)
class SnapshotPartition:
    path: str
    format: str
    row_count: int
    sha256: str = ""

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any], *, default_format: str) -> "SnapshotPartition":
        partition_format = _optional_text(payload.get("format")).lower() or default_format
        if partition_format not in SUPPORTED_SNAPSHOT_FORMATS:
            raise InvalidSnapshotManifestError(f"unsupported partition.format: {partition_format}")
        return cls(
            path=_require_text("partition.path", payload.get("path")),
            format=partition_format,
            row_count=_require_int("partition.row_count", payload.get("row_count")),
            sha256=_optional_text(payload.get("sha256")).lower(),
        )

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if not self.sha256:
            payload.pop("sha256")
        return payload


@dataclass(frozen=True, slots=True)
class MaterializedSnapshotManifest:
    version: str
    dataset_id: str
    status: str
    source_dataset_id: str
    snapshot_format: str
    window: Mapping[str, Any]
    primary_keys: tuple[str, ...]
    columns: tuple[SnapshotColumn, ...]
    row_count: int
    symbol_count: int
    partitions: tuple[SnapshotPartition, ...]
    created_at: str = ""
    notes: tuple[str, ...] = ()
    manifest_path: str = ""

    @classmethod
    def from_path(cls, path: Path | str) -> "MaterializedSnapshotManifest":
        manifest_path = Path(path).resolve()
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(payload, Mapping):
            raise InvalidSnapshotManifestError("snapshot manifest must contain a JSON object.")
        return cls.from_mapping(payload, manifest_path=manifest_path)

    @classmethod
    def from_mapping(
        cls,
        payload: Mapping[str, Any],
        *,
        manifest_path: Path | str | None = None,
    ) -> "MaterializedSnapshotManifest":
        snapshot_format = _normalize_format(payload.get("snapshot_format"))
        raw_columns = payload.get("columns")
        if not isinstance(raw_columns, list):
            raise InvalidSnapshotManifestError("columns must be a list.")
        columns = tuple(SnapshotColumn.from_mapping(_require_mapping("column", item)) for item in raw_columns)
        if not columns:
            raise InvalidSnapshotManifestError("columns must contain at least one column.")
        column_names = tuple(column.name for column in columns)
        if len(column_names) != len(set(column_names)):
            raise InvalidSnapshotManifestError("columns must not contain duplicate names.")

        raw_partitions = payload.get("partitions")
        if not isinstance(raw_partitions, list):
            raise InvalidSnapshotManifestError("partitions must be a list.")
        partitions = tuple(
            SnapshotPartition.from_mapping(_require_mapping("partition", item), default_format=snapshot_format)
            for item in raw_partitions
        )
        if not partitions:
            raise InvalidSnapshotManifestError("partitions must contain at least one partition.")

        window = _require_mapping("window", payload.get("window"))
        _require_text("window.start_time", window.get("start_time"))
        _require_text("window.end_time", window.get("end_time"))

        notes = payload.get("notes")
        if notes is None:
            normalized_notes: tuple[str, ...] = ()
        elif isinstance(notes, list):
            normalized_notes = tuple(_optional_text(item) for item in notes if _optional_text(item))
        else:
            raise InvalidSnapshotManifestError("notes must be a list when provided.")

        return cls(
            version=_require_text("version", payload.get("version")),
            dataset_id=_require_text("dataset_id", payload.get("dataset_id")),
            status=_require_text("status", payload.get("status")),
            source_dataset_id=_require_text("source_dataset_id", payload.get("source_dataset_id")),
            snapshot_format=snapshot_format,
            window=window,
            primary_keys=_require_text_list("primary_keys", payload.get("primary_keys")),
            columns=columns,
            row_count=_require_int("row_count", payload.get("row_count")),
            symbol_count=_require_int("symbol_count", payload.get("symbol_count")),
            partitions=partitions,
            created_at=_optional_text(payload.get("created_at")),
            notes=normalized_notes,
            manifest_path=str(Path(manifest_path).resolve()) if manifest_path is not None else "",
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "dataset_id": self.dataset_id,
            "status": self.status,
            "source_dataset_id": self.source_dataset_id,
            "snapshot_format": self.snapshot_format,
            "window": dict(self.window),
            "primary_keys": list(self.primary_keys),
            "columns": [column.as_dict() for column in self.columns],
            "row_count": self.row_count,
            "symbol_count": self.symbol_count,
            "partitions": [partition.as_dict() for partition in self.partitions],
            "created_at": self.created_at,
            "notes": list(self.notes),
            "manifest_path": self.manifest_path,
        }


@dataclass(frozen=True, slots=True)
class SnapshotPartitionPreflight:
    path: str
    format: str
    exists: bool
    expected_row_count: int
    actual_row_count: int | None = None
    expected_sha256: str = ""
    actual_sha256: str = ""
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "format": self.format,
            "exists": self.exists,
            "expected_row_count": self.expected_row_count,
            "actual_row_count": self.actual_row_count,
            "expected_sha256": self.expected_sha256,
            "actual_sha256": self.actual_sha256,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True, slots=True)
class SnapshotPreflight:
    ready: bool
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]
    manifest_path: str
    manifest: MaterializedSnapshotManifest | None = None
    partition_checks: tuple[SnapshotPartitionPreflight, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "blockers": list(self.blockers),
            "warnings": list(self.warnings),
            "manifest_path": self.manifest_path,
            "manifest": None if self.manifest is None else self.manifest.as_dict(),
            "partition_checks": [item.as_dict() for item in self.partition_checks],
        }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inspect_csv_partition(
    path: Path,
    *,
    manifest: MaterializedSnapshotManifest,
    partition: SnapshotPartition,
) -> tuple[int, set[str], set[str], str, str, str]:
    columns = {column.name for column in manifest.columns}
    start_time = _normalize_date_text(manifest.window.get("start_time"))
    end_time = _normalize_date_text(manifest.window.get("end_time"))
    symbols: set[str] = set()
    row_count = 0
    min_trade_date = ""
    max_trade_date = ""

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = tuple(str(name) for name in (reader.fieldnames or ()))
        header_fields = set(header)
        missing_columns = columns - header_fields
        extra_columns = header_fields - columns
        if missing_columns:
            return 0, missing_columns, extra_columns, "", "", ""

        for row in reader:
            row_count += 1
            raw_symbol = _optional_text(row.get("stock_code"))
            if raw_symbol:
                symbols.add(raw_symbol)
            raw_trade_date = _normalize_date_text(row.get("trade_date"))
            if raw_trade_date:
                if not min_trade_date or raw_trade_date < min_trade_date:
                    min_trade_date = raw_trade_date
                if not max_trade_date or raw_trade_date > max_trade_date:
                    max_trade_date = raw_trade_date

    if min_trade_date and start_time and min_trade_date < start_time:
        missing_columns.add(f"trade_date_before_window:{min_trade_date}")
    if max_trade_date and end_time and max_trade_date > end_time:
        missing_columns.add(f"trade_date_after_window:{max_trade_date}")
    return row_count, missing_columns, extra_columns, min_trade_date, max_trade_date, ",".join(sorted(symbols))


def _preflight_partition(
    manifest: MaterializedSnapshotManifest,
    partition: SnapshotPartition,
    *,
    manifest_dir: Path,
) -> SnapshotPartitionPreflight:
    path = _resolve_partition_path(partition.path, manifest_dir=manifest_dir)
    blockers: list[str] = []
    warnings: list[str] = []
    actual_row_count: int | None = None
    actual_sha256 = ""

    if not path.exists():
        blockers.append(f"partition file does not exist: {path}")
        return SnapshotPartitionPreflight(
            path=str(path),
            format=partition.format,
            exists=False,
            expected_row_count=partition.row_count,
            expected_sha256=partition.sha256,
            blockers=tuple(blockers),
            warnings=tuple(warnings),
        )

    if partition.format == "csv":
        actual_row_count, missing_columns, extra_columns, min_trade_date, max_trade_date, _symbols = _inspect_csv_partition(
            path,
            manifest=manifest,
            partition=partition,
        )
        if missing_columns:
            blockers.append(f"csv partition has missing/out-of-window columns: {sorted(missing_columns)}")
        if extra_columns:
            warnings.append(f"csv partition has extra columns: {sorted(extra_columns)}")
        if actual_row_count != partition.row_count:
            blockers.append(
                f"csv partition row_count mismatch: expected {partition.row_count}, actual {actual_row_count}"
            )
        if min_trade_date and max_trade_date:
            warnings.append(f"csv partition trade_date range: {min_trade_date}..{max_trade_date}")
    else:
        warnings.append(f"{partition.format} partition existence checked; content validation is deferred.")

    if partition.sha256:
        actual_sha256 = _sha256_file(path)
        if actual_sha256.lower() != partition.sha256.lower():
            blockers.append(f"partition sha256 mismatch: expected {partition.sha256}, actual {actual_sha256}")

    return SnapshotPartitionPreflight(
        path=str(path),
        format=partition.format,
        exists=True,
        expected_row_count=partition.row_count,
        actual_row_count=actual_row_count,
        expected_sha256=partition.sha256,
        actual_sha256=actual_sha256,
        blockers=tuple(blockers),
        warnings=tuple(warnings),
    )


def preflight_snapshot_manifest(
    path: Path | str,
    *,
    expected_dataset_id: str | None = None,
) -> SnapshotPreflight:
    manifest_path = Path(path).resolve()
    blockers: list[str] = []
    warnings: list[str] = []

    if not manifest_path.exists():
        return SnapshotPreflight(
            ready=False,
            blockers=(f"snapshot manifest does not exist: {manifest_path}",),
            warnings=(),
            manifest_path=str(manifest_path),
        )

    try:
        manifest = MaterializedSnapshotManifest.from_path(manifest_path)
    except Exception as exc:
        return SnapshotPreflight(
            ready=False,
            blockers=(f"snapshot manifest parse failed: {type(exc).__name__}: {exc}",),
            warnings=(),
            manifest_path=str(manifest_path),
        )

    if manifest.status != "ready":
        blockers.append(f"snapshot status is not ready: {manifest.status}")
    expected_id = _optional_text(expected_dataset_id)
    if expected_id and manifest.dataset_id != expected_id:
        blockers.append(f"snapshot dataset_id mismatch: expected {expected_id}, actual {manifest.dataset_id}")
    if manifest.source_dataset_id != manifest.dataset_id:
        warnings.append(
            f"source_dataset_id differs from dataset_id: {manifest.source_dataset_id} != {manifest.dataset_id}"
        )

    column_names = {column.name for column in manifest.columns}
    missing_keys = [key for key in manifest.primary_keys if key not in column_names]
    if missing_keys:
        blockers.append(f"primary_keys missing from columns: {missing_keys}")
    partition_row_sum = sum(partition.row_count for partition in manifest.partitions)
    if partition_row_sum != manifest.row_count:
        blockers.append(f"partition row_count sum mismatch: expected {manifest.row_count}, actual {partition_row_sum}")

    partition_checks = tuple(
        _preflight_partition(manifest, partition, manifest_dir=manifest_path.parent)
        for partition in manifest.partitions
    )
    for check in partition_checks:
        blockers.extend(check.blockers)
        warnings.extend(check.warnings)

    if manifest.snapshot_format == "csv":
        csv_checks = [check for check in partition_checks if check.actual_row_count is not None]
        if csv_checks:
            actual_total_rows = sum(int(check.actual_row_count or 0) for check in csv_checks)
            if actual_total_rows != manifest.row_count:
                blockers.append(
                    f"csv total row_count mismatch: expected {manifest.row_count}, actual {actual_total_rows}"
                )
    else:
        warnings.append(f"{manifest.snapshot_format} snapshot content validation is deferred.")

    return SnapshotPreflight(
        ready=not blockers,
        blockers=tuple(blockers),
        warnings=tuple(warnings),
        manifest_path=str(manifest_path),
        manifest=manifest,
        partition_checks=partition_checks,
    )
