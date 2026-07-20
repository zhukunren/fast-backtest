from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Mapping

import pytest

from tools import paper_provider_catalog_snapshot as catalog


class FakeTransport:
    def __init__(
        self,
        *,
        body: bytes,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        failure: Exception | None = None,
    ) -> None:
        self.body = body
        self.status_code = status_code
        self.headers = headers or {
            "Content-Type": "application/json; charset=utf-8",
            "Date": "Mon, 20 Jul 2026 00:00:01 GMT",
            "X-Private": "must-not-be-retained",
        }
        self.failure = failure
        self.calls: list[dict[str, object]] = []

    def get(
        self,
        *,
        url: str,
        headers: Mapping[str, str],
        timeout_sec: int,
        max_response_body_bytes: int,
    ) -> catalog.HttpResult:
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "timeout_sec": timeout_sec,
                "max_response_body_bytes": max_response_body_bytes,
            }
        )
        if self.failure is not None:
            raise self.failure
        return catalog.HttpResult(
            status_code=self.status_code,
            headers=self.headers,
            body=self.body,
        )


def _clock() -> object:
    values = iter(("2026-07-20T00:00:00.000+00:00", "2026-07-20T00:00:01.000+00:00"))
    return lambda: next(values)


def _monotonic() -> object:
    values = iter((10.0, 10.125))
    return lambda: next(values)


def _self_hash(payload: Mapping[str, object]) -> str:
    projection = {key: value for key, value in payload.items() if key != "manifest_sha256"}
    encoded = json.dumps(
        projection,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _governance(tmp_path: Path) -> catalog.GovernancePaths:
    predecessor = (
        tmp_path / "governance" / "q3_official_api_amendment_002j.json"
    )
    amendment = (
        tmp_path / "governance" / "q3_official_api_amendment_002k.json"
    )
    amendment.parent.mkdir(parents=True, exist_ok=True)
    predecessor_payload: dict[str, object] = {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "amendment_id": catalog.PREDECESSOR_AMENDMENT_ID,
        "recorded_at_utc": "2026-07-19T23:59:58Z",
    }
    predecessor_payload["amendment_sha256"] = _self_hash(predecessor_payload)
    predecessor.write_text(
        json.dumps(
            predecessor_payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    payload: dict[str, object] = {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "amendment_id": catalog.AUTHORIZATION_AMENDMENT_ID,
        "recorded_at_utc": "2026-07-19T23:59:59Z",
        "amends": {
            "official_api_amendment_002j": {
                "path": "paper/control_plane/fixture-a002j.json",
                "file_sha256": hashlib.sha256(predecessor.read_bytes()).hexdigest(),
                "self_sha256": predecessor_payload["amendment_sha256"],
                "preserved_byte_for_byte": True,
            }
        },
        "post_a002j_user_confirmation": {
            "confirmation_received_after_a002j": True,
            "all_previously_exposed_deepseek_credentials_revoked_confirmed": True,
            "distinct_replacement_credential_created_confirmed": True,
            "replacement_credential_local_environment_only_confirmed": True,
            "replacement_environment_variable_name": "DEEPSEEK_API_KEY",
            "credential_value_received_in_confirmation": False,
            "credential_value_read_compared_retained_or_hashed_by_agent": False,
        },
        "authorization_scope": {
            "authenticated_catalog_observation_calls_allowed": True,
            "new_excluded_pilot_generation_authorized_by_this_artifact": False,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
        },
        "execution_freeze_gate": {
            "formal_model_generation_allowed": False,
            "schedule_creation_allowed": False,
            "ready_for_schedule": False,
        },
        "observability_at_freeze": {
            "formal_official_api_generation_attempt_count_observed_in_workspace": 0,
            "formal_schedule_exists": False,
            "q3_a003_exists": False,
        },
    }
    payload["amendment_sha256"] = _self_hash(payload)
    amendment.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return catalog.GovernancePaths(
        authorization_amendment=amendment,
        predecessor_amendment=predecessor,
        a003=tmp_path / "governance" / "a003.json",
        schedule=tmp_path / "governance" / "schedule.json",
        authorization_amendment_public_path="paper/control_plane/fixture-a002k.json",
        predecessor_amendment_public_path="paper/control_plane/fixture-a002j.json",
    )


def test_qwen_snapshot_is_bounded_sorted_self_hashed_and_secret_free(tmp_path: Path) -> None:
    secret = "SYNTHETIC-QWEN-CREDENTIAL-MUST-NOT-BE-RETAINED"
    body = json.dumps(
        {
            "object": "list",
            "data": [
                {"id": "text-model", "object": "model", "owned_by": "provider"},
                {"id": "qwen3-coder-plus-2025-09-23", "object": "model"},
                {"id": "qwen3-coder-flash", "object": "model"},
            ],
        }
    ).encode("utf-8")
    transport = FakeTransport(body=body)
    output = tmp_path / "qwen.json"

    result = catalog.collect_catalog(
        provider_id="qwen_official",
        output_path=output,
        transport=transport,
        environment={"DASHSCOPE_API_KEY": secret},
        clock=_clock(),
        monotonic=_monotonic(),
        governance_paths=_governance(tmp_path),
    )

    assert transport.calls == [
        {
            "url": "https://dashscope.aliyuncs.com/compatible-mode/v1/models",
            "headers": {"Authorization": f"Bearer {secret}", "Accept": "application/json"},
            "timeout_sec": 30,
            "max_response_body_bytes": catalog.MAX_RESPONSE_BODY_BYTES,
        }
    ]
    assert result["code_model_ids_observed"] == [
        "qwen3-coder-flash",
        "qwen3-coder-plus-2025-09-23",
    ]
    assert result["selected_request_model_observed"] is True
    assert result["elapsed_ms"] == 125
    assert result["decoded_response_body_sha256"] == hashlib.sha256(body).hexdigest()
    assert result["authorization_amendment"]["amendment_id"] == (
        catalog.AUTHORIZATION_AMENDMENT_ID
    )
    assert result["collector_file_sha256"] == hashlib.sha256(
        Path(catalog.__file__).read_bytes()
    ).hexdigest()
    assert result["manifest_sha256"] == _self_hash(result)
    artifact = output.read_bytes()
    assert secret.encode("utf-8") not in artifact
    assert b"X-Private" not in artifact
    assert b"must-not-be-retained" not in artifact
    assert json.loads(artifact)["credential_environment_variable"] == "DASHSCOPE_API_KEY"


def test_deepseek_snapshot_preserves_only_public_model_identity_fields(tmp_path: Path) -> None:
    body = json.dumps(
        {
            "data": [
                {
                    "id": "deepseek-v4-pro",
                    "object": "model",
                    "owned_by": "deepseek",
                    "private": "discard-me",
                },
                {"id": "deepseek-v4-flash", "object": "model", "owned_by": "deepseek"},
            ]
        }
    ).encode("utf-8")
    output = tmp_path / "deepseek.json"

    result = catalog.collect_catalog(
        provider_id="deepseek_official",
        output_path=output,
        transport=FakeTransport(body=body),
        environment={"DEEPSEEK_API_KEY": "SYNTHETIC-DEEPSEEK-CREDENTIAL"},
        clock=_clock(),
        monotonic=_monotonic(),
        governance_paths=_governance(tmp_path),
    )

    assert result["models_observed"] == [
        {"id": "deepseek-v4-flash", "object": "model", "owned_by": "deepseek"},
        {"id": "deepseek-v4-pro", "object": "model", "owned_by": "deepseek"},
    ]
    assert result["selection_made_before_any_deepseek_generation"] is True
    assert result["selected_request_model_observed"] is True
    assert "private" not in output.read_text(encoding="utf-8")


def test_missing_frozen_model_is_recorded_without_reselection(tmp_path: Path) -> None:
    body = json.dumps(
        {"data": [{"id": "qwen3-coder-replacement", "object": "model"}]}
    ).encode("utf-8")
    output = tmp_path / "qwen-drift.json"

    result = catalog.collect_catalog(
        provider_id="qwen_official",
        output_path=output,
        transport=FakeTransport(body=body),
        environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
        clock=_clock(),
        monotonic=_monotonic(),
        governance_paths=_governance(tmp_path),
    )

    assert output.is_file()
    assert result["selected_request_model"] == "qwen3-coder-plus-2025-09-23"
    assert result["selected_request_model_observed"] is False
    assert result["selection_changed_by_refresh"] is False


@pytest.mark.parametrize(
    "body",
    [
        b'{"data":[],"data":[]}',
        b'{"data":[{"id":"model"}],"value":NaN}',
        b'{"not_data":[]}',
        b'{"data":[]}',
    ],
)
def test_invalid_catalog_response_is_not_written(tmp_path: Path, body: bytes) -> None:
    output = tmp_path / "invalid.json"
    with pytest.raises(catalog.CatalogSnapshotError):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=output,
            transport=FakeTransport(body=body),
            environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
            clock=_clock(),
            monotonic=_monotonic(),
            governance_paths=_governance(tmp_path),
        )
    assert not output.exists()


def test_http_or_transport_failure_does_not_expose_secret_or_write(tmp_path: Path) -> None:
    secret = "SYNTHETIC-SECRET-IN-EXCEPTION"
    for transport in (
        FakeTransport(body=secret.encode("utf-8"), status_code=401),
        FakeTransport(body=b"", failure=RuntimeError(secret)),
    ):
        output = tmp_path / f"failure-{len(transport.calls)}-{id(transport)}.json"
        with pytest.raises(catalog.CatalogSnapshotError) as caught:
            catalog.collect_catalog(
                provider_id="deepseek_official",
                output_path=output,
                transport=transport,
                environment={"DEEPSEEK_API_KEY": secret},
                clock=_clock(),
                monotonic=_monotonic(),
                governance_paths=_governance(tmp_path),
            )
        assert secret not in str(caught.value)
        assert not output.exists()


def test_response_limit_and_content_type_fail_closed(tmp_path: Path) -> None:
    cases = (
        FakeTransport(body=b"x" * (catalog.MAX_RESPONSE_BODY_BYTES + 1)),
        FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}', headers={"Content-Type": "text/plain"}),
    )
    for index, transport in enumerate(cases):
        output = tmp_path / f"bounded-{index}.json"
        with pytest.raises(catalog.CatalogSnapshotError):
            catalog.collect_catalog(
                provider_id="deepseek_official",
                output_path=output,
                transport=transport,
                environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
                clock=_clock(),
                monotonic=_monotonic(),
                governance_paths=_governance(tmp_path),
            )
        assert not output.exists()


def test_existing_target_blocks_request_before_environment_access(tmp_path: Path) -> None:
    output = tmp_path / "existing.json"
    output.write_text("historical evidence\n", encoding="utf-8")
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')

    with pytest.raises(catalog.CatalogSnapshotError, match="already exists"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=output,
            transport=transport,
            environment={},
            governance_paths=_governance(tmp_path),
        )

    assert transport.calls == []
    assert output.read_text(encoding="utf-8") == "historical evidence\n"


def test_missing_environment_name_fails_without_request(tmp_path: Path) -> None:
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')
    with pytest.raises(catalog.CatalogSnapshotError, match="DEEPSEEK_API_KEY"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=tmp_path / "missing.json",
            transport=transport,
            environment={},
            governance_paths=_governance(tmp_path),
        )
    assert transport.calls == []


def test_governance_gate_rejects_a003_or_schedule_before_request(tmp_path: Path) -> None:
    for blocked_name in ("a003", "schedule"):
        governance = _governance(tmp_path / blocked_name)
        blocked_path = getattr(governance, blocked_name)
        blocked_path.write_text("{}\n", encoding="utf-8")
        transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')
        with pytest.raises(catalog.CatalogSnapshotError, match="already exists"):
            catalog.collect_catalog(
                provider_id="deepseek_official",
                output_path=tmp_path / f"{blocked_name}.json",
                transport=transport,
                environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
                governance_paths=governance,
            )
        assert transport.calls == []


def test_governance_gate_rejects_tampered_a002k_before_request(tmp_path: Path) -> None:
    governance = _governance(tmp_path)
    payload = json.loads(governance.authorization_amendment.read_text(encoding="utf-8"))
    payload["authorization_scope"]["formal_generation_authorized"] = True
    governance.authorization_amendment.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')
    with pytest.raises(catalog.CatalogSnapshotError, match="does not authorize"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=tmp_path / "tampered.json",
            transport=transport,
            environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
            governance_paths=governance,
        )
    assert transport.calls == []


def test_catalog_rejects_unconsumed_pagination(tmp_path: Path) -> None:
    body = b'{"data":[{"id":"deepseek-v4-pro"}],"has_more":true}'
    with pytest.raises(catalog.CatalogSnapshotError, match="another page"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=tmp_path / "paged.json",
            transport=FakeTransport(body=body),
            environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
            clock=_clock(),
            monotonic=_monotonic(),
            governance_paths=_governance(tmp_path),
        )
