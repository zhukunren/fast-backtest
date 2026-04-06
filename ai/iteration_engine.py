"""[核心AI组件] 迭代优化引擎 - AI驱动的策略优化循环

这是AI模块的核心编排器，自动化实现以下流程:
  1. 生成初始策略 (StrategyGenerator)
  2. 执行回测 (BacktestExecutor)
  3. 计算指标 (MetricsAnalyzer)
  4. 对比约束条件 (ConstraintParser)
  5. 根据结果反馈给AI
  6. 循环迭代直至达到目标

使用示例:
    from ai import IterationEngine, ConstraintParser, QwenClient
    from pathlib import Path
    from config import get_config

    cfg = get_config()
    client = QwenClient(
        api_key=cfg.ai_api_key,
        model=cfg.ai_model,
        base_url=cfg.ai_base_url
    )

    engine = IterationEngine(
        client=client,
        template_path=Path("strategies/templates/basic.py"),
        output_base_dir=Path("output/ai_runs")
    )

    parser = ConstraintParser()
    constraints = parser.parse("累计收益率 > 50%, 夏普比率 > 1.5")

    result = engine.optimize(
        prompt="优化一个基于RSI和布林带的策略，适合ChiNext",
        constraints=constraints,
        max_iterations=5
    )

    if result.success:
        print(f"✓ 优化成功！")
        print(f"  最终策略: {result.final_strategy_path}")
        print(f"  最好的迭代: 第{result.best_iteration}次")
        for metric, value in result.best_metrics.items():
            print(f"    {metric}: {value:.4f}")
    else:
        print(f"✗ 未达成目标，最接近的结果在第{result.best_iteration}次迭代")

详见: docs/ai/AI_ARCHITECTURE.md -> IterationEngine
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import get_config
from core.run_metadata import build_run_metadata, write_run_metadata
from .backtest_executor import BacktestExecutor
from .constraint_parser import Constraint
from .llm_client import LLMClient
from .logger import get_logger, IterationLogger
from .metrics_analyzer import MetricsAnalyzer
from .strategy_generator import StrategyGenerator
from .path_utils import sanitize_strategy_name
from .strategy_security import validate_strategy_code_security
from .strategy_validator import validate_strategy_structure

MAX_ALLOWED_ITERS = max(1, int(os.environ.get("AI_MAX_ALLOWED_ITERS", "50")))
MAX_ALLOWED_CANDIDATES = max(1, int(os.environ.get("AI_MAX_ALLOWED_CANDIDATES", "16")))


@dataclass
class IterationResult:
    """迭代结果"""

    success: bool
    iterations: List[Dict]
    best_metrics: Dict[str, float]
    best_iteration: int
    final_strategy_path: Optional[Path]
    run_dir: Optional[Path]


class IterationEngine:
    """迭代优化引擎"""

    def __init__(
        self,
        client: LLMClient,
        template_path: Path,
        output_base_dir: Path,
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ):
        gen_kwargs = {}
        if temperature is not None:
            gen_kwargs["temperature"] = temperature
        if max_tokens is not None:
            gen_kwargs["max_tokens"] = max_tokens
        self.generator = StrategyGenerator(client, template_path, **gen_kwargs)
        self.executor = BacktestExecutor()
        self.analyzer = MetricsAnalyzer()
        self.output_base_dir = output_base_dir
        self.logger = get_logger("ai_iteration")
        self.iter_logger = IterationLogger(self.logger)

    def _resolve_candidate_generation_runtime(
        self,
        cfg,
        *,
        candidate_count: Optional[int],
        candidate_gen_workers: Optional[int],
    ) -> Tuple[int, int]:
        cfg_candidate_count = max(1, int(getattr(cfg.ai, "candidates_per_iter", 1)))
        resolved_candidate_count = max(1, int(candidate_count or cfg_candidate_count))
        if resolved_candidate_count > MAX_ALLOWED_CANDIDATES:
            self.logger.warning(
                "candidate_count capped: requested=%s capped=%s",
                resolved_candidate_count,
                MAX_ALLOWED_CANDIDATES,
            )
            resolved_candidate_count = MAX_ALLOWED_CANDIDATES

        cfg_workers = max(0, int(getattr(cfg.ai, "candidate_gen_workers", 0)))
        if candidate_gen_workers is None:
            resolved_workers = cfg_workers
        else:
            resolved_workers = max(0, int(candidate_gen_workers))
        if resolved_workers <= 0:
            resolved_workers = min(resolved_candidate_count, 4)
        else:
            resolved_workers = min(resolved_workers, resolved_candidate_count)
        return resolved_candidate_count, resolved_workers

    def _generate_iteration_candidates(
        self,
        *,
        request: str,
        constraints: List[Constraint],
        prev_code: Optional[str],
        prev_metrics: Optional[dict],
        failures: Optional[list[str]],
        iteration: int,
        base_temp: float,
        candidate_count: int,
        candidate_gen_workers: int,
    ) -> dict[int, dict[str, Any]]:
        generated: dict[int, dict[str, Any]] = {}

        def _generate_one(candidate_idx: int) -> dict[str, Any]:
            temp = self._candidate_temperature(base_temp, candidate_idx, candidate_count)
            code = self.generator.generate(
                request,
                constraints,
                prev_code=prev_code,
                prev_metrics=prev_metrics,
                failures=failures,
                iteration=iteration,
                temperature=temp,
            )
            return {"code": code, "temperature": temp}

        if candidate_count <= 1 or candidate_gen_workers <= 1:
            for cand_idx in range(1, candidate_count + 1):
                try:
                    generated[cand_idx] = _generate_one(cand_idx)
                except Exception as e:
                    generated[cand_idx] = {"error": str(e)}
            return generated

        with ThreadPoolExecutor(max_workers=candidate_gen_workers) as pool:
            future_map = {
                pool.submit(_generate_one, cand_idx): cand_idx
                for cand_idx in range(1, candidate_count + 1)
            }
            for fut in as_completed(future_map):
                cand_idx = future_map[fut]
                try:
                    generated[cand_idx] = fut.result()
                except Exception as e:
                    generated[cand_idx] = {"error": str(e)}
        return generated

    def _resolve_failed_iteration_state(
        self,
        *,
        candidate_count: int,
        candidate_records: List[dict[str, Any]],
        generated: dict[int, dict[str, Any]],
    ) -> Tuple[list[str], Optional[str]]:
        reasons = [str(x.get("error") or "") for x in candidate_records if x.get("error")]
        fallback_failures = [r for r in reasons if r][:5] or ["本轮候选全部失败"]

        last_generated_code = None
        for cand_idx in range(1, candidate_count + 1):
            entry = generated.get(cand_idx) or {}
            code_val = entry.get("code")
            if isinstance(code_val, str) and code_val.strip():
                last_generated_code = code_val
                break
        return fallback_failures, last_generated_code

    def _select_iteration_records(
        self,
        successful_candidates: List[dict[str, Any]],
    ) -> Tuple[dict[str, Any], Optional[dict[str, Any]]]:
        selected = successful_candidates[0]
        for rec in successful_candidates[1:]:
            if self._is_better(rec["metrics"], selected["metrics"]):
                selected = rec

        met_records = [rec for rec in successful_candidates if rec["constraints_met"]]
        winner = None
        if met_records:
            winner = met_records[0]
            for rec in met_records[1:]:
                if self._is_better(rec["metrics"], winner["metrics"]):
                    winner = rec
        return selected, winner

    def _persist_success_candidate(
        self,
        *,
        run_dir: Path,
        name_hint: str,
        winner: dict[str, Any],
        meta: Dict[str, Any],
        iteration: int,
    ) -> Path:
        success_dir = run_dir / "success"
        success_dir.mkdir(exist_ok=True)
        final_path = success_dir / f"{name_hint}.py"
        final_path.write_text(winner["code"], encoding="utf-8")
        (success_dir / "metrics.json").write_text(
            json.dumps(winner["metrics"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        winner_diagnostics_file = str(winner.get("diagnostics_file") or "").strip()
        if winner_diagnostics_file and Path(winner_diagnostics_file).exists():
            (success_dir / "diagnostics.json").write_text(
                Path(winner_diagnostics_file).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        elif winner.get("diagnostics"):
            (success_dir / "diagnostics.json").write_text(
                json.dumps(winner["diagnostics"], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        meta["extra"]["status"] = "success"
        meta["extra"]["best_iteration"] = iteration
        meta["extra"]["best_metrics"] = winner["metrics"]
        meta["extra"]["best_candidate"] = winner["candidate"]
        write_run_metadata(run_dir, meta, filename="run_meta.json")
        return final_path

    def _serialize_iteration_candidates(
        self,
        candidate_records: List[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return [{k: v for k, v in rec.items() if k not in {"code"}} for rec in candidate_records]

    def _build_iteration_history_entry(
        self,
        *,
        iteration: int,
        candidate_count: int,
        selected_candidate: Optional[int],
        metrics: Dict[str, Any],
        constraints_met: bool,
        failures: list[str],
        candidate_records: List[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "iteration": iteration,
            "candidate_count": candidate_count,
            "selected_candidate": selected_candidate,
            "metrics": metrics,
            "constraints_met": constraints_met,
            "failures": failures,
            "candidates": self._serialize_iteration_candidates(candidate_records),
        }

    def _build_failed_run_result(
        self,
        *,
        run_dir: Path,
        meta: Dict[str, Any],
        iterations: List[dict[str, Any]],
        best_iteration: int,
        best_metrics: Optional[dict[str, Any]],
    ) -> IterationResult:
        meta["extra"]["status"] = "failed"
        meta["extra"]["best_iteration"] = best_iteration
        meta["extra"]["best_metrics"] = best_metrics or {}
        write_run_metadata(run_dir, meta, filename="run_meta.json")

        self.logger.warning("迭代失败: run_id=%s best_iter=%s", run_dir.name, best_iteration)

        return IterationResult(
            success=False,
            iterations=iterations,
            best_metrics=best_metrics or {},
            best_iteration=best_iteration,
            final_strategy_path=None,
            run_dir=run_dir,
        )

    def _build_candidate_record(
        self,
        *,
        candidate: int,
        status: str,
        temperature: Optional[float] = None,
        error: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
        diagnostics: Optional[Dict[str, Any]] = None,
        diagnostics_file: Optional[str] = None,
        constraints_met: Optional[bool] = None,
        failures: Optional[list[str]] = None,
        strategy_path: Optional[str] = None,
        code: Optional[str] = None,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "candidate": candidate,
            "status": status,
        }
        if temperature is not None:
            record["temperature"] = temperature
        if error is not None:
            record["error"] = error
        if metrics is not None:
            record["metrics"] = metrics
        if diagnostics is not None:
            record["diagnostics"] = diagnostics
        if diagnostics_file is not None:
            record["diagnostics_file"] = diagnostics_file
        if constraints_met is not None:
            record["constraints_met"] = constraints_met
        if failures is not None:
            record["failures"] = failures
        if strategy_path is not None:
            record["strategy_path"] = strategy_path
        if code is not None:
            record["code"] = code
        return record

    def _validate_generated_strategy_code(
        self,
        *,
        code: str,
        cfg,
        source: str,
    ) -> None:
        validate_strategy_code_security(code, source=source)
        compile(code, "<strategy>", "exec")
        if bool(getattr(cfg.ai, "static_validate", True)):
            struct_errors = validate_strategy_structure(code)
            if struct_errors:
                raise ValueError("; ".join(struct_errors))

    def _persist_candidate_backtest_artifacts(
        self,
        *,
        cand_dir: Path,
        metrics: Dict[str, Any],
        diagnostic_report: Dict[str, Any] | None,
    ) -> Optional[Path]:
        (cand_dir / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        diagnostics_path = None
        if diagnostic_report is not None:
            diagnostics_path = cand_dir / "diagnostics.json"
            diagnostics_path.write_text(
                json.dumps(diagnostic_report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return diagnostics_path

    def _collect_diagnostic_feedback(
        self,
        diagnostic_report: Dict[str, Any] | None,
    ) -> list[str]:
        if not isinstance(diagnostic_report, dict):
            return []
        feedback: list[str] = []
        for item in diagnostic_report.get("feedback_lines") or []:
            if item is None:
                continue
            text = str(item).strip()
            if text:
                feedback.append(text)
        return feedback

    def run(
        self,
        request: str,
        constraints: List[Constraint],
        max_iters: int,
        start_time: str,
        end_time: str,
        *,
        name_hint: str = "ai_strategy",
        candidate_count: Optional[int] = None,
        candidate_gen_workers: Optional[int] = None,
    ) -> IterationResult:
        """
        执行迭代优化

        Args:
            request: 用户需求
            constraints: 约束列表
            max_iters: 最大迭代次数
            start_time: 回测开始日期
            end_time: 回测结束日期
            name_hint: 策略名称

        Returns:
            迭代结果
        """
        safe_name = sanitize_strategy_name(name_hint)
        if safe_name != str(name_hint or "").strip():
            self.logger.info("策略名已规范化: raw=%s safe=%s", name_hint, safe_name)
        name_hint = safe_name
        try:
            max_iters = int(max_iters)
        except Exception:
            max_iters = 1
        max_iters = max(1, max_iters)
        if max_iters > MAX_ALLOWED_ITERS:
            self.logger.warning("max_iters capped: requested=%s capped=%s", max_iters, MAX_ALLOWED_ITERS)
            max_iters = MAX_ALLOWED_ITERS

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = self.output_base_dir / f"{timestamp}_{name_hint}"
        run_dir.mkdir(parents=True, exist_ok=True)
        run_id = run_dir.name

        cfg = get_config()
        run_fast_pipeline = bool(cfg.run.fast_pipeline)
        candidate_count, candidate_gen_workers = self._resolve_candidate_generation_runtime(
            cfg,
            candidate_count=candidate_count,
            candidate_gen_workers=candidate_gen_workers,
        )

        meta = build_run_metadata(
            cfg,
            run_id=run_id,
            start_time=start_time,
            end_time=end_time,
            fast_pipeline=run_fast_pipeline,
            strategy_module=str(self.generator.template_path),
            strategy_meta=None,
            extra={
                "status": "running",
                "ai": {
                    "name_hint": name_hint,
                    "max_iters": max_iters,
                    "template_path": str(self.generator.template_path),
                    "candidate_count": candidate_count,
                    "candidate_gen_workers": candidate_gen_workers,
                },
            },
        )
        write_run_metadata(run_dir, meta, filename="run_meta.json")

        (run_dir / "request.txt").write_text(request, encoding="utf-8")
        (run_dir / "constraints.json").write_text(
            json.dumps([asdict(c) for c in constraints], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        iterations: list[dict[str, Any]] = []
        best_metrics: Optional[dict] = None
        best_iteration = -1
        prev_code: Optional[str] = None
        prev_metrics: Optional[dict] = None
        failures: Optional[list[str]] = None

        self.logger.info(
            "迭代开始: run_id=%s name=%s max_iters=%s candidates=%s gen_workers=%s start=%s end=%s fast=%s",
            run_id,
            name_hint,
            max_iters,
            candidate_count,
            candidate_gen_workers,
            start_time,
            end_time,
            run_fast_pipeline,
        )
        if constraints:
            for c in constraints:
                self.logger.info("约束: %s %s %s", c.metric, c.op, c.value)

        print(f"[AI] 运行目录: {run_dir}")
        print("[AI] 约束条件:")
        for c in constraints:
            print(f"  - {c.metric} {c.op} {c.value}")

        for i in range(1, max_iters + 1):
            print(f"\n[AI] 迭代 {i}/{max_iters}...")
            self.iter_logger.log_iteration_start(i, max_iters)
            iter_dir = run_dir / "iterations" / f"iter_{i:03d}"
            iter_dir.mkdir(parents=True, exist_ok=True)
            cand_root = iter_dir / "candidates"
            cand_root.mkdir(parents=True, exist_ok=True)

            base_temp = float(getattr(self.generator, "temperature", 0.2))
            generated = self._generate_iteration_candidates(
                request=request,
                constraints=constraints,
                prev_code=prev_code,
                prev_metrics=prev_metrics,
                failures=failures,
                iteration=i,
                base_temp=base_temp,
                candidate_count=candidate_count,
                candidate_gen_workers=candidate_gen_workers,
            )

            candidate_records: list[dict[str, Any]] = []
            successful_candidates: list[dict[str, Any]] = []

            for cand_idx in range(1, candidate_count + 1):
                cand_dir = cand_root / f"cand_{cand_idx:03d}"
                cand_dir.mkdir(parents=True, exist_ok=True)

                gen_data = generated.get(cand_idx, {})
                if "error" in gen_data:
                    err = str(gen_data.get("error") or "生成失败")
                    print(f"  [候选{cand_idx}] 代码生成失败: {err}")
                    (cand_dir / "generation_error.txt").write_text(err, encoding="utf-8")
                    self.logger.error("迭代 %s 候选 %s 代码生成失败: %s", i, cand_idx, err)
                    candidate_records.append(
                        self._build_candidate_record(
                            candidate=cand_idx,
                            status="generation_error",
                            error=err,
                        )
                    )
                    continue

                code = str(gen_data.get("code") or "")
                temperature = float(gen_data.get("temperature") or base_temp)
                self.iter_logger.log_code_generated(i, len(code.splitlines()))

                try:
                    self._validate_generated_strategy_code(
                        code=code,
                        cfg=cfg,
                        source=f"{run_id}:iter_{i:03d}:cand_{cand_idx:03d}",
                    )
                    self.iter_logger.log_syntax_validated(i)
                except (SyntaxError, ValueError) as e:
                    err = str(e)
                    print(f"  [候选{cand_idx}] 校验失败: {err}")
                    (cand_dir / "compile_error.txt").write_text(err, encoding="utf-8")
                    self.logger.exception("迭代 %s 候选 %s 代码校验失败: %s", i, cand_idx, err)
                    candidate_records.append(
                        self._build_candidate_record(
                            candidate=cand_idx,
                            status="validation_error",
                            temperature=temperature,
                            error=err,
                        )
                    )
                    continue

                strategy_path = cand_dir / f"{name_hint}_iter_{i:03d}_cand_{cand_idx:03d}.py"
                strategy_path.write_text(code, encoding="utf-8")

                try:
                    self.iter_logger.log_backtest_start(i)
                    merged_df = self.executor.run(
                        strategy_path,
                        start_time,
                        end_time,
                    )
                    metrics = self.analyzer.compute(merged_df)
                    diagnostic_report = self.executor.get_diagnostic_report()
                    self.iter_logger.log_backtest_complete(i, metrics)
                except Exception as e:
                    err = str(e)
                    print(f"  [候选{cand_idx}] 回测失败: {err}")
                    (cand_dir / "backtest_error.txt").write_text(err, encoding="utf-8")
                    self.logger.exception("迭代 %s 候选 %s 回测失败: %s", i, cand_idx, err)
                    candidate_records.append(
                        self._build_candidate_record(
                            candidate=cand_idx,
                            status="backtest_error",
                            temperature=temperature,
                            error=err,
                        )
                    )
                    continue

                diagnostics_path = self._persist_candidate_backtest_artifacts(
                    cand_dir=cand_dir,
                    metrics=metrics,
                    diagnostic_report=diagnostic_report,
                )

                qc_ok, qc_failures = self._check_quality_gates(
                    metrics,
                    self.executor.get_summary_df(),
                    diagnostic_report,
                    cfg,
                )
                if not qc_ok:
                    msg = "; ".join(qc_failures) if qc_failures else "质量门槛未通过"
                    print(f"  [候选{cand_idx}] 质量门槛未通过: {msg}")
                    (cand_dir / "quality_gate_error.txt").write_text(msg, encoding="utf-8")
                    candidate_records.append(
                        self._build_candidate_record(
                            candidate=cand_idx,
                            status="quality_gate_failed",
                            temperature=temperature,
                            metrics=metrics,
                            diagnostics=self._diagnostic_snapshot(diagnostic_report),
                            diagnostics_file=str(diagnostics_path) if diagnostics_path is not None else None,
                            error=msg,
                        )
                    )
                    continue

                ok, constraint_failures = self._check_constraints(metrics, constraints)
                diagnostic_feedback = self._collect_diagnostic_feedback(diagnostic_report)
                failures_list = self._merge_failure_lines(constraint_failures, diagnostic_feedback)
                self.iter_logger.log_constraints_check(i, ok, failures_list)

                print(f"  [候选{cand_idx}] 指标:")
                for key in ["cum_return", "max_drawdown", "sharpe_ratio", "win_rate"]:
                    if key in metrics:
                        val = metrics[key]
                        if key in {"cum_return", "max_drawdown", "win_rate"}:
                            print(f"    {key}: {val:.2%}")
                        else:
                            print(f"    {key}: {val:.2f}")

                record = self._build_candidate_record(
                    candidate=cand_idx,
                    status="ok",
                    temperature=temperature,
                    metrics=metrics,
                    constraints_met=ok,
                    failures=failures_list,
                    diagnostics=self._diagnostic_snapshot(diagnostic_report),
                    diagnostics_file=str(diagnostics_path) if diagnostics_path is not None else None,
                    strategy_path=str(strategy_path),
                    code=code,
                )
                candidate_records.append(record)
                successful_candidates.append(record)

            if not successful_candidates:
                fallback_failures, last_generated_code = self._resolve_failed_iteration_state(
                    candidate_count=candidate_count,
                    candidate_records=candidate_records,
                    generated=generated,
                )
                print("  [未满足] 本轮候选全部失败")
                for reason in fallback_failures:
                    print(f"    - {reason}")

                if last_generated_code:
                    prev_code = last_generated_code
                prev_metrics = None
                failures = fallback_failures
                iterations.append(
                    self._build_iteration_history_entry(
                        iteration=i,
                        candidate_count=candidate_count,
                        selected_candidate=None,
                        metrics={},
                        constraints_met=False,
                        failures=fallback_failures,
                        candidate_records=candidate_records,
                    )
                )
                continue

            selected, winner = self._select_iteration_records(successful_candidates)

            if best_metrics is None or self._is_better(selected["metrics"], best_metrics):
                best_metrics = selected["metrics"]
                best_iteration = i

            history_rec = winner or selected
            iterations.append(
                self._build_iteration_history_entry(
                    iteration=i,
                    candidate_count=candidate_count,
                    selected_candidate=history_rec["candidate"],
                    metrics=history_rec["metrics"],
                    constraints_met=history_rec["constraints_met"],
                    failures=history_rec["failures"],
                    candidate_records=candidate_records,
                )
            )

            if winner is not None:
                print(f"  [成功] 约束条件全部满足（候选 {winner['candidate']}）")
                self.logger.info(
                    "迭代成功: run_id=%s best_iter=%s candidate=%s",
                    run_id,
                    i,
                    winner["candidate"],
                )
                final_path = self._persist_success_candidate(
                    run_dir=run_dir,
                    name_hint=name_hint,
                    winner=winner,
                    meta=meta,
                    iteration=i,
                )

                return IterationResult(
                    success=True,
                    iterations=iterations,
                    best_metrics=winner["metrics"],
                    best_iteration=i,
                    final_strategy_path=final_path,
                    run_dir=run_dir,
                )

            print(f"  [未满足] 选择候选 {selected['candidate']} 进入下一轮")
            for fail_msg in selected["failures"]:
                print(f"    - {fail_msg}")
            prev_code = selected["code"]
            prev_metrics = selected["metrics"]
            failures = selected["failures"]

        print(f"\n[失败] 达到最大迭代次数 {max_iters}，未满足约束")
        if best_iteration >= 0:
            print(f"[最佳] 迭代 {best_iteration}:")
            if best_metrics:
                for key, val in best_metrics.items():
                    if key in {"cum_return", "max_drawdown", "win_rate"}:
                        print(f"  {key}: {val:.2%}")
                    elif isinstance(val, float):
                        print(f"  {key}: {val:.2f}")

        return self._build_failed_run_result(
            run_dir=run_dir,
            meta=meta,
            iterations=iterations,
            best_iteration=best_iteration,
            best_metrics=best_metrics,
        )

    def _candidate_temperature(
        self,
        base_temperature: float,
        candidate_idx: int,
        candidate_count: int,
    ) -> float:
        if candidate_count <= 1:
            return max(0.0, min(0.95, base_temperature))
        center = (candidate_count + 1) / 2.0
        delta = (candidate_idx - center) * 0.08
        return max(0.0, min(0.95, base_temperature + delta))

    def _merge_failure_lines(self, *groups: list[str] | None) -> list[str]:
        merged: list[str] = []
        seen: set[str] = set()
        for group in groups:
            for item in group or []:
                text = str(item or "").strip()
                if not text or text in seen:
                    continue
                seen.add(text)
                merged.append(text)
        return merged

    def _diagnostic_snapshot(self, diagnostics: Dict[str, Any] | None) -> Dict[str, Any]:
        if not isinstance(diagnostics, dict):
            return {}
        concentration = diagnostics.get("concentration") or {}
        multi_start = diagnostics.get("multi_start") or {}
        issues = diagnostics.get("issues") or []
        return {
            "issue_count": int(len(issues)),
            "issue_types": [
                str(item.get("issue_type"))
                for item in issues
                if isinstance(item, dict) and str(item.get("issue_type") or "").strip()
            ],
            "feedback_lines": [str(item) for item in diagnostics.get("feedback_lines") or [] if str(item).strip()],
            "top1_slot_profit_share": concentration.get("top1_slot_profit_share"),
            "top3_slot_profit_share": concentration.get("top3_slot_profit_share"),
            "trade_return_hhi": concentration.get("trade_return_hhi"),
            "avg_trade_return": concentration.get("avg_trade_return"),
            "stock_equal_avg_trade_return": concentration.get("stock_equal_avg_trade_return"),
            "robust_score": multi_start.get("robust_score") if isinstance(multi_start, dict) else None,
            "oos_gap": multi_start.get("oos_gap") if isinstance(multi_start, dict) else None,
            "worst_cum_return": multi_start.get("worst_cum_return") if isinstance(multi_start, dict) else None,
        }

    def _metric_gate_value(self, source: Dict[str, Any] | None, key: str) -> float | None:
        if not isinstance(source, dict) or key not in source:
            return None
        try:
            return float(source[key])
        except Exception:
            return None

    def _check_constraints(
        self, metrics: Dict[str, float], constraints: List[Constraint]
    ) -> Tuple[bool, List[str]]:
        """检查约束"""
        failures = []
        for c in constraints:
            if c.metric not in metrics:
                failures.append(f"{c.metric} 未计算")
                continue

            value = metrics[c.metric]
            ok = False
            if c.op == ">=":
                ok = value >= c.value
            elif c.op == ">":
                ok = value > c.value
            elif c.op == "<=":
                ok = value <= c.value
            elif c.op == "<":
                ok = value < c.value

            if not ok:
                failures.append(
                    f"{c.metric}={value:.4f} 不满足 {c.op} {c.value:.4f}"
                )

        return (len(failures) == 0), failures

    def _check_quality_gates(
        self,
        metrics: Dict[str, float],
        summary_df,
        diagnostics: Dict[str, Any] | None,
        cfg,
    ) -> Tuple[bool, List[str]]:
        failures: list[str] = []
        min_trades = int(getattr(cfg.ai, "min_trades", 0) or 0)
        min_num_days = int(getattr(cfg.ai, "min_num_days", 0) or 0)

        if min_num_days > 0:
            num_days = metrics.get("num_days")
            if num_days is None or float(num_days) < float(min_num_days):
                failures.append(f"num_days<{min_num_days}")

        if min_trades > 0:
            trade_cnt = None
            if summary_df is not None:
                for key in ["交易笔数", "trade_count", "trade_cnt"]:
                    if key in summary_df.columns:
                        trade_cnt = float(summary_df[key].fillna(0).sum())
                        break
            if trade_cnt is None:
                failures.append("trade_count_unavailable")
            elif trade_cnt < min_trades:
                failures.append(f"trade_count<{min_trades}")

        diagnostics_cfg = getattr(cfg, "diagnostics", None)
        diagnostics_enabled = bool(getattr(diagnostics_cfg, "enabled", True))
        if diagnostics_enabled:
            if not isinstance(diagnostics, dict):
                failures.append("diagnostics_unavailable")
                return len(failures) == 0, failures

            concentration = diagnostics.get("concentration") or {}
            max_top1_profit_share = float(getattr(diagnostics_cfg, "max_top1_profit_share", 1.0) or 1.0)
            if max_top1_profit_share < 1.0:
                top1_share = self._metric_gate_value(concentration, "top1_slot_profit_share")
                if top1_share is None:
                    failures.append("top1_slot_profit_share_unavailable")
                elif top1_share > max_top1_profit_share:
                    failures.append(
                        f"top1_slot_profit_share={top1_share:.4f} > {max_top1_profit_share:.4f}"
                    )

            max_trade_return_hhi = float(getattr(diagnostics_cfg, "max_trade_return_hhi", 1.0) or 1.0)
            if max_trade_return_hhi < 1.0:
                trade_hhi = self._metric_gate_value(concentration, "trade_return_hhi")
                if trade_hhi is None:
                    failures.append("trade_return_hhi_unavailable")
                elif trade_hhi > max_trade_return_hhi:
                    failures.append(f"trade_return_hhi={trade_hhi:.4f} > {max_trade_return_hhi:.4f}")

            if bool(getattr(diagnostics_cfg, "multi_start_enabled", False)):
                multi_start = diagnostics.get("multi_start") or {}
                min_robust = float(getattr(diagnostics_cfg, "min_multi_start_robust_score", -1e9) or -1e9)
                robust_score = self._metric_gate_value(multi_start, "robust_score")
                if robust_score is None:
                    failures.append("multi_start_robust_score_unavailable")
                elif robust_score < min_robust:
                    failures.append(
                        f"multi_start_robust_score={robust_score:.4f} < {min_robust:.4f}"
                    )

        return len(failures) == 0, failures

    def _is_better(self, m1: Dict, m2: Dict) -> bool:
        """比较两组指标（简单实现：优先累计收益）"""
        return m1.get("cum_return", 0) > m2.get("cum_return", 0)
