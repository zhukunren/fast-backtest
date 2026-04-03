"""
Background job runners for web server.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from config import get_config

from .backtest_executor import BacktestExecutor
from .iteration_engine import IterationEngine
from .metrics_analyzer import MetricsAnalyzer
from .web_models import JobRecord


def _set_job_progress(
    job: JobRecord,
    *,
    status: str,
    overall_progress: float,
    message: str,
    details: dict | None = None,
) -> None:
    progress = {
        "status": status,
        "overall_progress": overall_progress,
        "message": message,
    }
    if isinstance(details, dict) and details:
        progress["details"] = details
    job.progress = progress


def _start_job(job: JobRecord, *, message: str, append_job_log: Callable[[JobRecord, str, str], None]) -> None:
    job.status = "running"
    job.started_at = datetime.now()
    _set_job_progress(job, status="running", overall_progress=0.05, message=message)
    append_job_log(job, message, "info")


def _finish_job_error(
    job: JobRecord,
    *,
    error: str,
    message: str,
    level: str,
    log_message: str | None = None,
    append_job_log: Callable[[JobRecord, str, str], None],
) -> None:
    job.status = "error"
    job.error = error
    job.ended_at = datetime.now()
    _set_job_progress(job, status="error", overall_progress=1.0, message=message)
    append_job_log(job, log_message or message, level)


def _finish_job_done(
    job: JobRecord,
    *,
    message: str,
    append_job_log: Callable[[JobRecord, str, str], None],
    details: dict | None = None,
) -> None:
    job.status = "done"
    job.ended_at = datetime.now()
    _set_job_progress(job, status="done", overall_progress=1.0, message=message, details=details)
    append_job_log(job, message, "info")


@dataclass
class WebJobRuntime:
    job_store: dict[str, JobRecord]
    job_lock: object
    config_lock: object
    user_last_strategy: dict[str, dict]
    vip_max_iters_limit: int
    vip_candidate_count_limit: int
    vip_gen_workers_limit: int
    append_job_log: Callable[[JobRecord, str, str], None]
    web_logger: object
    build_strategy_generator: Callable[[], object]
    build_llm_client: Callable[[], object]
    validate_strategy_code_security: Callable[[str], None]
    validate_strategy_path_security: Callable[[Path], None]
    normalize_date: Callable[[str], str]
    parse_int_with_default: Callable[[object, int], int]
    clamp_int: Callable[[int, int, int], int]
    goal_to_constraints: Callable[[str, object], list]
    resolve_existing_strategy_path: Callable[[str, str], Path | None]
    get_user_output_root: Callable[[str], Path]
    with_user_output_env: Callable[[str], object]
    with_ai_stats_env: Callable[[], object]
    finalize_job_outputs: Callable[..., None]


def run_backtest_job(job_id: str, user_id: str, payload: dict, *, runtime: WebJobRuntime) -> None:
    with runtime.job_lock:
        job = runtime.job_store.get(job_id)
    if job is None:
        return

    _start_job(job, message="开始回测", append_job_log=runtime.append_job_log)

    cfg = get_config()
    start_time = runtime.normalize_date(payload.get("start_time") or cfg.backtest.start_time)
    end_time = runtime.normalize_date(payload.get("end_time") or cfg.backtest.end_time)
    strategy_request = str(payload.get("strategy_request") or "").strip()
    raw_strategy_path = str(payload.get("trade_function_file") or "").strip()
    strategy_path = runtime.resolve_existing_strategy_path(user_id, raw_strategy_path)
    if raw_strategy_path and strategy_path is None:
        _finish_job_error(
            job,
            error="strategy_path_invalid",
            message="策略路径无效",
            level="warning",
            append_job_log=runtime.append_job_log,
        )
        return

    last_state = runtime.user_last_strategy.get(user_id, {})
    last_request = str(last_state.get("strategy_request") or "").strip()
    if not strategy_path and (not strategy_request or last_request == strategy_request):
        strategy_path = runtime.resolve_existing_strategy_path(
            user_id, str(last_state.get("strategy_path") or "")
        )

    if strategy_request and (not strategy_path or last_request != strategy_request):
        try:
            generator = runtime.build_strategy_generator()
            code = generator.generate(strategy_request, constraints=[], iteration=1)
            runtime.validate_strategy_code_security(code)
            compile(code, "<strategy>", "exec")
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            session_dir = runtime.get_user_output_root(user_id) / "ai_runs" / f"{ts}_ai_strategy"
            session_dir.mkdir(parents=True, exist_ok=True)
            out_path = session_dir / "ai_strategy.py"
            out_path.write_text(code, encoding="utf-8")
            (session_dir / "request.txt").write_text(strategy_request, encoding="utf-8")
            strategy_path = out_path
            runtime.user_last_strategy[user_id] = {
                "strategy_request": strategy_request,
                "strategy_path": str(strategy_path),
                "generated_at": datetime.now().isoformat(),
            }
        except Exception:
            runtime.web_logger.exception("backtest generate failed: job_id=%s user_id=%s", job_id, user_id)
            _finish_job_error(
                job,
                error="generate_failed",
                message="生成失败",
                level="error",
                append_job_log=runtime.append_job_log,
            )
            return

    if not strategy_path:
        _finish_job_error(
            job,
            error="strategy_not_found",
            message="未找到策略",
            level="error",
            log_message="未找到策略文件",
            append_job_log=runtime.append_job_log,
        )
        return

    try:
        runtime.validate_strategy_path_security(Path(strategy_path))
    except Exception:
        runtime.web_logger.exception(
            "backtest strategy security check failed: job_id=%s user_id=%s path=%s",
            job_id,
            user_id,
            strategy_path,
        )
        _finish_job_error(
            job,
            error="strategy_security_violation",
            message="策略安全校验失败",
            level="error",
            append_job_log=runtime.append_job_log,
        )
        return

    try:
        _set_job_progress(job, status="running", overall_progress=0.2, message="执行回测")
        runtime.append_job_log(job, "执行回测", "info")
        with runtime.config_lock:
            with runtime.with_user_output_env(user_id):
                with runtime.with_ai_stats_env():
                    executor = BacktestExecutor()
                    merged_df = executor.run(Path(strategy_path), start_time, end_time)
                    metrics = MetricsAnalyzer().compute(merged_df)
                    summary_df = executor.get_summary_df()

        _set_job_progress(job, status="running", overall_progress=0.9, message="写入结果")
        runtime.append_job_log(job, "写入结果", "info")
        runtime.finalize_job_outputs(
            job,
            merged_df=merged_df,
            summary_df=summary_df,
            metrics=metrics,
            strategy_path=Path(strategy_path),
            request_text=strategy_request or None,
        )

        _finish_job_done(job, message="完成", append_job_log=runtime.append_job_log)
    except Exception:
        runtime.web_logger.exception("backtest run failed: job_id=%s user_id=%s", job_id, user_id)
        _finish_job_error(
            job,
            error="backtest_failed",
            message="回测失败",
            level="error",
            append_job_log=runtime.append_job_log,
        )


def run_vip_job(job_id: str, user_id: str, payload: dict, *, runtime: WebJobRuntime) -> None:
    with runtime.job_lock:
        job = runtime.job_store.get(job_id)
    if job is None:
        return

    _start_job(job, message="VIP优化中", append_job_log=runtime.append_job_log)

    cfg = get_config()
    start_time = runtime.normalize_date(payload.get("start_time") or cfg.backtest.start_time)
    end_time = runtime.normalize_date(payload.get("end_time") or cfg.backtest.end_time)
    cfg_max_iters = runtime.parse_int_with_default(getattr(cfg.ai, "max_iters", 5), default=5)
    max_iters_raw = payload.get("max_iters", cfg_max_iters)
    max_iters = runtime.parse_int_with_default(max_iters_raw, default=cfg_max_iters)
    max_iters = runtime.clamp_int(max_iters, min_value=1, max_value=runtime.vip_max_iters_limit)

    cfg_candidate_default = runtime.parse_int_with_default(getattr(cfg.ai, "candidates_per_iter", 1), default=1)
    candidate_raw = payload.get("candidate_count") or payload.get("candidates_per_iter") or cfg_candidate_default
    candidate_count = runtime.parse_int_with_default(candidate_raw, default=cfg_candidate_default)
    candidate_count = runtime.clamp_int(candidate_count, min_value=1, max_value=runtime.vip_candidate_count_limit)

    cfg_workers_default = runtime.parse_int_with_default(getattr(cfg.ai, "candidate_gen_workers", 0), default=0)
    workers_raw = payload.get("candidate_gen_workers", cfg_workers_default)
    candidate_gen_workers = runtime.parse_int_with_default(workers_raw, default=cfg_workers_default)
    if candidate_gen_workers < 0:
        candidate_gen_workers = 0
    candidate_gen_workers = min(candidate_gen_workers, runtime.vip_gen_workers_limit, candidate_count)
    goal = payload.get("goal")
    target_value = payload.get("target_value")
    constraints = runtime.goal_to_constraints(goal, target_value)
    strategy_request = str(payload.get("strategy_request") or "").strip()

    if not constraints:
        _finish_job_error(
            job,
            error="invalid_goal",
            message="目标无效",
            level="warning",
            append_job_log=runtime.append_job_log,
        )
        return

    try:
        with runtime.config_lock:
            with runtime.with_user_output_env(user_id):
                engine = IterationEngine(
                    runtime.build_llm_client(),
                    Path("strategies/templates/template.py"),
                    runtime.get_user_output_root(user_id) / "ai_runs",
                    temperature=cfg.ai.temperature,
                    max_tokens=cfg.ai.max_tokens,
                )
                result = engine.run(
                    request=strategy_request,
                    constraints=constraints,
                    max_iters=max_iters,
                    start_time=start_time,
                    end_time=end_time,
                    name_hint="vip_strategy",
                    candidate_count=candidate_count,
                    candidate_gen_workers=(candidate_gen_workers if candidate_gen_workers > 0 else None),
                )

        vip_iters = []
        for item in result.iterations:
            metrics = item.get("metrics") or {}
            vip_iters.append(
                {
                    "metrics": {
                        "total_return": metrics.get("cum_return"),
                        "max_drawdown": metrics.get("max_drawdown"),
                        "sharpe_ratio": metrics.get("sharpe_ratio"),
                    }
                }
            )

        _set_job_progress(
            job,
            status="running",
            overall_progress=0.7,
            message="VIP优化完成，生成结果中",
            details={"vip": {"iterations": vip_iters}},
        )

        best_path = result.final_strategy_path
        if best_path is None and result.best_iteration > 0 and result.run_dir:
            guess = Path(result.run_dir) / "iterations" / f"iter_{result.best_iteration:03d}" / f"vip_strategy_iter_{result.best_iteration:03d}.py"
            if guess.exists():
                best_path = guess

        if best_path is None:
            raise RuntimeError("VIP优化未生成策略")

        try:
            runtime.validate_strategy_path_security(Path(best_path))
        except Exception:
            runtime.web_logger.exception(
                "vip strategy security check failed: job_id=%s user_id=%s path=%s",
                job_id,
                user_id,
                best_path,
            )
            _finish_job_error(
                job,
                error="strategy_security_violation",
                message="策略安全校验失败",
                level="error",
                append_job_log=runtime.append_job_log,
            )
            return

        with runtime.config_lock:
            with runtime.with_user_output_env(user_id):
                with runtime.with_ai_stats_env():
                    executor = BacktestExecutor()
                    merged_df = executor.run(Path(best_path), start_time, end_time)
                    metrics = MetricsAnalyzer().compute(merged_df)
                    summary_df = executor.get_summary_df()

        runtime.finalize_job_outputs(
            job,
            merged_df=merged_df,
            summary_df=summary_df,
            metrics=metrics,
            strategy_path=Path(best_path),
            request_text=strategy_request,
        )

        _finish_job_done(
            job,
            message="VIP完成",
            append_job_log=runtime.append_job_log,
            details={"vip": {"iterations": vip_iters}},
        )
    except Exception:
        runtime.web_logger.exception("vip run failed: job_id=%s user_id=%s", job_id, user_id)
        _finish_job_error(
            job,
            error="vip_failed",
            message="VIP失败",
            level="error",
            append_job_log=runtime.append_job_log,
        )


__all__ = [
    "WebJobRuntime",
    "run_backtest_job",
    "run_vip_job",
]
