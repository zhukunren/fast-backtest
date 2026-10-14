"""Owned asynchronous research jobs, durable idempotency and budget reservation."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from uuid import uuid4

from web.codex_contract import qualified, valid_backtest
from web.codex_result_projection import public_error, summary_feedback
from web.codex_runtime_port import CodexRequestError
from web.task_lease import TaskOwnershipError


def _digest(value):
    return hashlib.sha256(value).hexdigest()


class ToolJobs:
    def __init__(self, lease, principal, checkpoint, runtime):
        self.runtime = runtime
        self.lease, self.principal, self.checkpoint = lease, principal, checkpoint
        self.threads = {}
        self.lock = threading.Lock()
        self.changed = threading.Event()
        self.stopped = threading.Event()

    def _check(self):
        if self.stopped.is_set():
            raise RuntimeError("research_job_stopped")
        self.checkpoint()

    def task(self):
        return self.runtime.get_run(self.lease.task_id, principal=self.principal)

    def _mutate(self, action):
        def owned(payload):
            if payload.get("owner_id") != self.principal.user_id:
                raise TaskOwnershipError("foreign research job")
            action(payload)

        return self.lease._state._mutate_lease(self.lease, owned)

    def submit(self, kind, arguments, source_path, output):
        self._check()
        expected = {"idempotency_key", "expected_revision"} if kind == "backtest" else {"idempotency_key", "code"}
        if set(arguments) != expected:
            raise CodexRequestError("tool_arguments_invalid")
        token = arguments["idempotency_key"]
        if type(token) is not str or not 1 <= len(token) <= 128:
            raise CodexRequestError("tool_arguments_invalid")
        if kind == "experiment" and (type(arguments["code"]) is not str or len(arguments["code"].encode()) > 200000):
            raise CodexRequestError("tool_arguments_invalid")
        job_id = "job-" + _digest((kind + "\n" + token).encode())
        arguments_hash = _digest(json.dumps(arguments, sort_keys=True, allow_nan=False).encode())
        directory = output / "jobs" / job_id
        with self.lock:
            created: list[bool] = []
            self._mutate(
                lambda task: self._reserve(
                    task, job_id, kind, arguments, arguments_hash, source_path, directory, created
                )
            )
            if created:
                thread = threading.Thread(
                    target=self._run, args=(job_id, kind, source_path, directory), daemon=True, name=job_id
                )
                self.threads[job_id] = thread
                try:
                    thread.start()
                except Exception as exc:
                    self._fail(job_id, exc)
                    raise
        return self.get(job_id)

    def _reserve(self, task, job_id, kind, arguments, arguments_hash, source_path, directory, created):
        if task.get("cancellation_requested") or self.stopped.is_set():
            raise CodexRequestError("research_job_stopped")
        jobs = task.setdefault("tool_jobs", {})
        if job_id in jobs:
            if jobs[job_id]["arguments_hash"] != arguments_hash:
                raise CodexRequestError("idempotency_key_conflict", 409)
            return
        self._admit(task, kind)
        directory.mkdir(parents=True, exist_ok=True)
        revision = None
        if kind == "backtest":
            source = source_path.read_bytes()
            revision = _digest(source)
            if revision != arguments["expected_revision"] or revision != task.get("source_hash"):
                raise CodexRequestError("candidate_revision_changed", 409)
            (directory / "candidate.py").write_bytes(source)
        else:
            (directory / "experiment.py").write_text(arguments["code"], encoding="utf-8")
        counter = "backtest_used" if kind == "backtest" else "experiment_used"
        task[counter] = int(task.get(counter, 0)) + 1
        jobs[job_id] = {"kind": kind, "status": "running", "revision": revision, "arguments_hash": arguments_hash}
        task["tool_pending_job"] = job_id
        task["status"] = "backtesting" if kind == "backtest" else "experimenting"
        if kind == "backtest":
            task["iteration"] = task[counter]
        created.append(True)

    @staticmethod
    def _admit(task, kind):
        if task.get("tool_pending_job"):
            raise CodexRequestError("research_job_in_progress", 409)
        if task.get("isolation_cleanup_pending"):
            raise CodexRequestError("sandbox_cleanup_unconfirmed", 409)
        if task.get("steer_messages"):
            raise CodexRequestError("pending_user_input", 409)
        if task.get("tool_qualified") or task.get("tool_validated"):
            raise CodexRequestError("research_already_completed", 409)
        counter = "backtest_used" if kind == "backtest" else "experiment_used"
        limit = task["request"]["iterations"] if kind == "backtest" else max(4, task["request"]["iterations"] * 4)
        if int(task.get(counter, 0)) >= limit:
            raise CodexRequestError("research_job_budget_exhausted", 409)

    def get(self, job_id):
        self._check()
        job = self.task().get("tool_jobs", {}).get(job_id) if type(job_id) is str else None
        if job is None:
            raise CodexRequestError("job_not_found", 404)
        result = {"job_id": job_id, "kind": job["kind"], "status": job["status"]}
        if job["status"] == "running" and job_id not in self.threads:
            return {**result, "status": "outcome_unconfirmed", "ok": False}
        for key in ("result", "error", "fatal"):
            if key in job:
                result[key] = job[key]
        return result

    def _run(self, job_id, kind, source_path, directory):
        try:
            self._check()
            task = self.task()
            result = self._backtest(directory, task) if kind == "backtest" else self._experiment(directory)
            self._check()
            self._complete(job_id, result, source_path)
        except Exception as exc:
            self._fail(job_id, exc)
        finally:
            self.changed.set()

    def _backtest(self, directory, task):
        from web.backtest_queue import WebWorkerSettings

        result = self.runtime.backtest(
            directory / "candidate.py",
            directory,
            task["request"],
            self._worker_lease(),
            WebWorkerSettings.from_environment(),
        )
        valid = valid_backtest(result, task["request"])
        return {
            **summary_feedback(result, task["request"], valid=valid, qualified=qualified(result, task["request"])),
            "validated": task["request"].get("run_mode") == "single" and valid,
        }

    def _worker_lease(self):
        owner = self

        class WorkerLease:
            task_id = owner.lease.task_id

            def checkpoint(self):
                owner._check()

            def update_metadata(self, **values):
                owner.lease.update_metadata(**values)

        return WorkerLease()

    def _experiment(self, directory):
        from web.backtest_queue import WebWorkerSettings
        from web.codex_experiment_process import run_experiment_process

        name = "jshs-strategy-" + uuid4().hex
        self.lease.update_metadata(
            active_sandbox_name=name, active_sandbox_names=[name], isolation_cleanup_pending=True
        )
        settings = WebWorkerSettings.from_environment()
        command = {
            "experiment": {
                "code_path": str(directory / "experiment.py"),
                "result_path": str(directory / "experiment.json"),
            },
            "isolated": {
                "container_name": name,
                "image": os.environ.get("WEB_CODEX_SANDBOX_IMAGE", ""),
                "memory_bytes": settings.memory_bytes,
            },
        }
        return run_experiment_process(
            directory,
            command,
            settings,
            checkpoint=self._check,
            cleanup=lambda: self.runtime.cleanup([name], self.lease),
        )

    def _complete(self, job_id, result, source_path):
        def completed(task):
            if task.get("cancellation_requested") or self.stopped.is_set():
                raise TaskOwnershipError("cancelled job cannot publish")
            job = task["tool_jobs"][job_id]
            if task.get("tool_pending_job") != job_id or task.get("isolation_cleanup_pending"):
                raise RuntimeError("job cleanup or ownership unconfirmed")
            if job["kind"] == "backtest":
                if _digest(source_path.read_bytes()) != job["revision"] or task.get("source_hash") != job["revision"]:
                    raise ValueError("candidate revision changed")
                feedback = {**result, "iteration": task["backtest_used"]}
                task.setdefault("results", []).append(feedback)
                task["completed"] = int(task.get("completed", 0)) + 1
                task["tool_qualified"] = result["qualified"] is True
                task["tool_validated"] = result["validated"] is True
            job.update(status="completed", result=result)
            task.update(tool_pending_job=None, status="generating")

        self._mutate(completed)

    def _fail(self, job_id, exc):
        def failed(task):
            job = task["tool_jobs"][job_id]
            cancelled = self.stopped.is_set() or task.get("cancellation_requested")
            job.update(
                status="cancelled" if cancelled else "failed",
                error=public_error(exc),
                fatal=isinstance(exc, (MemoryError, TimeoutError)),
            )
            if task.get("tool_pending_job") == job_id:
                task.update(tool_pending_job=None, status="generating")

        try:
            self._mutate(failed)
        except TaskOwnershipError:
            pass

    def stop(self):
        self.stopped.set()
        with self.lock:
            threads = list(self.threads.values())
        for thread in threads:
            thread.join(timeout=30)
            if thread.is_alive():
                self.lease.update_metadata(isolation_cleanup_pending=True)
                raise RuntimeError("research job cleanup unconfirmed")
