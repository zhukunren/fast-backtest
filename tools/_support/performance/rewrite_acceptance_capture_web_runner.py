"""Subprocess and resource measurement for Web rewrite acceptance."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tools._support.performance.rewrite_acceptance_capture_common import _process_tree_memory_snapshot
from tools._support.performance.rewrite_acceptance_capture_web_protocol import _sha256_file, _stage_web_owner
from tools._support.performance.rewrite_acceptance_capture_web_worker import _WEB_WORKER_SCRIPT


@dataclass(frozen=True, slots=True)
class _WebResourceState:
    psutil: Any
    available: int
    timeout_sec: float
    minimum_start_bytes: int
    stop_available_bytes: int


def _resolve_web_resource_state(protocol: Mapping[str, Any]) -> _WebResourceState:
    resource = protocol.get("resource_budget")
    resource = resource if isinstance(resource, Mapping) else {}
    timeout_sec = float(resource.get("sample_timeout_sec") or 240.0)
    minimum_start_bytes = int(float(resource.get("minimum_start_available_gib") or 0.0) * 1024**3)
    stop_available_bytes = int(float(resource.get("stop_available_gib") or 0.0) * 1024**3)
    try:
        import psutil

        available = int(psutil.virtual_memory().available)
    except Exception:
        psutil = None
        available = 0
    return _WebResourceState(
        psutil=psutil,
        available=available,
        timeout_sec=timeout_sec,
        minimum_start_bytes=minimum_start_bytes,
        stop_available_bytes=stop_available_bytes,
    )


def _deferred_start_sample(
    *,
    state: _WebResourceState,
    owner_id: str,
    case: str,
    side: str,
    pair_index: int,
    source_identity: Mapping[str, Any],
    started: float,
) -> dict[str, Any] | None:
    if state.minimum_start_bytes and state.available < state.minimum_start_bytes:
        return {
            "status": "deferred_resource",
            "error": (f"available memory below start budget: {state.available} < {state.minimum_start_bytes}"),
            "owner": owner_id,
            "case": case,
            "side": side,
            "pair_index": pair_index,
            "source_identity": source_identity,
            "wall_sec": float(time.perf_counter() - started),
            "minimum_available_bytes": state.available,
        }
    return None


def _build_worker_spec(
    *,
    protocol: Mapping[str, Any],
    owner: Mapping[str, Any],
    side: str,
    case: str,
    source_root: Path,
    stage_root: Path,
    data_paths: Mapping[str, Path],
    sample_root: Path,
    capture_stage_telemetry: bool = True,
) -> tuple[Path, Path, Path, dict[str, Any]]:
    window = owner.get(side, {}).get("effective_window", {})
    if not isinstance(window, Mapping):
        window = {}
    spec_path = sample_root / "worker_spec.json"
    capture_path = sample_root / "worker_result.json"
    payload_path = sample_root / "financial_payload.json"
    required = protocol.get("output_policy", {}).get("required_output_families", ())
    if not isinstance(required, Sequence) or isinstance(required, (str, bytes)):
        required = ()
    spec = {
        "source_root": str(source_root.resolve()),
        "stage_root": str(stage_root.resolve()),
        "data_root": str(data_paths["price_panel"].parent.resolve()),
        "price_panel": str(data_paths["price_panel"].resolve()),
        "owner_name": str(owner.get("name") or ""),
        "original_source_path": str((source_root / owner[side]["source_path"]).resolve()),
        "window": {str(key): str(value) for key, value in window.items()},
        "warmup": case == "warm",
        "required_output_families": [str(item) for item in required],
        "capture_path": str(capture_path.resolve()),
        "payload_path": str(payload_path.resolve()),
        "frozen_indices": [
            {"code": role.removeprefix("index:"), "path": str(path.resolve()), "sha256": _sha256_file(path)}
            for role, path in sorted(data_paths.items(), key=lambda item: item[0].casefold())
            if role.startswith("index:")
            and (not owner.get("required_index_codes") or role.removeprefix("index:") in owner["required_index_codes"])
        ],
    }
    oracle = Path(__file__).with_name("rewrite_acceptance_projection.py")
    oracle_copy = sample_root / "_acceptance_projection.py"
    oracle_copy.write_bytes(oracle.read_bytes())
    spec["oracle_path"] = str(oracle_copy.resolve())
    spec["oracle_sha256"] = _sha256_file(oracle_copy)
    telemetry = protocol.get("stage_telemetry") if capture_stage_telemetry else None
    if telemetry is not None:
        from tools._support.performance.rewrite_acceptance_stage_observer import CONTRACT

        if not isinstance(telemetry, Mapping) or telemetry.get("contract") != CONTRACT:
            raise ValueError("Unsupported stage observation contract")
        collector = Path(__file__).with_name("rewrite_acceptance_stage_observer.py").read_bytes()
        digest = hashlib.sha256(collector).hexdigest()
        if digest != telemetry.get("collector_sha256"):
            raise ValueError("Stage collector hash mismatch")
        collector_copy = sample_root / "_acceptance_stage_observer.py"
        collector_copy.write_bytes(collector)
        spec["stage_observer_path"] = str(collector_copy.resolve())
        spec["stage_observer_sha256"] = digest
        spec["stage_observer_contract"] = CONTRACT
        spec["stage_observer_evidence_path"] = str((sample_root / "stage_telemetry.json").resolve())
    spec_path.write_text(json.dumps(spec, ensure_ascii=True, sort_keys=True), encoding="utf-8")
    return spec_path, capture_path, payload_path, spec


def _start_web_worker(
    *, source_root: Path, spec_path: Path, stdout_path: Path, stderr_path: Path
) -> tuple[subprocess.Popen[str], list[str], threading.Thread, threading.Thread, Any, dict[int, Any]]:
    env = os.environ.copy()
    from core import checkout_import_roots

    env["PYTHONPATH"] = os.pathsep.join(map(str, checkout_import_roots(source_root.resolve())))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    process = subprocess.Popen(
        [sys.executable, "-c", _WEB_WORKER_SCRIPT, str(spec_path.resolve())],
        cwd=str(source_root.resolve()),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    errors: list[str] = []
    stdout_thread = threading.Thread(target=_drain_stream, args=(process.stdout, stdout_path, errors), daemon=True)
    stderr_thread = threading.Thread(target=_drain_stream, args=(process.stderr, stderr_path, errors), daemon=True)
    stdout_thread.start()
    stderr_thread.start()
    try:
        import psutil

        root_process = psutil.Process(process.pid)
        known_processes = {root_process.pid: root_process}
    except Exception:
        root_process = None
        known_processes = {}
    return process, errors, stdout_thread, stderr_thread, root_process, known_processes


def _update_worker_peaks(
    root_process: Any, known_processes: dict[int, Any], peaks: tuple[int, int, int]
) -> tuple[int, int, int]:
    if root_process is None:
        return peaks
    current = _process_tree_memory_snapshot(root_process, known_processes)
    return max(peaks[0], current[0]), max(peaks[1], current[1]), max(peaks[2], current[2])


def _monitor_web_worker(
    *,
    process: subprocess.Popen[str],
    root_process: Any,
    known_processes: dict[int, Any],
    resource_state: _WebResourceState,
    started: float,
    stdout_thread: threading.Thread,
    stderr_thread: threading.Thread,
    errors: list[str],
    measurement_path: Path | None = None,
) -> dict[str, Any]:
    peaks = (0, 0, 0)
    minimum_available = resource_state.available
    termination_status = ""
    measurement_finished = None
    observer_cpu_sec = 0.0
    observer_wall_sec = 0.0
    observer_samples = 0
    while process.poll() is None:
        if measurement_finished is None:
            probe_wall_started = time.perf_counter()
            probe_cpu_started = time.process_time()
            peaks = _update_worker_peaks(root_process, known_processes, peaks)
            observer_cpu_sec += time.process_time() - probe_cpu_started
            observer_wall_sec += time.perf_counter() - probe_wall_started
            observer_samples += 1
            if measurement_path is not None and measurement_path.is_file():
                measurement_finished = json.loads(measurement_path.read_text(encoding="utf-8"))["finished_at"]
                measurement_path.with_suffix(".ack").touch()
        if resource_state.psutil is not None:
            try:
                current_available = int(resource_state.psutil.virtual_memory().available)
                minimum_available = min(minimum_available or current_available, current_available)
                if resource_state.stop_available_bytes and current_available < resource_state.stop_available_bytes:
                    termination_status = "deferred_resource"
                    _terminate_process_tree(process, known_processes)
                    break
            except Exception:
                pass
        if time.perf_counter() - started >= resource_state.timeout_sec:
            termination_status = "timeout"
            _terminate_process_tree(process, known_processes)
            break
        time.sleep(0.02)
    return_code = process.poll()
    if return_code is None:
        try:
            return_code = process.wait(timeout=2.0)
        except Exception:
            return_code = -9
    stdout_thread.join(timeout=2.0)
    stderr_thread.join(timeout=2.0)
    if measurement_finished is None:
        peaks = _update_worker_peaks(root_process, known_processes, peaks)
    return {
        "returncode": int(return_code),
        "termination_status": termination_status,
        "peak_rss_bytes": peaks[0],
        "peak_working_set_bytes": peaks[1],
        "peak_uss_bytes": peaks[2],
        "minimum_available_bytes": minimum_available,
        "memory_observer_cpu_sec": observer_cpu_sec,
        "memory_observer_wall_sec": observer_wall_sec,
        "memory_observer_samples": observer_samples,
        "errors": errors,
        "wall_sec": (measurement_finished or time.perf_counter()) - started,
    }


def _merge_worker_result(sample: dict[str, Any], capture_path: Path) -> dict[str, Any]:
    observer_terminal_status = sample.get("status")
    if capture_path.is_file():
        try:
            worker_result = json.loads(capture_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            worker_result = {"status": "failed", "error": f"worker result unreadable: {exc}"}
        if isinstance(worker_result, Mapping):
            for key in (
                "status",
                "error",
                "financial_digest",
                "financial_payload_path",
                "core_wall_sec",
                "stage_timings_sec",
                "output_contract",
                "source_identity",
                "oracle_sha256",
                "stage_telemetry",
                "network_fallback_attempts",
                "verified_index_inputs",
                "measurement_scope",
            ):
                if key in worker_result:
                    sample[key] = (
                        {**sample.get(key, {}), **worker_result[key]}
                        if key == "source_identity"
                        else worker_result[key]
                    )
    if observer_terminal_status in {"deferred_resource", "timeout", "cancelled", "canceled"}:
        sample["status"] = observer_terminal_status
    if sample["status"] == "completed" and not sample.get("financial_digest"):
        sample["status"] = "failed"
        sample["error"] = "worker completed without financial digest"
    if int(sample["returncode"]) != 0 and sample["status"] == "completed":
        sample["status"] = "failed"
        sample["error"] = f"worker exited with return code {sample['returncode']}"
    return sample


def _terminate_process_tree(process: subprocess.Popen[str], known: dict[int, Any]) -> None:
    processes_by_pid = {pid: item for pid, item in known.items() if pid != process.pid}
    try:
        root = known.get(process.pid, process)
        processes_by_pid.update((item.pid, item) for item in root.children(recursive=True))
    except Exception:
        pass
    processes = list(processes_by_pid.values())
    for child in reversed(processes):
        try:
            child.terminate()
        except Exception:
            pass
    try:
        process.terminate()
    except Exception:
        pass
    try:
        process.wait(timeout=2.0)
    except Exception:
        pass
    for child in reversed(processes):
        try:
            if child.is_running():
                child.kill()
        except Exception:
            pass
    try:
        if process.poll() is None:
            process.kill()
    except Exception:
        pass


def _drain_stream(stream: Any, path: Path, errors: list[str]) -> None:
    try:
        with path.open("w", encoding="utf-8", errors="replace", newline="") as output:
            for line in iter(stream.readline, ""):
                output.write(line)
                output.flush()
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")


def _run_web_sample(
    *,
    protocol: Mapping[str, Any],
    protocol_path: Path,
    owner: Mapping[str, Any],
    side: str,
    case: str,
    pair_index: int,
    source_root: Path,
    candidate_root: Path,
    data_paths: Mapping[str, Path],
    experiment_root: Path,
    financial_only: bool,
) -> dict[str, Any]:
    started = time.perf_counter()
    owner_id = str(owner.get("id") or "")
    owner_name = str(owner.get("name") or "")
    sample_root = experiment_root / case / owner_name / f"pair_{pair_index:03d}" / side
    sample_root.mkdir(parents=True, exist_ok=True)
    stage_root = sample_root / "source_stage"
    process = None
    known_processes = {}
    try:
        identity = _stage_web_owner(owner=owner, side=side, source_root=source_root, stage_root=stage_root)
        if side == "baseline" and not identity["protocol_source_match"]:
            raise ValueError(
                f"baseline source hash does not match protocol for {owner_id}: "
                f"expected={identity['expected_source_sha256']} actual={identity['actual_source_sha256']}"
            )
        resource_state = _resolve_web_resource_state(protocol)
        deferred = _deferred_start_sample(
            state=resource_state,
            owner_id=owner_id,
            case=case,
            side=side,
            pair_index=pair_index,
            source_identity=identity,
            started=started,
        )
        if deferred is not None:
            return deferred
        if case == "edit" and not isinstance(owner.get("edit"), Mapping):
            return {
                "status": "not_configured",
                "error": "protocol owner has no edit case configuration",
                "owner": owner_id,
                "case": case,
                "side": side,
                "pair_index": pair_index,
                "source_identity": identity,
                "wall_sec": float(time.perf_counter() - started),
            }

        spec_path, capture_path, _payload_path, _spec = _build_worker_spec(
            protocol=protocol,
            owner=owner,
            side=side,
            case=case,
            source_root=source_root,
            stage_root=stage_root,
            data_paths=data_paths,
            sample_root=sample_root,
        )
        measurement_path = sample_root / "measurement_finished.json"
        _spec["measurement_path"] = str(measurement_path.resolve())
        spec_path.write_text(json.dumps(_spec, ensure_ascii=True, sort_keys=True), encoding="utf-8")
        stdout_path = sample_root / "stdout.log"
        stderr_path = sample_root / "stderr.log"
        process, errors, stdout_thread, stderr_thread, root_process, known_processes = _start_web_worker(
            source_root=source_root, spec_path=spec_path, stdout_path=stdout_path, stderr_path=stderr_path
        )
        monitor = _monitor_web_worker(
            process=process,
            root_process=root_process,
            known_processes=known_processes,
            resource_state=resource_state,
            started=started,
            stdout_thread=stdout_thread,
            stderr_thread=stderr_thread,
            errors=errors,
            measurement_path=measurement_path,
        )
        sample: dict[str, Any] = {
            "status": monitor["termination_status"] or ("completed" if monitor["returncode"] == 0 else "failed"),
            "owner": owner_id,
            "case": case,
            "side": side,
            "pair_index": pair_index,
            "returncode": monitor["returncode"],
            "wall_sec": monitor["wall_sec"],
            "peak_rss_bytes": monitor["peak_rss_bytes"],
            "peak_working_set_bytes": monitor["peak_working_set_bytes"],
            "peak_uss_bytes": monitor["peak_uss_bytes"],
            "minimum_available_bytes": monitor["minimum_available_bytes"],
            "memory_observer_cpu_sec": monitor.get("memory_observer_cpu_sec"),
            "memory_observer_wall_sec": monitor.get("memory_observer_wall_sec"),
            "memory_observer_samples": monitor.get("memory_observer_samples"),
            "stdout_path": str(stdout_path.resolve()),
            "stderr_path": str(stderr_path.resolve()),
            "source_identity": identity,
        }
        if errors:
            sample["log_drain_errors"] = list(errors)
        _merge_worker_result(sample, capture_path)
        if financial_only:
            sample["measurement_class"] = "financial_only"
        return sample
    except Exception as exc:
        if process is not None and process.poll() is None:
            _terminate_process_tree(process, known_processes)
        return {
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
            "owner": owner_id,
            "case": case,
            "side": side,
            "pair_index": pair_index,
            "wall_sec": float(time.perf_counter() - started),
        }
