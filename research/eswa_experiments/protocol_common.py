"""Shared constants and primitive validators for ESWA protocol modules."""

from __future__ import annotations

import hashlib
import json
import re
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
