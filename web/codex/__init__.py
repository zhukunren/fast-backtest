"""Web codex modules."""

from core import _register_moved_modules


def _previous_names() -> dict[str, str]:
    return {
        "activity": "web.domains.codex.sessions.activity",
        "agent_runtime": "web.domains.codex.execution.agent_runtime",
        "agent_session": "web.domains.codex.sessions.agent_session",
        "agent_workspace": "web.domains.codex.execution.agent_workspace",
        "backtest_worker": "web.domains.codex.execution.backtest_worker",
        "contract": "web.domains.codex.requests.contract",
        "conversation_service": "web.domains.codex.sessions.conversation_service",
        "conversation_store": "web.domains.codex.sessions.conversation_store",
        "conversations": "web.domains.codex.sessions.conversations",
        "identity": "web.domains.codex.requests.identity",
        "isolation_lifecycle": "web.domains.codex.execution.isolation_lifecycle",
        "memory": "web.domains.codex.sessions.memory",
        "process_environment": "web.domains.codex.execution.process_environment",
        "process_resources": "web.domains.codex.execution.process_resources",
        "process_transport": "web.domains.codex.execution.process_transport",
        "project_process": "web.domains.codex.execution.project_process",
        "project_runtime": "web.domains.codex.execution.project_runtime",
        "project_worker": "web.domains.codex.execution.project_worker",
        "request_contract": "web.domains.codex.requests.request_contract",
        "research_runtime": "web.domains.codex.execution.research_runtime",
        "result_projection": "web.domains.codex.requests.result_projection",
        "routes": "web.domains.codex.routes",
        "run_state": "web.domains.codex.sessions.run_state",
        "saved_strategies": "web.domains.codex.sessions.saved_strategies",
        "sdk_config": "web.domains.codex.execution.sdk_config",
        "sdk_events": "web.domains.codex.execution.sdk_events",
        "sdk_native": "web.domains.codex.execution.sdk_native",
        "sdk_process": "web.domains.codex.execution.sdk_process",
        "sdk_worker": "web.domains.codex.execution.sdk_worker",
        "service": "web.domains.codex.service",
        "task_submission": "web.domains.codex.requests.task_submission",
        "tool_contract": "web.domains.codex.requests.tool_contract",
        "tool_jobs": "web.domains.codex.sessions.tool_jobs",
        "tools": "web.domains.codex.sessions.tools",
        "worker_input": "web.domains.codex.execution.worker_input",
        "worker_process": "web.domains.codex.execution.worker_process",
        "worker_standby": "web.domains.codex.execution.worker_standby",
    }


_register_moved_modules(__path__, _previous_names)
