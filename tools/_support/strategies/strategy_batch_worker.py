"""Serial, trusted local-strategy worker with independent strategy modules.

Setup arrives on the owned stdin pipe; configuration is never persisted or
reloaded between jobs. This is the existing local CLI trust boundary, not the
Web untrusted-code execution port.
"""

from __future__ import annotations

import base64
import gc
import json
import os
import pickle
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace


def _watch_parent(pid: int, created: float) -> None:
    import psutil

    from tools import multi_strategy_backtest as batch

    while True:
        try:
            alive = psutil.Process(pid).create_time() == created
        except psutil.Error:
            alive = False
        if not alive:
            batch._terminate_process_tree(SimpleNamespace(pid=os.getpid()), force_tree=True)
            os._exit(1)
        time.sleep(0.5)


def _reap_children() -> None:
    import psutil

    children = psutil.Process().children(recursive=True)
    for child in reversed(children):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(children, timeout=3)
    if alive:
        raise RuntimeError("strategy descendants could not be reaped")


def main() -> int:
    setup = json.loads(sys.stdin.buffer.readline())
    cfg = pickle.loads(base64.b64decode(setup["config"]))  # trusted parent-owned anonymous pipe
    from core.contracts.execution import get_execution_policy
    from data.batch_panel_inputs import BatchPanelInputs, market_input_stamp
    from tools import multi_strategy_backtest as batch
    from tools._support.strategies.strategy_batch_ledger import source_hash

    policy = get_execution_policy(cfg)
    threading.Thread(target=_watch_parent, args=(setup["parent_pid"], setup["parent_created"]), daemon=True).start()
    options = batch.BatchRuntimeOptions(
        write_run_metadata=setup["keep_artifacts"],
        write_running_metadata=False,
        write_logs=setup["keep_artifacts"],
        git_snapshot=setup.get("git_snapshot"),
        artifact_policy=setup["artifact_policy"],
    )
    inputs = (
        BatchPanelInputs(Path(setup["market_root"]), cfg=cfg, max_bytes=setup["market_bytes"])
        if setup["reuse_panel"]
        else None
    )
    baseline_environment = dict(os.environ)
    baseline_cwd = Path.cwd()
    destination = Path(setup["result_path"])
    expected_stamp = tuple(tuple(item) for item in setup["data_stamp"])
    input_files = tuple(Path(item[0]) for item in expected_stamp)
    try:
        if "ready_path" in setup:
            Path(setup["ready_path"]).touch()
        while raw := sys.stdin.buffer.readline():
            job = json.loads(raw)
            if job.get("shutdown"):
                return 0
            started = time.perf_counter()
            market_before = inputs.stats() if inputs is not None else {}
            modules_before = set(sys.modules)
            try:
                if market_input_stamp(input_files) != expected_stamp:
                    raise ValueError("batch market input changed after admission")
                path = Path(job["source_path"])
                if source_hash(path) != job["source_sha256"]:
                    raise ValueError("strategy source changed after the batch manifest was captured")
                with inputs.run_scope() if inputs is not None else nullcontext():
                    result = batch.run_one(
                        job["module"],
                        base_cfg=cfg,
                        base_execution_policy=policy,
                        base_output=Path(setup["output_root"]),
                        cleanup_output=not setup["keep_artifacts"],
                        runtime_options=options,
                        market_inputs=inputs,
                    )
                if source_hash(path) != job["source_sha256"]:
                    raise ValueError("strategy source changed during execution")
                if market_input_stamp(input_files) != expected_stamp:
                    raise ValueError("batch market input changed during execution")
                payload = batch._result_to_payload(result)
                market_after = inputs.stats() if inputs is not None else {}
                payload["worker"] = {
                    "pid": os.getpid(),
                    "market_inputs": market_after,
                    "market_view_task_delta": {
                        key: value - market_before[key]
                        for key, value in market_after.items()
                        if key.startswith(("view_", "lease_hit_", "column_")) or key == "columns_loaded"
                    },
                }
            except Exception as exc:
                payload = batch._result_to_payload(
                    batch.StrategyResult(
                        module=job["module"],
                        status="failed",
                        duration=0.0,
                        output_dir=Path(setup["output_root"]),
                        error=str(exc),
                    )
                )
                try:
                    payload["fatal_batch"] = market_input_stamp(input_files) != expected_stamp
                except Exception:
                    payload["fatal_batch"] = True
            finally:
                # Fresh module dictionaries for subsequent independent strategies;
                # keep framework modules and their native/JIT initialization warm.
                for name in tuple(sys.modules):
                    if name not in modules_before and (
                        name.startswith("strategy_module_") or name.startswith("strategy_library.")
                    ):
                        sys.modules.pop(name, None)
                os.environ.clear()
                os.environ.update(baseline_environment)
                os.chdir(baseline_cwd)
                _reap_children()
                gc.collect()
            payload["worker_duration_sec"] = time.perf_counter() - started
            batch._write_json_atomic(
                destination, {"worker_id": setup["worker_id"], "task_id": job["id"], "result": payload}
            )
    finally:
        if inputs is not None:
            inputs.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
