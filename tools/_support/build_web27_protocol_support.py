"""Freeze the replay identity for all 29 active Web strategy owners.

This is an identity capture tool only.  It does not run a backtest, copy the
large panel, or mutate the frozen R0 evidence and Web generation directories.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_FREEZE_ROOT = ROOT / "output" / "tools" / "web29_isolation_20261027_v2"
EXPECTED_WEB_OWNER_COUNT = 29
PROTOCOL_SCHEMA_VERSION = 1
PROTOCOL_VERSION = "strategy-isolation-web29-single-scan-v3"

_PRICE_PANEL_FILE_ROLES = {
    "stock_basic.csv": "stock_universe_sidecar",
    "stock_daily.manifest.json": "panel_manifest_sidecar",
    "stock_daily.parquet": "price_panel",
    "trade_calendar.csv": "trade_calendar_sidecar",
}


def file_digest(path: Path) -> str:
    """Return the SHA-256 digest of a file without loading it into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON evidence {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"JSON evidence must be an object: {path}")
    return payload


def _relative_path(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return path.as_posix()


def _manifest_path(root: Path, value: Any) -> Path:
    text = str(value or "").replace("\\", "/").lstrip("/")
    if not text:
        raise ValueError("manifest entry has an empty path")
    path = (root / Path(*text.split("/"))).resolve()
    try:
        path.relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"manifest path escapes root: {value!r}") from exc
    return path


def _json_value(value: Any) -> Any:
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Mapping):
        return {
            str(key): _json_value(item) for key, item in sorted(value.items(), key=lambda item: str(item[0]).casefold())
        }
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _module_from_path(root: Path, source_path: Path) -> str:
    relative = source_path.resolve().relative_to(root.resolve())
    return ".".join(relative.with_suffix("").parts)


def _config_digest(config_path: Path) -> str:
    return file_digest(config_path)


def _read_strategy_config(config_path: Path) -> dict[str, str]:
    from web.library.metadata import _parse_strategy_config

    return dict(_parse_strategy_config(config_path))


def _load_descriptor(source_path: Path) -> dict[str, Any]:
    """Load author metadata without executing a backtest."""
    from strategies.api import load_strategy_descriptor

    try:
        descriptor = load_strategy_descriptor(str(source_path), reload_module=True)
    except Exception as exc:  # noqa: BLE001 - the protocol records the pending reason
        return {"status": "pending", "error": f"{type(exc).__name__}: {exc}"}

    requirements = getattr(descriptor, "requirements", None)
    requirements_payload = {}
    if requirements is not None and callable(getattr(requirements, "to_dict", None)):
        requirements_payload = _json_value(requirements.to_dict())
    spec = getattr(descriptor, "spec", None)
    strategy = getattr(descriptor, "strategy", None)
    meta = getattr(strategy, "STRATEGY_META", {})
    return {
        "status": "ready",
        "mode": str(getattr(strategy, "STRATEGY_META", {}).get("execution_mode", "panel")),
        "scope": str(getattr(spec, "feature_scope", "")),
        "parameters": _json_value(dict(getattr(descriptor, "parameters", {}) or {})),
        "contract_hash": str(getattr(descriptor, "contract_hash", "")),
        "requirements": requirements_payload,
        "strategy_meta_execution_mode": str(meta.get("execution_mode", "panel")),
    }


def _validate_frozen_source_files(source_manifest: Mapping[str, Any], baseline_root: Path) -> int:
    source_files = source_manifest.get("source_files")
    if not isinstance(source_files, list) or not source_files:
        raise ValueError("frozen source manifest has no source_files")
    checked_source_files = 0
    source_failures: list[str] = []
    for entry in source_files:
        if not isinstance(entry, Mapping):
            raise ValueError("source manifest contains a non-object source entry")
        path = _manifest_path(baseline_root, entry.get("path"))
        expected = str(entry.get("sha256") or "")
        if not path.is_file():
            source_failures.append(f"missing:{entry.get('path')}")
            continue
        actual = file_digest(path)
        checked_source_files += 1
        if actual != expected:
            source_failures.append(f"hash:{entry.get('path')}")
    if source_failures:
        preview = ", ".join(source_failures[:5])
        raise ValueError(f"frozen source verification failed ({len(source_failures)}): {preview}")
    return checked_source_files


def _validate_frozen_input_files(
    source_manifest: Mapping[str, Any], freeze_root: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    input_files = source_manifest.get("input_files")
    if not isinstance(input_files, list) or not input_files:
        raise ValueError("frozen source manifest has no input_files")
    frozen_inputs: list[dict[str, Any]] = []
    pending_inputs: list[dict[str, Any]] = []
    for entry in input_files:
        if not isinstance(entry, Mapping):
            raise ValueError("source manifest contains a non-object input entry")
        frozen_path = _manifest_path(freeze_root, entry.get("path"))
        expected = str(entry.get("sha256") or "")
        if not frozen_path.is_file():
            pending_inputs.append(
                {"kind": "frozen_input", "path": str(entry.get("path") or ""), "reason": "frozen copy is missing"}
            )
            continue
        actual = file_digest(frozen_path)
        if actual != expected:
            raise ValueError(f"frozen input hash mismatch: {entry.get('path')} expected={expected} actual={actual}")
        original_text = str(entry.get("original") or "")
        original_path = Path(original_text) if original_text else None
        original_status = "missing"
        original_hash = None
        if original_path is not None and original_path.is_file():
            original_hash = file_digest(original_path)
            original_status = "match" if original_hash == expected else "changed"
        if original_status != "match":
            pending_inputs.append(
                {
                    "kind": "live_input_binding",
                    "path": str(entry.get("path") or ""),
                    "reason": f"live original is {original_status}; use the frozen copy",
                    "original": original_text,
                    "frozen_sha256": expected,
                    "original_sha256": original_hash,
                }
            )
        relative_name = str(entry.get("path") or "").replace("\\", "/")
        frozen_inputs.append(
            {
                "path": relative_name,
                "sha256": expected,
                "bytes": int(entry.get("bytes") or frozen_path.stat().st_size),
                "role": entry.get("role") or _PRICE_PANEL_FILE_ROLES.get(Path(relative_name).name, "frozen_input"),
                "frozen_path": str(frozen_path.resolve()),
                "original": _relative_path(ROOT, original_path) if original_path else original_text,
                "original_status": original_status,
                "original_sha256": original_hash,
            }
        )
    return frozen_inputs, pending_inputs


def _validate_frozen_panel_sidecar(
    freeze_root: Path, frozen_inputs: list[dict[str, Any]], pending_inputs: list[dict[str, Any]]
) -> None:
    manifest_entry = next((item for item in frozen_inputs if item["path"].endswith("stock_daily.manifest.json")), None)
    panel_entry = next((item for item in frozen_inputs if item["path"].endswith("stock_daily.parquet")), None)
    if manifest_entry is None or panel_entry is None:
        pending_inputs.append(
            {
                "kind": "panel_sidecar",
                "path": "data/stock_daily.manifest.json",
                "reason": "panel and manifest are both required for replay identity",
            }
        )
    else:
        manifest_path = freeze_root / Path(*manifest_entry["path"].split("/"))
        manifest_payload = _read_json(manifest_path)
        declared_panel_hash = str(manifest_payload.get("file_sha256") or "")
        if declared_panel_hash != panel_entry["sha256"]:
            raise ValueError(
                "panel manifest does not identify the frozen parquet: "
                f"declared={declared_panel_hash} actual={panel_entry['sha256']}"
            )
        manifest_entry["declared_panel_sha256"] = declared_panel_hash


def _validate_frozen_owner_inventory(inventory: Mapping[str, Any]) -> None:
    owners = inventory.get("owners")
    if not isinstance(owners, list):
        raise ValueError("strategy inventory has no owners")
    web_owners = [item for item in owners if isinstance(item, Mapping) and item.get("kind") == "web"]
    if len(web_owners) != EXPECTED_WEB_OWNER_COUNT:
        raise ValueError(f"frozen inventory Web owner count is {len(web_owners)}, expected {EXPECTED_WEB_OWNER_COUNT}")


def _validate_frozen_evidence(freeze_root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    source_manifest_path = freeze_root / "source_and_inputs.json"
    inventory_path = freeze_root / "strategy_inventory.json"
    archive_path = freeze_root / "baseline_source.zip"
    baseline_root = freeze_root / "baseline_source"
    if not baseline_root.is_dir():
        raise ValueError(f"frozen baseline source is missing: {baseline_root}")
    source_manifest = _read_json(source_manifest_path)
    inventory = _read_json(inventory_path)
    if source_manifest.get("status") != "frozen":
        raise ValueError("source_and_inputs.json is not a frozen manifest")
    if not archive_path.is_file():
        raise ValueError(f"frozen source archive is missing: {archive_path}")
    expected_archive_hash = str(source_manifest.get("source_archive_sha256") or "")
    actual_archive_hash = file_digest(archive_path)
    if expected_archive_hash != actual_archive_hash:
        raise ValueError(
            f"frozen source archive hash mismatch: expected={expected_archive_hash} actual={actual_archive_hash}"
        )

    checked_source_files = _validate_frozen_source_files(source_manifest, baseline_root)
    frozen_inputs, pending_inputs = _validate_frozen_input_files(source_manifest, freeze_root)
    _validate_frozen_panel_sidecar(freeze_root, frozen_inputs, pending_inputs)
    _validate_frozen_owner_inventory(inventory)
    source_file_count = len(source_manifest["source_files"])
    input_file_count = len(source_manifest["input_files"])

    verification = {
        "source_manifest": _relative_path(ROOT, source_manifest_path),
        "source_manifest_sha256": file_digest(source_manifest_path),
        "strategy_inventory": _relative_path(ROOT, inventory_path),
        "strategy_inventory_sha256": file_digest(inventory_path),
        "source_archive": _relative_path(ROOT, archive_path),
        "source_archive_sha256": actual_archive_hash,
        "baseline_source_root": _relative_path(ROOT, baseline_root),
        "source_files_declared": source_file_count,
        "source_files_verified": checked_source_files,
        "input_files_declared": input_file_count,
        "input_files_verified": len(frozen_inputs),
        "pending_inputs": pending_inputs,
    }
    return (
        source_manifest,
        inventory,
        {
            "baseline_root": baseline_root,
            "inputs": frozen_inputs,
            "pending_inputs": pending_inputs,
            "verification": verification,
        },
    )


def _effective_window(config: Mapping[str, Any]) -> dict[str, str]:
    from web.library.metadata import _resolve_effective_backtest_window

    return dict(_resolve_effective_backtest_window(dict(config)))


def _resolved_config(
    base_config: Any, local_config: Mapping[str, str], *, output_root: Path, effective_window: Mapping[str, str]
) -> dict[str, Any]:
    from web.library.evaluation_identity import _resolved_execution_config
    from web.runs.config import build_library_run_overrides

    overrides = build_library_run_overrides(
        dict(local_config), output_root=output_root, date_overrides=dict(effective_window)
    )
    resolved = _resolved_execution_config(base_config, overrides)
    semantic_overrides = {key: _json_value(value) for key, value in overrides.items() if not key.startswith("paths.")}
    if "strategy.module" in semantic_overrides:
        semantic_overrides["strategy.module"] = "<owner-source>"
    return {
        "local_config": dict(sorted(local_config.items(), key=lambda item: item[0].casefold())),
        "semantic_overrides": semantic_overrides,
        "resolved_config": resolved,
    }


def _owner_record(
    *,
    owner_name: str,
    baseline_root: Path,
    candidate_root: Path,
    baseline_owner: Mapping[str, Any],
    candidate_dir: Path,
    output_dir: Path,
    base_config: Any,
    pending_inputs: list[dict[str, Any]],
    window_cache: dict[tuple[str, str], dict[str, str]],
) -> dict[str, Any]:
    owner_id = f"web:{owner_name}"
    baseline_source_rel = str(baseline_owner.get("source_path") or "").replace("\\", "/")
    baseline_source = _manifest_path(baseline_root, baseline_source_rel)
    baseline_config = (
        _manifest_path(baseline_root, str(baseline_owner["config_path"]))
        if baseline_owner.get("config_path")
        else baseline_source.parent / "config.ini"
    )
    candidate_config = candidate_dir / "config.ini"
    if not baseline_config.is_file():
        raise ValueError(f"frozen Web config is missing: {baseline_config}")
    if not candidate_config.is_file():
        raise ValueError(f"candidate Web config is missing: {candidate_config}")

    candidate_local_config = _read_strategy_config(candidate_config)
    baseline_local_config = _read_strategy_config(baseline_config)
    candidate_module_path: Path | None = None
    try:
        from core.strategy_catalog import resolve_profile_source

        candidate_module_path = resolve_profile_source(
            candidate_dir,
            candidate_local_config.get("strategy.module", ""),
            library=candidate_root / "strategy_library",
        )
    except Exception as exc:  # noqa: BLE001 - keep the owner pending, not silently equivalent
        pending_inputs.append({"kind": "candidate_source", "owner": owner_id, "reason": str(exc)})
    if candidate_module_path is None or not candidate_module_path.is_file():
        pending_inputs.append(
            {
                "kind": "candidate_source",
                "owner": owner_id,
                "path": candidate_local_config.get("strategy.module", ""),
                "reason": "config.ini does not resolve to a local strategy file",
            }
        )
        candidate_module_text = ""
        candidate_descriptor = {"status": "pending", "error": "source file is missing"}
    else:
        candidate_module_text = _module_from_path(candidate_root, candidate_module_path)
        candidate_descriptor = _load_descriptor(candidate_module_path)
        if candidate_descriptor.get("status") != "ready":
            pending_inputs.append(
                {
                    "kind": "candidate_descriptor",
                    "owner": owner_id,
                    "path": _relative_path(ROOT, candidate_module_path),
                    "reason": candidate_descriptor.get("error", "descriptor load failed"),
                }
            )

    def window_for(local_config: Mapping[str, str]) -> dict[str, str]:
        key = (str(local_config.get("backtest.start_time", "")), str(local_config.get("backtest.end_time", "")))
        if key not in window_cache:
            window_cache[key] = _effective_window(local_config)
        return dict(window_cache[key])

    try:
        baseline_window = window_for(baseline_local_config)
        candidate_window = window_for(candidate_local_config)
    except Exception as exc:  # noqa: BLE001 - preserve the exact pending reason
        pending_inputs.append({"kind": "effective_window", "owner": owner_id, "reason": f"{type(exc).__name__}: {exc}"})
        baseline_window = {}
        candidate_window = {}

    baseline_profile = {
        "module": str(baseline_owner.get("baseline_module") or ""),
        "source_path": baseline_source_rel,
        "source_sha256": file_digest(baseline_source),
        "config_path": _relative_path(baseline_root, baseline_config),
        "config_sha256": _config_digest(baseline_config),
        "config": _resolved_config(
            base_config,
            baseline_local_config,
            output_root=output_dir / "baseline" / owner_name,
            effective_window=baseline_window,
        ),
        "effective_window": baseline_window,
        "parameters": _json_value(baseline_owner.get("parameters", {})),
        "mode": str(baseline_owner.get("mode", "")),
        "scope": str(baseline_owner.get("scope", "")),
        "contract_hash": str(baseline_owner.get("contract_hash", "")),
        "requirements": _json_value(baseline_owner.get("requirements", {})),
    }
    candidate_profile: dict[str, Any] = {
        "module": candidate_module_text,
        "configured_module": candidate_local_config.get("strategy.module", ""),
        "source_path": _relative_path(candidate_root, candidate_module_path)
        if candidate_module_path is not None
        else None,
        "source_sha256": file_digest(candidate_module_path)
        if candidate_module_path is not None and candidate_module_path.is_file()
        else None,
        "config_path": _relative_path(candidate_root, candidate_config),
        "config_sha256": _config_digest(candidate_config),
        "config": _resolved_config(
            base_config,
            candidate_local_config,
            output_root=output_dir / "candidate" / owner_name,
            effective_window=candidate_window,
        ),
        "effective_window": candidate_window,
        "descriptor": candidate_descriptor,
    }
    if baseline_window != candidate_window:
        raise ValueError(f"effective windows differ for {owner_id}")
    for field in ("semantic_overrides", "resolved_config"):
        if baseline_profile["config"][field] != candidate_profile["config"][field]:
            raise ValueError(f"semantic config differs for {owner_id}: {field}")
    return {
        "id": owner_id,
        "name": owner_name,
        "required_index_codes": list(baseline_owner.get("required_index_codes", [])),
        "baseline": baseline_profile,
        "candidate": candidate_profile,
        "comparison": {"financial_status": "NOT_MEASURED", "performance_status": "NOT_MEASURED"},
    }
