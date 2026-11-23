"""Owned local worker. Setup uses a trusted anonymous pipe, never user pickle files."""

from __future__ import annotations

import base64
import contextlib
import gc
import json
import os
import pickle
import sys
import threading
import time
import traceback
from pathlib import Path


def _send(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=True, allow_nan=False) + "\n")
    sys.stdout.flush()


def _watch_parent(pid: int, created: float):
    import psutil

    while True:
        try:
            if psutil.Process(pid).create_time() != created:
                _reap_children()
                os._exit(1)
        except psutil.Error:
            _reap_children()
            os._exit(1)
        time.sleep(0.5)


def _reap_children():
    import psutil

    children = psutil.Process().children(recursive=True)
    for child in reversed(children):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(children, timeout=3)


def main() -> int:
    session = None
    try:
        setup = json.loads(sys.stdin.buffer.readline())
        threading.Thread(target=_watch_parent, args=(setup["parent_pid"], setup["parent_created"]), daemon=True).start()
        cfg = pickle.loads(base64.b64decode(setup["config"]))  # Only our parent-owned pipe.
        data_environment = setup["data_environment"]
        if "LOCAL_DATA_DIR" in data_environment:
            os.environ.pop("SAMPLE_DATA_DIR", None)
        os.environ.update(data_environment)
        baseline_environment = dict(os.environ)
        baseline_cwd = Path.cwd()
        with open(os.devnull, "w", encoding="utf-8") as quiet:
            with contextlib.redirect_stdout(quiet):
                from .engine import EngineSession
                from .identity import digest
                from .native_module import NativeModuleProgram
                from .program import BatchProgram
                from .runtime_guard import RuntimeGuard

                runtime_guard = RuntimeGuard.verify_worker(setup["runtime_snapshot"])
                runtime_id = digest(runtime_guard.snapshot["identity"])
                author_protocol = setup.get("author_protocol", "batch")
                if author_protocol not in {"batch", "native"}:
                    raise ValueError("unknown worker author protocol")
                program = (
                    BatchProgram(Path(setup["source"]))
                    if author_protocol == "batch"
                    else NativeModuleProgram(Path(setup["source"]), protocol=setup["program_protocol"])
                )
                if program.source_sha256 != setup["source_sha256"]:
                    raise ValueError("worker source differs from the frozen batch")
                session = EngineSession(
                    cfg,
                    program,
                    Path(setup["output"]),
                    feature_cache_bytes=setup["feature_cache_bytes"],
                    raw_cache_bytes=setup["raw_cache_bytes"],
                    use_raw_cache=setup["use_raw_cache"],
                    export_observations=setup.get("export_observations", False),
                    market_root=Path(setup["market_root"]) if setup.get("market_root") else None,
                )
                if digest(session.inputs_identity) != digest(setup["input_identity"]):
                    raise ValueError("worker market input identity differs from the frozen run")
            _send({"type": "ready", "pid": os.getpid(), "runtime_identity": runtime_id})
            while raw := sys.stdin.buffer.readline():
                task = json.loads(raw)
                if task.get("shutdown"):
                    return 0
                started = time.perf_counter()
                guard_sec = 0.0
                try:
                    check_started = time.perf_counter()
                    runtime_guard.check()
                    guard_sec += time.perf_counter() - check_started
                    with contextlib.redirect_stdout(quiet):
                        result = session.execute(task)
                    check_started = time.perf_counter()
                    runtime_guard.check()
                    guard_sec += time.perf_counter() - check_started
                except Exception as exc:
                    from .runtime_guard import FrozenRuntimeChanged

                    result = {
                        "candidate_id": task["candidate_id"],
                        "status": "failed",
                        "duration_sec": time.perf_counter() - started,
                        "error": f"{type(exc).__name__}: {exc}",
                        "traceback": traceback.format_exc()[-16000:],
                    }
                    try:
                        session.check_inputs()
                    except Exception:
                        result["fatal_batch"] = True
                    if isinstance(exc, FrozenRuntimeChanged):
                        result.update(fatal_batch=True, fatal_reason="runtime_changed")
                finally:
                    _reap_children()
                    os.environ.clear()
                    os.environ.update(baseline_environment)
                    os.chdir(baseline_cwd)
                    gc.collect()
                result["runtime_identity"] = runtime_id
                result["runtime_guard_sec"] = guard_sec
                result["worker_duration_sec"] = time.perf_counter() - started
                _send(
                    {
                        "type": "result",
                        "task_id": task["task_id"],
                        "feature_affinity": result.pop("feature_affinity", None),
                        "result": result,
                        "pid": os.getpid(),
                        "runtime_identity": runtime_id,
                    }
                )
                if result["status"] not in {"completed", "no_signal"}:
                    return 1
    except Exception as exc:
        from .runtime_guard import FrozenRuntimeChanged

        _send(
            {
                "type": "fatal",
                "error": f"{type(exc).__name__}: {exc}",
                "reason": "runtime_changed" if isinstance(exc, FrozenRuntimeChanged) else "initialization_failed",
                "traceback": traceback.format_exc()[-16000:],
            }
        )
        return 2
    finally:
        if session is not None:
            session.close()
        _reap_children()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
