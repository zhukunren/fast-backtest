"""Frozen Web protocol identity and staging helpers."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from tools._support.performance.build_web27_protocol_support import EXPECTED_WEB_OWNER_COUNT


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_join(root: Path, relative: str | Path) -> Path:
    root = Path(root).resolve()
    candidate = (root / Path(str(relative).replace("\\", "/"))).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"path escapes root: {relative}")
    return candidate


def load_web_protocol(path: Path) -> dict[str, Any]:
    """Load and validate the frozen Web27 replay protocol."""

    protocol_path = Path(path)
    try:
        payload = json.loads(protocol_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read Web protocol {protocol_path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("Web protocol must be a JSON object")
    if int(payload.get("schema_version", -1)) != 1:
        raise ValueError("unsupported Web protocol schema")
    owners = payload.get("owners")
    if not isinstance(owners, list) or not owners:
        raise ValueError("Web protocol must declare owners")
    seen: set[str] = set()
    for owner in owners:
        if not isinstance(owner, Mapping):
            raise ValueError("Web protocol owner must be an object")
        owner_id = str(owner.get("id") or "").strip()
        name = str(owner.get("name") or "").strip()
        if not owner_id or not name:
            raise ValueError("Web protocol owner id and name are required")
        if owner_id in seen:
            raise ValueError(f"duplicate Web protocol owner: {owner_id}")
        seen.add(owner_id)
        for side in ("baseline", "candidate"):
            record = owner.get(side)
            if not isinstance(record, Mapping):
                raise ValueError(f"owner {owner_id} is missing {side} identity")
            if not str(record.get("source_path") or "").strip():
                raise ValueError(f"owner {owner_id} is missing {side}.source_path")
            if not str(record.get("config_path") or "").strip():
                raise ValueError(f"owner {owner_id} is missing {side}.config_path")
    if payload.get("acceptance"):
        declared_count = payload.get("discovery", {}).get("owner_count")
        if len(owners) != EXPECTED_WEB_OWNER_COUNT or declared_count != EXPECTED_WEB_OWNER_COUNT:
            raise ValueError(f"formal acceptance must cover exactly {EXPECTED_WEB_OWNER_COUNT} declared owners")
    return payload


def select_web_protocol_owners(
    protocol: Mapping[str, Any], requested: Sequence[str] | None = None
) -> list[Mapping[str, Any]]:
    """Select stable owner IDs without allowing duplicates or silent omissions."""

    raw_owners = protocol.get("owners")
    if not isinstance(raw_owners, list):
        raise ValueError("Web protocol owners must be a list")
    owners = sorted(
        (owner for owner in raw_owners if isinstance(owner, Mapping)),
        key=lambda item: str(item.get("id") or item.get("name") or "").casefold(),
    )
    by_token: dict[str, Mapping[str, Any]] = {}
    for owner in owners:
        owner_id = str(owner.get("id") or "").strip()
        name = str(owner.get("name") or "").strip()
        for token in (owner_id, name, owner_id.removeprefix("web:")):
            if token:
                by_token.setdefault(token.casefold(), owner)
    if requested is None or not tuple(str(item).strip() for item in requested if str(item).strip()):
        return owners
    selected: list[Mapping[str, Any]] = []
    seen: set[str] = set()
    for raw_token in requested:
        for token in str(raw_token).split(","):
            token = token.strip()
            if not token:
                continue
            owner = by_token.get(token.casefold())
            if owner is None:
                raise ValueError(f"unknown Web protocol owner: {token}")
            owner_id = str(owner.get("id") or "")
            if owner_id in seen:
                raise ValueError(f"duplicate requested Web protocol owner: {token}")
            seen.add(owner_id)
            selected.append(owner)
    return sorted(selected, key=lambda item: str(item.get("id") or "").casefold())


def _resolve_protocol_relative_path(value: str, *, protocol_path: Path, candidate_root: Path) -> Path:
    raw = Path(str(value).replace("\\", "/"))
    if raw.is_absolute():
        return raw.resolve()
    candidate = _safe_join(candidate_root, raw)
    if candidate.exists():
        return candidate
    return _safe_join(protocol_path.parent, raw)


def _protocol_data_paths(protocol: Mapping[str, Any], protocol_path: Path, candidate_root: Path) -> dict[str, Path]:
    inputs = protocol.get("inputs")
    files = inputs.get("files") if isinstance(inputs, Mapping) else None
    if not isinstance(files, list):
        raise ValueError("Web protocol has no frozen input file list")
    paths: dict[str, Path] = {}
    for item in files:
        if not isinstance(item, Mapping):
            continue
        role = str(item.get("role") or "")
        frozen_path = str(item.get("frozen_path") or item.get("path") or "")
        if not frozen_path:
            raise ValueError("Web protocol input is missing frozen_path")
        path = _resolve_protocol_relative_path(frozen_path, protocol_path=protocol_path, candidate_root=candidate_root)
        expected = str(item.get("sha256") or "").strip()
        if not path.is_file():
            raise ValueError(f"frozen Web input is missing: {path}")
        if expected and _sha256_file(path) != expected:
            raise ValueError(f"frozen Web input hash mismatch: {path}")
        paths[role] = path
    required_roles = {"price_panel", "panel_manifest_sidecar", "stock_universe_sidecar", "trade_calendar_sidecar"}
    missing = sorted(required_roles - set(paths), key=str.casefold)
    if missing:
        raise ValueError(f"frozen Web input roles are missing: {missing}")
    input_root = paths["price_panel"].parent
    for item in protocol.get("additional_frozen_indices", ()):
        code = str(item["code"])
        path = _resolve_protocol_relative_path(item["path"], protocol_path=protocol_path, candidate_root=candidate_root)
        if not path.is_relative_to(input_root) or not path.is_file():
            raise ValueError(f"frozen Web index is outside the bound data root or missing: {code}")
        if not item.get("sha256") or _sha256_file(path) != item["sha256"]:
            raise ValueError(f"frozen Web index hash mismatch: {code}")
        role = f"index:{code}"
        if role in paths:
            raise ValueError(f"duplicate frozen Web index: {code}")
        paths[role] = path
    return paths


def _stage_web_owner(*, owner: Mapping[str, Any], side: str, source_root: Path, stage_root: Path) -> dict[str, Any]:
    name = str(owner.get("name") or "").strip()
    identity = owner.get(side)
    if not isinstance(identity, Mapping):
        raise ValueError(f"owner {name} has no {side} identity")
    source_rel = str(identity.get("source_path") or "").strip()
    config_rel = str(identity.get("config_path") or "").strip()
    source = _safe_join(source_root, source_rel)
    config = _safe_join(source_root, config_rel)
    if not config.is_file():
        config = _safe_join(source_root, Path("web") / "strategy_library" / name / "config.ini")
    if not source.is_file() or not config.is_file():
        raise ValueError(f"{side} owner source/config is missing for {name}")

    target_dir = stage_root / "web" / "strategy_library" / name
    target_dir.mkdir(parents=True, exist_ok=True)
    target_source = target_dir / source.name
    target_config = target_dir / config.name
    shutil.copy2(source, target_source)
    shutil.copy2(config, target_config)
    # The frozen input keeps its original bytes and digest. The disposable worker
    # owns a portable, self-contained copy even when the profile binds a shared module.
    from core.strategy_catalog import bind_profile_module

    description = config.parent / "strategy_description.json"
    if source.parent != config.parent:
        target_config.write_bytes(bind_profile_module(config.read_bytes(), source.name))
    if description.is_file() and source.parent != config.parent:
        manifest = json.loads(description.read_bytes())
        manifest["source"]["file"] = source.name
        (target_dir / description.name).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    elif description.is_file():
        shutil.copy2(description, target_dir / description.name)
    actual_source_sha256 = _sha256_file(source)
    actual_config_sha256 = _sha256_file(config)
    expected_source_sha256 = str(identity.get("source_sha256") or "").strip()
    expected_config_sha256 = str(identity.get("config_sha256") or "").strip()
    if expected_source_sha256 and actual_source_sha256 != expected_source_sha256:
        raise ValueError(f"{side} source hash does not match protocol for {name}")
    if expected_config_sha256 and actual_config_sha256 != expected_config_sha256:
        raise ValueError(f"{side} config hash does not match protocol for {name}")
    return {
        "side": side,
        "name": name,
        "source_root": str(source_root.resolve()),
        "source_path": str(source),
        "staged_source_path": str(target_source.resolve()),
        "config_path": str(config),
        "staged_config_path": str(target_config.resolve()),
        "expected_source_sha256": expected_source_sha256,
        "actual_source_sha256": actual_source_sha256,
        "config_sha256": actual_config_sha256,
        "protocol_source_match": (not expected_source_sha256 or actual_source_sha256 == expected_source_sha256),
    }


def verify_source_snapshot(protocol: Mapping[str, Any], side: str, source_root: Path) -> None:
    """Verify the complete frozen source closure, not only the strategy file."""
    identity = protocol.get("source", {}).get(side, {})
    path = identity.get("source_files_manifest")
    if not path:
        if protocol.get("acceptance"):
            raise ValueError(f"{side} source closure manifest is required")
        return
    manifest = Path(path)
    if _sha256_file(manifest) != identity.get("source_files_manifest_sha256"):
        raise ValueError(f"{side} source closure manifest changed")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(payload.get("files"), list) or not payload["files"]:
        raise ValueError(f"{side} source closure is empty")
    for item in payload["files"]:
        path = _safe_join(source_root, item["path"])
        if _sha256_file(path) != item["sha256"]:
            raise ValueError(f"{side} source dependency changed: {item['path']}")


def verify_measurement_driver(protocol: Mapping[str, Any], *, driver_root: Path | None = None) -> None:
    """Pin the observer/comparator independently of the product snapshots."""
    identity = protocol.get("measurement_implementation")
    if identity is None:
        return
    root = (driver_root or Path(__file__).resolve().parents[3]).resolve()
    if Path(identity["root"]).resolve() != root:
        raise ValueError("measurement driver root does not match executing driver")
    files = identity.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("measurement driver source closure is empty")
    for item in files:
        if _sha256_file(_safe_join(root, item["path"])) != item["sha256"]:
            raise ValueError("measurement driver changed: " + item["path"])
