"""Explicit lightweight acceptance: final cumulative returns only, never speed."""

from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any, Callable, Sequence

from tools._support.performance.build_web27_protocol_support import EXPECTED_WEB_OWNER_COUNT
from tools._support.performance.rewrite_acceptance_capture_common import _write_json
from tools._support.performance.rewrite_acceptance_capture_web_protocol import (
    _protocol_data_paths,
    _sha256_file,
    _stage_web_owner,
    load_web_protocol,
    verify_source_snapshot,
)
from tools._support.performance.rewrite_acceptance_capture_web_runner import (
    _build_worker_spec,
    _deferred_start_sample,
    _resolve_web_resource_state,
    _start_web_worker,
    _terminate_process_tree,
)

_CONTRACT_KEYS = (
    "owners",
    "inputs",
    "source",
    "acceptance",
    "resource_budget",
    "numeric_semantics",
    "output_policy",
    "discovery",
)


def _final_return(payload: dict[str, Any]) -> dict[str, Any]:
    metrics = payload.get("metrics")
    value = metrics.get("final_net_value") if isinstance(metrics, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError("final net value is missing or non-finite; missing values are not zero")
    nav = float(value)
    return {
        "final_net_value": nav,
        "final_cumulative_return": nav - 1.0,
        "final_net_value_hex": nav.hex(),
        "final_cumulative_return_hex": (nav - 1.0).hex(),
    }


def _reuse_side(
    protocol: dict[str, Any], owner: dict[str, Any], side: str, roots: Sequence[Path]
) -> dict[str, Any] | None:
    values = []
    evidence = []
    for root in roots:
        prior_path = root.parent / "protocol/web29_protocol.json"
        if not prior_path.is_file():
            continue
        prior = load_web_protocol(prior_path)
        if any(prior.get(key) != protocol.get(key) for key in _CONTRACT_KEYS):
            continue
        prior_hash = _sha256_file(prior_path)
        seen = set()
        pattern = "*/" + owner["name"] + "/pair_*/" + side + "/sample.json"
        for path in sorted(root.glob(pattern), key=lambda p: str(p).casefold()):
            record = json.loads(path.read_text(encoding="utf-8"))
            identity = record.get("source_identity", {})
            if (
                record.get("status") not in {"completed", "no_signal"}
                or record.get("owner") != owner["id"]
                or record.get("side") != side
            ):
                continue
            if record.get("protocol_sha256") != prior_hash:
                raise ValueError("saved record protocol identity mismatch: " + str(path))
            if (
                identity.get("actual_source_sha256") != owner[side]["source_sha256"]
                or identity.get("config_sha256") != owner[side]["config_sha256"]
                or identity.get("import_isolation_ok") is not True
            ):
                raise ValueError("saved record source/config identity mismatch: " + str(path))
            digest = record.get("financial_digest")
            if digest in seen:
                continue
            payload_path = Path(record["financial_payload_path"])
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            actual = hashlib.sha256(
                json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(
                    "utf-8"
                )
            ).hexdigest()
            if not digest or actual != digest:
                raise ValueError("saved financial payload integrity failure: " + str(payload_path))
            seen.add(digest)
            values.append(_final_return(payload))
            evidence.append(str(path.resolve()))
    if not values:
        return None
    if len({item["final_net_value_hex"] for item in values}) != 1:
        raise ValueError("saved final returns are unstable for " + owner["id"] + " " + side)
    return {
        "status": "completed",
        "scope": "final_cumulative_return_only",
        "origin": "reused_completed_backtest",
        **values[0],
        "evidence": evidence,
        "performance_evaluated": False,
    }


def _run_side(*, protocol, protocol_path, owner, side, source_root, candidate_root, data_paths, output_root):
    """Run the original engine once, with safety monitoring but no performance probe."""
    started = time.perf_counter()
    sample_root = output_root / owner["name"] / side
    sample_root.mkdir(parents=True, exist_ok=True)
    stage_root = sample_root / "source_stage"
    process = None
    known = {}
    try:
        identity = _stage_web_owner(owner=owner, side=side, source_root=source_root, stage_root=stage_root)
        safety = _resolve_web_resource_state(protocol)
        deferred = _deferred_start_sample(
            state=safety,
            owner_id=owner["id"],
            case="final_return",
            side=side,
            pair_index=0,
            source_identity=identity,
            started=started,
        )
        if deferred:
            return deferred
        spec_path, capture_path, _, spec = _build_worker_spec(
            protocol=protocol,
            owner=owner,
            side=side,
            case="cold",
            source_root=source_root,
            stage_root=stage_root,
            data_paths=data_paths,
            sample_root=sample_root,
            capture_stage_telemetry=False,
        )
        spec.update(final_return_only=True, warmup=False, required_output_families=[])
        spec.pop("oracle_path", None)
        spec.pop("oracle_sha256", None)
        _write_json(spec_path, spec)
        process, errors, out_thread, err_thread, root_process, known = _start_web_worker(
            source_root=source_root,
            spec_path=spec_path,
            stdout_path=sample_root / "stdout.log",
            stderr_path=sample_root / "stderr.log",
        )
        terminal = None
        while process.poll() is None:
            if (
                safety.psutil is not None
                and safety.stop_available_bytes
                and safety.psutil.virtual_memory().available < safety.stop_available_bytes
            ):
                terminal = "deferred_resource"
                _terminate_process_tree(process, known)
                break
            if time.perf_counter() - started >= safety.timeout_sec:
                terminal = "timeout"
                _terminate_process_tree(process, known)
                break
            time.sleep(0.05)
        out_thread.join(timeout=2)
        err_thread.join(timeout=2)
        if terminal:
            return {
                "status": terminal,
                "error": "safety guard stopped return-only execution",
                "available_bytes_at_stop": safety.psutil.virtual_memory().available if safety.psutil else None,
                "required_system_reserve_bytes": safety.stop_available_bytes,
                "performance_evaluated": False,
            }
        result = (
            json.loads(capture_path.read_text(encoding="utf-8"))
            if capture_path.exists()
            else {"status": "failed", "error": "worker produced no result"}
        )
        if process.returncode != 0 or result.get("status") != "completed":
            return {
                "status": "failed",
                "error": result.get("error", "return-only worker failed"),
                "performance_evaluated": False,
            }
        _final_return({"metrics": {"final_net_value": result.get("final_net_value")}})
        result.update(
            origin="new_return_only_backtest",
            evidence=[str(capture_path.resolve())],
            source_identity=identity,
            capture_sha256=_sha256_file(capture_path),
        )
        return result
    except Exception as exc:
        if process is not None and process.poll() is None:
            _terminate_process_tree(process, known)
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "performance_evaluated": False}


def _reuse_checkpoint(previous, *, protocol_hash, owner, side, output_root):
    """Resume only a completed side backed by its own matching worker result."""
    if (
        previous.get("report_kind") != "web29_final_return_acceptance"
        or previous.get("scope") != "final_cumulative_return_only"
        or previous.get("protocol_sha256") != protocol_hash
    ):
        return None
    rows = [row for row in previous.get("owners", ()) if row.get("owner") == owner["id"]]
    if len(rows) != 1:
        return None
    row = rows[0]
    result = row.get(side, {})
    if result.get("status") != "completed" or result.get("origin") != "new_return_only_backtest":
        return None
    identity = result.get("source_identity", {})
    if (
        row.get("name") != owner["name"]
        or row.get("window") != owner["baseline"]["effective_window"]
        or identity.get("actual_source_sha256") != owner[side]["source_sha256"]
        or identity.get("config_sha256") != owner[side]["config_sha256"]
        or result.get("import_isolation_ok") is not True
    ):
        raise ValueError("completed return-only checkpoint identity mismatch")
    capture_path = output_root / owner["name"] / side / "worker_result.json"
    if result.get("evidence") != [str(capture_path.resolve())]:
        raise ValueError("completed return-only checkpoint path mismatch")
    capture = json.loads(capture_path.read_text(encoding="utf-8"))
    if not capture or any(result.get(key) != value for key, value in capture.items()):
        raise ValueError("completed return-only checkpoint payload mismatch")
    digest = _sha256_file(capture_path)
    if result.get("capture_sha256", digest) != digest:
        raise ValueError("completed return-only checkpoint integrity failure")
    values = _final_return({"metrics": {"final_net_value": result.get("final_net_value")}})
    if any(result.get(key) != value for key, value in values.items()):
        raise ValueError("completed return-only checkpoint return mismatch")
    return {**result, "capture_sha256": digest, "resumed_completed_side": True}


def capture_final_returns(
    output_path: Path,
    *,
    protocol_path: Path,
    baseline_root: Path,
    candidate_root: Path,
    reuse_roots: Sequence[Path] = (),
    run_side: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    protocol = load_web_protocol(protocol_path)
    owners = sorted(protocol["owners"], key=lambda item: item["id"].casefold())
    if len(owners) != EXPECTED_WEB_OWNER_COUNT:
        raise ValueError("lightweight acceptance requires all 29 owners")
    baseline_root, candidate_root = baseline_root.resolve(), candidate_root.resolve()
    verify_source_snapshot(protocol, "baseline", baseline_root)
    verify_source_snapshot(protocol, "candidate", candidate_root)
    data_paths = _protocol_data_paths(protocol, protocol_path.resolve(), candidate_root)
    protocol_hash = _sha256_file(protocol_path)
    previous = json.loads(output_path.read_text(encoding="utf-8")) if output_path.is_file() else {}
    runner = run_side or _run_side
    rows = []
    report = {
        "schema_version": 1,
        "report_kind": "web29_final_return_acceptance",
        "scope": "final_cumulative_return_only",
        "status": "RUNNING",
        "ok": False,
        "performance_evaluated": False,
        "full_financial_equivalence_evaluated": False,
        "strategy_production": "paused",
        "protocol_sha256": protocol_hash,
        "owners": rows,
    }
    for owner in owners:
        row = {"owner": owner["id"], "name": owner["name"], "window": owner["baseline"]["effective_window"]}
        for side, root in (("baseline", baseline_root), ("candidate", candidate_root)):
            try:
                result = _reuse_side(protocol, owner, side, reuse_roots)
                if result is None:
                    result = _reuse_checkpoint(
                        previous,
                        protocol_hash=protocol_hash,
                        owner=owner,
                        side=side,
                        output_root=output_path.parent / "runs",
                    )
                if result is None:
                    result = runner(
                        protocol=protocol,
                        protocol_path=protocol_path,
                        owner=owner,
                        side=side,
                        source_root=root,
                        candidate_root=candidate_root,
                        data_paths=data_paths,
                        output_root=output_path.parent / "runs",
                    )
                row[side] = result
            except Exception as exc:
                row[side] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        if all(row[side].get("status") == "completed" for side in ("baseline", "candidate")):
            try:
                left = _final_return({"metrics": {"final_net_value": row["baseline"].get("final_net_value")}})
                right = _final_return({"metrics": {"final_net_value": row["candidate"].get("final_net_value")}})
                row["status"] = (
                    "PASS" if left["final_cumulative_return"] == right["final_cumulative_return"] else "FAIL"
                )
                row["exact_equal"] = row["status"] == "PASS"
            except ValueError as exc:
                row.update(status="INCOMPLETE", exact_equal=False, error=str(exc))
        else:
            row["status"] = "INCOMPLETE"
            row["exact_equal"] = False
        rows.append(row)
        _write_json(output_path, report)
        print(f"[FINAL RETURN] {len(rows)}/29 {owner['id']} {row['status']}", flush=True)
    verify_source_snapshot(protocol, "baseline", baseline_root)
    verify_source_snapshot(protocol, "candidate", candidate_root)
    report["summary"] = {
        "total": len(rows),
        "exact_equal": sum(row["status"] == "PASS" for row in rows),
        "mismatched": sum(row["status"] == "FAIL" for row in rows),
        "incomplete": sum(row["status"] == "INCOMPLETE" for row in rows),
        "reused_sides": sum(
            row[s].get("origin") == "reused_completed_backtest" for row in rows for s in ("baseline", "candidate")
        ),
    }
    report["status"] = (
        "PASS"
        if report["summary"]["exact_equal"] == EXPECTED_WEB_OWNER_COUNT
        else "FAIL"
        if report["summary"]["mismatched"]
        else "INCONCLUSIVE"
    )
    report["ok"] = report["status"] == "PASS"
    _write_json(output_path, report)
    return report
