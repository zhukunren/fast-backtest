from __future__ import annotations

import sys
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.web_jobs import run_backtest_job, run_vip_job
from ai.web_models import JobRecord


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
