from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from tools import paper_official_api_experiment as api
from tools import paper_q3_experiment as q3


_MISSING = object()


def _source_hash(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _report(source: str, endpoint: str = "diagnostic") -> dict[str, object]:
    passed = "PASS" in source
    endpoint_checks = {
        name: {"passed": passed} for name in api.runtime_conformance.ENDPOINT_CHECK_NAMES
    }
    checks = {
        name: {"passed": passed} for name in api.runtime_conformance.CHECK_NAMES
    }
    return {
        "artifact_type": "paper_strategy_runtime_conformance",
        "schema_version": api.runtime_conformance.SCHEMA_VERSION,
        "endpoint": endpoint,
        "source_sha256": _source_hash(source),
        "interface_mode": "canonical_v1",
        "endpoint_passed": passed,
        "passed": passed,
        "static": {
            "accepted": True,
            "syntax_ok": True,
            "security_ok": True,
            "domain_static_report": {"issues": []},
        },
        "runtime": {
            "endpoint": endpoint,
            "endpoint_passed": passed,
            "passed": passed,
            "checks": checks,
            "endpoints": {
                endpoint: {
                    "variant": endpoint,
                    "checks": endpoint_checks,
                    "passed": passed,
                }
            },
        },
    }


def _body(
    content: str,
    *,
    model: str = "fixture-model",
    response_id: str = "response-id",
    finish_reason: str = "stop",
    role: str = "assistant",
    refusal: object = None,
    tool_calls: object = None,
    usage: object = None,
    system_fingerprint: object = _MISSING,
) -> bytes:
    message: dict[str, object] = {"role": role, "content": content}
    if refusal is not None:
        message["refusal"] = refusal
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    payload: dict[str, object] = {
        "id": response_id,
        "model": model,
        "choices": [{"message": message, "finish_reason": finish_reason}],
        "usage": usage
        if usage is not None
        else {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
    }
    if system_fingerprint is not _MISSING:
        payload["system_fingerprint"] = system_fingerprint
    return json.dumps(payload).encode("utf-8")


class FakeTransport:
    def __init__(self, results: list[api.HttpResult]) -> None:
        self.results = list(results)
        self.authorization_headers: list[str] = []

    def post(self, *, url, headers, payload, timeout_sec):
        self.authorization_headers.append(headers["Authorization"])
        return self.results.pop(0)


class RaisingTransport:
    def __init__(self, error: BaseException) -> None:
        self.error = error

    def post(self, *, url, headers, payload, timeout_sec):
        raise self.error


def _config() -> api.ProviderConfig:
    return api.ProviderConfig(
        provider_id="qwen_official",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        model="fixture-model",
        api_key_env=("DASHSCOPE_API_KEY",),
        max_tokens=1400,
        temperature=0.2,
        top_p=0.95,
        timeout_sec=30,
    )


def _create_directory_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        completed = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            pytest.skip("Windows junction creation is unavailable")
        return
    try:
        link.symlink_to(target, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"symbolic links are unavailable: {type(exc).__name__}")


def _remove_directory_link(link: Path) -> None:
    if os.name == "nt":
        link.rmdir()
    else:
        link.unlink()


@pytest.mark.parametrize(
    "environment_names",
    (
        ("QWEN_API_KEY",),
        ("DASHSCOPE_API_KEY", "QWEN_API_KEY"),
    ),
)
def test_qwen_credential_environment_rejects_legacy_name_and_aliases(
    environment_names: tuple[str, ...],
) -> None:
    with pytest.raises(api.OfficialApiContractError, match="DASHSCOPE_API_KEY"):
        api._validate_provider_config(replace(_config(), api_key_env=environment_names))


def test_api_key_loading_uses_only_the_explicit_environment_mapping() -> None:
    assert api.load_api_key(
        _config(),
        environment={"DASHSCOPE_API_KEY": " synthetic-credential "},
    ) == ("synthetic-credential", "DASHSCOPE_API_KEY")
    with pytest.raises(api.OfficialApiContractError, match="unavailable"):
        api.load_api_key(_config(), environment={})


def test_default_pilot_entry_is_locked_by_a002k_before_network() -> None:
    assert api.DEFAULT_AMENDMENT.name == "q3_official_api_amendment_002k.json"
    transport = FakeTransport([])
    with pytest.raises(api.OfficialApiContractError, match="not authorized"):
        api.run_pilot(
            amendment_path=api.DEFAULT_AMENDMENT,
            provider_id="qwen_official",
            output_root=Path("unused-pilot-output"),
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "synthetic-credential"},
        )
    assert transport.authorization_headers == []


def _pilot_amendment() -> dict[str, object]:
    return {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "status": api.PILOT_ONLY_STATUS,
        "authorization_scope": {
            "official_api_calls_authorized": True,
            "providers_authorized": ["qwen_official"],
        },
        "engineering_pilot": {
            "allowed": True,
            "confirmation_is_local_only": True,
            "formal_q3_task_ids_allowed": False,
            "included_in_confirmatory_denominator": False,
            "maximum_logical_generation_calls_per_provider": 4,
            "maximum_physical_http_attempts_per_provider": 8,
            "pilot_task": {
                key: api.PILOT_TASK[key] for key in ("id", "category", "oracle_family")
            },
            "required_providers": ["qwen_official"],
        },
        "providers": [
            {
                "provider_id": "qwen_official",
                "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "model": "fixture-model",
                "api_key_env": ["DASHSCOPE_API_KEY"],
                "max_tokens": 1400,
                "temperature": 0.2,
                "top_p": 0.95,
                "timeout_sec": 30,
            }
        ],
        "execution_freeze_gate": {
            "formal_model_generation_allowed": False,
            "ready_for_schedule": False,
            "blocking_fields": ["engineering_pilot.qwen_official"],
        },
    }


def _write_amendment(path: Path, amendment: dict[str, object]) -> None:
    amendment["amendment_sha256"] = q3._stable_hash(amendment)
    path.write_text(json.dumps(amendment), encoding="utf-8")


def test_python_response_parser_is_strict_but_accepts_one_fence() -> None:
    assert api.parse_python_response("PASS") == ("PASS", "", "raw_python")
    assert api.parse_python_response("```python\nPASS\n```") == (
        "PASS",
        "",
        "single_python_fence",
    )
    source, error, framing = api.parse_python_response("text\n```python\nPASS\n```")
    assert not source and error and not framing
    source, error, _framing = api.parse_python_response("```python\nPASS\n```\ntrailing")
    assert not source and error
    for rejected in ("```py\nPASS\n```", "```\nPASS\n```", "```python\nPASS\n```\n```python\nPASS\n```"):
        source, error, framing = api.parse_python_response(rejected)
        assert not source and error and not framing


def test_attempt_retains_sanitized_request_and_never_writes_key(tmp_path: Path) -> None:
    secret = "SECRET-MUST-NOT-BE-WRITTEN"
    transport = FakeTransport(
        [
            api.HttpResult(
                status_code=200,
                headers={"Request-ID": "request-one", "X-Request-ID": "request-two"},
                body=_body(
                    "```python\nPASS\n```",
                    system_fingerprint="fp_fixture_2026_07_20",
                ),
            )
        ]
    )
    result = api.run_api_attempt(
        attempt_dir=tmp_path / "attempt",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key=secret,
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=transport,
        evaluator=_report,
    )
    assert result["usable_source"] is True
    assert result["response_framing"] == "single_python_fence"
    assert result["diagnostic_report"]["passed"] is True
    assert result["system_fingerprint"] == "fp_fixture_2026_07_20"
    assert result["provider_request_ids"] == {
        "request-id": "request-one",
        "x-request-id": "request-two",
    }
    assert list(result["provider_request_ids"]) == ["request-id", "x-request-id"]
    assert transport.authorization_headers == [f"Bearer {secret}"]
    for path in sorted((tmp_path / "attempt").rglob("*"), key=lambda item: item.as_posix().casefold()):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()


def test_attempt_records_missing_provider_identity_as_nulls(tmp_path: Path) -> None:
    result = api.run_api_attempt(
        attempt_dir=tmp_path / "attempt",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
        ),
        evaluator=_report,
    )

    assert result["usable_source"] is True
    assert result["system_fingerprint"] is None
    assert result["provider_request_ids"] == {
        "request-id": None,
        "x-request-id": None,
    }


def test_attempt_redacts_key_echoes_and_rejects_model_mismatch(tmp_path: Path) -> None:
    secret = "SECRET-MUST-NOT-BE-WRITTEN"
    reflected = FakeTransport(
        [
            api.HttpResult(
                status_code=200,
                headers={"x-request-id": secret},
                body=_body("PASS"),
            )
        ]
    )
    reflected_result = api.run_api_attempt(
        attempt_dir=tmp_path / "reflected",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key=secret,
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=reflected,
        evaluator=_report,
    )
    assert reflected_result["usable_source"] is False
    assert reflected_result["response_body_credential_redacted"] is False
    assert reflected_result["response_header_credential_redacted"] is True
    assert reflected_result["provider_request_ids"] == {
        "request-id": None,
        "x-request-id": "[REDACTED_API_KEY]",
    }
    retained_headers = json.loads(
        (tmp_path / "reflected" / "response_headers.json").read_text(encoding="utf-8")
    )
    assert retained_headers["x-request-id"] == "[REDACTED_API_KEY]"
    assert reflected_result["diagnostic_report_binding_errors"] == [
        "API key was redacted from provider or evaluator evidence"
    ]
    for path in sorted((tmp_path / "reflected").rglob("*"), key=lambda item: item.as_posix().casefold()):
        if path.is_file():
            assert secret.encode("utf-8") not in path.read_bytes()

    mismatch = api.run_api_attempt(
        attempt_dir=tmp_path / "mismatch",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key=secret,
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS", model="other-model"))]
        ),
        evaluator=_report,
    )
    assert mismatch["usable_source"] is False
    assert mismatch["response_model"] == "other-model"
    assert mismatch["diagnostic_report_binding_errors"]


def test_transport_exception_is_redacted_but_keyboard_interrupt_propagates(tmp_path: Path) -> None:
    secret = "SECRET-MUST-NOT-BE-WRITTEN"
    result = api.run_api_attempt(
        attempt_dir=tmp_path / "exception",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key=secret,
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=RaisingTransport(api.RetryableTransportError(f"transport exposed {secret}")),
        evaluator=_report,
    )
    assert result["transport_failure"] is True
    assert result["network_error_credential_redacted"] is True
    assert secret not in result["network_error"]
    with pytest.raises(KeyboardInterrupt):
        api.run_api_attempt(
            attempt_dir=tmp_path / "interrupt",
            prompt="prompt",
            request_seed=7,
            config=_config(),
            api_key=secret,
            api_key_env_used="DASHSCOPE_API_KEY",
            transport=RaisingTransport(KeyboardInterrupt()),
            evaluator=_report,
        )


def test_cell_retries_transport_failure_but_not_malformed_success(tmp_path: Path) -> None:
    sleeps: list[float] = []
    transport = FakeTransport(
        [
            api.HttpResult(status_code=503, headers={}, body=b"service unavailable"),
            api.HttpResult(status_code=200, headers={}, body=_body("PASS")),
        ]
    )
    terminal = api.run_api_cell(
        cell_dir=tmp_path / "retry",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=transport,
        evaluator=_report,
        sleeper=sleeps.append,
    )
    assert terminal["attempt_count"] == 2
    assert terminal["usable_terminal_record"] is True
    assert sleeps == [api.DEFAULT_RETRY_DELAY_SEC]
    assert terminal["attempts"][0]["retry_reason"] == "http_status_503"

    malformed = FakeTransport(
        [api.HttpResult(status_code=200, headers={}, body=_body("text\n```python\nPASS\n```"))]
    )
    terminal = api.run_api_cell(
        cell_dir=tmp_path / "malformed",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=malformed,
        evaluator=_report,
    )
    assert terminal["attempt_count"] == 1
    assert terminal["usable_terminal_record"] is False

    not_implemented = FakeTransport(
        [api.HttpResult(status_code=501, headers={}, body=b"not implemented")]
    )
    terminal = api.run_api_cell(
        cell_dir=tmp_path / "http-501",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=not_implemented,
        evaluator=_report,
    )
    assert terminal["attempt_count"] == 1
    assert terminal["attempts"][0]["transport_failure"] is False
    assert terminal["usable_terminal_record"] is False


def test_cell_and_http_ledger_propagate_provider_identity(tmp_path: Path) -> None:
    cell_dir = tmp_path / "cell"
    terminal = api.run_api_cell(
        cell_dir=cell_dir,
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport(
            [
                api.HttpResult(
                    status_code=200,
                    headers={"request-id": "rid-one", "x-request-id": "rid-two"},
                    body=_body("PASS", system_fingerprint="fp_terminal"),
                )
            ]
        ),
        evaluator=_report,
    )
    expected_request_ids = {
        "request-id": "rid-one",
        "x-request-id": "rid-two",
    }

    assert terminal["system_fingerprint"] == "fp_terminal"
    assert terminal["provider_request_ids"] == expected_request_ids
    ledger = api._http_attempt_ledger(cell_dir)
    assert ledger["attempts"][0]["system_fingerprint"] == "fp_terminal"
    assert ledger["attempts"][0]["provider_request_ids"] == expected_request_ids


def test_cell_resume_rejects_tampered_retained_body(tmp_path: Path) -> None:
    cell_dir = tmp_path / "cell"
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "SECRET-MUST-NOT-BE-WRITTEN",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport([api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]),
    )
    (cell_dir / "attempts" / "a01" / "response_body.bin").write_bytes(b"tampered")
    with pytest.raises(api.OfficialApiContractError, match="response_body_file_sha256"):
        api.run_api_cell(**kwargs, transport=FakeTransport([]))


def test_cell_resume_rejects_unbound_attempt_evidence(tmp_path: Path) -> None:
    cell_dir = tmp_path / "cell"
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "synthetic-secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
        ),
    )
    (cell_dir / "attempts" / "a01" / "unbound.txt").write_text(
        "synthetic-secret",
        encoding="utf-8",
    )

    with pytest.raises(api.OfficialApiContractError, match="unbound evidence"):
        api.run_api_cell(**kwargs, transport=FakeTransport([]))


@pytest.mark.parametrize(
    ("relative_path", "as_directory"),
    (
        ("extra.txt", False),
        ("attempts/extra.txt", False),
        ("attempts/a02", True),
        ("confirmation.json", True),
    ),
)
def test_cell_resume_rejects_unbound_cell_entries(
    tmp_path: Path,
    relative_path: str,
    as_directory: bool,
) -> None:
    cell_dir = tmp_path / relative_path.replace("/", "_")
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "synthetic-secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
        ),
    )
    unbound_path = cell_dir / Path(relative_path)
    if as_directory:
        unbound_path.mkdir()
    else:
        unbound_path.write_text("unbound", encoding="utf-8")

    with pytest.raises(api.OfficialApiContractError, match="unbound"):
        api.run_api_cell(**kwargs, transport=FakeTransport([]))


@pytest.mark.parametrize(
    ("relative_path", "is_directory"),
    (
        ("attempts", True),
        ("attempts/a01", True),
        ("attempts/a01/attempt.json", False),
        ("cell.json", False),
    ),
)
def test_cell_resume_rejects_linked_evidence(
    tmp_path: Path,
    relative_path: str,
    is_directory: bool,
) -> None:
    cell_dir = tmp_path / relative_path.replace("/", "_")
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "synthetic-secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
        ),
    )
    link = cell_dir / Path(relative_path)
    target = tmp_path / f"external_{relative_path.replace('/', '_')}"
    link.rename(target)
    try:
        link.symlink_to(target, target_is_directory=is_directory)
    except (NotImplementedError, OSError) as exc:
        target.rename(link)
        pytest.skip(f"symbolic links are unavailable: {type(exc).__name__}")

    with pytest.raises(api.OfficialApiContractError, match="link or reparse point"):
        api.run_api_cell(**kwargs, transport=FakeTransport([]))


@pytest.mark.skipif(os.name != "nt", reason="Windows junction regression")
def test_cell_resume_rejects_windows_junction(tmp_path: Path) -> None:
    cell_dir = tmp_path / "junction_cell"
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "synthetic-secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
        ),
    )
    junction = cell_dir / "attempts"
    target = tmp_path / "external_attempts"
    junction.rename(target)
    completed = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(junction), str(target)],
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        target.rename(junction)
        pytest.skip("Windows junction creation is unavailable")
    try:
        assert api._metadata_is_link_or_reparse(junction.lstat())
        with pytest.raises(api.OfficialApiContractError, match="link or reparse point"):
            api.run_api_cell(**kwargs, transport=FakeTransport([]))
    finally:
        junction.rmdir()


def test_new_cell_rejects_linked_parent(tmp_path: Path) -> None:
    target = tmp_path / "external_parent"
    target.mkdir()
    linked_parent = tmp_path / "linked_parent"
    if os.name == "nt":
        completed = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(linked_parent), str(target)],
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            pytest.skip("Windows junction creation is unavailable")
    else:
        try:
            linked_parent.symlink_to(target, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            pytest.skip(f"symbolic links are unavailable: {type(exc).__name__}")
    try:
        with pytest.raises(api.OfficialApiContractError, match="link or reparse point"):
            api.run_api_cell(
                cell_dir=linked_parent / "new_cell",
                prompt="prompt",
                request_seed=7,
                config=_config(),
                api_key="synthetic-secret",
                api_key_env_used="DASHSCOPE_API_KEY",
                transport=FakeTransport(
                    [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
                ),
                evaluator=_report,
            )
        assert not (target / "new_cell").exists()
    finally:
        if os.name == "nt":
            linked_parent.rmdir()
        else:
            linked_parent.unlink()


def test_atomic_evidence_write_rejects_linked_parent(tmp_path: Path) -> None:
    target = tmp_path / "external_write_target"
    target.mkdir()
    linked_parent = tmp_path / "linked_write_parent"
    _create_directory_link(linked_parent, target)
    try:
        with pytest.raises(api.OfficialApiContractError, match="link or reparse point"):
            api._write_json(linked_parent / "nested" / "artifact.json", {"retained": True})
        assert not (target / "nested").exists()
    finally:
        _remove_directory_link(linked_parent)


@pytest.mark.parametrize("stage", ("repair", "generic_confirmation"))
def test_pilot_stages_reject_linked_evidence_root(
    tmp_path: Path,
    stage: str,
) -> None:
    config = _config()
    block = q3.Block(
        sequence=1,
        task_id=api.PILOT_TASK["id"],
        replicate=1,
        order=q3.ONE_SHOT_ARMS,
    )
    output_root = tmp_path / "output"
    api.run_one_shot_blocks(
        blocks=[block],
        tasks=[api.PILOT_TASK],
        output_root=output_root,
        config=config,
        api_key="synthetic-secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport(
            [
                api.HttpResult(status_code=200, headers={}, body=_body("PASS_INTERFACE")),
                api.HttpResult(status_code=200, headers={}, body=_body("PASS_CONTRACT")),
            ]
        ),
        evaluator=_report,
    )
    if stage == "generic_confirmation":
        api.run_repair_blocks(
            blocks=[block],
            tasks=[api.PILOT_TASK],
            output_root=output_root,
            config=config,
            api_key="synthetic-secret",
            api_key_env_used="DASHSCOPE_API_KEY",
            transport=FakeTransport([]),
            evaluator=_report,
        )
    identity_root = output_root / api._model_identity(config)
    linked_root = identity_root / (
        q3.REPAIR_ARM
        if stage == "repair"
        else "pilot_generic_confirmation_claims"
    )
    target = tmp_path / f"external_{stage}"
    target.mkdir()
    _create_directory_link(linked_root, target)
    try:
        with pytest.raises(api.OfficialApiContractError, match="link or reparse point"):
            if stage == "repair":
                api.run_repair_blocks(
                    blocks=[block],
                    tasks=[api.PILOT_TASK],
                    output_root=output_root,
                    config=config,
                    api_key="synthetic-secret",
                    api_key_env_used="DASHSCOPE_API_KEY",
                    transport=FakeTransport([]),
                    evaluator=_report,
                )
            else:
                api.run_pilot_generic_confirmation(
                    blocks=[block],
                    output_root=output_root,
                    config=config,
                    api_key="synthetic-secret",
                    experiment_bindings={"test_binding": "retained"},
                    evaluator=_report,
                )
        assert list(target.iterdir()) == []
    finally:
        _remove_directory_link(linked_root)


def test_cell_resume_scans_bound_cell_artifact_for_secret(tmp_path: Path) -> None:
    cell_dir = tmp_path / "cell"
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "synthetic-secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport(
            [api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]
        ),
    )
    terminal_path = cell_dir / "cell.json"
    terminal = json.loads(terminal_path.read_text(encoding="utf-8"))
    terminal["unbound_note"] = "synthetic-secret"
    terminal_path.write_text(json.dumps(terminal), encoding="utf-8")

    with pytest.raises(api.OfficialApiContractError, match="API key leaked"):
        api.run_api_cell(**kwargs, transport=FakeTransport([]))


@pytest.mark.parametrize("tampered_artifact", ["body", "headers"])
def test_cell_resume_rebuilds_provider_identity_after_hash_recomputation(
    tmp_path: Path,
    tampered_artifact: str,
) -> None:
    cell_dir = tmp_path / tampered_artifact
    kwargs = {
        "cell_dir": cell_dir,
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    api.run_api_cell(
        **kwargs,
        transport=FakeTransport(
            [
                api.HttpResult(
                    status_code=200,
                    headers={"request-id": "rid-one", "x-request-id": "rid-two"},
                    body=_body("PASS", system_fingerprint="fp_original"),
                )
            ]
        ),
    )
    attempt_dir = cell_dir / "attempts" / "a01"
    attempt_path = attempt_dir / "attempt.json"
    attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
    if tampered_artifact == "body":
        body_path = attempt_dir / "response_body.bin"
        body = json.loads(body_path.read_text(encoding="utf-8"))
        body["system_fingerprint"] = "fp_tampered"
        body_path.write_text(json.dumps(body), encoding="utf-8")
        attempt["response_body_file_sha256"] = q3._sha256_file(body_path)
        expected_error = "system_fingerprint"
    else:
        headers_path = attempt_dir / "response_headers.json"
        headers = json.loads(headers_path.read_text(encoding="utf-8"))
        headers["x-request-id"] = "rid-tampered"
        headers_path.write_text(json.dumps(headers), encoding="utf-8")
        attempt["response_headers_file_sha256"] = q3._sha256_file(headers_path)
        expected_error = "provider_request_ids"
    attempt_path.write_text(json.dumps(attempt), encoding="utf-8")

    with pytest.raises(api.OfficialApiContractError, match=expected_error):
        api.run_api_cell(**kwargs, transport=FakeTransport([]))


@pytest.mark.parametrize(
    "base_url",
    [
        "http://dashscope.aliyuncs.com/compatible-mode/v1",
        "https://dashscope.aliyuncs.com.evil.example/compatible-mode/v1",
        "https://user@dashscope.aliyuncs.com/compatible-mode/v1",
        "https://dashscope.aliyuncs.com/compatible-mode/v1?redirect=1",
        "https://127.0.0.1/compatible-mode/v1",
    ],
)
def test_provider_endpoint_must_match_the_exact_official_origin(
    tmp_path: Path,
    base_url: str,
) -> None:
    attempt_dir = tmp_path / "attempt"
    with pytest.raises(api.OfficialApiContractError):
        api.run_api_attempt(
            attempt_dir=attempt_dir,
            prompt="prompt",
            request_seed=7,
            config=replace(_config(), base_url=base_url),
            api_key="secret",
            api_key_env_used="DASHSCOPE_API_KEY",
            transport=FakeTransport([]),
            evaluator=_report,
        )
    assert not attempt_dir.exists()


@pytest.mark.parametrize(
    "body",
    [
        _body("PASS", finish_reason="length"),
        _body("PASS", role="tool"),
        _body("PASS", refusal="refused"),
        _body("PASS", tool_calls=[{"id": "call"}]),
        b'{"id":"one","id":"two","model":"fixture-model","choices":[],"usage":{}}',
        b'{"id":"one","model":"fixture-model","choices":[],"usage":{"total_tokens":NaN}}',
        json.dumps(
            {
                "id": "response-id",
                "model": "fixture-model",
                "choices": [
                    {"message": {"role": "assistant", "content": "PASS"}, "finish_reason": "stop"},
                    {"message": {"role": "assistant", "content": "PASS"}, "finish_reason": "stop"},
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode("utf-8"),
    ],
)
def test_successful_http_with_invalid_response_schema_is_not_usable(
    tmp_path: Path,
    body: bytes,
) -> None:
    terminal = api.run_api_cell(
        cell_dir=tmp_path / hashlib.sha256(body).hexdigest(),
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport([api.HttpResult(status_code=200, headers={}, body=body)]),
        evaluator=_report,
    )
    assert terminal["attempt_count"] == 1
    assert terminal["usable_terminal_record"] is False


def test_usage_total_must_cover_prompt_and_completion_components() -> None:
    normalized, errors = api._normalize_usage(
        {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 10}
    )

    assert normalized == {
        "prompt_tokens": 10,
        "completion_tokens": 8,
        "total_tokens": 10,
    }
    assert errors == ["usage.total_tokens is smaller than the component sum"]


@pytest.mark.parametrize(
    "system_fingerprint",
    [
        123,
        "fp_invalid\n",
        "x" * (api.MAX_PROVIDER_IDENTITY_VALUE_LENGTH + 1),
    ],
)
def test_malformed_system_fingerprint_makes_success_response_unusable(
    tmp_path: Path,
    system_fingerprint: object,
) -> None:
    result = api.run_api_attempt(
        attempt_dir=tmp_path / hashlib.sha256(repr(system_fingerprint).encode()).hexdigest(),
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport(
            [
                api.HttpResult(
                    status_code=200,
                    headers={},
                    body=_body("PASS", system_fingerprint=system_fingerprint),
                )
            ]
        ),
        evaluator=_report,
    )

    assert result["usable_source"] is False
    assert result["system_fingerprint"] is None
    assert "invalid_response_system_fingerprint" in result["parse_error"]


def test_truthy_non_boolean_or_sparse_runtime_report_is_rejected(tmp_path: Path) -> None:
    def malformed_report(source: str, endpoint: str = "diagnostic"):
        report = _report(source, endpoint)
        report["passed"] = "false"
        report["endpoint_passed"] = "false"
        report["runtime"] = {"endpoint": endpoint, "passed": "false", "endpoint_passed": "false"}
        return report

    result = api.run_api_attempt(
        attempt_dir=tmp_path / "attempt",
        prompt="prompt",
        request_seed=7,
        config=_config(),
        api_key="secret",
        api_key_env_used="DASHSCOPE_API_KEY",
        transport=FakeTransport([api.HttpResult(status_code=200, headers={}, body=_body("PASS"))]),
        evaluator=malformed_report,
    )
    assert result["usable_source"] is False
    assert "runtime report passed is not boolean" in result["diagnostic_report_binding_errors"]


def test_retry_budget_is_hard_capped_and_non_transport_errors_propagate(tmp_path: Path) -> None:
    kwargs = {
        "cell_dir": tmp_path / "cell",
        "prompt": "prompt",
        "request_seed": 7,
        "config": _config(),
        "api_key": "secret",
        "api_key_env_used": "DASHSCOPE_API_KEY",
        "evaluator": _report,
    }
    with pytest.raises(api.OfficialApiContractError, match="exactly 0 or 1"):
        api.run_api_cell(**kwargs, transport=FakeTransport([]), transport_retries=2)
    with pytest.raises(ValueError, match="local adapter defect"):
        api.run_api_cell(
            **kwargs,
            transport=RaisingTransport(ValueError("local adapter defect")),
        )


def test_pilot_runs_full_chain_and_deduplicates_confirmation(
    tmp_path: Path,
) -> None:
    amendment_path = tmp_path / "amendment.json"
    _write_amendment(amendment_path, _pilot_amendment())
    environment = {"DASHSCOPE_API_KEY": "secret"}
    transport = FakeTransport(
        [
            api.HttpResult(status_code=200, headers={}, body=_body("PASS_SHARED")),
            api.HttpResult(status_code=200, headers={}, body=_body("PASS_SHARED")),
        ]
    )
    confirmation_calls: list[str] = []

    def evaluator(source: str, endpoint: str = "diagnostic"):
        if endpoint == "confirmation":
            confirmation_calls.append(source)
        return _report(source, endpoint)

    summary = api.run_pilot(
        amendment_path=amendment_path,
        provider_id="qwen_official",
        output_root=tmp_path / "output",
        transport=transport,
        evaluator=evaluator,
        environment=environment,
    )
    assert summary["status"] == "completed_excluded"
    assert summary["pilot_readiness_passed"] is True
    assert len(summary["pilot_generic_confirmation_rows"]) == 3
    assert confirmation_calls == ["PASS_SHARED"]
    assert all(
        row["pilot_generic_evidence_valid"]
        for row in summary["pilot_generic_confirmation_rows"]
    )
    resumed = api.run_pilot(
        amendment_path=amendment_path,
        provider_id="qwen_official",
        output_root=tmp_path / "output",
        transport=FakeTransport([]),
        evaluator=evaluator,
        environment=environment,
    )
    assert resumed == summary
    assert confirmation_calls == ["PASS_SHARED"]


def test_pilot_executes_repair_and_rejects_confirmation_tamper(
    tmp_path: Path,
) -> None:
    amendment_path = tmp_path / "amendment.json"
    _write_amendment(amendment_path, _pilot_amendment())
    environment = {"DASHSCOPE_API_KEY": "SECRET-MUST-NOT-BE-WRITTEN"}
    summary = api.run_pilot(
        amendment_path=amendment_path,
        provider_id="qwen_official",
        output_root=tmp_path / "output",
        transport=FakeTransport(
            [
                api.HttpResult(status_code=200, headers={}, body=_body("PASS_INTERFACE")),
                api.HttpResult(status_code=200, headers={}, body=_body("FAIL_CONTRACT")),
                api.HttpResult(status_code=200, headers={}, body=_body("PASS_REPAIRED")),
            ]
        ),
        evaluator=_report,
        environment=environment,
    )
    assert summary["repair_rows"][0]["repairs_used"] == 1
    assert summary["http_attempt_ledger"]["physical_http_attempt_count"] == 3
    claim_reports = sorted(
        (tmp_path / "output").rglob("pilot_generic_confirmation_claims/*/report.json"),
        key=lambda item: item.as_posix().casefold(),
    )
    report = json.loads(claim_reports[0].read_text(encoding="utf-8"))
    report["passed"] = not report["passed"]
    claim_reports[0].write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(api.OfficialApiContractError, match="pilot generic claim binding differs"):
        api.run_pilot(
            amendment_path=amendment_path,
            provider_id="qwen_official",
            output_root=tmp_path / "output",
            transport=FakeTransport([]),
            evaluator=_report,
            environment=environment,
        )


def test_pilot_readiness_is_evidence_based_not_oracle_outcome_based(
    tmp_path: Path,
) -> None:
    amendment_path = tmp_path / "amendment.json"
    _write_amendment(amendment_path, _pilot_amendment())
    summary = api.run_pilot(
        amendment_path=amendment_path,
        provider_id="qwen_official",
        output_root=tmp_path / "output",
        transport=FakeTransport(
            [
                api.HttpResult(status_code=200, headers={}, body=_body("FAIL_INTERFACE")),
                api.HttpResult(status_code=200, headers={}, body=_body("FAIL_CONTRACT")),
                api.HttpResult(status_code=200, headers={}, body=_body("FAIL_REPAIR_1")),
                api.HttpResult(status_code=200, headers={}, body=_body("FAIL_REPAIR_2")),
            ]
        ),
        evaluator=_report,
        environment={"DASHSCOPE_API_KEY": "secret"},
    )
    assert summary["repair_rows"][0]["repairs_used"] == 2
    assert not any(
        row["pilot_generic_chain_passed"]
        for row in summary["pilot_generic_confirmation_rows"]
    )
    assert all(
        row["pilot_generic_evidence_valid"]
        for row in summary["pilot_generic_confirmation_rows"]
    )
    assert summary["pilot_readiness_passed"] is True
