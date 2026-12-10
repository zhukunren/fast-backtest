"""A resumable Codex analyst: native tools, writable scratch space, protected source."""

from __future__ import annotations

import json
import queue
import shutil
import threading
import tomllib
from pathlib import Path

from web.domains.codex.execution.project_worker import stream_generation
from web.domains.codex.execution.worker_input import read_commands
from web.strategy_assistant_prompt import context_instructions


def toml_value(value) -> str:
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(key) + "=" + toml_value(item) for key, item in sorted(value.items())) + "}"
    if isinstance(value, list):
        return "[" + ",".join(toml_value(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=True)


def isolated_home(host: Path, root: Path) -> Path:
    """Reuse authentication/provider settings, never host tools, hooks or permissions."""
    home = root / "codex-home"
    home.mkdir(mode=0o700, exist_ok=True)
    home.chmod(0o700)
    auth = host / "auth.json"
    if auth.is_file():
        shutil.copyfile(auth, home / "auth.json")
        (home / "auth.json").chmod(0o600)
    path = host / "config.toml"
    raw = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    permitted = {key: raw[key] for key in ("model", "model_provider", "model_reasoning_effort") if key in raw}
    providers = {}
    provider_fields = {
        "name",
        "base_url",
        "env_key",
        "wire_api",
        "requires_openai_auth",
        "http_headers",
        "env_http_headers",
        "experimental_bearer_token",
        "request_max_retries",
        "stream_max_retries",
        "stream_idle_timeout_ms",
    }
    for name, provider in (raw.get("model_providers") or {}).items():
        providers[name] = {key: value for key, value in provider.items() if key in provider_fields}
    if providers:
        permitted["model_providers"] = providers
    (home / "config.toml").write_text(
        "\n".join(key + "=" + toml_value(value) for key, value in sorted(permitted.items())), encoding="utf-8"
    )
    (home / "config.toml").chmod(0o600)
    return home


def analyst_options(root: Path) -> dict:
    """The only agent-writable root is scratch; no dangerous fallback or network side door."""
    from openai_codex import ApprovalMode, Sandbox

    return {
        "cwd": str(root / "analysis"),
        "sandbox": Sandbox.workspace_write,
        "approval_mode": ApprovalMode.deny_all,
        "developer_instructions": context_instructions(root),
        "config": {
            "features": {"shell_tool": True, "unified_exec": True, "apps": False, "plugins": False, "hooks": False},
            "sandbox_workspace_write": {
                "writable_roots": [],
                "network_access": False,
                "exclude_slash_tmp": True,
                "exclude_tmpdir_env_var": True,
            },
            "project_doc_max_bytes": 0,
            "shell_environment_policy": {
                "inherit": "core",
                "ignore_default_excludes": False,
                "experimental_use_profile": False,
                "set": {"PYTHONDONTWRITEBYTECODE": "1", "TMPDIR": str(root / "analysis/tmp")},
            },
        },
    }


def run_request(setup: dict, request: dict, emit) -> dict:
    from openai_codex import Codex, CodexConfig

    root = Path(request["root"]).resolve()
    home = isolated_home(Path(setup["home"]), root)
    options = analyst_options(root)
    model = request.get("model") or setup.get("model")
    if model:
        options["model"] = model
    if setup.get("reasoning_effort"):
        options["config"]["model_reasoning_effort"] = setup["reasoning_effort"]
    config = CodexConfig(
        codex_bin=setup.get("binary"),
        cwd=str(root / "analysis"),
        env={"CODEX_HOME": str(home)},
        config_overrides=("project_doc_max_bytes=0", 'model_reasoning_summary="none"'),
    )
    with Codex(config) as codex:
        version = getattr(codex._client, "_runtime_version", "")
        if request.get("runtime_version") and request["runtime_version"] != version:
            raise RuntimeError("Codex 版本已改变，请新建分析会话后继续")
        if request.get("thread_id"):
            thread = codex.thread_resume(request["thread_id"], **options)
        else:
            thread = codex.thread_start(**options, ephemeral=False)
        emit({"kind": "session", "thread_id": thread.id, "runtime_version": version})

        def public_event(event):
            if event.get("kind") == "tool":
                emit({"kind": "stage", "text": "正在执行策略诊断工具"})
            elif event.get("kind") == "reply":
                emit(event)
            elif event.get("kind") == "stage":
                emit({"kind": "stage", "text": "正在分析策略与回测证据"})

        return stream_generation(thread, {**request, "op": "research"}, public_event)


def main() -> None:
    commands: queue.Queue = queue.Queue(maxsize=4)
    threading.Thread(target=read_commands, args=(commands,), daemon=True).start()
    setup = commands.get()
    while True:
        request = commands.get()
        if request.get("op") == "shutdown":
            return

        def emit(event):
            print(json.dumps({"id": request["id"], "event": event}), flush=True)

        try:
            if request.get("op") != "analysis":
                raise ValueError("unsupported analyst operation")
            result = run_request(setup, request, emit)
            print(json.dumps({"id": request["id"], "ok": True, "result": result}), flush=True)
        except Exception as exc:
            print(json.dumps({"id": request["id"], "ok": False, "error": str(exc)[:2000]}), flush=True)


if __name__ == "__main__":
    main()
