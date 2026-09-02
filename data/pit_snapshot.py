"""Versioned PIT snapshot loading and strategy-input materialization."""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pandas as pd

from core.pit_identity import (
    pit_snapshot_from_root,
    pit_snapshot_identity_from_config,
)

from .pit_primitives import PITDatasetSpec, PITContractError, validate_pit_frame
from .pit_providers import (
    CorporateActionProvider,
    IndustryProvider,
    PITDataProvider,
    UniverseProvider,
)


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PITContractError(f"PIT manifest is invalid: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PITContractError(f"PIT manifest must be an object: {path}")
    return payload


def _read_dataset(path: Path, *, fmt: str, name: str) -> pd.DataFrame:
    try:
        if fmt in {"parquet", "pq"} or path.suffix.casefold() == ".parquet":
            return pd.read_parquet(path)
        if fmt in {"csv", "txt"} or path.suffix.casefold() in {".csv", ".txt"}:
            return pd.read_csv(path)
    except Exception as exc:
        raise PITContractError(f"failed to read PIT dataset {name!r}: {exc}") from exc
    raise PITContractError(f"unsupported PIT dataset format: {name}={fmt!r}")


def _resolved_spec(
    name: str,
    entry: Mapping[str, Any],
    override: PITDatasetSpec | Mapping[str, Any] | None,
    frame: pd.DataFrame,
) -> PITDatasetSpec:
    raw = override.to_dict() if isinstance(override, PITDatasetSpec) else dict(override or {})
    raw.setdefault("name", name)
    raw.setdefault("key_columns", entry.get("key_columns", ("stock_code",)))
    raw.setdefault("value_columns", entry.get("value_columns", entry.get("fields", ())))
    raw.setdefault("effective_from_column", entry.get("effective_from_column", "effective_from"))
    raw.setdefault("effective_to_column", entry.get("effective_to_column", "effective_to"))
    raw.setdefault("available_at_column", entry.get("available_at_column", "available_at"))
    raw.setdefault("required", entry.get("required", True))
    parsed = PITDatasetSpec.from_value(raw)
    if parsed.value_columns:
        return parsed
    excluded = {
        *parsed.key_columns,
        parsed.effective_from_column,
        parsed.effective_to_column,
        parsed.available_at_column,
    }
    return PITDatasetSpec(
        name=parsed.name,
        key_columns=parsed.key_columns,
        value_columns=tuple(column for column in frame.columns if column not in excluded),
        effective_from_column=parsed.effective_from_column,
        effective_to_column=parsed.effective_to_column,
        available_at_column=parsed.available_at_column,
        required=parsed.required,
        allow_open_ended=parsed.allow_open_ended,
    )


class PitSnapshot:
    """Immutable view over one validated PIT manifest and its data files."""

    def __init__(
        self,
        root: Path,
        *,
        identity: Mapping[str, Any],
        manifest: Mapping[str, Any],
        dataset_paths: Mapping[str, str],
        verified: bool,
    ) -> None:
        self.root = root
        self.identity = MappingProxyType(dict(identity))
        self.manifest = MappingProxyType(dict(manifest))
        self.dataset_paths = MappingProxyType(dict(dataset_paths))
        self.verified = bool(verified)

    @classmethod
    def open(
        cls,
        root: str | Path,
        *,
        snapshot_id: str = "",
        expected_version: str = "",
        verify_content: bool = True,
    ) -> "PitSnapshot":
        identity = pit_snapshot_from_root(
            root,
            snapshot_id=snapshot_id,
            expected_version=expected_version,
            verify_content=verify_content,
        )
        manifest_path = Path(str(identity["manifest_path"]))
        return cls(
            Path(root).expanduser().resolve(),
            identity=identity,
            manifest=_read_manifest(manifest_path),
            dataset_paths=identity.get("dataset_paths", {}),
            verified=bool(identity.get("content_verified")),
        )

    def dataset_entry(self, name: str) -> Mapping[str, Any]:
        datasets = self.manifest.get("datasets")
        if not isinstance(datasets, Mapping) or name not in datasets:
            raise PITContractError(f"PIT snapshot does not declare dataset: {name}")
        entry = datasets[name]
        if not isinstance(entry, Mapping):
            raise PITContractError(f"PIT dataset entry is invalid: {name}")
        return entry

    def load_dataset(
        self,
        name: str,
        *,
        spec: PITDatasetSpec | Mapping[str, Any] | None = None,
    ) -> pd.DataFrame:
        entry = self.dataset_entry(name)
        path_text = self.dataset_paths.get(name)
        if not path_text:
            raise PITContractError(f"PIT snapshot has no resolved path for dataset: {name}")
        path = Path(path_text)
        frame = _read_dataset(
            path,
            fmt=str(entry.get("format") or path.suffix.lstrip(".") or "csv").strip().casefold(),
            name=name,
        )
        expected_rows = entry.get("rows")
        if expected_rows is not None and int(expected_rows) != len(frame):
            raise PITContractError(
                f"PIT dataset row count mismatch: {name} expected={expected_rows} actual={len(frame)}"
            )
        declared_columns = entry.get("columns")
        if isinstance(declared_columns, (list, tuple)):
            actual = {str(column).casefold() for column in frame.columns}
            missing = [column for column in declared_columns if str(column).casefold() not in actual]
            if missing:
                raise PITContractError(f"PIT dataset columns missing: {name}={missing}")
        parsed = _resolved_spec(name, entry, spec, frame)
        return validate_pit_frame(frame, parsed, source=f"pit.{name}")

    def load_reference_dataset(self, name: str, *, fields: Iterable[str]) -> pd.DataFrame:
        entry = self.dataset_entry(name)
        path_text = self.dataset_paths.get(name)
        if not path_text:
            raise PITContractError(f"PIT snapshot has no resolved path for dataset: {name}")
        frame = _read_dataset(
            Path(path_text),
            fmt=str(entry.get("format") or "csv").strip().casefold(),
            name=name,
        )
        value_columns = tuple(str(field).strip() for field in fields if str(field).strip())
        required = {"trade_date", "available_at", *value_columns}
        missing = sorted(required - set(frame.columns), key=str.casefold)
        if missing:
            raise PITContractError(f"PIT reference dataset is missing columns: {name}={missing}")
        if frame.empty:
            raise PITContractError(f"required PIT reference dataset is empty: {name}")
        out = frame.loc[:, ["trade_date", "available_at", *value_columns]].copy()
        out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
        out["available_at"] = pd.to_datetime(out["available_at"], errors="coerce", utc=True).dt.tz_convert(None).dt.normalize()
        if out[["trade_date", "available_at"]].isna().any().any():
            raise PITContractError(f"PIT reference dataset contains invalid dates: {name}")
        if out["available_at"].gt(out["trade_date"]).any():
            raise PITContractError(f"PIT reference available_at must be <= trade_date: {name}")
        if out.duplicated(subset=["trade_date", "available_at"], keep=False).any():
            raise PITContractError(f"PIT reference dataset contains duplicate date keys: {name}")
        return out.sort_values(["trade_date", "available_at"], kind="mergesort").reset_index(drop=True)

    def strategy_data_inputs(self, advanced: Any) -> Any:
        auxiliary = {
            spec.dataset: self.load_dataset(spec.dataset, spec=spec.to_dict())
            for spec in getattr(advanced, "auxiliary_data", ())
        }
        datasets = self.manifest.get("datasets")
        if not isinstance(datasets, Mapping):
            raise PITContractError("PIT snapshot datasets must be an object")
        references: dict[str, pd.DataFrame] = {}
        for spec in getattr(advanced, "reference_series", ()):
            selected = next(
                (
                    raw_name
                    for raw_name in datasets
                    if str(raw_name).casefold() in {spec.symbol.casefold(), spec.name.casefold()}
                ),
                None,
            )
            if selected is None:
                raise PITContractError(f"PIT reference dataset was not supplied: {spec.symbol}")
            references[spec.symbol.strip().upper()] = self.load_reference_dataset(
                str(selected),
                fields=spec.fields,
            )
        # The strategy layer normalizes this mapping into its typed input
        # container. Keeping the data owner independent avoids a data ->
        # strategy import cycle and preserves the layer boundary contract.
        return {"auxiliary": auxiliary, "references": references}

    def provider(
        self,
        name: str,
        *,
        spec: PITDatasetSpec | Mapping[str, Any] | None = None,
    ) -> PITDataProvider:
        entry = self.dataset_entry(name)
        frame = self.load_dataset(name, spec=spec)
        parsed = _resolved_spec(name, entry, spec, frame)
        return PITDataProvider(
            frame,
            spec=parsed,
            source=f"pit.{name}",
            snapshot_identity=self.identity,
        )

    def _provider(self, name: str, provider_type: type[PITDataProvider]) -> PITDataProvider:
        entry = self.dataset_entry(name)
        frame = self.load_dataset(name)
        return provider_type(
            frame,
            spec={
                "name": name,
                "key_columns": entry.get("key_columns", ("stock_code",)),
                "value_columns": entry.get("value_columns", entry.get("fields", ())),
                "required": entry.get("required", True),
            },
            source=f"pit.{name}",
            snapshot_identity=self.identity,
        )

    def universe_provider(self, *, name: str = "universe") -> UniverseProvider:
        return self._provider(name, UniverseProvider)  # type: ignore[return-value]

    def industry_provider(self, *, name: str = "industry") -> IndustryProvider:
        return self._provider(name, IndustryProvider)  # type: ignore[return-value]

    def corporate_action_provider(self, *, name: str = "corporate_actions") -> CorporateActionProvider:
        return self._provider(name, CorporateActionProvider)  # type: ignore[return-value]


def load_pit_snapshot(
    root: str | Path,
    *,
    snapshot_id: str = "",
    expected_version: str = "",
    verify_content: bool = True,
) -> PitSnapshot:
    return PitSnapshot.open(
        root,
        snapshot_id=snapshot_id,
        expected_version=expected_version,
        verify_content=verify_content,
    )


def configured_pit_snapshot(cfg: Any | None) -> PitSnapshot | None:
    identity = pit_snapshot_identity_from_config(cfg, verify_content=True)
    if identity is None:
        return None
    return PitSnapshot.open(
        identity["manifest_path"],
        snapshot_id=str(identity.get("snapshot_id") or ""),
        expected_version=str(identity.get("version") or ""),
        verify_content=True,
    )


def join_pit_frame(
    panel: pd.DataFrame,
    frame: pd.DataFrame,
    *,
    spec: PITDatasetSpec | Mapping[str, Any],
    source: str = "pit",
    available_at_output_col: str = "",
) -> pd.DataFrame:
    return PITDataProvider(frame, spec=spec, source=source).join_panel(
        panel,
        available_at_output_col=available_at_output_col,
    )


__all__ = [
    "CorporateActionProvider",
    "IndustryProvider",
    "PITDataProvider",
    "PITDatasetSpec",
    "PitSnapshot",
    "PITContractError",
    "UniverseProvider",
    "configured_pit_snapshot",
    "join_pit_frame",
    "load_pit_snapshot",
    "validate_pit_frame",
]
