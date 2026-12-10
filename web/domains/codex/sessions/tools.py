"""Task-bound native strategy tools; long computation is owned by ToolJobs."""

import hashlib
import json
import threading

from web.domains.codex.requests.contract import validate_candidate
from web.domains.codex.requests.result_projection import candidate_feedback
from web.domains.codex.requests.tool_contract import TOOLS
from web.domains.codex.sessions import run_state as runs
from web.domains.codex.sessions.run_state import CodexRequestError
from web.domains.codex.sessions.tool_jobs import ToolJobs


class StrategyTools:
    def __init__(self, *, task_id, principal, lease, backtest, settings):
        self.task_id, self.principal, self.lease = task_id, principal, lease
        self.stopped = threading.Event()
        self.jobs = ToolJobs(lease, principal, self.checkpoint, backtest=backtest, settings=settings)

    def stop(self):
        self.stopped.set()
        self.jobs.stop()

    def checkpoint(self):
        if self.stopped.is_set():
            raise RuntimeError("research_controller_stopped")
        runs.checkpoint(self.lease)

    def call(self, name, arguments):
        if name not in TOOLS or type(arguments) is not dict:
            raise CodexRequestError("unknown_strategy_tool")
        task = runs.get_run(self.task_id, principal=self.principal)
        self.checkpoint()
        source_path, output = runs.paths(self.task_id)
        if name == "get_job":
            if set(arguments) != {"job_id"}:
                raise CodexRequestError("tool_arguments_invalid")
            return self.jobs.get(arguments["job_id"])
        if name == "save_strategy":
            return self._save_request(arguments, task)
        if name in {"run_backtest", "run_python_experiment"}:
            return self.jobs.submit(
                "backtest" if name == "run_backtest" else "experiment", arguments, source_path, output
            )
        if task.get("tool_qualified") or task.get("tool_validated"):
            return {
                "qualified": bool(task.get("tool_qualified")),
                "validated": bool(task.get("tool_validated")),
                "stop": True,
            }
        if name == "patch_candidate":
            return self._patch(arguments, task, source_path, output)
        if name in {"get_capability", "explain_composition"}:
            return self._capability_read(name, arguments, task)
        if arguments:
            raise CodexRequestError("tool_arguments_invalid")
        return self._read(name, task, source_path)

    @staticmethod
    def _capability_read(name, arguments, task):
        from strategies.authoring.capability_details import capability_details, explain_composition
        from web.domains.codex.requests.contract import request_execution, task_authoring_contract

        expected = {"id"} if name == "get_capability" else {"capability_ids", "input_fields"}
        if set(arguments) != expected:
            raise CodexRequestError("tool_arguments_invalid")
        if name == "get_capability" and (not isinstance(arguments["id"], str) or len(arguments["id"]) > 64):
            raise CodexRequestError("capability_query_invalid")
        if name == "explain_composition" and any(
            not isinstance(arguments[key], list) or len(arguments[key]) > limit
            for key, limit in (("capability_ids", 32), ("input_fields", 128))
        ):
            raise CodexRequestError("capability_query_invalid")
        execution = request_execution(task["request"])
        contract = task_authoring_contract(task["request"], execution=execution)
        inventory = contract["data_inventory"]
        try:
            if name == "get_capability":
                if not isinstance(arguments["id"], str):
                    raise ValueError("invalid capability")
                return capability_details(
                    arguments["id"], task["request"], execution=execution, data_inventory=inventory
                )
            return explain_composition(
                arguments["capability_ids"],
                task["request"],
                execution=execution,
                input_fields=arguments["input_fields"],
                data_inventory=inventory,
            )
        except (TypeError, ValueError, KeyError):
            raise CodexRequestError("capability_query_invalid") from None

    @staticmethod
    def _read(name, task, source_path):
        if name in {"get_contract", "list_fields"}:
            from web.domains.codex.requests.contract import task_authoring_contract

            contract = task_authoring_contract(task["request"])
            return (
                contract
                if name == "get_contract"
                else {
                    "fields": contract["fields"],
                    "reserved_fields": contract["reserved_fields"],
                    "data_inventory": contract["data_inventory"],
                }
            )
        if name == "read_candidate":
            source = source_path.read_bytes() if source_path.exists() else b""
            return {"source": source.decode("utf-8"), "revision": hashlib.sha256(source).hexdigest()}
        from web.domains.codex.requests.result_projection import public_run

        return {"results": public_run(task)["results"]}

    def _patch(self, arguments, task, source_path, output):
        if set(arguments) != {"source", "description", "expected_revision"}:
            raise CodexRequestError("tool_arguments_invalid")
        try:
            source, description = validate_candidate(
                {"source": arguments["source"], "description": arguments["description"]}, task["request"]
            )
        except (ValueError, TypeError, SyntaxError) as exc:
            return {"ok": False, **candidate_feedback(exc)}

        def publish(payload):
            if payload.get("cancellation_requested") or payload.get("owner_id") != self.principal.user_id:
                raise CodexRequestError("candidate_publication_denied", 409)
            if payload.get("tool_pending_job") or payload.get("tool_qualified") or payload.get("tool_validated"):
                raise CodexRequestError("candidate_locked_by_job", 409)
            if payload.get("steer_messages"):
                raise CodexRequestError("pending_user_input", 409)
            old = source_path.read_bytes() if source_path.exists() else b""
            if hashlib.sha256(old).hexdigest() != arguments["expected_revision"]:
                raise CodexRequestError("candidate_revision_changed", 409)
            source_path.parent.mkdir(parents=True, exist_ok=True)
            output.mkdir(parents=True, exist_ok=True)
            source_path.write_text(source, encoding="utf-8", newline="\n")
            (output / "candidate.py").write_text(source, encoding="utf-8", newline="\n")
            (output / "strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
            payload["source_hash"] = description["source"]["sha256"]

        self.lease.mutate(publish)
        return {"revision": description["source"]["sha256"]}

    def _save_request(self, arguments, task):
        if arguments:
            raise CodexRequestError("tool_arguments_invalid")
        if task["request"]["run_mode"] != "curve":
            raise CodexRequestError("strategy_not_qualified_for_saving", 409)
        self.lease.update_metadata(save_requested=True)
        return {
            "save_requested": True,
            "qualification_required": True,
            "publication": "after_qualification_and_cleanup",
        }
