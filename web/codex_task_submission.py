from __future__ import annotations

import os
import threading
from uuid import uuid4

from web.codex_contract import normalize_request, request_execution
from web.codex_identity import OPERATOR, CodexPrincipal
from web.codex_runtime_port import CodexRequestError, CodexRuntimePort, pending_strategy_save


def start_run(
    data: object,
    *,
    principal: CodexPrincipal = OPERATOR,
    resume_from: str | None = None,
    runtime: CodexRuntimePort,
    conversation_id=None,
    on_start=None,
    context_provider=None,
) -> dict:
    if not principal.operator:
        # User identities can be provisioned and tested before execution is
        # isolated. Never route them through the existing trusted worker.
        raise CodexRequestError("当前账号暂不能创建策略任务，请联系管理员。", 503)
    execution_mode = os.environ.get("WEB_CODEX_EXECUTION_MODE", "native").strip()
    if execution_mode not in {"native", "project"}:
        raise CodexRequestError("WEB_CODEX_EXECUTION_MODE 必须为 native 或 project", 503)
    try:
        request = normalize_request(data)
    except (ValueError, TypeError, OverflowError) as exc:
        raise CodexRequestError(str(exc)) from exc
    resumed = _resume_task(resume_from, request, principal, runtime) if resume_from is not None else None
    if not request_execution(request).uses_config_weights:
        if os.environ.get("WEB_CODEX_DEPLOYMENT_MODE", "local") != "local":
            raise CodexRequestError("托管模型认证尚未完成上线验收，不能使用本机操作者登录提供托管策略服务。", 503)
        account = runtime.account_operation("status")
        if not account.get("authenticated"):
            raise CodexRequestError("请先连接策略研究服务", 409)
        if execution_mode == "project" and not request["model"]:
            request["model"] = next((m["id"] for m in account["models"] if m.get("default")), "")
        if request["model"] and request["model"] not in {m["id"] for m in account["models"]}:
            raise CodexRequestError("当前账号不支持所选模型")
    if conversation_id is not None and not callable(on_start):
        raise CodexRequestError("对话关联无效")
    state = runtime.state("codex-" + "0" * 32)
    from web.codex_isolation_lifecycle import reconcile_pending_sandboxes

    reconcile_pending_sandboxes(state.task_store, "codex-run:")
    task_id = "codex-" + uuid4().hex
    lease = runtime.state(task_id).start_task(total=request["iterations"], task_id=task_id)
    if lease is None:
        raise CodexRequestError("正在生成策略、回测或维护，请等待当前任务完成", 409)
    try:
        lease.update_metadata(
            request=request,
            status="starting",
            iteration=0,
            cancellation_requested=False,
            owner_id=principal.user_id,
            artifact_storage_version=2,
            public_contract_version="web-project-authoring-v1"
            if execution_mode == "project"
            else "web-strategy-authoring-v1",
            execution_backend="trusted_project" if execution_mode == "project" else "isolated_preview",
            resume_thread_id=None if resumed is None else resumed["thread_id"],
            resume_task_id=resume_from,
            **(
                {"strategy_id": resumed["saved_strategy"], "strategy_revision": resumed["saved_revision"]}
                if resumed is not None and resumed.get("saved_strategy") and resumed.get("saved_revision")
                else {}
            ),
        )
        if conversation_id is not None:
            on_start(conversation_id, task_id, request)
            lease.update_metadata(conversation_id=conversation_id)
        execution_kwargs = {"context_provider": context_provider} if context_provider is not None else {}
        thread = threading.Thread(
            target=runtime.execute_run, args=(lease, request), kwargs=execution_kwargs, daemon=True, name=task_id
        )
        thread.start()
    except Exception as exc:
        runtime.finish(lease, "failed", error=str(exc))
        raise
    return runtime.get_run(task_id, principal=principal)


def _resume_task(task_id, request, principal, runtime):
    from web.codex_sdk_config import NATIVE_TOOLS_VERSION

    resumed = runtime.get_run(task_id, principal=principal)
    if resumed.get("owner_id") != principal.user_id:
        raise CodexRequestError("任务不存在", 404)
    if (
        resumed.get("running")
        or resumed.get("public_contract_version") != "web-strategy-authoring-v1"
        or not resumed.get("thread_id")
    ):
        raise CodexRequestError("该会话不能恢复，请创建新的策略任务。", 409)
    fixed_fields = set(request) - {"requirement", "iterations"}
    if any(resumed["request"].get(key) != request[key] for key in fixed_fields):
        raise CodexRequestError("继续会话不能改变固定回测条件。", 409)
    if resumed.get("native_tools_version") != NATIVE_TOOLS_VERSION:
        raise CodexRequestError("该历史会话没有当前原生工具合同，请创建新的策略任务。", 409)
    if pending_strategy_save(resumed, request):
        raise CodexRequestError("请先完成达标策略保存后再继续研究。", 409)
    return resumed
