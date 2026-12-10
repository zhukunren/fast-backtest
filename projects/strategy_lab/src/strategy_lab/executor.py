from __future__ import annotations

import base64
import json
import os
import pickle
import queue
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import psutil
from core.runtime.resources import private_tree_bytes as private_bytes

from .candidates import open_candidates
from .engine import bind_program_config, input_identity, load_profile, safe_config_identity
from .identity import digest
from .ledger import RunLedger
from .runtime_guard import FrozenRuntimeChanged, RuntimeGuard
from .validity import PREFIX_AUDIT

STARTUP_MEMORY_REJECTION_LIMIT = 3


class FrozenInputChanged(RuntimeError):
    pass


def available_memory(pool, memory_budget_mb: int | None) -> int:
    """Bound the whole job by RSS as well as host availability.

    Summed RSS conservatively charges shared mappings to each process. It is
    an upper bound, not a measurement of unique physical memory or PSS.
    """
    available = psutil.virtual_memory().available
    if memory_budget_mb is None:
        return available
    retained = 0
    pids = {os.getpid(), *(worker.process.pid for worker in pool)}
    seen = set()
    for pid in pids:
        try:
            root = psutil.Process(pid)
            processes = [root] if pid == os.getpid() else [root, *root.children(recursive=True)]
            for process in processes:
                if process.pid not in seen:
                    seen.add(process.pid)
                    retained += int(process.memory_info().rss)
        except psutil.NoSuchProcess:
            continue
    return min(available, max(0, memory_budget_mb * 1024**2 - retained))


def stop_tree(process):
    try:
        parent = psutil.Process(process.pid)
        children = parent.children(recursive=True)
        for child in reversed(children):
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        if process.poll() is None:
            process.kill()
        psutil.wait_procs(children, timeout=3)
    except psutil.NoSuchProcess:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


class Worker:
    def __init__(self, slot: int, setup: dict, output: Path):
        self.slot = slot
        self.task = None
        self.ready = False
        self.jobs = 0
        self._closed = False
        self.started = time.monotonic()
        self.created = self.started
        self.messages = queue.Queue()
        self.wake_up = None
        self.log = (output / f"worker_{slot}.log").open("ab")
        env = dict(os.environ)
        for name in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
            "NUMBA_NUM_THREADS",
        ):
            env[name] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONUTF8"] = "1"
        if "runtime_snapshot" in setup:
            # Namespace bytecode by the pinned content identity, so a newly
            # edited checkout cannot execute a stale timestamp-based .pyc.
            env["PYTHONPYCACHEPREFIX"] = str(output / "_bytecode" / digest(setup["runtime_snapshot"]["identity"]))
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        self.process = subprocess.Popen(
            [sys.executable, "-m", "strategy_lab.worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            env=env,
            **kwargs,
        )
        threading.Thread(target=self._read, daemon=True).start()
        self.send(setup)

    def _read(self):
        try:
            for line in self.process.stdout:
                self.messages.put(json.loads(line))
                if self.wake_up is not None:
                    self.wake_up.set()
        except Exception as exc:
            self.messages.put({"type": "fatal", "error": f"invalid worker protocol: {exc}"})
        finally:
            self.messages.put({"type": "eof"})
            if self.wake_up is not None:
                self.wake_up.set()

    def send(self, payload):
        self.process.stdin.write((json.dumps(payload, ensure_ascii=True) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def submit(self, task):
        self.task = task
        self.started = time.monotonic()
        self.send(task)

    def failure(self, message, status="failed"):
        return {
            "candidate_id": self.task["candidate_id"],
            "status": status,
            "duration_sec": time.monotonic() - self.started,
            "error": message,
        }

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self.ready and self.task is None and self.process.poll() is None:
                try:
                    self.send({"shutdown": True})
                    self.process.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            stop_tree(self.process)
        finally:
            for stream in (self.process.stdin, self.process.stdout):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass
            self.log.close()


def _poll_worker(worker, *, runtime_id, now, timeout_sec, timer):
    result = None
    became_ready = False
    while not worker.messages.empty():
        message = worker.messages.get_nowait()
        if message["type"] == "ready":
            if message.get("runtime_identity") != runtime_id:
                raise FrozenRuntimeChanged("worker did not acknowledge the frozen runtime")
            worker.ready = became_ready = True
            worker.ready_at = time.monotonic()
            timer.add_many({"worker_ready": worker.ready_at - worker.created})
        elif message["type"] == "result":
            if worker.task is None or message["task_id"] != worker.task["task_id"]:
                raise ValueError("worker returned an unowned task")
            if message.get("runtime_identity") != runtime_id:
                raise FrozenRuntimeChanged("worker result has a different runtime identity")
            result = message["result"]
            worker.feature_affinity = message.get("feature_affinity")
        elif message["type"] == "fatal":
            if message.get("reason") == "runtime_changed":
                raise FrozenRuntimeChanged(message["error"])
            if worker.task is None:
                raise RuntimeError(f"worker initialization failed: {message['error']}")
            result = worker.failure(message["error"])
    if result is None and worker.task:
        if worker.process.poll() is not None:
            result = worker.failure(f"worker exited with code {worker.process.returncode}")
        elif now - worker.started > timeout_sec:
            worker.close()
            result = worker.failure("task wall-clock timeout", "timeout")
    if not worker.ready and now - worker.created > min(timeout_sec, 120):
        raise RuntimeError("worker initialization timed out")
    if not worker.ready and worker.process.poll() is not None:
        raise RuntimeError("worker exited during initialization; see worker log")
    return result, became_ready


def run_batch(batch, profile, output, **options):
    from .identity import write_json
    from .measurement import directory_bytes, resource_measurement

    with resource_measurement() as measured:
        result = _run_batch(batch, profile, output, **options)
    result["measurement"] = {
        **measured,
        "batch_timings_sec": result["batch_timings_sec"],
        "batch_counters": result["batch_counters"],
        "output_bytes": directory_bytes(Path(output).resolve()),
        "scope": "this invocation including validation, worker startup and account tasks; no equal-workload speedup claim",
    }
    write_json(Path(output) / "measurement.json", result["measurement"])
    return result


def _run_batch(
    batch: Path,
    profile: Path,
    output: Path,
    *,
    workers=1,
    worker_memory_mb=6144,
    feature_cache_mb=256,
    worker_max_jobs=256,
    timeout_sec=1800.0,
    resume=False,
    retry_failed=False,
    use_raw_cache=True,
    max_tasks: int | None = None,
    memory_budget_mb: int | None = None,
    candidate_id: str | None = None,
    export_observations=False,
    selection: Path | None = None,
    raw_cache_mb: int | None = None,
    market_cache_dir: Path | None = None,
):
    if workers < 1 or worker_memory_mb < 256 or feature_cache_mb < 0 or worker_max_jobs < 1 or timeout_sec <= 0:
        raise ValueError("invalid workers, memory budget, cache budget, recycling or timeout")
    if feature_cache_mb * 2 > worker_memory_mb:
        raise ValueError("feature cache budget may not exceed half the worker budget")
    if raw_cache_mb is not None and (raw_cache_mb < 1 or raw_cache_mb + feature_cache_mb > worker_memory_mb * 3 // 4):
        raise ValueError(
            "raw + feature cache budgets must leave at least one quarter of the worker budget for transient computation"
        )
    if max_tasks is not None and max_tasks < 1:
        raise ValueError("max_tasks must be positive")
    if memory_budget_mb is not None and memory_budget_mb < 256:
        raise ValueError("whole-job memory budget must be at least 256 MiB")
    if candidate_id is not None and selection is not None:
        raise ValueError("choose either candidate_id or selection")
    requested_workers = workers
    if memory_budget_mb is not None:
        workers = min(workers, max(0, (memory_budget_mb - 1024) // worker_memory_mb))
    batch = Path(batch).resolve()
    output = Path(output).resolve()
    if output == batch or batch in output.parents or output in batch.parents:
        raise ValueError("execution output must be separate from generation output")
    if (
        output.exists()
        and not resume
        and any(
            path.name != ".backtest_output.lock" for path in sorted(output.iterdir(), key=lambda p: p.name.casefold())
        )
    ):
        raise ValueError("run output must be empty; use --resume for an existing run")
    from backtest.orchestration.mode_runners import StageTimer
    from core.runtime.output_lock import output_run_lock
    from data.batch_panel_inputs import resolve_batch_market_root

    timer = StageTimer(enabled=True)
    output.mkdir(parents=True, exist_ok=True)
    with output_run_lock(output, purpose="strategy_lab_run"), ExitStack() as sources:
        with timer.measure("catalog_open"):
            catalog = open_candidates(batch)
        manifest, program = catalog.manifest, catalog.program
        selected_candidates = None
        selection_manifest = None
        if selection is not None:
            from .similarity import read_selection

            selected_candidates, selection_manifest = read_selection(selection, catalog)
            sources.enter_context(selected_candidates)
        with timer.measure("profile_prepare"):
            cfg, data_environment = load_profile(profile, output_root=output / "runtime")
            cfg = bind_program_config(cfg, program)
        # Explicit inner parallelism owns the parallel axis for this profile.
        if cfg.performance.kernel_threads != 1:
            workers = min(workers, 1)
        resource_policy = {
            "requested_workers": requested_workers,
            "worker_limit": workers,
            "kernel_threads": cfg.performance.kernel_threads,
            "worker_private_budget_mb": worker_memory_mb,
            "memory_budget_mb": memory_budget_mb,
            "parent_reserve_mb": 1024,
            "startup_memory_rejection_limit": STARTUP_MEMORY_REJECTION_LIMIT,
            "accounting": "host availability and optional conservative process-tree RSS; shared pages may be counted more than once",
            "worker_private_accounting": "Windows private committed bytes; USS elsewhere when available, otherwise RSS",
        }
        with timer.measure("runtime_snapshot"):
            runtime_guard = RuntimeGuard.capture()
        runtime_id = digest(runtime_guard.snapshot["identity"])
        with timer.measure("input_identity"):
            market_identity = input_identity(cfg)
        binding = {
            "schema": 1,
            "generation": manifest["fingerprint"],
            "candidate_catalog": catalog.binding,
            "source": program.source_sha256,
            "config": safe_config_identity(cfg),
            "input_identity": market_identity,
            "runtime": runtime_guard.snapshot["identity"],
            "feature_cache_mb": feature_cache_mb,
            "raw_cache": use_raw_cache,
            "scheduling_policy": catalog.adapter.scheduling_policy,
            "validity_policy": PREFIX_AUDIT,
        }
        if export_observations:
            binding["account_observations"] = "account-observations-v1"
        if raw_cache_mb is not None:
            binding["raw_cache_mb"] = raw_cache_mb
        if selection_manifest is not None:
            binding["selection"] = {
                "identity": selection_manifest["identity"],
                "content": selection_manifest["selection_digest"],
            }
        market_root = resolve_batch_market_root(
            output / "market_inputs",
            market_cache_dir,
            batch,
            output,
            *(Path(item[0]) for item in binding["input_identity"]["stamps"]),
        )
        with timer.measure("ledger_prepare"):
            ledger = RunLedger(
                output,
                identity=binding,
                candidates=batch / "candidates.sqlite",
                expected_count=1
                if candidate_id is not None
                else len(selected_candidates)
                if selected_candidates is not None
                else manifest["counts"]["accepted"],
                resume=resume,
                candidate_manifest=manifest,
                selected_candidate_id=candidate_id,
                catalog_source=catalog,
                selected_candidates=selected_candidates,
                feature_affinity=catalog.adapter.kind == "native" and feature_cache_mb > 0,
            )
        pool = []
        wake_up = threading.Event()
        counters = {
            "workers_started": 0,
            "peak_worker_processes": 0,
            "peak_active_tasks": 0,
            "peak_worker_private_bytes": 0,
            "feature_affinity_claims": 0,
            "claim_transactions": 0,
            "result_transactions": 0,
        }

        def checkpoint(status, **extra):
            return ledger.checkpoint(status, batch_timings_sec=timer.snapshot(), batch_counters=dict(counters), **extra)

        memory_bytes = worker_memory_mb * 1024**2
        try:
            with ledger.connection:
                ledger.connection.execute(
                    "INSERT OR REPLACE INTO metadata VALUES ('resource_policy',?)", (json.dumps(resource_policy),)
                )
            if workers < 1:
                return checkpoint("blocked_memory", resource_policy=resource_policy)
            if retry_failed:
                ledger.retry_failed()
            setup = {
                "source": str(program.path),
                "source_sha256": program.source_sha256,
                "author_protocol": catalog.adapter.kind,
                "program_protocol": getattr(program, "protocol", None),
                "config": base64.b64encode(pickle.dumps(cfg)).decode("ascii"),
                "data_environment": data_environment,
                "output": str(output),
                "market_root": str(market_root),
                "feature_cache_bytes": feature_cache_mb * 1024**2,
                "raw_cache_bytes": (min(512, worker_memory_mb // 4) if raw_cache_mb is None else raw_cache_mb)
                * 1024**2,
                "use_raw_cache": use_raw_cache,
                "export_observations": export_observations,
                "parent_pid": os.getpid(),
                "input_identity": binding["input_identity"],
                "runtime_snapshot": runtime_guard.snapshot,
                "parent_created": psutil.Process().create_time(),
            }
            last_memory = last_checkpoint = last_report = 0.0
            finished_this_call = 0
            submitted = 0
            startup_memory_rejections = 0
            while ledger.counts["pending"] or ledger.counts["running"]:
                wake_up.clear()
                now = time.monotonic()
                memory_check_due = now - last_memory >= 0.5
                completed = []
                for worker in list(pool):
                    result, became_ready = _poll_worker(
                        worker, runtime_id=runtime_id, now=now, timeout_sec=timeout_sec, timer=timer
                    )
                    memory_check_due = memory_check_due or became_ready
                    if result is not None:
                        completed.append((worker, result))
                        if result.get("fatal_batch"):
                            break
                if completed:
                    with timer.measure("ledger_commit"):
                        ledger.complete_many((worker.task, result) for worker, result in completed)
                    counters["result_transactions"] += 1
                    for worker, result in completed:
                        feature_sec = (result.get("timings_sec") or {}).get("batch_panel_build_features")
                        if feature_sec is not None:
                            stage = "resident_task_features" if worker.jobs else "first_task_features"
                            timer.add_many({stage: feature_sec})
                        finished_this_call += 1
                        worker.jobs += 1
                        worker.task = None
                        if result.get("fatal_batch"):
                            if result.get("fatal_reason") == "runtime_changed":
                                raise FrozenRuntimeChanged(result.get("error", "frozen runtime changed"))
                            raise FrozenInputChanged(result.get("error", "frozen inputs changed"))
                        if result["status"] not in {"completed", "no_signal"} or worker.jobs >= worker_max_jobs:
                            with timer.measure("worker_recycle"):
                                worker.close()
                            pool.remove(worker)
                if memory_check_due:
                    available = available_memory(pool, memory_budget_mb)
                    for worker in list(pool):
                        private = private_bytes(worker.process.pid)
                        counters["peak_worker_private_bytes"] = max(counters["peak_worker_private_bytes"], private)
                        if private > memory_bytes or available < 128 * 1024**2:
                            if worker.task:
                                with timer.measure("ledger_commit"):
                                    ledger.complete(
                                        worker.task,
                                        worker.failure("worker/job memory budget or host memory floor exceeded"),
                                    )
                                counters["result_transactions"] += 1
                                worker.task = None
                                finished_this_call += 1
                            elif worker.jobs == 0:
                                startup_memory_rejections += 1
                            worker.close()
                            pool.remove(worker)
                    last_memory = now
                idle = []
                for worker in list(pool):
                    if worker.ready and worker.task is None and worker.process.poll() is not None:
                        worker.close()
                        pool.remove(worker)
                        continue
                    if worker.ready and worker.task is None:
                        idle.append(worker)
                if max_tasks is not None:
                    idle = idle[: max_tasks - submitted]
                if idle and ledger.counts["pending"]:
                    with timer.measure("ledger_claim"):
                        tasks = ledger.claim_many(getattr(worker, "feature_affinity", None) for worker in idle)
                    counters["claim_transactions"] += int(bool(tasks))
                    with timer.measure("task_dispatch"):
                        for worker, task in zip(idle, tasks, strict=False):
                            if worker.jobs == 0:
                                timer.add_many({"first_dispatch_wait": time.monotonic() - worker.ready_at})
                            worker.submit(task)
                            counters["feature_affinity_claims"] += int(task["matched_feature_affinity"])
                    submitted += len(tasks)
                counters["peak_active_tasks"] = max(counters["peak_active_tasks"], ledger.counts["running"])
                if (
                    max_tasks is not None
                    and submitted >= max_tasks
                    and not ledger.counts["running"]
                    and ledger.counts["pending"]
                ):
                    return checkpoint(
                        "paused_limit", finished_this_call=finished_this_call, resource_policy=resource_policy
                    )
                if not ledger.counts["pending"] and not ledger.counts["running"]:
                    break
                if startup_memory_rejections >= STARTUP_MEMORY_REJECTION_LIMIT and not pool:
                    return checkpoint(
                        "blocked_memory",
                        reason="worker startup repeatedly exceeded the private-memory budget or host memory floor",
                        startup_memory_rejections=startup_memory_rejections,
                        finished_this_call=finished_this_call,
                        resource_policy=resource_policy,
                    )
                if (
                    startup_memory_rejections < STARTUP_MEMORY_REJECTION_LIMIT
                    and len(pool) < workers
                    and ledger.counts["pending"]
                    and (max_tasks is None or submitted < max_tasks)
                ):
                    headroom = sum(max(0, memory_bytes - private_bytes(worker.process.pid)) for worker in pool)
                    required = 1024**3 + memory_bytes + headroom
                    available = available_memory(pool, memory_budget_mb)
                    if available >= required:
                        runtime_guard.check()
                        slot = next(index for index in range(workers) if all(item.slot != index for item in pool))
                        with timer.measure("worker_launch"):
                            worker = Worker(slot, setup, output)
                            worker.wake_up = wake_up
                            pool.append(worker)
                        counters["workers_started"] += 1
                        counters["peak_worker_processes"] = max(counters["peak_worker_processes"], len(pool))
                    elif not pool:
                        return checkpoint(
                            "blocked_memory",
                            available_bytes=available,
                            required_bytes=required,
                            resource_policy=resource_policy,
                        )
                if now - last_checkpoint >= 1:
                    checkpoint("running", active_workers=len(pool), resource_policy=resource_policy)
                    last_checkpoint = now
                if now - last_report >= 10:
                    print(
                        f"[BATCH] done={ledger.counts['done']} failed={ledger.counts['failed']} "
                        f"pending={ledger.counts['pending']} total={ledger.total} workers={len(pool)}",
                        file=sys.stderr,
                        flush=True,
                    )
                    last_report = now
                wake_up.wait(0.02)
            return checkpoint("completed", finished_this_call=finished_this_call, resource_policy=resource_policy)
        except FrozenRuntimeChanged as exc:
            checkpoint("runtime_changed", error=str(exc))
            raise
        except FrozenInputChanged:
            checkpoint("input_changed")
            raise
        except KeyboardInterrupt:
            checkpoint("interrupted")
            raise
        except BaseException:
            checkpoint("interrupted")
            raise
        finally:
            for worker in pool:
                worker.close()
            ledger.close()
