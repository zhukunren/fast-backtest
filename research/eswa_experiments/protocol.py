"""Validation and identity for a frozen ESWA experiment protocol."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .protocol_common import (
    REQUIRED_BUDGETS,
    ProtocolError,
    _require_mapping,
    _require_sha256,
    canonical_json,
    stable_hash,
    stable_input_identity,
)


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
