"""Bounded resident CLI supervisor; all durable results belong to one ledger."""

from __future__ import annotations

import base64
import hashlib
import importlib.metadata
import json
import os
import pickle
import subprocess
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from core.output_lock import output_run_lock
from core.research_identity import stable_hash
from tools._support.strategy_batch_ledger import BatchLedger


def _validate_output_directory(path: Path, *, root: Path, resume: bool) -> Path:
    resolved = path.expanduser().resolve()
    if resolved.parent == resolved or resolved in {root.resolve(), (root / "tools").resolve(), Path.home().resolve()}:
        raise ValueError(f"batch output must be a dedicated directory: {resolved}")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError(f"batch output is not a directory: {resolved}")
    if resolved.is_dir() and not resume:
        existing = [
            p.name
            for p in sorted(resolved.iterdir(), key=lambda p: p.name.casefold())
            if p.name != ".backtest_output.lock"
        ]
        if existing:
            if (resolved / "batch.sqlite").is_file():
                raise ValueError(
                    f'批次目录已有账本：{resolved}。续跑请使用 --output-dir "{resolved}" --resume；新任务请指定空目录。'
                )
            raise ValueError(
                f"输出目录非空且没有 batch.sqlite：{resolved}。请选择新的空目录；旧版 CSV/checkpoint 不能直接续跑。"
            )
    return resolved


def runtime_identity(root: Path) -> str:
    digest = hashlib.sha256()
    paths = [root / "tools/multi_strategy_backtest.py"]
    for directory in (
        "app",
        "backtest",
        "config",
        "core",
        "data",
        "quant_runtime",
        "runtime_lifecycle",
        "strategies",
        "trading",
    ):
        paths.extend((root / directory).rglob("*.py"))
    paths.extend((root / "tools/_support").glob("strategy_batch_*.py"))
    for path in sorted(paths, key=lambda p: str(p).casefold()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def available_bytes() -> int:
    import psutil

    return int(psutil.virtual_memory().available)


def private_tree_bytes(pid: int) -> int:
    import psutil

    try:
        parent = psutil.Process(pid)
        processes = [parent, *parent.children(recursive=True)]
    except psutil.NoSuchProcess:
        return 0
    total = 0
    for process in processes:
        try:
            memory = process.memory_full_info()
            total += int(getattr(memory, "uss", memory.rss))
        except psutil.NoSuchProcess:
            continue
    return total


class BatchWorker:
    def __init__(self, *, slot: int, setup: dict, directory: Path, memory_bytes: int, batch_api: Any):
        self.batch_api = batch_api
        self.slot = slot
        directory.mkdir(parents=True, exist_ok=True)
        self.worker_id = uuid4().hex
        self.result_path = directory / f"result_{self.worker_id}.json"
        self.log = (directory / "worker.log").open("wb")
        env = dict(os.environ)
        for name in (
            "KERNEL_THREADS",
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
            "NUMBA_NUM_THREADS",
        ):
            env[name] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONUTF8"] = "1"
        self.job = None
        self.jobs = 0
        self.memory_bytes = memory_bytes
        self.last_memory_check = 0.0
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "tools._support.strategy_batch_worker"],
                cwd=batch_api.ROOT,
                stdin=subprocess.PIPE,
                stdout=self.log,
                stderr=self.log,
                env=env,
                **batch_api._child_creation_kwargs(),
            )
            batch_api._ACTIVE_CHILD_PROCESSES.add(self.process)
            self.send({**setup, "result_path": str(self.result_path), "worker_id": self.worker_id})
        except BaseException:
            if getattr(self, "process", None) is not None:
                self.close()
            else:
                self.log.close()
            raise

    def send(self, value: dict) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write((json.dumps(value, ensure_ascii=True) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def submit(self, job: dict) -> None:
        self.result_path.unlink(missing_ok=True)
        self.job = job
        self.started = time.monotonic()
        self.send(job)

    def failure(self, message: str, *, timeout: bool = False) -> dict:
        assert self.job is not None
        return self.batch_api._result_to_payload(
            self.batch_api.StrategyResult(
                module=self.job["module"],
                status="timeout" if timeout else "failed",
                duration=time.monotonic() - self.started,
                output_dir=self.result_path.parent,
                error=message,
                timed_out=timeout,
                exit_code=self.process.poll(),
            )
        )

    def poll(self, timeout: float) -> dict | None:
        if self.job is None:
            return None
        if self.result_path.is_file():
            message = json.loads(self.result_path.read_text(encoding="utf-8"))
            if message.get("worker_id") != self.worker_id:
                raise RuntimeError("resident worker result belongs to another worker generation")
            if message["task_id"] != self.job["id"]:
                raise RuntimeError("resident worker result belongs to another task")
            if message["result"].get("module") != self.job["module"]:
                raise RuntimeError("resident worker result belongs to another strategy")
            return message["result"]
        if self.process.poll() is not None:
            return self.failure(f"resident worker exited with code {self.process.returncode}; see {self.log.name}")
        if timeout and time.monotonic() - self.started > timeout:
            self.close()
            return self.failure("strategy wall-clock timeout", timeout=True)
        if time.monotonic() - self.last_memory_check > 0.5:
            self.last_memory_check = time.monotonic()
            try:
                exceeded = private_tree_bytes(self.process.pid) > self.memory_bytes
                pressure = available_bytes() < 128 * 1024**2
            except Exception as exc:
                self.close()
                return self.failure(f"cannot verify worker memory budget: {exc}")
            if exceeded or pressure:
                self.close()
                return self.failure("worker memory limit exceeded" if exceeded else "host memory pressure")
        return None

    def close(self) -> None:
        if not self.log.closed:
            if self.process.poll() is None and self.job is None:
                try:
                    self.send({"shutdown": True})
                    self.process.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            self.batch_api._terminate_process_tree(self.process, force_tree=True)
            self.batch_api._ACTIVE_CHILD_PROCESSES.discard(self.process)
            if self.process.stdin is not None:
                self.process.stdin.close()
            self.log.close()
            self.result_path.unlink(missing_ok=True)


def _supervise(*, batch_api: Any, ledger, writer, setup, cli, output_dir, worker_factory=BatchWorker) -> int:
    from core import resolve_worker_count

    limit = min(resolve_worker_count(cli.outer_workers, default=1), max(1, ledger.total))
    memory_bytes = cli.worker_memory_mb * 1024**2
    workers: list[BatchWorker] = []
    last_checkpoint = 0.0
    last_report = 0.0
    try:
        while ledger.finished < ledger.total:
            for worker in list(workers):
                if worker.job is None:
                    continue
                try:
                    payload = worker.poll(cli.timeout_sec)
                except Exception as exc:
                    payload = worker.failure(str(exc))
                if payload is None:
                    continue
                payload["checkpoint_path"] = str(ledger.path)
                ledger.complete(worker.job["id"], payload)
                writer.write(
                    batch_api._result_from_payload(payload, module=worker.job["module"], fallback_output=output_dir)
                )
                worker.job = None
                if payload.get("fatal_batch"):
                    ledger.checkpoint(status="input_changed")
                    print("[ERROR] Batch market inputs changed; pending tasks were not executed.")
                    return 2
                worker.jobs += 1
                if (
                    worker.jobs >= cli.worker_max_jobs
                    or payload["status"] not in {"completed", "no_signal"}
                    or worker.process.poll() is not None
                ):
                    worker.close()
                    workers.remove(worker)
            for worker in list(workers):
                if worker.job is None:
                    if worker.process.poll() is not None:
                        worker.close()
                        workers.remove(worker)
                        continue
                    job = ledger.claim()
                    if job is not None:
                        try:
                            worker.submit(job)
                        except Exception as exc:
                            worker.job = job
                            payload = worker.failure(f"worker submission failed: {exc}")
                            ledger.complete(job["id"], payload)
                            writer.write(
                                batch_api._result_from_payload(
                                    payload, module=job["module"], fallback_output=output_dir
                                )
                            )
                            worker.close()
                            workers.remove(worker)
            if ledger.finished >= ledger.total:
                break
            if len(workers) < limit:
                # Reserve both existing workers' unallocated headroom and the
                # new process. Never bypass admission for the first worker.
                headroom = sum(max(0, memory_bytes - private_tree_bytes(w.process.pid)) for w in workers)
                required = 1024**3 + memory_bytes + headroom
                available = available_bytes()
                if available >= required:
                    job = ledger.claim()
                    if job is not None:
                        slot = next(i for i in range(limit) if all(w.slot != i for w in workers))
                        worker = None
                        try:
                            worker = worker_factory(
                                slot=slot,
                                setup=setup,
                                directory=output_dir / "_workers" / str(slot),
                                memory_bytes=memory_bytes,
                                batch_api=batch_api,
                            )
                            worker.submit(job)
                            workers.append(worker)
                        except Exception as exc:
                            if worker is not None:
                                worker.close()
                            payload = batch_api._result_to_payload(
                                batch_api.StrategyResult(
                                    module=job["module"],
                                    status="failed",
                                    duration=0,
                                    output_dir=output_dir,
                                    error=f"worker startup failed: {exc}",
                                )
                            )
                            ledger.complete(job["id"], payload)
                            writer.write(
                                batch_api._result_from_payload(
                                    payload, module=job["module"], fallback_output=output_dir
                                )
                            )
                elif not workers:
                    ledger.checkpoint(status="blocked_memory", available_bytes=available, required_bytes=required)
                    print("[WARN] Memory admission refused; pending tasks retained for --resume.")
                    return 2
            if time.monotonic() - last_checkpoint >= 1:
                ledger.checkpoint(status="running", active_workers=len(workers))
                last_checkpoint = time.monotonic()
            if time.monotonic() - last_report >= 10:
                print(
                    f"[BATCH] completed={ledger.finished}/{ledger.total} failed={ledger.failed} workers={len(workers)}",
                    flush=True,
                )
                last_report = time.monotonic()
            time.sleep(0.02)
        ledger.checkpoint(status="completed", active_workers=0)
        return 1 if ledger.failed else 0
    except KeyboardInterrupt:
        ledger.checkpoint(status="interrupted")
        return 130
    except BaseException:
        ledger.checkpoint(status="interrupted")
        raise
    finally:
        for worker in workers:
            worker.close()


def run_resident_batch(cli, targets: list[str], output_dir: Path, *, batch_api: Any) -> int:
    import psutil

    from backtest.engines import ENGINE_REGISTRY
    from config import get_config
    from core.config_validator import validate_config
    from data.batch_panel_inputs import market_input_files, market_input_stamp

    output_dir = _validate_output_directory(output_dir, root=batch_api.ROOT, resume=cli.resume)
    # Match the established CLI data-source boundary before capturing bundle
    # identity; run_one also removes these test-fixture overrides.
    os.environ.pop("LOCAL_DATA_DIR", None)
    os.environ.pop("SAMPLE_DATA_DIR", None)
    cfg = get_config(reload=True)
    cfg = replace(
        cfg,
        performance=replace(cfg.performance, kernel_threads=1, outer_workers=1),
        run=replace(cfg.run, plot_net_value=False, clear_outputs=False, clear_all_tables=False, quiet=True),
    )
    errors, _ = validate_config(cfg, engine_catalog=ENGINE_REGISTRY)
    if errors:
        raise ValueError("; ".join(errors))
    files = market_input_files(cfg)
    stamp = market_input_stamp(files)
    options = batch_api._build_batch_runtime_options(cfg, keep_artifacts=cli.keep_artifacts)
    packages = {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "pyarrow", "numba")}
    identity = stable_hash(
        {
            "schema": 2,
            "config": asdict(cfg),
            "data": stamp,
            "runtime": runtime_identity(batch_api.ROOT),
            "python": sys.version,
            "packages": packages,
            "artifact_policy": options.artifact_policy,
        }
    )
    with output_run_lock(output_dir, purpose="resident_strategy_batch"):
        if not cli.resume and (output_dir / "summary.csv").exists():
            raise ValueError("summary.csv already exists; use --resume or a new output directory")
        ledger = BatchLedger(output_dir / "batch.sqlite", identity=identity, resume=cli.resume)
        try:
            ledger.seed(targets, root=batch_api.ROOT, resume=cli.resume)
            if cli.retry_failed:
                ledger.retry_failed()
            setup = {
                "parent_pid": os.getpid(),
                "parent_created": psutil.Process().create_time(),
                "data_stamp": stamp,
                "config": base64.b64encode(pickle.dumps(cfg)).decode("ascii"),
                "keep_artifacts": cli.keep_artifacts,
                "artifact_policy": options.artifact_policy,
                "git_snapshot": options.git_snapshot,
                "output_root": str(batch_api._default_work_output(output_dir, keep_artifacts=cli.keep_artifacts)),
                "market_root": str(output_dir / "_market_inputs"),
                "reuse_panel": not cli.no_panel_reuse,
                "market_bytes": min(512, cli.worker_memory_mb // 4) * 1024**2,
            }
            with batch_api.SummaryCsvWriter(output_dir) as writer:
                for payload in ledger.results():
                    writer.write(
                        batch_api._result_from_payload(payload, module=payload["module"], fallback_output=output_dir)
                    )
                code = _supervise(
                    batch_api=batch_api, ledger=ledger, writer=writer, setup=setup, cli=cli, output_dir=output_dir
                )
            print(output_dir / "summary.csv")
            return code
        finally:
            ledger.close()
