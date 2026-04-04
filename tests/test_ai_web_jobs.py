from __future__ import annotations

import sys
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.web_jobs import run_backtest_job, run_vip_job
from ai.web_models import JobRecord
from ai.web_results import assemble_results_payload
from ai.web_routes_jobs import (
    api_job_results_handler,
    api_job_status_handler,
    build_legacy_status_payload,
)


pytestmark = pytest.mark.unit


def _make_job(job_id: str, *, kind: str = "backtest") -> JobRecord:
    return JobRecord(
        job_id=job_id,
        user_id="u1",
        kind=kind,
        status="pending",
        created_at=datetime.now(),
    )


def _make_runtime(job_store: dict[str, JobRecord], *, resolve_path=None, goal_to_constraints=None):
    logs: list[tuple[str, str]] = []
    return SimpleNamespace(
        job_store=job_store,
        job_lock=nullcontext(),
        config_lock=nullcontext(),
        user_last_strategy={},
        vip_max_iters_limit=5,
        vip_candidate_count_limit=3,
        vip_gen_workers_limit=2,
        append_job_log=lambda job, message, level: logs.append((level, message)),
        web_logger=SimpleNamespace(exception=lambda *args, **kwargs: None),
        build_strategy_generator=lambda: None,
        build_llm_client=lambda: None,
        validate_strategy_code_security=lambda code: None,
        validate_strategy_path_security=lambda path: None,
        normalize_date=lambda s: str(s),
        parse_int_with_default=lambda value, default=0: default if value is None else int(value),
        clamp_int=lambda value, min_value, max_value: max(min_value, min(value, max_value)),
        goal_to_constraints=goal_to_constraints or (lambda goal, target: []),
        resolve_existing_strategy_path=resolve_path or (lambda user_id, raw_path: None),
        get_user_output_root=lambda user_id: ROOT / "output" / "tests",
        with_user_output_env=lambda user_id: nullcontext(),
        with_ai_stats_env=lambda: nullcontext(),
        finalize_job_outputs=lambda *args, **kwargs: None,
        _logs=logs,
    )


def _make_routes_runtime(job_store: dict[str, JobRecord], *, build_results_payload=None):
    return SimpleNamespace(
        job_store=job_store,
        job_lock=nullcontext(),
        user_last_job={},
        prune_jobs_locked=lambda: None,
        build_results_payload=build_results_payload or (lambda current_job: current_job.result_payload),
        web_logger=SimpleNamespace(exception=lambda *args, **kwargs: None),
    )


def test_run_backtest_job_marks_invalid_strategy_path(monkeypatch) -> None:
    job = _make_job("job_1")
    runtime = _make_runtime({"job_1": job})
    monkeypatch.setattr(
        "ai.web_jobs.get_config",
        lambda: SimpleNamespace(backtest=SimpleNamespace(start_time="20240101", end_time="20240131")),
    )

    run_backtest_job(
        "job_1",
        "u1",
        {"trade_function_file": "missing.py"},
        runtime=runtime,
    )

    assert job.status == "error"
    assert job.error == "strategy_path_invalid"
    assert job.progress["status"] == "error"
    assert job.progress["message"] == "策略路径无效"
    assert runtime._logs[-1] == ("warning", "策略路径无效")


def test_run_backtest_job_marks_backtest_failed_when_executor_raises(monkeypatch, tmp_path: Path) -> None:
    job = _make_job("job_2")
    strategy_path = tmp_path / "demo.py"
    strategy_path.write_text("class Strategy: pass\n", encoding="utf-8")
    runtime = _make_runtime(
        {"job_2": job},
        resolve_path=lambda user_id, raw_path: strategy_path,
    )

    class _FailingExecutor:
        def run(self, strategy_path: Path, start_time: str, end_time: str):
            _ = strategy_path, start_time, end_time
            raise RuntimeError("boom")

        def get_summary_df(self):
            return None

    monkeypatch.setattr(
        "ai.web_jobs.get_config",
        lambda: SimpleNamespace(backtest=SimpleNamespace(start_time="20240101", end_time="20240131")),
    )
    monkeypatch.setattr("ai.web_jobs.BacktestExecutor", _FailingExecutor)

    run_backtest_job(
        "job_2",
        "u1",
        {"trade_function_file": str(strategy_path)},
        runtime=runtime,
    )

    assert job.status == "error"
    assert job.error == "backtest_failed"
    assert job.progress["status"] == "error"
    assert job.progress["message"] == "回测失败"
    assert runtime._logs[-1] == ("error", "回测失败")


def test_run_vip_job_marks_invalid_goal(monkeypatch) -> None:
    job = _make_job("job_3", kind="vip")
    runtime = _make_runtime({"job_3": job}, goal_to_constraints=lambda goal, target: [])
    monkeypatch.setattr(
        "ai.web_jobs.get_config",
        lambda: SimpleNamespace(
            backtest=SimpleNamespace(start_time="20240101", end_time="20240131"),
            ai=SimpleNamespace(max_iters=5, candidates_per_iter=1, candidate_gen_workers=0),
        ),
    )

    run_vip_job(
        "job_3",
        "u1",
        {"goal": "bad_goal"},
        runtime=runtime,
    )

    assert job.status == "error"
    assert job.error == "invalid_goal"
    assert job.progress["status"] == "error"
    assert job.progress["message"] == "目标无效"
    assert runtime._logs[-1] == ("warning", "目标无效")


def test_build_legacy_status_payload_uses_job_record_result_payload() -> None:
    job = _make_job("job_legacy")
    job.status = "done"
    job.progress = {"overall_progress": 0.56}
    job.log_tail.extend(["line 1", "line 2"])
    job.result_payload = {
        "success": True,
        "performance": {
            "total_return": 0.12,
            "max_drawdown": -0.05,
            "sharpe_ratio": 1.8,
        },
    }

    payload = build_legacy_status_payload(
        job,
        build_results_payload=lambda current_job: current_job.result_payload,
        web_logger=SimpleNamespace(exception=lambda *args, **kwargs: None),
    )

    assert payload["job_status"]["status"] == "completed"
    assert payload["job_status"]["current_iter"] == 56
    assert payload["job_status"]["max_iters"] == 100
    assert payload["job_results"]["success"] is True
    assert payload["job_results"]["best_metrics"] == {
        "cum_return": 0.12,
        "max_drawdown": -0.05,
        "sharpe_ratio": 1.8,
    }
    assert payload["job_error"] is None


def test_build_legacy_status_payload_builds_and_caches_missing_results() -> None:
    job = _make_job("job_legacy_build")
    job.status = "done"
    calls: list[str] = []

    def _build_results(current_job: JobRecord) -> dict:
        calls.append(current_job.job_id)
        return {
            "performance": {
                "total_return": 0.2,
                "max_drawdown": -0.08,
                "sharpe_ratio": 2.1,
            },
        }

    payload = build_legacy_status_payload(
        job,
        build_results_payload=_build_results,
        web_logger=SimpleNamespace(exception=lambda *args, **kwargs: None),
    )

    assert calls == ["job_legacy_build"]
    assert job.result_payload == {
        "performance": {
            "total_return": 0.2,
            "max_drawdown": -0.08,
            "sharpe_ratio": 2.1,
        },
    }
    assert payload["job_results"]["best_metrics"] == {
        "cum_return": 0.2,
        "max_drawdown": -0.08,
        "sharpe_ratio": 2.1,
    }
    assert payload["job_results"]["success"] is True


def test_assemble_results_payload_sorts_file_links_case_insensitively() -> None:
    job = _make_job("job_files")
    job.files = {
        "z-report.csv": ROOT / "output" / "tests" / "z-report.csv",
        "Backtest_Summary.csv": ROOT / "output" / "tests" / "Backtest_Summary.csv",
        "a-metrics.json": ROOT / "output" / "tests" / "a-metrics.json",
    }

    payload = assemble_results_payload(job, merged_df=None, summary_df=None, metrics=None)

    assert list(payload["files"].keys()) == [
        "a-metrics.json",
        "Backtest_Summary.csv",
        "z-report.csv",
    ]


def test_api_job_results_handler_builds_and_caches_payload_once() -> None:
    app = Flask(__name__)
    job = _make_job("job_results")
    job.status = "done"
    calls: list[str] = []

    def _build_results(current_job: JobRecord) -> dict:
        calls.append(current_job.job_id)
        return {"ok": True, "job_id": current_job.job_id}

    runtime = _make_routes_runtime({"job_results": job}, build_results_payload=_build_results)

    with app.app_context():
        response = api_job_results_handler(user_id="u1", job_id="job_results", runtime=runtime)
        assert response.get_json() == {"ok": True, "job_id": "job_results"}

        second = api_job_results_handler(user_id="u1", job_id="job_results", runtime=runtime)
        assert second.get_json() == {"ok": True, "job_id": "job_results"}

    assert calls == ["job_results"]
    assert job.result_payload == {"ok": True, "job_id": "job_results"}


def test_api_job_status_handler_sorts_file_names_case_insensitively() -> None:
    app = Flask(__name__)
    job = _make_job("job_status")
    job.status = "running"
    job.files = {
        "z-report.csv": ROOT / "output" / "tests" / "z-report.csv",
        "Backtest_Summary.csv": ROOT / "output" / "tests" / "Backtest_Summary.csv",
        "a-metrics.json": ROOT / "output" / "tests" / "a-metrics.json",
    }
    runtime = _make_routes_runtime({"job_status": job})

    with app.app_context():
        response = api_job_status_handler(user_id="u1", job_id="job_status", runtime=runtime)
        payload = response.get_json()

    assert payload["files"] == [
        "a-metrics.json",
        "Backtest_Summary.csv",
        "z-report.csv",
    ]
