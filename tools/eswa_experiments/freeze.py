"""Immutable candidate freeze and one-claim OOS evaluation."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .protocol import ProtocolError, load_protocol, resolve_protocol_file, stable_hash
from .runner_support import _engine_overrides, _input_identity


FREEZE_SCHEMA_VERSION = 1


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _repo_scoped(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    root = Path(__file__).resolve().parents[2]
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ProtocolError(f"candidate must be inside repository: {resolved}") from exc
    return resolved


def _repo_relative(path: Path) -> str:
    root = Path(__file__).resolve().parents[2]
    return path.resolve().relative_to(root).as_posix()


def _stored_repo_path(raw: str) -> Path:
    root = Path(__file__).resolve().parents[2]
    candidate = Path(str(raw or "").strip()).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    return _repo_scoped(candidate)


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(dict(payload), ensure_ascii=True, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    temporary.replace(path)


def freeze_candidate(
    protocol_path: str | Path,
    candidate_path: str | Path,
    freeze_path: str | Path,
    *,
    candidate_id: str,
    selection_rule: str,
    selection_evidence: str = "",
) -> dict[str, Any]:
    protocol_file = Path(protocol_path).expanduser().resolve()
    protocol = load_protocol(protocol_file)
    candidate = _stored_repo_path(str(candidate_path))
    candidate_id = str(candidate_id or "").strip()
    selection_rule = str(selection_rule or "").strip()
    if not candidate_id or not selection_rule:
        raise ProtocolError("candidate_id and selection_rule are required")
    if protocol.role != "formal":
        raise ProtocolError("candidate freeze requires a formal protocol")
    if not selection_evidence:
        raise ProtocolError("formal candidate freeze requires selection evidence")
    identity, codes = _input_identity(protocol, protocol_file)
    evidence_path = ""
    evidence_sha256 = ""
    if selection_evidence:
        evidence = _stored_repo_path(selection_evidence)
        if not evidence.is_file():
            raise ProtocolError(f"selection evidence does not exist: {evidence}")
        evidence_path = _repo_relative(evidence)
        evidence_sha256 = _sha256_file(evidence)
        evidence_rows: list[dict[str, Any]] = []
        for raw in evidence.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                evidence_rows.append(item)
        candidate_hash = _sha256_file(candidate)
        linked = any(
            str(item.get("protocol_sha256") or "") == protocol.protocol_sha256
            and str(item.get("best_candidate_source_sha256") or item.get("candidate_sha256") or "") == candidate_hash
            for item in evidence_rows
        )
        if not linked:
            raise ProtocolError("selection evidence does not link the frozen candidate and protocol")
    candidate_hash = _sha256_file(candidate)
    payload = {
        "schema_version": FREEZE_SCHEMA_VERSION,
        "status": "frozen",
        "candidate_id": candidate_id,
        "candidate_path": _repo_relative(candidate),
        "candidate_sha256": candidate_hash,
        "protocol_id": protocol.protocol_id,
        "experiment_id": protocol.experiment_id,
        "protocol_sha256": protocol.protocol_sha256,
        "selection_rule": selection_rule,
        "selection_evidence": evidence_path,
        "selection_evidence_sha256": evidence_sha256,
        "data_identity": identity["stable_identity"],
        "data_identity_sha256": identity["stable_identity_sha256"],
        "universe_count": len(codes),
        "windows": protocol.payload["windows"],
        "engine": protocol.payload["engine"],
        "frozen_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    _write_json(Path(freeze_path).expanduser().resolve(), payload)
    return payload


def _load_freeze(path: str | Path) -> dict[str, Any]:
    freeze_path = Path(path).expanduser().resolve()
    try:
        payload = json.loads(freeze_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProtocolError(f"invalid freeze manifest: {freeze_path}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("status") != "frozen":
        raise ProtocolError("freeze manifest must be an object with status=frozen")
    return payload


def run_frozen_oos(
    protocol_path: str | Path,
    freeze_path: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    protocol_file = Path(protocol_path).expanduser().resolve()
    protocol = load_protocol(protocol_file)
    freeze = _load_freeze(freeze_path)
    if freeze.get("protocol_sha256") != protocol.protocol_sha256:
        raise ProtocolError("freeze manifest protocol hash does not match protocol")
    candidate = _stored_repo_path(str(freeze.get("candidate_path") or ""))
    actual_hash = _sha256_file(candidate)
    if actual_hash != str(freeze.get("candidate_sha256") or ""):
        raise ProtocolError("frozen candidate source hash changed after freeze")
    evidence_path = str(freeze.get("selection_evidence") or "").strip()
    evidence_hash = str(freeze.get("selection_evidence_sha256") or "").strip()
    if not evidence_path or not evidence_hash:
        raise ProtocolError("freeze manifest has no selection evidence identity")
    evidence = _stored_repo_path(evidence_path)
    if not evidence.is_file() or _sha256_file(evidence) != evidence_hash:
        raise ProtocolError("selection evidence changed after freeze")
    output = Path(output_dir).expanduser().resolve()
    claim_path = output / "oos_claim.json"
    if claim_path.exists():
        raise ProtocolError(f"OOS claim already exists: {claim_path}")
    identity, codes = _input_identity(protocol, protocol_file)
    current_stable_identity = identity.get("stable_identity")
    if not isinstance(current_stable_identity, Mapping):
        raise ProtocolError("current input identity is missing stable identity")
    if current_stable_identity != freeze.get("data_identity"):
        raise ProtocolError("data or universe identity changed after freeze")
    if stable_hash(current_stable_identity) != str(freeze.get("data_identity_sha256") or ""):
        raise ProtocolError("freeze data identity digest does not match current inputs")
    claim = {
        "schema_version": FREEZE_SCHEMA_VERSION,
        "status": "claimed",
        "candidate_id": freeze["candidate_id"],
        "candidate_sha256": actual_hash,
        "protocol_sha256": protocol.protocol_sha256,
        "claimed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    _write_json(claim_path, claim)
    try:
        from tools.agent_strategy_backtest import run_agent_strategy_backtest

        window = protocol.payload["windows"]["oos"]
        result = run_agent_strategy_backtest(
            module_or_path=str(candidate),
            start_time=window["start"],
            end_time=window["end"],
            output_dir=output,
            panel_source="parquet",
            panel_path=str(resolve_protocol_file(protocol_file, protocol.payload["data"]["panel"]["path"])),
            profile_timing=True,
            allow_outside_generated=True,
            extra_overrides=_engine_overrides(protocol),
            stock_code_list=codes,
        )
        payload = {
            "status": "completed" if result.get("ok") else "invalid",
            "candidate_id": freeze["candidate_id"],
            "candidate_sha256": actual_hash,
            "protocol_sha256": protocol.protocol_sha256,
            "input_identity": identity,
            "result": result,
        }
    except Exception as exc:
        payload = {
            "status": "failed",
            "candidate_id": freeze["candidate_id"],
            "candidate_sha256": actual_hash,
            "protocol_sha256": protocol.protocol_sha256,
            "input_identity": identity,
            "reason": str(exc),
        }
    _write_json(output / "oos_result.json", payload)
    return payload


__all__ = ["FREEZE_SCHEMA_VERSION", "freeze_candidate", "run_frozen_oos"]
