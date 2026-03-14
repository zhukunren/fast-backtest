"""
Job-related Flask route handlers (background jobs and result polling).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import threading
import uuid

from flask import jsonify, send_from_directory

from .web_models import JobRecord


@dataclass
class WebJobsRoutesRuntime:
    feature_manager: object
    feature_type: object
    user_role_enum: object
    get_call_limiter: object
    job_store: dict[str, JobRecord]
    job_lock: object
    user_last_job: dict[str, str]
    prune_jobs_locked: object
    get_user_output_root: object
    run_backtest_job: object
    run_vip_job: object
    build_results_payload: object
    build_legacy_status_payload: object


def api_backtest_handler(*, user_id: str, user_role, data: dict, runtime: WebJobsRoutesRuntime):
    limiter = runtime.get_call_limiter()
    if not runtime.feature_manager.has_feature(user_role, runtime.feature_type.BACKTEST):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    allowed, error_msg = limiter.check_and_increment(user_id, runtime.feature_type.BACKTEST)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    job_id = uuid.uuid4().hex[:12]
    job_dir = runtime.get_user_output_root(user_id) / "jobs" / job_id

    job = JobRecord(
        job_id=job_id,
        user_id=user_id,
        kind="backtest",
        status="queued",
        created_at=datetime.now(),
        output_dir=job_dir,
    )

    with runtime.job_lock:
        runtime.prune_jobs_locked()
        runtime.job_store[job_id] = job
        runtime.user_last_job[user_id] = job_id

    thread = threading.Thread(
        target=runtime.run_backtest_job,
        args=(job_id, user_id, data),
        daemon=True,
    )
    thread.start()

    return jsonify({"ok": True, "job_id": job_id})


def api_job_status_handler(*, user_id: str, job_id: str, runtime: WebJobsRoutesRuntime):
    with runtime.job_lock:
        runtime.prune_jobs_locked()
        job = runtime.job_store.get(job_id)

    if job is None or job.user_id != user_id:
        return jsonify({"ok": False, "error": "job_not_found"}), 404

    payload = {
        "ok": True,
        "job_id": job.job_id,
        "status": job.status,
        "error": job.error,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "ended_at": job.ended_at.isoformat() if job.ended_at else None,
        "progress": job.progress or None,
        "log_tail": list(job.log_tail),
        "files": list(job.files.keys()),
    }
    return jsonify(payload)


def api_job_results_handler(*, user_id: str, job_id: str, runtime: WebJobsRoutesRuntime):
    with runtime.job_lock:
        runtime.prune_jobs_locked()
        job = runtime.job_store.get(job_id)

    if job is None or job.user_id != user_id:
        return jsonify({"ok": False, "error": "job_not_found"}), 404

    if job.status != "done":
        return jsonify({"ok": False, "error": "job_not_done", "status": job.status}), 409

    if job.result_payload is not None:
        return jsonify(job.result_payload)

    result = runtime.build_results_payload(job)
    job.result_payload = result
    return jsonify(result)


def api_job_download_handler(*, user_id: str, job_id: str, filename: str, runtime: WebJobsRoutesRuntime):
    with runtime.job_lock:
        runtime.prune_jobs_locked()
        job = runtime.job_store.get(job_id)

    if job is None or job.user_id != user_id:
        return jsonify({"ok": False, "error": "job_not_found"}), 404

    file_path = job.files.get(filename)
    if file_path is None or not Path(file_path).exists():
        return jsonify({"ok": False, "error": "file_not_found"}), 404

    return send_from_directory(Path(file_path).parent, Path(file_path).name, as_attachment=True)


def api_vip_start_handler(*, user_id: str, user_role, data: dict, runtime: WebJobsRoutesRuntime):
    if user_role not in (runtime.user_role_enum.VIP, runtime.user_role_enum.ADMIN):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    limiter = runtime.get_call_limiter()
    if not runtime.feature_manager.has_feature(user_role, runtime.feature_type.AI_ITERATION):
        return jsonify({"ok": False, "error": "权限不足"}), 403
    allowed, error_msg = limiter.check_and_increment(user_id, runtime.feature_type.AI_ITERATION)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    strategy_request = str(data.get("strategy_request") or "").strip()
    goal = str(data.get("goal") or "").strip()
    if not strategy_request:
        return jsonify({"ok": False, "error": "strategy_request_required"}), 400
    if not goal:
        return jsonify({"ok": False, "error": "goal_required"}), 400

    job_id = uuid.uuid4().hex[:12]
    job_dir = runtime.get_user_output_root(user_id) / "jobs" / job_id

    job = JobRecord(
        job_id=job_id,
        user_id=user_id,
        kind="vip_optimize",
        status="queued",
        created_at=datetime.now(),
        output_dir=job_dir,
    )

    with runtime.job_lock:
        runtime.prune_jobs_locked()
        runtime.job_store[job_id] = job
        runtime.user_last_job[user_id] = job_id

    thread = threading.Thread(
        target=runtime.run_vip_job,
        args=(job_id, user_id, data),
        daemon=True,
    )
    thread.start()

    return jsonify({"ok": True, "job_id": job_id})


def api_status_handler(*, user_id: str, runtime: WebJobsRoutesRuntime):
    with runtime.job_lock:
        runtime.prune_jobs_locked()
        job_id = runtime.user_last_job.get(user_id)
        job = runtime.job_store.get(job_id) if job_id else None

    if job is None:
        return jsonify({"job_status": None})

    return jsonify(runtime.build_legacy_status_payload(job))


__all__ = [
    "WebJobsRoutesRuntime",
    "api_backtest_handler",
    "api_job_download_handler",
    "api_job_results_handler",
    "api_job_status_handler",
    "api_status_handler",
    "api_vip_start_handler",
]
