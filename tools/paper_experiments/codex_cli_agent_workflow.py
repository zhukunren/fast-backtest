from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

from .agent_workflow import run_agent_workflow_experiment
from .common import (
    PaperExperimentError,
    read_json,
    sha256_bytes,
    sha256_file,
    write_json,
)


TASK_PATTERN = re.compile(r"^Task:\s*(\S+)\s*$", re.MULTILINE)
ITERATION_PATTERN = re.compile(r"^Repair iteration:\s*(\d+)\s*$", re.MULTILINE)
ARM_PATTERN = re.compile(r"^Tool feedback \(([^)]+)\):\s*$", re.MULTILINE)


def parse_codex_jsonl(text: str) -> dict[str, object]:
    thread_id = ""
    usage: dict[str, int] = {}
    completed_item_types: list[str] = []
    event_count = 0
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PaperExperimentError(
                f"invalid Codex JSONL event at line {line_number}: {exc}"
            ) from exc
        if not isinstance(event, dict):
            raise PaperExperimentError(
                f"Codex JSONL event at line {line_number} is not an object"
            )
        event_count += 1
        event_type = str(event.get("type", ""))
        if event_type == "thread.started":
            thread_id = str(event.get("thread_id", ""))
        elif event_type == "item.completed":
            item = event.get("item", {})
            if isinstance(item, dict):
                completed_item_types.append(str(item.get("type", "")))
        elif event_type == "turn.completed":
            raw_usage = event.get("usage", {})
            if isinstance(raw_usage, dict):
                usage = {
                    str(key): int(value)
                    for key, value in raw_usage.items()
                    if isinstance(value, (int, float))
                }
    if not usage:
        raise PaperExperimentError("Codex JSONL did not contain turn.completed usage")
    return {
        "thread_id": thread_id,
        "usage": usage,
        "completed_item_types": completed_item_types,
        "event_count": event_count,
    }


def _prompt_metadata(user_prompt: str) -> dict[str, object]:
    task_match = TASK_PATTERN.search(user_prompt)
    iteration_match = ITERATION_PATTERN.search(user_prompt)
    arm_match = ARM_PATTERN.search(user_prompt)
    return {
        "task_id": task_match.group(1) if task_match else "",
        "iteration": int(iteration_match.group(1)) if iteration_match else 0,
        "arm": arm_match.group(1) if arm_match else "",
    }


def materialize_codex_protocol(
    *,
    base_protocol_path: Path,
    overlay_path: Path,
    output_path: Path,
    provider_base_url: str,
) -> tuple[dict[str, object], str]:
    base_protocol_path = Path(base_protocol_path).resolve()
    overlay_path = Path(overlay_path).resolve()
    overlay = read_json(overlay_path)
    expected_base_digest = str(overlay.get("base_protocol_sha256", "")).lower()
    actual_base_digest = sha256_file(base_protocol_path)
    if expected_base_digest != actual_base_digest:
        raise PaperExperimentError(
            "Codex protocol overlay base digest mismatch: "
            f"{actual_base_digest} != {expected_base_digest}"
        )
    protocol = read_json(base_protocol_path)
    protocol["experiment_id"] = str(overlay["experiment_id"])
    protocol["frozen_at"] = str(overlay["frozen_at"])
    protocol["scope"] = overlay["scope"]
    config = protocol.get("agent_workflow")
    if not isinstance(config, dict):
        raise PaperExperimentError("base protocol does not define agent_workflow")
    overrides = overlay.get("agent_workflow_overrides")
    if not isinstance(overrides, dict):
        raise PaperExperimentError("Codex protocol overlay has no agent_workflow_overrides")
    config.update(overrides)
    provider_url = provider_base_url.rstrip("/")
    parsed_url = urlparse(provider_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise PaperExperimentError("provider base URL must be an absolute HTTP(S) URL")
    runtime = overlay.get("codex_cli_runtime")
    if not isinstance(runtime, dict):
        raise PaperExperimentError("Codex protocol overlay has no codex_cli_runtime")
    protocol["codex_cli_runtime"] = {
        **runtime,
        "provider_transport": parsed_url.scheme,
        "provider_base_url_sha256": sha256_bytes(provider_url.encode("utf-8")),
    }
    write_json(output_path, protocol)
    return protocol, sha256_file(output_path)


class CodexCliGenerator:
    def __init__(
        self,
        *,
        model: str,
        reasoning_effort: str,
        provider_base_url: str,
        audit_dir: Path,
        auth_json: Path | None = None,
        api_key_env: str = "CODEX_API_KEY",
        auth_json_field: str = "OPENAI_API_KEY",
        codex_executable: str = "codex",
        timeout_sec: float = 300.0,
    ) -> None:
        executable = shutil.which(codex_executable)
        if not executable:
            raise PaperExperimentError(f"Codex executable not found: {codex_executable}")
        version_result = subprocess.run(
            [executable, "--version"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=30,
        )
        if version_result.returncode != 0:
            raise PaperExperimentError(
                f"cannot read Codex CLI version: {version_result.stderr.strip()}"
            )
        api_key = os.environ.get(api_key_env, "")
        credential_source = f"environment:{api_key_env}"
        if not api_key and auth_json is not None:
            auth = read_json(Path(auth_json).resolve())
            api_key = str(auth.get(auth_json_field, ""))
            credential_source = f"auth_json_field:{auth_json_field}"
        if not api_key:
            raise PaperExperimentError(
                f"Codex API key missing from {api_key_env} and configured auth JSON"
            )
        provider_base_url = provider_base_url.rstrip("/")
        parsed_url = urlparse(provider_base_url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise PaperExperimentError("provider base URL must be an absolute HTTP(S) URL")
        self._executable = executable
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._provider_base_url = provider_base_url
        self._api_key = api_key
        self._timeout_sec = float(timeout_sec)
        self._audit_dir = Path(audit_dir).resolve()
        self._audit_dir.mkdir(parents=True, exist_ok=True)
        self._call_index = 0
        self.identity = {
            "kind": "codex_cli_external_author",
            "repository": f"relay-advertised/{model}",
            "model": model,
            "model_identity_status": "relay_advertised_not_independently_verified",
            "cli_version": version_result.stdout.strip(),
            "inference_backend": "codex_exec_custom_responses_provider",
            "provider_transport": parsed_url.scheme,
            "provider_base_url_sha256": sha256_bytes(
                provider_base_url.encode("utf-8")
            ),
            "wire_api": "responses",
            "reasoning_effort": reasoning_effort,
            "session_isolation": (
                "fresh_ephemeral_empty_workspace_ignore_user_config_per_generation"
            ),
            "sandbox": "read-only",
            "credential_source": credential_source,
            "token_accounting": "codex_exec_turn_completed_usage",
        }

    def generate(self, *, system_prompt: str, user_prompt: str) -> dict[str, object]:
        self._call_index += 1
        call_root = self._audit_dir / f"call_{self._call_index:03d}"
        workspace = call_root / "empty_workspace"
        workspace.mkdir(parents=True, exist_ok=False)
        prompt = f"{system_prompt.rstrip()}\n\n{user_prompt.lstrip()}"
        prompt_path = call_root / "prompt.txt"
        events_path = call_root / "events.jsonl"
        stderr_path = call_root / "stderr.txt"
        last_message_path = call_root / "last_message.txt"
        prompt_path.write_text(prompt, encoding="utf-8")
        command = [
            self._executable,
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--model",
            self._model,
            "-c",
            'model_provider="relay"',
            "-c",
            'model_providers.relay.name="relay"',
            "-c",
            'model_providers.relay.wire_api="responses"',
            "-c",
            "model_providers.relay.requires_openai_auth=true",
            "-c",
            f"model_providers.relay.base_url={json.dumps(self._provider_base_url)}",
            "-c",
            f"model_reasoning_effort={json.dumps(self._reasoning_effort)}",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--color",
            "never",
            "--json",
            "-C",
            str(workspace),
            "--output-last-message",
            str(last_message_path),
            "-",
        ]
        child_env = os.environ.copy()
        child_env["CODEX_API_KEY"] = self._api_key
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                input=prompt,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
                timeout=self._timeout_sec,
                cwd=workspace,
                env=child_env,
            )
        except subprocess.TimeoutExpired as exc:
            raise PaperExperimentError(
                f"Codex generation timed out after {self._timeout_sec:.1f}s"
            ) from exc
        wall_sec = time.perf_counter() - started
        events_path.write_text(completed.stdout, encoding="utf-8")
        stderr_path.write_text(completed.stderr, encoding="utf-8")
        metadata = _prompt_metadata(user_prompt)
        metadata.update(
            {
                "call_index": self._call_index,
                "returncode": completed.returncode,
                "wall_sec": wall_sec,
                "prompt_sha256": sha256_bytes(prompt.encode("utf-8")),
            }
        )
        if completed.returncode != 0:
            write_json(call_root / "call.json", metadata)
            error_tail = "\n".join(completed.stderr.strip().splitlines()[-8:])
            raise PaperExperimentError(
                f"Codex generation exited {completed.returncode}: {error_tail}"
            )
        parsed = parse_codex_jsonl(completed.stdout)
        raw_output = (
            last_message_path.read_text(encoding="utf-8")
            if last_message_path.is_file()
            else ""
        )
        usage = parsed["usage"]
        assert isinstance(usage, dict)
        metadata.update(parsed)
        metadata["raw_output_sha256"] = sha256_bytes(raw_output.encode("utf-8"))
        write_json(call_root / "call.json", metadata)
        return {
            "raw_output": raw_output,
            "input_tokens": int(usage.get("input_tokens", 0)),
            "output_tokens": int(usage.get("output_tokens", 0)),
            "wall_sec": wall_sec,
        }

    def audit_summary(self) -> dict[str, object]:
        records = [
            read_json(path)
            for path in sorted(self._audit_dir.glob("call_*/call.json"), key=lambda p: p.as_posix().casefold())
        ]
        unexpected = sorted(
            {
                str(item_type)
                for record in records
                for item_type in record.get("completed_item_types", [])
                if str(item_type) != "agent_message"
            },
            key=str.casefold,
        )
        return {
            "call_count": len(records),
            "returncode_failures": sum(int(item.get("returncode", 1)) != 0 for item in records),
            "unexpected_completed_item_types": unexpected,
            "tool_free": not unexpected,
            "total_cached_input_tokens": sum(
                int(item.get("usage", {}).get("cached_input_tokens", 0))
                for item in records
            ),
            "total_cache_write_input_tokens": sum(
                int(item.get("usage", {}).get("cache_write_input_tokens", 0))
                for item in records
            ),
            "total_reasoning_output_tokens": sum(
                int(item.get("usage", {}).get("reasoning_output_tokens", 0))
                for item in records
            ),
            "calls": records,
        }


def run_codex_cli_agent_experiment(
    *,
    base_protocol_path: Path,
    overlay_path: Path,
    output_dir: Path,
    provider_base_url: str,
    auth_json: Path | None,
    api_key_env: str,
    codex_executable: str,
    timeout_sec: float,
) -> dict[str, object]:
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    derived_protocol_path = output_dir / "derived_protocol.json"
    protocol, _digest = materialize_codex_protocol(
        base_protocol_path=base_protocol_path,
        overlay_path=overlay_path,
        output_path=derived_protocol_path,
        provider_base_url=provider_base_url,
    )
    runtime = protocol.get("codex_cli_runtime", {})
    if not isinstance(runtime, dict):
        raise PaperExperimentError("derived protocol has no codex_cli_runtime")
    generator = CodexCliGenerator(
        model=str(runtime["model"]),
        reasoning_effort=str(runtime["reasoning_effort"]),
        provider_base_url=provider_base_url,
        audit_dir=output_dir / "cli_calls",
        auth_json=auth_json,
        api_key_env=api_key_env,
        codex_executable=codex_executable,
        timeout_sec=timeout_sec,
    )
    report = run_agent_workflow_experiment(
        protocol_path=derived_protocol_path,
        model_dir=Path("."),
        output_dir=output_dir,
        generator=generator,
    )
    audit = generator.audit_summary()
    report["codex_cli_audit"] = audit
    expected_calls = sum(int(item.get("iterations_used", 0)) for item in report["sessions"])
    audit_failures: list[str] = []
    if int(audit["call_count"]) != expected_calls:
        audit_failures.append(
            f"Codex call count mismatch: {audit['call_count']} != {expected_calls}"
        )
    if not bool(audit["tool_free"]):
        audit_failures.append("Codex generated unexpected completed tool items")
    report["validation_failures"] = [
        *report.get("validation_failures", []),
        *audit_failures,
    ]
    report["valid"] = not report["validation_failures"]
    write_json(output_dir / "report.json", report)
    return report


__all__ = [
    "CodexCliGenerator",
    "materialize_codex_protocol",
    "parse_codex_jsonl",
    "run_codex_cli_agent_experiment",
]
