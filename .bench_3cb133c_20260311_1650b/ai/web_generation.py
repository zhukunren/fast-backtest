"""
Legacy generation job helpers extracted from web_server.
"""
from __future__ import annotations

from pathlib import Path

from config import get_config

from .constraint_parser import ConstraintParser
from .dual_ai_engine import BasicAIEngine
from .iteration_engine import IterationEngine


def run_generation(
    *,
    state: dict,
    log_web,
    build_llm_client,
    request_text,
    name,
    max_iters,
    start_time,
    end_time,
    promote,
    update_config,
    mode,
):
    """
    Legacy background generation entrypoint.
    """
    current_job = state.get("current_job")
    if current_job is None:
        raise RuntimeError("current_job is None")

    current_job._logs = []
    current_job._current_iter = 0
    current_job._max_iters = 1 if mode == "basic" else max_iters
    current_job._log_seq = 0

    def log(message, log_type="info"):
        current_job._log_seq += 1
        current_job._logs.append(
            {"seq": current_job._log_seq, "message": message, "type": log_type}
        )
        job_id = getattr(current_job, "job_id", "")
        prefix = f"job_id={job_id} " if job_id else ""
        log_web(prefix + message, log_type=log_type)

    try:
        if mode == "basic":
            run_generation_basic(
                state=state,
                log=log,
                request_text=request_text,
                name=name,
                start_time=start_time,
                end_time=end_time,
            )
        else:
            run_generation_optimize(
                state=state,
                log=log,
                build_llm_client=build_llm_client,
                request_text=request_text,
                name=name,
                max_iters=max_iters,
                start_time=start_time,
                end_time=end_time,
            )
    except Exception as exc:
        log(f"错误: {str(exc)}", "error")
        state["job_error"] = str(exc)


def run_generation_basic(
    *,
    state: dict,
    log,
    request_text,
    name,
    start_time,
    end_time,
):
    """
    Legacy basic generation task (no constraints).
    """
    current_job = state.get("current_job")
    if current_job is None:
        raise RuntimeError("current_job is None")

    log(f"开始生成策略: {name}", "info")
    log(f"需求: {request_text}", "info")
    log("模式: 基础生成（无约束）", "info")

    current_job._current_iter = 1

    engine = BasicAIEngine()
    result = engine.generate_and_backtest(
        request=request_text,
        strategy_name=name,
        start_time=start_time,
        end_time=end_time,
    )

    if result.get("success"):
        metrics = result.get("metrics") or {}
        log("生成完成", "success")
        log(f"收益率: {metrics.get('cum_return', 0):.2%}", "info")
        log(f"回撤: {metrics.get('max_drawdown', 0):.2%}", "info")
        log(f"夏普: {metrics.get('sharpe_ratio', 0):.2f}", "info")

        state["job_results"] = {
            "success": True,
            "best_metrics": metrics,
            "best_iteration": 1,
            "final_strategy_code": result.get("code", ""),
        }
        return

    err = result.get("error", "生成失败")
    log(f"错误: {err}", "error")
    state["job_error"] = err


def run_generation_optimize(
    *,
    state: dict,
    log,
    build_llm_client,
    request_text,
    name,
    max_iters,
    start_time,
    end_time,
):
    """
    Legacy VIP optimize task (with constraints).
    """
    current_job = state.get("current_job")
    if current_job is None:
        raise RuntimeError("current_job is None")

    log(f"开始生成策略: {name}", "info")
    log(f"需求: {request_text}", "info")
    log("模式: 约束优化", "info")

    cfg = get_config()
    candidate_count = max(1, int(getattr(cfg.ai, "candidates_per_iter", 1)))
    candidate_gen_workers = max(0, int(getattr(cfg.ai, "candidate_gen_workers", 0)))

    # 解析约束
    log("解析约束条件...", "info")
    parser = ConstraintParser()
    constraints = parser.parse(request_text)
    for c in constraints:
        log(f"  - {c.metric} {c.op} {c.value}", "info")

    # 初始化组件
    log("初始化AI客户端...", "info")
    client = build_llm_client()

    # 创建引擎
    template_path = Path("strategies") / "templates" / "template.py"
    output_dir = Path(cfg.ai.output_dir)

    class _WebIterationLogger:
        def __init__(self, log_fn):
            self._log = log_fn

        def log_iteration_start(self, iteration_num: int, max_iters_val: int):
            current_job._current_iter = iteration_num
            self._log(f"迭代 {iteration_num}/{max_iters_val}", "info")

        def log_code_generated(self, iteration_num: int, code_lines: int):
            pass

        def log_syntax_validated(self, iteration_num: int):
            pass

        def log_backtest_start(self, iteration_num: int):
            pass

        def log_backtest_complete(self, iteration_num: int, metrics: dict):
            pass

        def log_constraints_check(self, iteration_num: int, met: bool, failures: list):
            pass

    engine = IterationEngine(
        client,
        template_path,
        output_dir,
        temperature=cfg.ai.temperature,
        max_tokens=cfg.ai.max_tokens,
    )
    engine.iter_logger = _WebIterationLogger(log)

    # 运行迭代
    log("开始迭代优化...", "info")
    result = engine.run(
        request_text,
        constraints,
        max_iters,
        start_time,
        end_time,
        name_hint=name,
        candidate_count=candidate_count,
        candidate_gen_workers=(candidate_gen_workers if candidate_gen_workers > 0 else None),
    )

    if result.success:
        log(f"成功! 策略已保存: {result.final_strategy_path}", "success")
        if result.best_metrics:
            log(f"收益率: {result.best_metrics.get('cum_return', 0):.2%}", "info")
            log(f"回撤: {result.best_metrics.get('max_drawdown', 0):.2%}", "info")
            log(f"夏普: {result.best_metrics.get('sharpe_ratio', 0):.2f}", "info")

        # 读取生成的代码
        final_code = ""
        if result.final_strategy_path:
            final_code = result.final_strategy_path.read_text(encoding="utf-8")

        state["job_results"] = {
            "success": True,
            "best_metrics": result.best_metrics,
            "best_iteration": result.best_iteration,
            "final_strategy_code": final_code,
        }
    else:
        log(
            f"未满足约束。最佳迭代: {result.best_iteration}, 指标: {result.best_metrics}",
            "warning",
        )
        state["job_results"] = {
            "success": False,
            "best_metrics": result.best_metrics,
            "best_iteration": result.best_iteration,
            "message": "达到最大迭代次数，未满足所有约束",
        }


__all__ = [
    "run_generation",
    "run_generation_basic",
    "run_generation_optimize",
]
