"""A persistent project agent with host-owned, fixed-condition backtests."""

from __future__ import annotations

import json
import os
import re
import time
from uuid import uuid4

from web.domains.codex.execution.agent_workspace import prepare_workspace, read_task_file, write_task_json
from web.domains.codex.execution.sdk_process import codex_worker_memory_bytes, worker_tree_rss
from web.domains.codex.requests.contract import (
    authoring_prompt,
    installation_config,
    request_execution,
    run_assessment,
    validate_candidate,
)
from web.domains.codex.sessions import run_state as runs
from web.domains.codex.sessions.activity import RunActivity
from web.domains.codex.sessions.memory import memory_budget, memory_repair_feedback, session_memory_guidance
from web.strategies.execution_plan import CodexWorkerSettings, StrategyExecutionPlan
from web.tasks.backtest_queue import WebWorkerSettings


def bounded_setting(name: str, default: int, maximum: int) -> int:
    value = int(os.environ.get(name) or default)
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return value


class AgentSession:
    def __init__(self, lease, request, *, backtest, wait_for_memory, context_provider=None):
        self.wait_for_memory = wait_for_memory
        self.lease, self.request = lease, request
        self.backtest, self.context_provider = backtest, context_provider
        self.settings = CodexWorkerSettings.bind(
            WebWorkerSettings.from_environment(), StrategyExecutionPlan(request_execution(request), isolated=False)
        )
        self.source_path, self.run_root = runs.paths(lease.task_id)
        self.run_root.mkdir(parents=True, exist_ok=True)
        saved = runs.get_run(lease.task_id)
        self.resume_feedback = saved.get("resume_feedback")
        self.attempts = len(saved.get("results", []))
        self.valid_runs = sum(item.get("valid") is True for item in saved.get("results", []))
        self.repairs = self.attempts - self.valid_runs
        self.max_repairs = saved.get("max_repairs") or bounded_setting("WEB_CODEX_MAX_REPAIRS", 8, 100)
        self.timeout = bounded_setting("WEB_CODEX_TASK_TIMEOUT_SEC", 3600, 86400)
        self.started = time.monotonic()
        self.previous_elapsed = float(saved.get("agent_elapsed_sec", 0))
        self.deadline = self.started + self.timeout - self.previous_elapsed
        self.memory = codex_worker_memory_bytes()
        self.memory_peak = 0
        self.activity = RunActivity(lease)
        self.activity.entries = list(saved.get("activities", []))
        self.activity.sequence = max((item["id"] for item in self.activity.entries), default=0)
        self.bridge = None
        self.terminal = None
        self.error = ""
        self.processing = False
        self.pending_request_id = None
        journal_root = self.run_root / "requests"
        for journal in sorted(journal_root.glob("*.json"), key=lambda path: path.name):
            record = json.loads(journal.read_text(encoding="utf-8"))
            if record.get("state") == "queued":
                if self.pending_request_id is not None:
                    raise RuntimeError("任务存在多个待执行回测请求")
                self.pending_request_id = journal.stem
        self.workspace = prepare_workspace(
            runs.ROOT,
            self.run_root,
            self.source_path.name,
            request,
            self.timeout,
            execution_plan=self.settings.execution_plan,
        )
        self.control = self.workspace / ".codex-task"
        task_file = self.control / "task.json"
        task = json.loads(read_task_file(task_file, self.workspace))
        task["memory_budget"] = memory_budget(self.settings.memory_bytes)
        task["agent_memory_budget"] = {"scope": "codex_project_session_tree_rss", "limit_bytes": self.memory}
        task["backtest_submission"] = "submit_then_yield_turn"
        if self.resume_feedback:
            task["resume_feedback"] = self.resume_feedback
        write_task_json(task_file, task, self.workspace)
        self.thread_id = saved.get("thread_id")
        self.runtime = saved.get("runtime", {})
        lease.update_metadata(
            execution_mode="project_agent",
            workspace=str(self.workspace),
            max_repairs=self.max_repairs,
            valid_iterations=self.valid_runs,
            repair_count=self.repairs,
            pending_backtest_id=self.pending_request_id,
        )

    def context(self) -> str:
        if not self.context_provider:
            return ""
        conversation_id = runs.get_run(self.lease.task_id).get("conversation_id")
        return self.context_provider(conversation_id, self.lease.task_id)

    def guard(self) -> None:
        runs.checkpoint(self.lease)
        if time.monotonic() >= self.deadline:
            raise TimeoutError("策略研究达到任务总时长上限，可保留当前工作区检查结果")
        if self.bridge is not None and getattr(self.bridge, "process", None) is not None:
            rss = worker_tree_rss(self.bridge.process)
            if rss is not None:
                self.memory_peak = max(self.memory_peak, rss)
            if rss is not None and rss > self.memory:
                raise MemoryError(
                    f"Codex 项目会话超出内存限制：采样峰值 {self.memory_peak / 1024**2:.1f} MiB，"
                    f"上限 {self.memory / 1024**2:.0f} MiB（包含诊断子进程）"
                )

    def sdk_event(self, event: dict) -> None:
        if event.get("kind") == "session":
            self.thread_id = event["thread_id"]
            self.runtime = event.get("runtime", {})
            self.lease.update_metadata(thread_id=self.thread_id, runtime=self.runtime)
        else:
            self.activity.sdk_event(event)

    def checkpoint(self) -> None:
        self.guard()
        if self.processing:
            return
        self.processing = True
        try:
            for path in sorted((self.control / "requests").glob("*.json"), key=lambda p: p.name):
                if not re.fullmatch(r"[0-9a-f]{32}\.json", path.name):
                    continue
                result_path = self.control / "responses" / path.name
                # Acknowledgements are not results. Keep the accepted source
                # outside the writable workspace until the SDK has exited.
                journal = self.run_root / "requests" / path.name
                new_request = not journal.is_file()
                if not new_request:
                    record = json.loads(journal.read_text(encoding="utf-8"))
                    result = (
                        record.get("feedback", record)
                        if record.get("state") != "queued"
                        else self.acknowledgement(journal.stem)
                    )
                else:
                    try:
                        candidate = json.loads(read_task_file(path, self.workspace))
                    except (ValueError, OSError) as exc:
                        candidate = {"error": str(exc)}
                    result = self.queue_candidate(path.stem, candidate)
                if not result_path.exists() or new_request:
                    write_task_json(result_path, result, self.workspace)
        finally:
            self.processing = False

    def acknowledgement(self, identity: str, *, accepted: bool = True) -> dict:
        return {
            "submitted": accepted,
            "status": "queued",
            "request_id": identity,
            "yield_turn": True,
            "stop": False,
            "message": "回测请求已保存。立即结束当前回合；后端释放会话进程后执行，真实反馈会在恢复同一线程时提供。",
        }

    def queue_candidate(self, identity: str, candidate) -> dict:
        if not re.fullmatch(r"[0-9a-f]{32}", identity):
            raise ValueError("回测请求编号无效")
        journal = self.run_root / "requests" / (identity + ".json")
        journal.parent.mkdir(exist_ok=True)
        if self.pending_request_id is not None:
            feedback = self.acknowledgement(self.pending_request_id, accepted=False)
            feedback["message"] = "已有待执行请求，请立即结束当前回合，不要重复提交或继续修改策略。"
            record = {"state": "completed", "feedback": feedback}
        else:
            record = {"state": "queued", "candidate": candidate}
            feedback = self.acknowledgement(identity)
            self.pending_request_id = identity
        write_task_json(journal, record, self.run_root)
        self.lease.update_metadata(pending_backtest_id=self.pending_request_id)
        return feedback

    def process_pending(self) -> dict:
        if self.bridge is not None:
            raise RuntimeError("必须释放 Codex 会话进程后才能执行回测")
        identity = self.pending_request_id
        if identity is None:
            raise RuntimeError("没有待执行的回测请求")
        journal = self.run_root / "requests" / (identity + ".json")
        record = json.loads(journal.read_text(encoding="utf-8"))
        # A crash after append_result must not execute the accepted request a
        # second time. Only the host's result history is authoritative.
        previous = next(
            (
                item
                for item in runs.get_run(self.lease.task_id).get("results", [])
                if item.get("request_id") == identity
            ),
            None,
        )
        if previous is None:
            feedback = self.evaluate(record["candidate"], request_id=identity)
        else:
            if previous.get("qualified") or previous.get("validated"):
                self.terminal = "validated" if previous.get("validated") else "qualified"
            elif self.valid_runs >= self.request["iterations"]:
                self.terminal = "unmet"
            elif self.repairs >= self.max_repairs:
                self.terminal, self.error = "failed", "工程修复预算已用完"
            output = self.run_root / f"iteration_{previous['iteration']:02d}"
            summary_file = output / "summary.json"
            summary = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.is_file() else previous
            feedback = self.feedback(previous, summary, output)
        write_task_json(journal, {"state": "completed", "feedback": feedback}, self.run_root)
        write_task_json(self.control / "responses" / journal.name, feedback, self.workspace)
        self.pending_request_id = None
        self.lease.update_metadata(pending_backtest_id=None)
        return feedback

    def previous_memory_failure(self, source_hash: str) -> dict | None:
        # Only host-owned results count. A changed source or budget can run again.
        for result in reversed(runs.get_run(self.lease.task_id).get("results", [])):
            if (
                result.get("failure_code") == "backtest_memory_limit"
                and not result.get("retry_skipped")
                and result.get("source_hash") == source_hash
                and result.get("resource_usage", {}).get("limit_bytes") == self.settings.memory_bytes
            ):
                return {
                    "ok": False,
                    "status": "resource_limit",
                    "failure_code": "backtest_memory_limit",
                    "failure_stage": result.get("failure_stage", ""),
                    "reason": "相同源码已在相同内存预算下超限，本轮未重复启动回测。请先减少复制或中间列再提交。",
                    "resource_usage": result["resource_usage"],
                    "retry_skipped": True,
                    "previous_failure_iteration": result["iteration"],
                }
        return None

    def evaluate(self, candidate, *, request_id: str | None = None) -> dict:
        self.guard()
        if self.bridge is not None:
            raise RuntimeError("必须释放 Codex 会话进程后才能执行回测")
        if self.terminal:
            return {"stop": True, "status": self.terminal, "error": self.error}
        if self.valid_runs >= self.request["iterations"] or self.repairs >= self.max_repairs:
            self.terminal = "unmet" if self.valid_runs >= self.request["iterations"] else "failed"
            self.error = "" if self.terminal == "unmet" else "工程修复预算已用完"
            return {"stop": True, "status": self.terminal, "error": self.error}
        self.attempts += 1
        self.activity.iteration = self.attempts
        self.lease.update_metadata(iteration=self.attempts, status="generating")
        output = self.run_root / f"iteration_{self.attempts:02d}"
        output.mkdir(exist_ok=True)
        source = description = None
        summary = {}
        try:
            source, description = validate_candidate(candidate, self.request)
        except (ValueError, TypeError, SyntaxError) as exc:
            result = {"iteration": self.attempts, "valid": False, "error": str(exc)[:3000], "stage": "validation"}
        else:
            self.guard()
            self.source_path.parent.mkdir(parents=True, exist_ok=True)
            self.source_path.write_text(source, encoding="utf-8", newline="\n")
            summary = self.previous_memory_failure(description["source"]["sha256"])
            if summary is not None:
                (output / "summary.json").write_text(
                    json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            else:
                self.wait_for_memory(
                    self.lease,
                    self.settings.memory_bytes + self.settings.parent_reserve_bytes,
                    self.settings,
                    self.activity,
                    checkpoint=self.guard,
                    wait_until_available=True,
                )
                self.lease.update_metadata(status="backtesting")
                self.lease.set_current("正在执行 Codex 请求的真实回测")
                self.activity.add("stage", "执行固定条件的真实回测")

                session = self

                class GuardedLease:
                    task_id = session.lease.task_id

                    def checkpoint(self):
                        session.guard()

                try:
                    summary = self.backtest(self.source_path, output, self.request, GuardedLease(), self.settings)
                except (RuntimeError, TimeoutError) as exc:
                    summary = {"ok": False, "status": "failed", "reason": str(exc)[:3000]}
            self.guard()
            if summary.get("failure_code") == "backtest_memory_limit":
                summary["memory_repair"] = memory_repair_feedback(summary, self.settings.memory_bytes)
                (output / "summary.json").write_text(
                    json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            assessment = run_assessment(summary, self.request)
            valid, passed = assessment["run_valid"], assessment["qualified"]
            debug_passed = self.request.get("run_mode") == "single" and valid
            result = {
                "iteration": self.attempts,
                "valid": valid,
                "qualified": passed,
                "validated": debug_passed,
                "metrics": summary.get("metrics", {}),
                "objective": summary.get("objective", {}),
                "status": summary.get("status"),
                "error": summary.get("reason", "") if not valid else "",
                "failure_stage": summary.get("failure_stage", ""),
                "failure_code": summary.get("failure_code", ""),
                "retry_skipped": summary.get("retry_skipped", False),
                "previous_failure_iteration": summary.get("previous_failure_iteration"),
                "memory_repair": summary.get("memory_repair"),
                "resource_usage": summary.get("resource_usage", {}),
                "source_hash": description["source"]["sha256"],
                "stage": "backtest",
            }
            if not valid and not result["error"]:
                result["error"] = "回测有效性或固定条件校验未通过，请阅读 summary.json 中的审计和合同结果"
            (self.run_root / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
            (self.run_root / "strategy_description.json").write_text(
                json.dumps(description, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (self.run_root / "config.ini").write_text(installation_config(self.request), encoding="utf-8")
            self.lease.update_metadata(source_hash=description["source"]["sha256"])
            if passed or debug_passed:
                self.terminal = "validated" if debug_passed else "qualified"
        self.valid_runs += int(result["valid"])
        self.repairs += int(not result["valid"])
        result.update(valid_iteration=self.valid_runs if result["valid"] else None, repair_count=self.repairs)
        if request_id is not None:
            result["request_id"] = request_id
        self.lease.append_result(result)
        if not self.terminal and self.valid_runs >= self.request["iterations"]:
            self.terminal = "unmet"
        if not self.terminal and self.repairs >= self.max_repairs:
            self.terminal, self.error = "failed", "工程修复预算已用完；有效回测次数单独计算"
        self.lease.update_metadata(
            valid_iterations=self.valid_runs, repair_count=self.repairs, completed=self.valid_runs
        )
        if result.get("failure_code") == "backtest_memory_limit":
            activity = (
                "重复已跳过：先修改策略以降低内存" if result.get("retry_skipped") else "内存超限：优先修复内存占用"
            )
        else:
            activity = "回测有效" if result["valid"] else "需要修复：" + str(result["error"])
        self.activity.add("result", activity)
        return self.feedback(result, summary, output)

    def feedback(self, result: dict, summary: dict, output) -> dict:
        mirror = self.control / "runs" / output.name
        if not mirror.resolve().is_relative_to(self.workspace.resolve()):
            raise ValueError("回测反馈目录不能指向工作区外部")
        mirror.mkdir(exist_ok=True)
        write_task_json(mirror / "summary.json", summary or result, self.workspace)
        log_path = output / "backtest.log"
        diagnostic = ""
        if log_path.is_file() and not result["valid"]:
            with log_path.open("rb") as log:
                log.seek(max(0, log_path.stat().st_size - 16000))
                diagnostic = log.read().decode("utf-8", errors="replace")
        self.lease.update_metadata(status="generating")
        self.lease.set_current(
            "Codex 正在修复内存占用"
            if result.get("failure_code") == "backtest_memory_limit"
            else "Codex 正在读取回测反馈并继续研究"
        )
        return {
            **result,
            "stop": self.terminal is not None,
            "task_status": self.terminal,
            "valid_runs": self.valid_runs,
            "valid_run_limit": self.request["iterations"],
            "repair_limit": self.max_repairs,
            "summary": summary,
            "summary_path": str((mirror / "summary.json").relative_to(self.workspace)),
            "diagnostic": diagnostic,
            "user_guidance": self.context(),
        }

    def run(self, bridge_factory) -> tuple[str, str]:
        initial = authoring_prompt(runs.ROOT, self.request, memory_bytes=self.settings.memory_bytes)
        initial += session_memory_guidance(self.memory)
        initial += "\n本任务交付路径与命令见 .codex-task/task.json。\n" + self.context()
        if self.resume_feedback:
            initial += "\n上次中断的真实反馈，继续前先处理失败原因：\n" + json.dumps(
                self.resume_feedback, ensure_ascii=False
            )
        prompt = initial
        try:
            for _ in range(self.request["iterations"] + self.max_repairs + 2):
                self.checkpoint()
                if self.pending_request_id is not None:
                    feedback = self.process_pending()
                    prompt = initial + "\n已保存请求的真实回测反馈：\n" + json.dumps(feedback, ensure_ascii=False)
                if self.terminal:
                    break
                self.wait_for_memory(
                    self.lease,
                    self.memory + self.settings.parent_reserve_bytes,
                    self.settings,
                    self.activity,
                    checkpoint=self.guard,
                    wait_until_available=True,
                )
                self.lease.update_metadata(status="generating")
                self.lease.set_current("Codex 正在项目工作区中研究策略")
                self.activity.add("stage", "恢复 Codex 项目会话" if self.thread_id else "启动 Codex 项目会话")
                self.bridge = bridge_factory()
                try:
                    response = self.bridge.call(
                        "research",
                        model=self.request["model"],
                        prompt=prompt,
                        workspace=str(self.workspace),
                        thread_id=self.thread_id,
                        runtime=self.runtime,
                        timeout=max(1, self.deadline - time.monotonic()),
                        checkpoint=self.checkpoint,
                        memory_bytes=self.memory,
                        on_event=self.sdk_event,
                    )
                    self.thread_id = response["thread_id"]
                    self.lease.update_metadata(thread_id=self.thread_id)
                    self.checkpoint()
                finally:
                    self.bridge.close()
                    self.bridge = None
                if self.terminal:
                    break
                # A model can finish a turn before invoking the task command.
                # Submit its actual files once, then resume the SAME session.
                if self.pending_request_id is None:
                    try:
                        candidate = {
                            "source": read_task_file(
                                self.workspace / "strategy_library/generated" / self.source_path.name,
                                self.workspace,
                                200000,
                            ),
                            "description": read_task_file(
                                self.control / "strategy_description.json", self.workspace, 200000
                            ),
                        }
                    except (ValueError, OSError) as exc:
                        candidate = {"error": str(exc)}
                    self.queue_candidate(uuid4().hex, candidate)
                feedback = self.process_pending()
                prompt = (
                    "继续同一任务。先读本轮 summary 和诊断，定位失败阶段或未达标指标；"
                    "沿用已读合同，未变化的资料不重复读。修改同一策略与说明文件，然后运行 "
                    ".codex-task/task.json 的 backtest_command。该命令保存请求并返回 yield_turn=true。"
                    "提交后立即结束当前回合，不要等待结果、再次提交或运行其他命令；"
                    "后端释放会话进程并执行回测后，会恢复同一线程提供真实反馈。"
                    "未收到 stop=true 前请继续修复或优化。上一轮交付反馈：\n" + json.dumps(feedback, ensure_ascii=False)
                )
            return self.terminal or "failed", self.error or ("" if self.terminal else "会话轮数达到上限")
        except Exception:
            # Accepted results belong to the host, even if the agent's final
            # prose is interrupted. Cancellation/lease checks still run in the
            # service before committing the terminal status.
            if self.terminal:
                return self.terminal, self.error
            raise
        finally:
            try:
                self.lease.update_metadata(
                    agent_elapsed_sec=self.previous_elapsed + time.monotonic() - self.started,
                    agent_memory_usage={
                        "scope": "codex_project_session_tree_rss",
                        "limit_bytes": self.memory,
                        "peak_rss_bytes": self.memory_peak,
                    },
                )
            finally:
                if self.bridge is not None:
                    self.bridge.close()
