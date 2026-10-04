"""Factor-specific artifact catalog and generation payload validation."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from web.shared.generations import ArtifactSpec, GenerationError, GenerationSnapshot, GenerationStore

from .contracts import FACTOR_CLASSIFICATIONS

FACTOR_WEB_RELEASE_ID = "factor-v1-result-v1"
FACTOR_WEB_ARTIFACT_SPECS = (
    ArtifactSpec("meta.json", "factor_meta"),
    ArtifactSpec("factor_summary.json", "factor_summary"),
    ArtifactSpec("run_contract.json", "factor_run_contract"),
    ArtifactSpec("factor_metrics.json", "factor_metrics"),
    ArtifactSpec("daily_ic.json", "factor_daily_ic"),
    ArtifactSpec("layer_returns.json", "factor_layer_returns"),
    ArtifactSpec("horizon_decay.json", "factor_horizon_decay"),
    ArtifactSpec("exposure_report.json", "factor_exposure_report"),
    ArtifactSpec("causality.json", "factor_causality"),
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _require_text(payload: Mapping[str, Any], key: str, *, filename: str) -> str:
    value = str(payload.get(key) or "").strip()
    if not value:
        raise GenerationError(f"{filename} requires non-empty {key}")
    return value


def _require_sha(value: object, *, field: str, filename: str) -> str:
    selected = str(value or "").strip().casefold()
    if not _SHA256_RE.fullmatch(selected):
        raise GenerationError(f"{filename} requires 64-character {field}")
    return selected


def _require_list(payload: Mapping[str, Any], key: str, *, filename: str) -> list[Any]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise GenerationError(f"{filename}.{key} must be a list")
    return value


def _validate_evidence(evidence: object, *, filename: str) -> None:
    if not isinstance(evidence, Mapping):
        raise GenerationError(f"{filename}.evidence must be an object")
    if evidence.get("universe_mode") != "static_snapshot":
        raise GenerationError(f"{filename} only supports static_snapshot evidence")
    if evidence.get("evidence_tier") != "static_universe":
        raise GenerationError(f"{filename} evidence_tier must be static_universe")
    if evidence.get("point_in_time_universe") is not False:
        raise GenerationError(f"{filename} cannot claim point-in-time universe")
    if evidence.get("survivorship_bias_controlled") is not False:
        raise GenerationError(f"{filename} cannot claim survivorship control")


def _validate_meta(payload: Mapping[str, Any]) -> None:
    filename = "meta.json"
    if payload.get("schema_version") != "factor-web-meta-v1":
        raise GenerationError("meta.json schema_version is unsupported")
    if payload.get("status") != "completed":
        raise GenerationError("only completed factor generations can be published")
    _require_sha(payload.get("run_contract_hash"), field="run_contract_hash", filename=filename)
    _require_sha(payload.get("factor_definition_hash"), field="factor_definition_hash", filename=filename)
    identity = payload.get("source_identity")
    if not isinstance(identity, Mapping):
        raise GenerationError("meta.json.source_identity must be an object")
    for key in ("factor_sha256", "config_sha256", "config_canonical_hash", "description_sha256"):
        _require_sha(identity.get(key), field=f"source_identity.{key}", filename=filename)


def _validate_summary(payload: Mapping[str, Any]) -> None:
    if payload.get("schema_version") != "factor-summary-v1":
        raise GenerationError("factor_summary.json schema_version is unsupported")
    classification = _require_text(payload, "classification", filename="factor_summary.json")
    if classification not in FACTOR_CLASSIFICATIONS:
        raise GenerationError("factor_summary.json classification is unsupported")
    _validate_evidence(payload.get("evidence"), filename="factor_summary.json")
    _require_list(payload, "metrics", filename="factor_summary.json")


def _validate_run_contract(payload: Mapping[str, Any]) -> None:
    _require_text(payload, "dataset_id", filename="run_contract.json")
    _require_sha(payload.get("config_canonical_hash"), field="config_canonical_hash", filename="run_contract.json")
    horizons = _require_list(payload, "horizons", filename="run_contract.json")
    if not horizons or any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in horizons):
        raise GenerationError("run_contract.json horizons must contain positive integers")
    if not isinstance(payload.get("quantiles"), int) or int(payload["quantiles"]) < 2:
        raise GenerationError("run_contract.json quantiles must be at least 2")
    universe = payload.get("universe")
    _validate_evidence(universe, filename="run_contract.json")


def _validate_records(payload: Mapping[str, Any], *, filename: str, schema: str, key: str) -> None:
    if payload.get("schema_version") != schema:
        raise GenerationError(f"{filename} schema_version is unsupported")
    records = _require_list(payload, key, filename=filename)
    if len(records) > 100_000:
        raise GenerationError(f"{filename} exceeds bounded Web projection size")


def _validate_positive_horizon(value: object, *, field: str, filename: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GenerationError(f"{filename}.{field} must be a positive integer")


def _validate_layer_analysis(value: object) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise GenerationError("layer_returns.json.analysis must be an object")
    if value.get("schema_version") != "factor-layer-analysis-v1":
        raise GenerationError("layer_returns.json.analysis schema_version is unsupported")
    horizons = _require_list(value, "horizons", filename="layer_returns.json.analysis")
    if len(horizons) > 100:
        raise GenerationError("layer_returns.json.analysis exceeds bounded horizon count")
    for item in horizons:
        if not isinstance(item, Mapping):
            raise GenerationError("layer_returns.json.analysis.horizons must contain objects")
        _validate_positive_horizon(
            item.get("horizon"), field="analysis.horizons.horizon", filename="layer_returns.json"
        )
        if not isinstance(item.get("layers"), list):
            raise GenerationError("layer_returns.json.analysis horizon requires layers")


def _validate_horizon_decay(payload: Mapping[str, Any]) -> None:
    _validate_records(payload, filename="horizon_decay.json", schema="factor-horizon-decay-v1", key="metrics")
    if "horizons" in payload:
        horizons = _require_list(payload, "horizons", filename="horizon_decay.json")
        if len(horizons) > 100:
            raise GenerationError("horizon_decay.json exceeds bounded horizon count")
        for item in horizons:
            if not isinstance(item, Mapping):
                raise GenerationError("horizon_decay.json.horizons must contain objects")
            _validate_positive_horizon(item.get("horizon"), field="horizons.horizon", filename="horizon_decay.json")
    if "summary" in payload and not isinstance(payload["summary"], Mapping):
        raise GenerationError("horizon_decay.json.summary must be an object")


def _validate_exposure_report(payload: Mapping[str, Any]) -> None:
    if payload.get("schema_version") != "factor-exposure-report-v1":
        raise GenerationError("exposure_report.json schema_version is unsupported")
    _require_text(payload, "status", filename="exposure_report.json")
    if "summary" in payload and not isinstance(payload["summary"], Mapping):
        raise GenerationError("exposure_report.json.summary must be an object")
    for key in ("exposures", "daily"):
        if key in payload:
            records = _require_list(payload, key, filename="exposure_report.json")
            if len(records) > 100_000 or any(not isinstance(item, Mapping) for item in records):
                raise GenerationError(f"exposure_report.json.{key} must be a bounded object list")


def validate_factor_artifact(spec: ArtifactSpec, payload: Mapping[str, Any]) -> None:
    filename = spec.filename
    if filename == "meta.json":
        _validate_meta(payload)
    elif filename == "factor_summary.json":
        _validate_summary(payload)
    elif filename == "run_contract.json":
        _validate_run_contract(payload)
    elif filename == "factor_metrics.json":
        _validate_records(payload, filename=filename, schema="factor-metrics-v1", key="metrics")
    elif filename == "daily_ic.json":
        _validate_records(payload, filename=filename, schema="factor-daily-ic-v1", key="records")
    elif filename == "layer_returns.json":
        _validate_records(payload, filename=filename, schema="factor-layer-returns-v1", key="records")
        _validate_layer_analysis(payload.get("analysis"))
    elif filename == "horizon_decay.json":
        _validate_horizon_decay(payload)
    elif filename == "exposure_report.json":
        _validate_exposure_report(payload)
    elif filename == "causality.json":
        if payload.get("schema_version") != "factor-causality-v1" or payload.get("status") != "passed":
            raise GenerationError("causality.json must contain a passed factor-causality-v1 result")
    else:
        raise GenerationError(f"unsupported factor artifact: {filename}")


class FactorGenerationStore:
    def __init__(self, factor_dir: str | Path) -> None:
        self._store = GenerationStore(
            factor_dir,
            release_id=FACTOR_WEB_RELEASE_ID,
            artifact_specs=FACTOR_WEB_ARTIFACT_SPECS,
            payload_validator=validate_factor_artifact,
        )

    @property
    def current_pointer_path(self) -> Path:
        return self._store.current_pointer_path

    def publish(self, generation_id: str, source_dir: str | Path, *, activate: bool = True) -> GenerationSnapshot:
        return self._store.publish(generation_id, source_dir, activate=activate)

    def resolve(self, generation_id: str) -> GenerationSnapshot:
        return self._store.resolve(generation_id)

    def resolve_current(self) -> GenerationSnapshot:
        return self._store.resolve_current()

    def activate(self, generation_id: str) -> GenerationSnapshot:
        return self._store.activate(generation_id)

    def latest_attempt(self) -> dict[str, Any] | None:
        return self._store.latest_attempt()

    def list_ready(self) -> tuple[str, ...]:
        return self._store.list_ready()


def read_factor_artifact(snapshot: GenerationSnapshot, filename: str) -> dict[str, Any]:
    path = snapshot.artifact_path(filename)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise GenerationError(f"cannot read factor artifact {filename}: {exc}") from exc
    if not isinstance(payload, dict):
        raise GenerationError(f"factor artifact must be an object: {filename}")
    return payload


__all__ = [
    "FACTOR_WEB_ARTIFACT_SPECS",
    "FACTOR_WEB_RELEASE_ID",
    "FactorGenerationStore",
    "read_factor_artifact",
    "validate_factor_artifact",
]
