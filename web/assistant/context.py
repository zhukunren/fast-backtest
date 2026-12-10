"""Freeze one strategy definition and generation outside the agent's writable area."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict
from pathlib import Path

from backtest.artifacts import ArtifactGenerationError
from config import get_config
from core.frames.pit_identity import PitIdentityError, pit_snapshot_from_root
from web.cache.generation import WEB_CACHE_ARTIFACT_SPECS, resolve_current_web_cache, resolve_web_cache_generation
from web.domains.codex.execution.agent_workspace import read_task_file
from web.library.metadata import _parse_strategy_config, _resolve_library_strategy_file
from web.library.metadata_contract import read_strategy_description_manifest
from web.research.history import generation_summary
from web.runs.config import _LIBRARY_OVERRIDE_KEYS

ROOT = Path(__file__).resolve().parents[2]
MAX_CONTEXT_BYTES = 64 * 1024**2
PRIVATE_KEY = re.compile(r"password|passwd|secret|token|credential|api.?key|access.?key|dsn", re.I)
FINANCIAL_SECTIONS = ("backtest", "portfolio", "transaction_cost", "trade_constraints", "fixed_rebalance", "run")
PIT_KEYS = ("panel.pit_snapshot_root", "panel.pit_snapshot_id", "panel.pit_snapshot_version")


def assistant_root() -> Path:
    default = Path.home() / ".local/share/fast-backtest/strategy-assistant"
    root = Path(os.environ.get("WEB_STRATEGY_ASSISTANT_ROOT") or default).resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    return root


def clean(value):
    if isinstance(value, dict):
        return {key: clean(item) for key, item in sorted(value.items()) if not PRIVATE_KEY.search(key)}
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def _execution_values(config: dict) -> dict:
    return {
        f"{section}.{key}": value
        for section, fields in sorted(config.items())
        if isinstance(fields, dict)
        for key, value in fields.items()
        if f"{section}.{key}" in _LIBRARY_OVERRIDE_KEYS and section != "strategy" and not PRIVATE_KEY.search(key)
    }


def _recorded_pit(meta: dict) -> dict:
    identity = meta.get("evaluation_identity") or {}
    data_identity = identity.get("data_identity") or meta.get("data_identity") or {}
    return data_identity.get("pit_snapshot") or meta.get("pit_snapshot") or {}


def captured_config(meta: dict, configured: dict) -> dict:
    # Freeze defaults now as well, so subsequent service configuration edits
    # cannot change a definition-only conversation's diagnostic execution.
    values = _execution_values(asdict(get_config()))
    values.update({key: value for key, value in configured.items() if key in _LIBRARY_OVERRIDE_KEYS})
    values.pop("strategy.module", None)
    current_pit_root = values.get(PIT_KEYS[0], "")
    if meta:
        # The resolved identity intentionally omits PIT paths. Recover them
        # from the recorded config, never silently inherit today's selection.
        values.update(dict.fromkeys(PIT_KEYS, ""))
        saved = ((meta.get("cache_config") or {}).get("static") or {}).get("strategy_overrides") or {}
        values.update({key: value for key, value in saved.items() if key in _LIBRARY_OVERRIDE_KEYS})
        values.update(_execution_values(meta.get("config") or {}))
        values.update(_execution_values((meta.get("evaluation_identity") or {}).get("resolved_config") or {}))
        recorded_pit = _recorded_pit(meta)
        if recorded_pit:
            # A current root is only a locator: _pin_pit_selection verifies
            # that it can resolve the historical manifest identity below.
            values[PIT_KEYS[0]] = values.get(PIT_KEYS[0]) or current_pit_root
            values[PIT_KEYS[1]] = recorded_pit["snapshot_id"]
            values[PIT_KEYS[2]] = recorded_pit["version"]
    values.pop("strategy.module", None)
    return clean(values)


def _pin_pit_selection(values: dict, meta: dict) -> str:
    root = str(values.get(PIT_KEYS[0]) or "").strip()
    expected = _recorded_pit(meta)
    if not root:
        if expected or any(values.get(key) for key in PIT_KEYS[1:]):
            raise ValueError("历史 PIT 快照缺少可验证的数据位置，请恢复该快照后新建分析")
        return ""
    path = Path(root).expanduser()
    identity = pit_snapshot_from_root(
        path if path.is_absolute() else ROOT / path,
        snapshot_id=str(values.get(PIT_KEYS[1]) or ""),
        expected_version=str(values.get(PIT_KEYS[2]) or ""),
    )
    for key in ("snapshot_id", "version", "manifest_sha256", "identity_hash"):
        if expected.get(key) and expected[key] != identity[key]:
            raise ValueError("历史 PIT 快照身份不一致，请恢复原快照后新建分析")
    values.update(
        dict(zip(PIT_KEYS, (identity["manifest_path"], identity["snapshot_id"], identity["version"]), strict=True))
    )
    return identity["identity_hash"]


def freeze_context(directory: Path, destination: Path, generation_id: str | None) -> dict:
    """No imports of strategy code, current-pointer changes, or live output reads."""
    destination.mkdir(parents=True, mode=0o700)
    context_dir = destination / "context"
    context_dir.mkdir()
    configured = _parse_strategy_config(directory / "config.ini")
    source_path = _resolve_library_strategy_file(directory, configured.get("strategy.module"))
    # The resolver has already confined a publication to its package or one canonical library module.
    if source_path:
        source_root = (
            source_path.parent if configured.get("strategy.module", "").startswith("strategy_library.") else directory
        )
        source = read_task_file(source_path, source_root, 500000)
    else:
        source = ""
    source_hash = hashlib.sha256(source.encode("utf-8")).hexdigest() if source else ""
    snapshot = None
    if generation_id:
        snapshot = resolve_web_cache_generation(directory, generation_id)
    elif generation_id is None:
        try:
            snapshot = resolve_current_web_cache(directory)
        except ArtifactGenerationError:
            pass
    summary, meta = {}, {}
    size = 0
    files = []
    if snapshot is not None:
        summary = generation_summary(snapshot)
        for filename in sorted(WEB_CACHE_ARTIFACT_SPECS):
            try:
                path = snapshot.artifact_path(filename)
            except (ArtifactGenerationError, KeyError):
                continue
            size += path.stat().st_size
            if size > MAX_CONTEXT_BYTES:
                raise ValueError("该回测结果超过助手上下文容量，请选择较小的回测版本")
            payload = json.loads(path.read_text(encoding="utf-8"))
            if filename == "meta.json":
                meta = payload
                payload = {key: payload[key] for key in ("run_id", "timestamp", "metrics", "extra") if key in payload}
            (context_dir / filename).write_text(json.dumps(clean(payload), ensure_ascii=False), encoding="utf-8")
            files.append(filename)
    description = read_strategy_description_manifest(directory, source_path)
    if source:
        (context_dir / "strategy.py").write_bytes(source.encode("utf-8"))
    if description.get("status") == "verified":
        (context_dir / "strategy_description.json").write_text(
            json.dumps(clean(description["manifest"]), ensure_ascii=False), encoding="utf-8"
        )
    recorded_hash = summary.get("source_hash") or ""
    matches = bool(source_hash and (not snapshot or recorded_hash == source_hash))
    execution_config = captured_config(meta, configured)
    pit_identity_hash, pit_error = "", ""
    try:
        pit_identity_hash = _pin_pit_selection(execution_config, meta)
    except (PitIdentityError, ValueError):
        pit_error = "无法验证本会话所需的 PIT 数据快照；可继续分析已有证据，恢复原快照后请新建分析再诊断回测。"
    # Data selectors (including optional fields and PIT snapshot identity) must
    # survive a rerun, but are not part of the public conversation projection.
    (context_dir / "run_config.json").write_text(json.dumps(execution_config, ensure_ascii=False), encoding="utf-8")
    (context_dir / "source_admission.json").write_text(
        json.dumps({"source_path": str(source_path.resolve()) if source_path else "", "source_hash": source_hash}),
        encoding="utf-8",
    )
    scope = {
        "strategy": directory.name,
        "generation_id": snapshot.generation_id if snapshot else "",
        "start": summary.get("start", ""),
        "end": summary.get("end", ""),
        "source_hash": source_hash,
        "recorded_source_hash": recorded_hash,
        "source_matches_run": matches,
        "can_backtest": matches and not pit_error,
        "pit_identity_hash": pit_identity_hash,
        "definition_only": snapshot is None,
        "files": files,
        "config": {key: value for key, value in execution_config.items() if key.split(".")[0] in FINANCIAL_SECTIONS},
        "config_origin": "recorded" if (meta.get("evaluation_identity") or {}).get("resolved_config") else "current",
        "evidence_limits": [
            "缓存未必包含每个筛选条件的逐日值；没有成交记录不能直接证明没有信号。",
            "新诊断回测使用当前引擎与当前可用行情，不能直接视为原历史版本的精确复现。",
        ],
    }
    if not matches:
        scope["evidence_limits"].append(
            "当前策略源码与历史结果未能验证一致；源码只用于解释当前定义，禁止据此复现历史。"
        )
    if pit_error:
        scope["evidence_limits"].append(pit_error)
    (context_dir / "scope.json").write_text(json.dumps(scope, ensure_ascii=False), encoding="utf-8")
    (destination / "analysis").mkdir()
    return scope
