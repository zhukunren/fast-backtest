"""Native SDK research with asynchronous job feedback and one backend budget."""

import hashlib
import json
import re
import time

from web.codex_contract import authoring_prompt
from web.codex_identity import CodexPrincipal
from web.codex_result_projection import public_error
from web.codex_runtime_port import Cancelled, CodexRequestError
from web.codex_sdk_config import NATIVE_TOOLS_VERSION
from web.codex_sdk_process import ROOT, CodexBridge
from web.codex_tools import StrategyTools


class ResearchCompleted(RuntimeError):
    pass


class ResearchSession:
    def __init__(self, lease, request, bridge, runtime):
        self.runtime = runtime
        self.lease, self.request, self.bridge = lease, request, bridge
        task = self.runtime.get_run(lease.task_id)
        self.tools = StrategyTools(
            task_id=lease.task_id, principal=CodexPrincipal(task["owner_id"]), lease=lease, runtime=runtime
        )
        self.deadline = time.monotonic() + 600
        self.delivered = set()
        self.steering = 0
        self.inflight_steer = None
        self.turn_number = 0
        self.defer_steer_turn = -1

    def seed_candidate(self):
        previous_id = self.runtime.get_run(self.lease.task_id).get("resume_task_id")
        if previous_id is None:
            return
        previous = self.runtime.get_run(previous_id, principal=self.tools.principal)
        previous_directory = self.runtime.paths(previous_id)[1]
        source_file = previous_directory / "candidate.py"
        if not source_file.is_file() and not previous.get("source_hash"):
            return
        with source_file.open("rb") as handle:
            source = handle.read(200001)
        if len(source) > 200000 or hashlib.sha256(source).hexdigest() != previous.get("source_hash"):
            raise ValueError("previous candidate integrity changed")
        description = (previous_directory / "strategy_description.json").read_text(encoding="utf-8")
        revision = self.tools.call("read_candidate", {})["revision"]
        response = self.tools.call(
            "patch_candidate",
            {"source": source.decode("utf-8"), "description": description, "expected_revision": revision},
        )
        if response.get("ok") is False:
            raise ValueError("previous candidate cannot be resumed")

    def checkpoint(self):
        self.runtime.checkpoint(self.lease)
        if time.monotonic() >= self.deadline:
            raise TimeoutError("research deadline exceeded")
        task = self.runtime.get_run(self.lease.task_id)
        self._forward_steering(task)
        if task.get("tool_qualified") or task.get("tool_validated"):
            raise ResearchCompleted("qualified" if task.get("tool_qualified") else "validated")

    def _acknowledge_steering(self, event):
        if event["sequence"] != self.inflight_steer:
            raise RuntimeError("foreign steering acknowledgement")
        self.inflight_steer = None
        if event["status"] == "deferred":
            self.defer_steer_turn = self.turn_number
            return

        def accepted(task):
            task["steer_delivered"] = event["sequence"]
            task["steer_messages"] = [
                item for item in task.get("steer_messages", []) if item["sequence"] > event["sequence"]
            ]

        self.lease._state._mutate_lease(self.lease, accepted)
        self.steering = event["sequence"]

    def _forward_steering(self, task):
        drain = getattr(self.bridge, "drain_controls", None)
        if drain is not None:
            drain(self._acknowledge_steering)
        if self.inflight_steer is not None or self.defer_steer_turn == self.turn_number:
            return
        pending = [item for item in task.get("steer_messages", []) if item["sequence"] > self.steering]
        if pending:
            item = pending[0]
            self.bridge._send({"op": "steer", "sequence": item["sequence"], "text": item["message"]})
            self.inflight_steer = item["sequence"]

    def call_tool(self, name, arguments):
        self.checkpoint()
        try:
            return self.tools.call(name, arguments)
        except CodexRequestError as exc:
            code = str(exc)
            return {"ok": False, "error": code if re.fullmatch(r"[a-z_]{1,80}", code) else "tool_request_rejected"}
        except (ValueError, TypeError, FileNotFoundError) as exc:
            return {"ok": False, "error": public_error(exc)}

    def next_feedback(self):
        while True:
            self.checkpoint()
            task = self.tools.jobs.task()
            pending = task.get("tool_pending_job")
            if not pending:
                break
            if self.tools.jobs.get(pending)["status"] == "outcome_unconfirmed":
                raise RuntimeError("prior job outcome unconfirmed")
            self.tools.jobs.changed.wait(0.2)
            self.tools.jobs.changed.clear()
        feedback = []
        for job_id, job in task.get("tool_jobs", {}).items():
            if job_id in self.delivered:
                continue
            if job.get("fatal") or task.get("isolation_cleanup_pending"):
                raise RuntimeError("research job failed or cleanup unconfirmed")
            feedback.append(self.tools.jobs.get(job_id))
            self.delivered.add(job_id)
        return feedback

    def run(self, settings):
        prompt = authoring_prompt(ROOT, self.request, native_tools=True)
        external = None
        resume = self.runtime.get_run(self.lease.task_id).get("resume_thread_id")
        while True:
            self.checkpoint()
            self.turn_number += 1
            self.bridge.call(
                "research",
                model=self.request["model"],
                prompt=prompt,
                external_tool=external,
                resume_thread_id=resume,
                timeout=max(1, self.deadline - time.monotonic()),
                memory_bytes=settings.memory_bytes,
                checkpoint=self.checkpoint,
                on_tool=self.call_tool,
                on_session=lambda session: self.lease.update_metadata(
                    thread_id=session["thread_id"], native_tools_version=NATIVE_TOOLS_VERSION
                ),
                on_activity=lambda _event: self.lease.set_current("Codex 正在研究策略"),
            )
            feedback = self.next_feedback()
            pending_input = self.runtime.get_run(self.lease.task_id).get("steer_messages")
            if not feedback and not pending_input:
                return "unmet"
            prompt = (
                json.dumps({"jobs": feedback}, ensure_ascii=False, allow_nan=False)
                if feedback
                else "继续处理已排队的补充要求，固定条件不变。"
            )
            external, resume = "get_job" if feedback else None, None


def execute_research(lease, request, *, runtime, bridge_factory=CodexBridge):
    bridge, session = None, None
    status, error = "unmet", ""
    try:
        settings, _fixed, _configured = runtime.execution_settings(lease, request, None)
        bridge = bridge_factory(native_tools=True)
        session = ResearchSession(lease, request, bridge, runtime)
        session.seed_candidate()
        lease.update_metadata(status="generating", research_mode="native_tools")
        status = session.run(settings)
    except ResearchCompleted as exc:
        status = str(exc)
    except Cancelled:
        status = "cancelled"
    except Exception as exc:
        status, error = "failed", public_error(exc)
    finally:
        if bridge is not None:
            bridge.close()
        if session is not None:
            try:
                session.tools.stop()
            except Exception as exc:
                status, error = "failed", public_error(exc)
    runtime.finish(lease, status, error=error)
    if status == "qualified" and request.get("run_mode") == "curve" and session is not None:
        _save_completed(lease.task_id, session.tools.principal, runtime)


def _save_completed(task_id, principal, runtime):
    from web.codex_saved_strategies import save_run_artifact

    if runtime.get_run(task_id, principal=principal).get("status") != "qualified":
        return
    try:
        save_run_artifact(task_id, principal=principal, runtime=runtime)
    except Exception as exc:
        runtime.state(task_id).update_metadata(save_status="failed", error=public_error(exc))
