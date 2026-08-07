from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.agent_runtime.runtime import load_run_pack, module_to_path


PASS_LIKE_DECISIONS = frozenset({"pass", "approved", "promote"})
PASS_LIKE_EVIDENCE = frozenset({"pass", "passed", "ok", "done", "completed"})
FAIL_LIKE_EVIDENCE = frozenset({"fail", "failed", "reject", "rejected"})
TARGET_MODULES = {
    "validated": "strategy_library.validated",
    "builtin": "strategy_library.builtin",
}
EVIDENCE_SPECS = {
    "smoke": {
        "label": "offline smoke",
        "default_required": True,
        "recommended_command": "python -m integrations.agent_runtime.cli offline-smoke --pack --record-memory",
    },
    "topn_slice": {
        "label": "topn slice",
        "default_required": False,
        "recommended_command": "python tools/check_topn_slice.py --date 2025-05-16 --top 10",
    },
    "regression": {
        "label": "curated regression",
        "default_required": False,
        "recommended_command": "python tools/run_curated_regression.py --group integration",
    },
}
EVIDENCE_ALIASES = {
    "offline_smoke": "smoke",
    "smoke": "smoke",
    "slice": "topn_slice",
    "topn": "topn_slice",
    "topn_slice": "topn_slice",
    "regression": "regression",
}
OFFLINE_SMOKE_COMMANDS = frozenset({"offline-smoke", "run_offline_smoke"})
OFFLINE_SMOKE_MODULE = "strategy_library.builtin.offline_smoke"
DEFAULT_EVIDENCE_FILE_MATCHERS = {
    "topn_slice": ("topn", "slice"),
    "regression": ("regression",),
}


def _normalize_target(target: str) -> str:
    value = str(target or "validated").strip().lower()
    if value in {"validated", "strategy_library.validated"}:
        return "validated"
    if value in {"builtin", "strategy_library.builtin"}:
        return "builtin"
    supported = ", ".join(sorted(TARGET_MODULES))
    raise ValueError(f"unsupported promotion target: {target!r}; expected one of: {supported}")


def _tier_dir(name: str) -> Path:
    return ROOT / "strategy_library" / name


def _path_is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _path_scope(path: Path | None) -> str:
    if path is None:
        return "unknown"
    if _path_is_within(path, _tier_dir("generated")):
        return "generated"
    if _path_is_within(path, _tier_dir("validated")):
        return "validated"
    if _path_is_within(path, _tier_dir("builtin")):
        return "builtin"
    if _path_is_within(path, ROOT):
        return "repo"
    return "external"


def _target_module_name(*, target: str, file_stem: str) -> str:
    return f"{TARGET_MODULES[target]}.{file_stem}"


def _normalize_evidence_name(name: str) -> str:
    normalized = str(name or "").strip().lower().replace("-", "_")
    resolved = EVIDENCE_ALIASES.get(normalized)
    if resolved is None:
        supported = ", ".join(sorted(EVIDENCE_SPECS))
        raise ValueError(f"unsupported evidence name: {name!r}; expected one of: {supported}")
    return resolved


def _normalize_evidence_status(value: Any) -> str:
    status = str(value or "").strip().lower().replace("-", "_").replace("/", "_")
    if not status:
        return "not_provided"
    if status in PASS_LIKE_EVIDENCE:
        return "pass"
    if status in FAIL_LIKE_EVIDENCE:
        return "fail"
    if status in {"not_run", "not_started", "missing", "not_provided"}:
        return "not_provided"
    if status in {"na", "n_a", "not_applicable", "skip", "skipped"}:
        return "not_applicable"
    if status in {"review", "manual_review", "dry_run", "planned"}:
        return "review"
    return "invalid"


def _resolve_repo_path(path_like: str | Path | None, *, default: Path) -> Path:
    raw_value = str(path_like or "").strip()
    if not raw_value:
        return default.resolve()
    path = Path(raw_value)
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    if _path_is_within(resolved, ROOT):
        return resolved.relative_to(ROOT.resolve()).as_posix()
    return str(resolved)


def _sorted_child_paths(root: Path) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    return sorted(root.iterdir(), key=lambda item: item.name.casefold())


def _normalize_evidence_ref_mapping(items: dict[str, Any] | None) -> dict[str, str]:
    payload: dict[str, str] = {}
    for raw_name, raw_value in (items or {}).items():
        name = _normalize_evidence_name(str(raw_name))
        payload[name] = str(raw_value or "").strip()
    return payload


def _normalize_evidence_name_set(items: dict[str, Any] | None) -> set[str]:
    names: set[str] = set()
    for raw_name in (items or {}).keys():
        names.add(_normalize_evidence_name(str(raw_name)))
    return names


def _matches_default_evidence_file(name: str, path: Path) -> bool:
    if not path.is_file() or path.suffix.casefold() != ".json":
        return False
    tokens = DEFAULT_EVIDENCE_FILE_MATCHERS.get(name)
    if not tokens:
        return False
    lowered = path.name.casefold()
    return all(token in lowered for token in tokens)


def _candidate_default_smoke_evidence_refs(
    *,
    runs_root: str | Path | None = None,
) -> list[dict[str, str]]:
    root = _resolve_repo_path(runs_root, default=ROOT / "output" / "agent_runs")
    candidates: list[dict[str, str]] = []
    for run_dir in reversed([path for path in _sorted_child_paths(root) if path.is_dir()]):
        try:
            pack = load_run_pack(run_dir)
        except Exception:
            continue
        snapshot = pack.get("snapshot")
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        request = snapshot.get("request")
        request = request if isinstance(request, dict) else {}
        command = str(request.get("command") or "").strip().lower()
        module = str(snapshot.get("module") or "").strip()
        if command not in OFFLINE_SMOKE_COMMANDS and module != OFFLINE_SMOKE_MODULE:
            continue
        run_id = str(snapshot.get("run_id") or "").strip()
        run_target = run_id or str(run_dir)
        candidates.append(
            {
                "ref": f"run:{run_target}",
                "origin": "auto_discovered",
                "note": f"auto-discovered from {_display_path(run_dir)}",
            }
        )
    return candidates


def _candidate_default_file_evidence_refs(name: str) -> list[dict[str, str]]:
    evidence_root = ROOT / "output" / "agent_evidence"
    candidates: list[dict[str, str]] = []
    for path in reversed(_sorted_child_paths(evidence_root)):
        if not _matches_default_evidence_file(name, path):
            continue
        candidates.append(
            {
                "ref": f"file:{_display_path(path)}",
                "origin": "auto_discovered",
                "note": f"auto-discovered from {_display_path(path)}",
            }
        )
    return candidates


def _discover_default_evidence_refs(
    *,
    manual_evidence: dict[str, Any] | None,
    evidence_refs: dict[str, str] | None,
    runs_root: str | Path | None = None,
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, Any]]]:
    manual_names = _normalize_evidence_name_set(manual_evidence)
    explicit_refs = _normalize_evidence_ref_mapping(evidence_refs)
    discovered: dict[str, dict[str, str]] = {}
    issues: dict[str, dict[str, Any]] = {}

    for name in sorted(EVIDENCE_SPECS, key=str.casefold):
        if name in manual_names or name in explicit_refs:
            continue
        if name == "smoke":
            candidates = _candidate_default_smoke_evidence_refs(runs_root=runs_root)
        else:
            candidates = _candidate_default_file_evidence_refs(name)
        if not candidates:
            continue
        if len(candidates) == 1:
            discovered[name] = candidates[0]
            continue
        issues[name] = {
            "status": "ambiguous",
            "candidate_count": len(candidates),
            "candidate_refs": [str(item.get("ref") or "") for item in candidates],
            "note": f"multiple default {name} artifacts matched; provide an explicit evidence ref to disambiguate",
        }
    return discovered, issues


def parse_evidence_items(items: list[str]) -> dict[str, str]:
    payload: dict[str, str] = {}
    for item in items:
        name, separator, raw_status = str(item).partition("=")
        if not separator:
            raise ValueError(f"evidence must use name=status form: {item!r}")
        normalized_name = _normalize_evidence_name(name)
        payload[normalized_name] = str(raw_status or "").strip()
    return payload


def parse_evidence_ref_items(items: list[str]) -> dict[str, str]:
    payload: dict[str, str] = {}
    for item in items:
        name, separator, raw_ref = str(item).partition("=")
        if not separator:
            raise ValueError(f"evidence-ref must use name=ref form: {item!r}")
        normalized_name = _normalize_evidence_name(name)
        payload[normalized_name] = str(raw_ref or "").strip()
    return payload


def _parse_evidence_ref(value: str) -> tuple[str, str]:
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("evidence ref cannot be blank")
    lowered = raw.lower()
    if lowered.startswith("run:"):
        return "run", raw[4:].strip()
    if lowered.startswith("file:"):
        return "file", raw[5:].strip()
    if any(token in raw for token in ("\\", "/", ".json", ".txt", ".log", ".xml", ".md")):
        return "file", raw
    return "run", raw


def _read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _read_json_file(path: Path) -> Any:
    return json.loads(_read_text_file(path))


def _infer_status_from_pytest_text(text: str) -> str:
    failed_match = re.search(r"(?P<count>\d+)\s+failed", text, flags=re.IGNORECASE)
    if failed_match and int(failed_match.group("count")) > 0:
        return "fail"
    error_match = re.search(r"(?P<count>\d+)\s+errors?", text, flags=re.IGNORECASE)
    if error_match and int(error_match.group("count")) > 0:
        return "fail"
    passed_match = re.search(r"(?P<count>\d+)\s+passed", text, flags=re.IGNORECASE)
    if passed_match and int(passed_match.group("count")) > 0:
        return "pass"
    return "review"


def _infer_status_from_text(name: str, text: str) -> str:
    if name == "topn_slice":
        complete_match = re.search(
            r"TopN complete.*rows=(?P<rows>\d+)\s+top=(?P<top>\d+)",
            text,
            flags=re.IGNORECASE,
        )
        if complete_match:
            return (
                "pass"
                if int(complete_match.group("rows")) >= int(complete_match.group("top")) > 0
                else "fail"
            )
        if "TopN missing" in text or "TopN incomplete" in text:
            return "fail"
        return "review"
    if name == "regression":
        return _infer_status_from_pytest_text(text)
    if name == "smoke":
        lowered = text.lower()
        if "offline smoke passed" in lowered or "[ok]" in lowered:
            return "pass"
        if "failed" in lowered or "traceback" in lowered:
            return "fail"
        return "review"
    return "review"


def _infer_status_from_json(name: str, payload: Any) -> str:
    if isinstance(payload, dict):
        if name == "topn_slice":
            rows = payload.get("rows")
            top = payload.get("top")
            if type(rows) is int and type(top) is int:
                return (
                    "pass"
                    if rows >= top > 0
                    and payload.get("ok") is True
                    and payload.get("status") == "topn_slice_ok"
                    else "fail"
                )
            status = _normalize_evidence_status(payload.get("status"))
            if status != "invalid":
                return status
        if name == "regression":
            if isinstance(payload.get("ok"), bool):
                return "pass" if payload.get("ok") else "fail"
            status = _normalize_evidence_status(payload.get("status"))
            if status != "invalid":
                return status
        if name == "smoke":
            if isinstance(payload.get("ok"), bool):
                return "pass" if payload.get("ok") else "fail"
            status = _normalize_evidence_status(payload.get("status"))
            if status != "invalid":
                return status
        if isinstance(payload.get("ok"), bool):
            return "pass" if payload.get("ok") else "fail"
        status = _normalize_evidence_status(payload.get("status"))
        if status != "invalid":
            return status
    return "review"


def _load_evidence_from_run_pack(
    name: str,
    ref_target: str,
    *,
    runs_root: str | Path | None = None,
) -> dict[str, Any]:
    try:
        pack = load_run_pack(ref_target, runs_root=runs_root)
    except Exception as exc:
        return {
            "status": "invalid",
            "source": ref_target,
            "note": str(exc),
            "ref_kind": "run",
            "ref_target": ref_target,
        }

    snapshot = pack.get("snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    request = snapshot.get("request")
    request = request if isinstance(request, dict) else {}
    command = str(request.get("command") or "").strip().lower()
    module = str(snapshot.get("module") or "").strip()
    run_id = str(snapshot.get("run_id") or "").strip()
    run_dir = str(pack.get("run_dir") or "").strip()

    if name != "smoke":
        return {
            "status": "invalid",
            "source": run_dir or ref_target,
            "note": "run-pack evidence refs are currently only supported for smoke",
            "ref_kind": "run",
            "ref_target": ref_target,
        }
    if command not in OFFLINE_SMOKE_COMMANDS and module != OFFLINE_SMOKE_MODULE:
        return {
            "status": "invalid",
            "source": run_dir or ref_target,
            "note": "run pack is not an offline smoke result",
            "ref_kind": "run",
            "ref_target": ref_target,
        }
    return {
        "status": "pass" if str(snapshot.get("status") or "").strip().lower() == "completed" else "fail",
        "source": run_dir or ref_target,
        "note": f"linked from run pack {run_id or ref_target}",
        "ref_kind": "run",
        "ref_target": ref_target,
    }


def _load_evidence_from_file(name: str, ref_target: str) -> dict[str, Any]:
    path = Path(ref_target)
    resolved = (ROOT / path).resolve() if not path.is_absolute() else path.resolve()
    if not resolved.exists():
        return {
            "status": "invalid",
            "source": str(resolved),
            "note": f"evidence file not found: {resolved}",
            "ref_kind": "file",
            "ref_target": ref_target,
        }

    try:
        payload = _read_json_file(resolved)
        status = _infer_status_from_json(name, payload)
    except json.JSONDecodeError:
        payload = None
        status = _infer_status_from_text(name, _read_text_file(resolved))

    note = f"linked from file {resolved.name}"
    if isinstance(payload, dict) and payload.get("status"):
        note = f"{note}; source status={payload.get('status')}"
    return {
        "status": status,
        "source": str(resolved),
        "note": note,
        "ref_kind": "file",
        "ref_target": ref_target,
    }


def _load_evidence_refs(
    evidence_refs: dict[str, Any] | None,
    *,
    runs_root: str | Path | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, str], list[str], list[str]]:
    raw_refs = evidence_refs if isinstance(evidence_refs, dict) else {}
    resolved: dict[str, dict[str, Any]] = {}
    normalized_refs: dict[str, str] = {}
    unmet_requirements: list[str] = []
    hints: list[str] = []

    for raw_name, raw_value in raw_refs.items():
        name = _normalize_evidence_name(str(raw_name))
        ref_value = raw_value
        ref_origin = "explicit"
        ref_note = ""
        if isinstance(raw_value, dict):
            ref_value = raw_value.get("ref")
            ref_origin = str(raw_value.get("origin") or "explicit").strip() or "explicit"
            ref_note = str(raw_value.get("note") or "").strip()
        ref_value = str(ref_value or "").strip()
        normalized_refs[name] = ref_value
        if not ref_value:
            resolved[name] = {
                "status": "invalid",
                "source": "",
                "note": "evidence ref cannot be blank",
                "ref_kind": "unknown",
                "ref_target": "",
                "ref_origin": ref_origin,
            }
            unmet_requirements.append(f"evidence_ref_invalid:{name}")
            hints.append(f"provide a valid evidence ref for {name}")
            continue
        ref_kind, ref_target = _parse_evidence_ref(ref_value)
        item = (
            _load_evidence_from_run_pack(name, ref_target, runs_root=runs_root)
            if ref_kind == "run"
            else _load_evidence_from_file(name, ref_target)
        )
        if ref_note:
            existing_note = str(item.get("note") or "").strip()
            item["note"] = f"{existing_note}; {ref_note}" if existing_note else ref_note
        item["ref_origin"] = ref_origin
        resolved[name] = item
        if item.get("status") == "invalid":
            unmet_requirements.append(f"evidence_ref_invalid:{name}")
            hints.append(f"fix the evidence ref for {name} or provide {name}=pass manually")

    return resolved, normalized_refs, unmet_requirements, hints


def _merge_evidence_sources(
    *,
    manual_evidence: dict[str, Any] | None,
    ref_evidence: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for name, item in (ref_evidence or {}).items():
        merged[name] = dict(item)
    for raw_name, raw_item in (manual_evidence or {}).items():
        name = _normalize_evidence_name(str(raw_name))
        if isinstance(raw_item, dict):
            base = merged.get(name)
            base = dict(base) if isinstance(base, dict) else {}
            base.update(raw_item)
            merged[name] = base
            continue
        if name in merged and isinstance(merged[name], dict):
            merged[name] = {
                **merged[name],
                "status": raw_item,
            }
            continue
        merged[name] = raw_item
    return merged


def _normalize_required_evidence(items: list[str] | tuple[str, ...] | None) -> list[str]:
    normalized: list[str] = []
    for item in items or []:
        name = _normalize_evidence_name(str(item))
        if name not in normalized:
            normalized.append(name)
    return normalized


def _build_evidence_checklist(
    *,
    evidence: dict[str, Any] | None = None,
    required_evidence: list[str] | tuple[str, ...] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    raw_evidence = evidence if isinstance(evidence, dict) else {}
    required_names = set(_normalize_required_evidence(required_evidence))
    checklist: dict[str, dict[str, Any]] = {}
    unmet_requirements: list[str] = []
    hints: list[str] = []

    for name, spec in EVIDENCE_SPECS.items():
        raw_item = raw_evidence.get(name)
        note = ""
        source = ""
        inline_required = False
        ref_kind = ""
        ref_target = ""
        ref_origin = ""
        raw_status: Any = raw_item
        if isinstance(raw_item, dict):
            raw_status = raw_item.get("status")
            note = str(raw_item.get("note") or "").strip()
            source = str(raw_item.get("source") or "").strip()
            inline_required = bool(raw_item.get("required", False))
            ref_kind = str(raw_item.get("ref_kind") or "").strip()
            ref_target = str(raw_item.get("ref_target") or "").strip()
            ref_origin = str(raw_item.get("ref_origin") or "").strip()

        status = _normalize_evidence_status(raw_status)
        required = bool(spec["default_required"] or inline_required or name in required_names)
        passed = status == "pass"
        blocking = False
        if status == "invalid":
            blocking = True
            unmet_requirements.append(f"evidence_status_invalid:{name}")
        elif status == "fail":
            blocking = True
            unmet_requirements.append(f"evidence_failed:{name}")
        elif required and not passed:
            blocking = True
            unmet_requirements.append(f"evidence_missing:{name}")

        if blocking:
            hints.append(
                f"record {name}=pass after running: {spec['recommended_command']}"
            )

        checklist[name] = {
            "name": name,
            "label": spec["label"],
            "status": status,
            "required": required,
            "passed": passed,
            "blocking": blocking,
            "source": source,
            "note": note,
            "ref_kind": ref_kind,
            "ref_target": ref_target,
            "ref_origin": ref_origin,
            "recommended_command": spec["recommended_command"],
        }

    return checklist, unmet_requirements, hints


def _load_validation_evidence(
    run_ref: str | Path | None,
    *,
    runs_root: str | Path | None = None,
) -> dict[str, Any]:
    run_value = str(run_ref or "").strip()
    if not run_value:
        return {
            "present": False,
            "loaded": False,
            "run_ref": "",
            "run_id": "",
            "run_dir": "",
            "module": "",
            "decision": "",
            "promotion_target": "",
            "required_case_failures_count": 0,
            "hard_gate_failures_count": 0,
            "passed": False,
            "error": "",
        }

    try:
        pack = load_run_pack(run_value, runs_root=runs_root)
    except Exception as exc:
        return {
            "present": False,
            "loaded": False,
            "run_ref": run_value,
            "run_id": "",
            "run_dir": "",
            "module": "",
            "decision": "",
            "promotion_target": "",
            "required_case_failures_count": 0,
            "hard_gate_failures_count": 0,
            "passed": False,
            "error": str(exc),
        }

    validation_summary = pack.get("validation_summary")
    validation_summary = validation_summary if isinstance(validation_summary, dict) else {}
    validation_report_summary = validation_summary.get("summary")
    validation_report_summary = (
        validation_report_summary if isinstance(validation_report_summary, dict) else {}
    )
    snapshot = pack.get("snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    validation_module = str(
        validation_summary.get("module")
        or snapshot.get("module")
        or ""
    ).strip()
    decision = str(
        validation_summary.get("decision")
        or validation_report_summary.get("decision")
        or snapshot.get("validation_decision")
        or ""
    ).strip()
    required_case_failures = validation_report_summary.get("required_case_failures")
    required_case_failures = required_case_failures if isinstance(required_case_failures, list) else []
    hard_gate_failures = validation_report_summary.get("hard_gate_failures")
    hard_gate_failures = hard_gate_failures if isinstance(hard_gate_failures, list) else []
    trust_failures = validation_report_summary.get("trust_failures")
    trust_failures = trust_failures if isinstance(trust_failures, list) else []
    preflight_failures = validation_report_summary.get("preflight_failures")
    preflight_failures = preflight_failures if isinstance(preflight_failures, list) else []
    identity = validation_summary.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    preflight = validation_summary.get("preflight")
    preflight = preflight if isinstance(preflight, dict) else {}
    governance = validation_summary.get("research_governance")
    governance = governance if isinstance(governance, dict) else {}
    decision_lower = decision.lower()
    passed = bool(
        decision_lower in PASS_LIKE_DECISIONS
        and not required_case_failures
        and not hard_gate_failures
        and not trust_failures
        and not preflight_failures
        and str(preflight.get("status") or "").casefold() == "pass"
    )
    return {
        "present": bool(validation_summary),
        "loaded": True,
        "run_ref": run_value,
        "run_id": str(snapshot.get("run_id") or ""),
        "run_dir": str(pack.get("run_dir") or ""),
        "module": validation_module,
        "decision": decision,
        "promotion_target": str(validation_report_summary.get("promotion_target") or "").strip(),
        "required_case_failures_count": len(required_case_failures),
        "hard_gate_failures_count": len(hard_gate_failures),
        "trust_failures_count": len(trust_failures),
        "preflight_failures_count": len(preflight_failures),
        "identity": identity,
        "preflight": preflight,
        "research_governance": governance,
        "passed": passed,
        "error": "",
    }


def _append_validation_identity_requirements(
    validation: dict[str, Any],
    *,
    source_exists: bool,
    source_path: Path | None,
    unmet_requirements: list[str],
    hints: list[str],
) -> tuple[str, str]:
    identity = validation.get("identity")
    identity = identity if isinstance(identity, dict) else {}
    strategy_identity = identity.get("strategy_source")
    strategy_identity = strategy_identity if isinstance(strategy_identity, dict) else {}
    expected_source_hash = str(strategy_identity.get("sha256") or "").strip()
    current_source_hash = ""
    if source_exists and source_path is not None:
        sha = hashlib.sha256()
        with source_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                sha.update(chunk)
        current_source_hash = sha.hexdigest()
    if not expected_source_hash:
        unmet_requirements.append("strategy_source_hash_missing")
        hints.append("re-run promotion-grade validation so the report binds the strategy source hash")
    elif current_source_hash != expected_source_hash:
        unmet_requirements.append("strategy_source_hash_mismatch")
        hints.append("the strategy source changed after validation; validate the current source again")

    if not str(identity.get("protocol_sha256") or "").strip():
        unmet_requirements.append("validation_protocol_hash_missing")
        hints.append("re-run validation with the current identity-aware validation service")
    config_hashes = identity.get("case_config_hashes")
    if not isinstance(config_hashes, dict) or not config_hashes or any(
        not str(value or "").strip() for value in config_hashes.values()
    ):
        unmet_requirements.append("validation_config_hashes_missing")
        hints.append("validation must bind every case to its resolved config hash")
    data_identity = identity.get("data")
    data_identity = data_identity if isinstance(data_identity, dict) else {}
    if not str(data_identity.get("identity_hash") or "").strip():
        unmet_requirements.append("validation_data_identity_missing")
        hints.append("validation must bind a data identity before promotion")
    verified_content_hash = str(
        data_identity.get("content_sha256") or data_identity.get("snapshot_sha256") or ""
    ).strip()
    if not bool(data_identity.get("content_verified")) or not verified_content_hash:
        unmet_requirements.append("validation_data_content_unverified")
        hints.append("promotion-grade validation requires a verified immutable dataset or snapshot hash")
    if str(data_identity.get("source") or "").casefold() == "parquet":
        if data_identity.get("declared_matches_content") is False:
            unmet_requirements.append("validation_data_manifest_mismatch")
            hints.append("rebuild or repair the panel manifest before validation")
    git_identity = identity.get("git")
    if not isinstance(git_identity, dict) or not str(git_identity.get("commit") or "").strip():
        unmet_requirements.append("validation_git_identity_missing")
        hints.append("promotion-grade validation must record the engine Git commit")
    elif git_identity.get("dirty") is not False:
        unmet_requirements.append("validation_git_worktree_dirty")
        hints.append("commit the validated engine and protocol state before promotion")

    governance = validation.get("research_governance")
    governance = governance if isinstance(governance, dict) else {}
    if not bool(governance.get("sealed_holdout")) or str(governance.get("role") or "").casefold() != "sealed_holdout":
        unmet_requirements.append("sealed_holdout_validation_required")
        hints.append("validate a frozen campaign candidate once with a sealed_holdout protocol")
    if not str(governance.get("campaign_id") or "").strip() or not str(governance.get("candidate_id") or "").strip():
        unmet_requirements.append("sealed_holdout_campaign_identity_missing")
        hints.append("sealed validation must bind campaign_id and candidate_id")
    if str(governance.get("campaign_status") or "").casefold() != "frozen" or not bool(
        governance.get("holdout_claimed")
    ):
        unmet_requirements.append("sealed_holdout_claim_missing")
        hints.append("sealed validation must come from a claimed candidate in a frozen campaign")
    registered_protocol_hash = str(governance.get("sealed_protocol_sha256") or "").strip()
    if not registered_protocol_hash or registered_protocol_hash != str(identity.get("protocol_sha256") or "").strip():
        unmet_requirements.append("sealed_holdout_protocol_preregistration_mismatch")
        hints.append("sealed protocol must match the hash pre-registered before candidate discovery")
    multiplicity_gate = governance.get("multiplicity_gate")
    multiplicity_gate = multiplicity_gate if isinstance(multiplicity_gate, dict) else {}
    if not bool(multiplicity_gate.get("passed")):
        unmet_requirements.append("multiplicity_adjustment_not_passed")
        hints.append("the sealed holdout must pass the pre-registered Bonferroni-adjusted gate")
    return current_source_hash, expected_source_hash


def build_promotion_plan(
    module_name: str,
    *,
    run_ref: str | Path | None = None,
    target: str = "validated",
    runs_root: str | Path | None = None,
    evidence: dict[str, Any] | None = None,
    evidence_refs: dict[str, Any] | None = None,
    required_evidence: list[str] | tuple[str, ...] | None = None,
    auto_discover_evidence: bool = True,
) -> dict[str, Any]:
    normalized_target = _normalize_target(target)
    source_path: Path | None = None
    source_error = ""
    source_exists = False
    try:
        source_path = module_to_path(module_name)
        source_exists = source_path.exists()
    except Exception as exc:
        source_error = str(exc)

    source_scope = _path_scope(source_path)
    destination_path = (
        _tier_dir(normalized_target) / source_path.name if source_path is not None else _tier_dir(normalized_target)
    )
    destination_module = (
        _target_module_name(target=normalized_target, file_stem=source_path.stem)
        if source_path is not None
        else ""
    )
    validation = _load_validation_evidence(run_ref, runs_root=runs_root)
    provided_evidence_refs = _normalize_evidence_ref_mapping(evidence_refs)
    auto_discovered_evidence_refs, auto_discovery_issues = (
        _discover_default_evidence_refs(
            manual_evidence=evidence,
            evidence_refs=provided_evidence_refs,
            runs_root=runs_root,
        )
        if auto_discover_evidence
        else ({}, {})
    )
    effective_evidence_refs_input: dict[str, Any] = dict(provided_evidence_refs)
    for name, item in auto_discovered_evidence_refs.items():
        if name not in effective_evidence_refs_input:
            effective_evidence_refs_input[name] = item
    resolved_evidence_refs, effective_evidence_refs, evidence_ref_unmet, evidence_ref_hints = _load_evidence_refs(
        effective_evidence_refs_input,
        runs_root=runs_root,
    )
    merged_evidence = _merge_evidence_sources(
        manual_evidence=evidence,
        ref_evidence=resolved_evidence_refs,
    )
    evidence_checklist, evidence_unmet, evidence_hints = _build_evidence_checklist(
        evidence=merged_evidence,
        required_evidence=required_evidence,
    )

    expected_source_scope = "generated" if normalized_target == "validated" else "validated"
    expected_protocol_target = TARGET_MODULES[normalized_target]
    unmet_requirements: list[str] = list(evidence_ref_unmet) + list(evidence_unmet)
    hints: list[str] = list(evidence_ref_hints) + list(evidence_hints)

    for name, issue in auto_discovery_issues.items():
        if bool(evidence_checklist.get(name, {}).get("required")):
            unmet_requirements.append(f"auto_discovery_ambiguous:{name}")
        hints.append(
            f"multiple default {name} artifacts matched; pass --evidence-ref {name}=... or disable auto discovery"
        )

    if source_path is None:
        unmet_requirements.append("source_module_unresolved")
        if source_error:
            hints.append("check the module reference or file path before retrying promotion")
    elif not source_exists:
        unmet_requirements.append("source_module_not_found")
        hints.append("generate or restore the source strategy file before promotion")

    if source_exists and source_scope != expected_source_scope:
        unmet_requirements.append(f"source_scope_must_be_{expected_source_scope}")
        hints.append(
            f"promote to {normalized_target} only from strategies/{expected_source_scope}/ during the current phase"
        )

    if normalized_target == "builtin":
        unmet_requirements.append("builtin_promotion_manual_only")
        hints.append("builtin remains manual-only in the current phase; use this tool for assessment, not automatic writes")

    if not str(run_ref or "").strip():
        unmet_requirements.append("run_ref_required")
        hints.append("provide a run pack reference so promotion can be tied to structured validation evidence")
    elif not validation.get("loaded"):
        unmet_requirements.append("run_pack_unavailable")
        hints.append("verify the run pack path or run id before retrying promotion")
    elif not validation.get("decision"):
        unmet_requirements.append("validation_summary_missing")
        hints.append("run validation and ensure the run pack contains validation_summary.json")
    elif not validation.get("passed"):
        unmet_requirements.append("validation_not_passed")
        hints.append("only PASS/APPROVED/PROMOTE decisions without required-case or hard-gate failures are promotable")

    validation_target = str(validation.get("promotion_target") or "").strip()
    if validation_target and validation_target != expected_protocol_target:
        unmet_requirements.append("promotion_target_mismatch")
        hints.append("keep the CLI target aligned with the validation protocol promotion_target")
    validation_module = str(validation.get("module") or "").strip()
    if validation_module and validation_module != str(module_name or "").strip():
        unmet_requirements.append("validation_module_mismatch")
        hints.append("use a run pack whose validation module matches the source strategy module")

    current_source_hash, expected_source_hash = _append_validation_identity_requirements(
        validation,
        source_exists=source_exists,
        source_path=source_path,
        unmet_requirements=unmet_requirements,
        hints=hints,
    )

    eligible = not unmet_requirements
    status = "promotion_dry_run_ready" if eligible else "promotion_blocked"
    reason = ""
    if not eligible:
        if source_error:
            reason = source_error
        elif validation.get("error"):
            reason = str(validation.get("error") or "")
        else:
            reason = "; ".join(unmet_requirements)

    return {
        "ok": bool(eligible),
        "adapter": "agent_runtime",
        "status": status,
        "reason": reason,
        "eligible": bool(eligible),
        "requires_human_approval": True,
        "run_ref": str(run_ref or ""),
        "target": normalized_target,
        "auto_discover_evidence": bool(auto_discover_evidence),
        "evidence_refs": {
            str(key): str(value)
            for key, value in sorted(effective_evidence_refs.items(), key=lambda item: str(item[0]).casefold())
        },
        "provided_evidence_refs": {
            str(key): str(value)
            for key, value in sorted(provided_evidence_refs.items(), key=lambda item: str(item[0]).casefold())
        },
        "auto_discovered_evidence_refs": {
            str(key): str(value.get("ref") or "")
            for key, value in sorted(auto_discovered_evidence_refs.items(), key=lambda item: str(item[0]).casefold())
        },
        "auto_discovery_issues": {
            str(key): dict(value)
            for key, value in sorted(auto_discovery_issues.items(), key=lambda item: str(item[0]).casefold())
        },
        "source": {
            "module": str(module_name or "").strip(),
            "path": str(source_path) if source_path is not None else "",
            "exists": bool(source_exists),
            "scope": source_scope,
            "error": source_error,
            "current_sha256": current_source_hash,
            "validated_sha256": expected_source_hash,
        },
        "destination": {
            "module": destination_module,
            "path": str(destination_path),
            "exists": destination_path.exists(),
            "scope": normalized_target,
        },
        "validation": validation,
        "evidence": evidence_checklist,
        "unmet_requirements": unmet_requirements,
        "hints": hints,
    }


def promote_candidate(
    module_name: str,
    *,
    run_ref: str | Path | None = None,
    target: str = "validated",
    runs_root: str | Path | None = None,
    evidence: dict[str, Any] | None = None,
    evidence_refs: dict[str, Any] | None = None,
    required_evidence: list[str] | tuple[str, ...] | None = None,
    auto_discover_evidence: bool = True,
    approved: bool = False,
    execute: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    plan = build_promotion_plan(
        module_name,
        run_ref=run_ref,
        target=target,
        runs_root=runs_root,
        evidence=evidence,
        evidence_refs=evidence_refs,
        required_evidence=required_evidence,
        auto_discover_evidence=auto_discover_evidence,
    )
    result = {
        **plan,
        "approved": bool(approved),
        "execute": bool(execute),
        "overwrite": bool(overwrite),
    }
    if not execute:
        return result

    if not result["eligible"]:
        return result

    if not approved:
        unmet_requirements = list(result.get("unmet_requirements") or [])
        unmet_requirements.append("human_approval_required")
        hints = list(result.get("hints") or [])
        hints.append("re-run promote with explicit approval only after a human confirms the evidence")
        result.update(
            {
                "ok": False,
                "status": "promotion_blocked",
                "reason": "human approval flag is required for execute mode",
                "unmet_requirements": unmet_requirements,
                "hints": hints,
            }
        )
        return result

    source_path = Path(result["source"]["path"])
    destination_path = Path(result["destination"]["path"])
    if destination_path.exists() and not overwrite:
        unmet_requirements = list(result.get("unmet_requirements") or [])
        unmet_requirements.append("destination_exists")
        hints = list(result.get("hints") or [])
        hints.append("use --overwrite only after confirming the validated target should be replaced")
        result.update(
            {
                "ok": False,
                "status": "promotion_blocked",
                "reason": f"destination already exists: {destination_path}",
                "unmet_requirements": unmet_requirements,
                "hints": hints,
            }
        )
        return result

    validated_source_bytes = source_path.read_bytes()
    current_sha = hashlib.sha256(validated_source_bytes).hexdigest()
    validated_sha = str(result.get("source", {}).get("validated_sha256") or "")
    if not validated_sha or current_sha != validated_sha:
        result.update(
            {
                "ok": False,
                "status": "promotion_blocked",
                "reason": "strategy source changed after promotion planning",
                "unmet_requirements": [*(result.get("unmet_requirements") or []), "strategy_source_hash_mismatch"],
            }
        )
        return result

    destination_path.parent.mkdir(parents=True, exist_ok=True)
    action = "overwritten" if destination_path.exists() else "copied"
    provenance_path = destination_path.with_suffix(destination_path.suffix + ".promotion.json")
    temp_id = uuid4().hex
    destination_tmp = destination_path.with_name(f".{destination_path.name}.{temp_id}.tmp")
    provenance_tmp = provenance_path.with_name(f".{provenance_path.name}.{temp_id}.tmp")
    provenance_text = json.dumps(
        {
            "source_module": result["source"]["module"],
            "source_sha256": validated_sha,
            "destination_module": result["destination"]["module"],
            "run_ref": result.get("run_ref"),
            "validation_identity": result.get("validation", {}).get("identity", {}),
            "human_approved": True,
        },
        ensure_ascii=True,
        indent=2,
        sort_keys=True,
    )
    try:
        destination_tmp.write_bytes(validated_source_bytes)
        provenance_tmp.write_text(provenance_text, encoding="utf-8")
        destination_tmp.replace(destination_path)
        provenance_tmp.replace(provenance_path)
    finally:
        destination_tmp.unlink(missing_ok=True)
        provenance_tmp.unlink(missing_ok=True)
    result.update(
        {
            "ok": True,
            "status": "promotion_executed",
            "reason": "",
            "action": action,
            "destination": {
                **result["destination"],
                "exists": True,
                "provenance_path": str(provenance_path),
            },
        }
    )
    return result


__all__ = [
    "EVIDENCE_SPECS",
    "FAIL_LIKE_EVIDENCE",
    "PASS_LIKE_DECISIONS",
    "PASS_LIKE_EVIDENCE",
    "TARGET_MODULES",
    "build_promotion_plan",
    "parse_evidence_items",
    "parse_evidence_ref_items",
    "promote_candidate",
]
