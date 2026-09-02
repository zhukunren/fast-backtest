"""Validation and identity for a frozen ESWA experiment protocol."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
DATE_RE = re.compile(r"^\d{8}$")
PLACEHOLDER_RE = re.compile(r"^(?:__[^_]+__|TODO|TBD|REPLACE_ME)$", re.IGNORECASE)
REQUIRED_BUDGETS = (1, 3, 5, 10, 20)
REQUIRED_CONDITIONS = frozenset({"one_shot", "iterative", "random"})
SUPPORTED_ENGINES = frozenset({"legacy", "broker", "slot", "slot_broker", "fixed_rebalance"})
MULTIPLE_COMPARISON_METHODS = frozenset({"holm", "fdr_bh", "bonferroni", "none"})
_FILESYSTEM_IDENTITY_KEYS = frozenset({"path", "manifest_path", "dataset_base", "dataset_paths"})


class ProtocolError(ValueError):
    """Raised when a protocol cannot support an auditable experiment."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)


def stable_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def stable_input_identity(value: Any) -> Any:
    """Remove host-specific filesystem paths from persisted input identity."""
    if isinstance(value, Mapping):
        return {
            str(key): stable_input_identity(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
            if str(key).casefold() not in _FILESYSTEM_IDENTITY_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [stable_input_identity(item) for item in value]
    return value


def _require_mapping(value: Any, *, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ProtocolError(f"{path} must be an object")
    return value


def _require_text(value: Any, *, path: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ProtocolError(f"{path} must not be blank")
    return text


def _require_sha256(value: Any, *, path: str) -> str:
    text = _require_text(value, path=path).lower()
    if not SHA256_RE.fullmatch(text):
        raise ProtocolError(f"{path} must be a 64-character SHA-256")
    return text


def _require_date(value: Any, *, path: str) -> str:
    text = _require_text(value, path=path)
    if not DATE_RE.fullmatch(text):
        raise ProtocolError(f"{path} must use YYYYMMDD")
    return text


def _find_placeholders(value: Any, *, path: str = "protocol") -> list[str]:
    if isinstance(value, Mapping):
        issues: list[str] = []
        for key, item in value.items():
            issues.extend(_find_placeholders(item, path=f"{path}.{key}"))
        return issues
    if isinstance(value, (list, tuple)):
        issues = []
        for index, item in enumerate(value):
            issues.extend(_find_placeholders(item, path=f"{path}[{index}]"))
        return issues
    if isinstance(value, str) and PLACEHOLDER_RE.fullmatch(value.strip()):
        return [path]
    return []


def _validate_windows(raw: Any) -> dict[str, dict[str, str]]:
    windows = _require_mapping(raw, path="windows")
    required = ("is", "validation", "oos")
    resolved: dict[str, dict[str, str]] = {}
    for name in required:
        item = _require_mapping(windows.get(name), path=f"windows.{name}")
        start = _require_date(item.get("start"), path=f"windows.{name}.start")
        end = _require_date(item.get("end"), path=f"windows.{name}.end")
        if start > end:
            raise ProtocolError(f"windows.{name} start must not be after end")
        resolved[name] = {"start": start, "end": end}
    if resolved["is"]["end"] >= resolved["validation"]["start"]:
        raise ProtocolError("IS and validation windows overlap")
    if resolved["validation"]["end"] >= resolved["oos"]["start"]:
        raise ProtocolError("validation and OOS windows overlap")
    return resolved


def _validate_conditions(raw: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(raw, list) or not raw:
        raise ProtocolError("conditions must be a non-empty list")
    conditions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        condition = dict(_require_mapping(item, path=f"conditions[{index}]"))
        condition_id = _require_text(condition.get("id"), path=f"conditions[{index}].id")
        operator = _require_text(condition.get("operator"), path=f"conditions[{index}].operator")
        if condition_id in seen:
            raise ProtocolError(f"duplicate condition id: {condition_id}")
        seen.add(condition_id)
        condition["id"] = condition_id
        condition["operator"] = operator
        conditions.append(condition)
    if not REQUIRED_CONDITIONS.issubset(seen):
        missing = sorted(REQUIRED_CONDITIONS - seen, key=str.casefold)
        raise ProtocolError(f"formal conditions are missing: {missing}")
    return tuple(conditions)


def _validate_objectives(raw: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(raw, list) or not raw:
        raise ProtocolError("objectives must be a non-empty list")
    objectives: list[dict[str, Any]] = []
    seen: set[str] = set()
    primary_count = 0
    for index, item in enumerate(raw):
        objective = dict(_require_mapping(item, path=f"objectives[{index}]"))
        objective_id = _require_text(objective.get("id"), path=f"objectives[{index}].id")
        if objective_id in seen:
            raise ProtocolError(f"duplicate objective id: {objective_id}")
        seen.add(objective_id)
        _require_text(objective.get("category"), path=f"objectives[{index}].category")
        _require_text(objective.get("metric"), path=f"objectives[{index}].metric")
        operator = _require_text(objective.get("operator"), path=f"objectives[{index}].operator")
        if operator not in {">=", ">", "<=", "<", "="}:
            raise ProtocolError(f"objectives[{index}].operator is unsupported: {operator}")
        try:
            float(objective.get("target"))
            gap_scale = float(objective.get("gap_scale"))
            difficulty = float(objective.get("difficulty"))
        except (TypeError, ValueError) as exc:
            raise ProtocolError(
                f"objectives[{index}] target/gap_scale/difficulty must be numeric"
            ) from exc
        if gap_scale <= 0.0 or difficulty < 0.0:
            raise ProtocolError(f"objectives[{index}] has invalid gap_scale or difficulty")
        primary = bool(objective.get("primary", False))
        primary_count += int(primary)
        objective["id"] = objective_id
        objective["target"] = float(objective["target"])
        objective["gap_scale"] = gap_scale
        objective["difficulty"] = difficulty
        objective["primary"] = primary
        objectives.append(objective)
    if primary_count == 0:
        raise ProtocolError("at least one objective must be primary")
    return tuple(objectives)


def _validate_file_identity(raw: Any, *, path: str, required: bool) -> dict[str, Any]:
    item = dict(_require_mapping(raw, path=path))
    file_path = str(item.get("path") or "").strip()
    file_hash = str(item.get("sha256") or "").strip().lower()
    if required and not file_path:
        raise ProtocolError(f"{path}.path must be declared")
    if required:
        _require_sha256(file_hash, path=f"{path}.sha256")
    elif file_hash:
        _require_sha256(file_hash, path=f"{path}.sha256")
    item["path"] = file_path
    item["sha256"] = file_hash
    return item


def _validate_pit_snapshot(raw: Any) -> dict[str, Any]:
    item = dict(_require_mapping(raw, path="data.pit_snapshot"))
    item["root"] = _require_text(item.get("root"), path="data.pit_snapshot.root")
    item["snapshot_id"] = _require_text(item.get("snapshot_id"), path="data.pit_snapshot.snapshot_id")
    item["version"] = _require_text(item.get("version"), path="data.pit_snapshot.version")
    item["manifest_sha256"] = _require_sha256(
        item.get("manifest_sha256"), path="data.pit_snapshot.manifest_sha256"
    )
    return item


def _validate_statistics(raw: Any) -> dict[str, Any]:
    stats = dict(_require_mapping(raw, path="statistics"))
    endpoints = stats.get("primary_endpoints")
    if not isinstance(endpoints, list) or not endpoints or any(not str(item).strip() for item in endpoints):
        raise ProtocolError("statistics.primary_endpoints must be a non-empty list")
    try:
        primary_budget = int(stats.get("primary_budget"))
        alpha = float(stats.get("alpha"))
        bootstrap_reps = int(stats.get("bootstrap_reps"))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("statistics primary_budget/alpha/bootstrap_reps are invalid") from exc
    method = _require_text(stats.get("multiple_comparison"), path="statistics.multiple_comparison").lower()
    if method not in MULTIPLE_COMPARISON_METHODS:
        raise ProtocolError(f"unsupported multiple-comparison method: {method}")
    if primary_budget <= 0 or not 0.0 < alpha < 1.0 or bootstrap_reps < 100:
        raise ProtocolError("statistics contains an invalid budget, alpha, or bootstrap count")
    stats["primary_endpoints"] = [str(item).strip() for item in endpoints]
    stats["primary_budget"] = primary_budget
    stats["alpha"] = alpha
    stats["bootstrap_reps"] = bootstrap_reps
    stats["multiple_comparison"] = method
    return stats


def _validate_protocol(payload: Mapping[str, Any]) -> dict[str, Any]:
    from .protocol_validation import validate_protocol

    return validate_protocol(payload)


@dataclass(frozen=True, slots=True)
class ExperimentProtocol:
    """Normalized, hashable protocol payload used by every experiment run."""

    payload: dict[str, Any]
    protocol_sha256: str

    @property
    def role(self) -> str:
        return str(self.payload["role"])

    @property
    def protocol_id(self) -> str:
        return str(self.payload["protocol_id"])

    @property
    def experiment_id(self) -> str:
        return str(self.payload["experiment_id"])

    @property
    def budgets(self) -> tuple[int, ...]:
        return tuple(int(item) for item in self.payload["budgets"])

    @property
    def replicates(self) -> int:
        return int(self.payload["replicates"])

    def to_dict(self) -> dict[str, Any]:
        return json.loads(json.dumps(self.payload, ensure_ascii=True, sort_keys=True, default=str))


def load_protocol(path: str | Path) -> ExperimentProtocol:
    protocol_path = Path(path).expanduser().resolve()
    try:
        payload = json.loads(protocol_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProtocolError(f"failed to read protocol {protocol_path}: {exc}") from exc
    normalized = _validate_protocol(_require_mapping(payload, path="protocol"))
    return ExperimentProtocol(payload=normalized, protocol_sha256=stable_hash(normalized))


def verify_file_identity(path: str | Path, expected_sha256: str, *, label: str) -> dict[str, Any]:
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file():
        raise ProtocolError(f"{label} does not exist: {resolved}")
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    expected = _require_sha256(expected_sha256, path=f"{label}.sha256")
    if actual != expected:
        raise ProtocolError(f"{label} SHA-256 mismatch: expected={expected} actual={actual}")
    return {"path": str(resolved), "sha256": actual}


def resolve_protocol_file(protocol_path: str | Path, relative_path: str) -> Path:
    candidate = Path(relative_path)
    if candidate.is_absolute():
        return candidate.resolve()
    return (Path(protocol_path).expanduser().resolve().parent / candidate).resolve()


__all__ = [
    "ExperimentProtocol",
    "ProtocolError",
    "REQUIRED_BUDGETS",
    "canonical_json",
    "load_protocol",
    "resolve_protocol_file",
    "stable_input_identity",
    "stable_hash",
    "verify_file_identity",
]
