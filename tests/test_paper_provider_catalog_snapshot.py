from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping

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
        on_get: Callable[[], None] | None = None,
    ) -> None:
        self.body = body
        self.status_code = status_code
        self.headers = headers or {
            "Content-Type": "application/json; charset=utf-8",
            "Date": "Mon, 20 Jul 2026 00:00:01 GMT",
            "X-Private": "must-not-be-retained",
        }
        self.failure = failure
        self.on_get = on_get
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
        if self.on_get is not None:
            self.on_get()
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
    inadmissible = (
        tmp_path / "governance" / "q3_official_api_amendment_002i.json"
    )
    predecessor = (
        tmp_path / "governance" / "q3_official_api_amendment_002j.json"
    )
    amendment = (
        tmp_path / "governance" / "q3_official_api_amendment_002k.json"
    )
    amendment.parent.mkdir(parents=True, exist_ok=True)
    inadmissible_payload: dict[str, object] = {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "amendment_id": catalog.INADMISSIBLE_AMENDMENT_ID,
        "status": "credential_governance_remediated_formal_generation_locked",
        "created_date": "2026-07-19",
    }
    inadmissible_payload["amendment_sha256"] = _self_hash(inadmissible_payload)
    inadmissible.write_text(
        json.dumps(
            inadmissible_payload,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    inadmissible_binding = {
        "path": str(inadmissible.resolve()),
        "file_sha256": hashlib.sha256(inadmissible.read_bytes()).hexdigest(),
        "self_sha256": inadmissible_payload["amendment_sha256"],
        "preserved_byte_for_byte": True,
    }
    predecessor_payload: dict[str, object] = {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "amendment_id": catalog.PREDECESSOR_AMENDMENT_ID,
        "status": catalog.A002J_STATUS,
        "created_date": "2026-07-19",
        "amends": {
            "official_api_amendment_002i": inadmissible_binding,
        },
        "non_retroactivity": {
            "prior_amendments_modified": False,
            "prior_catalog_or_pilot_evidence_modified_or_deleted": False,
            "formal_official_api_outcomes_observed_before_this_correction": False,
            "formal_schedule_existed_at_this_correction": False,
            "q3_a003_existed_at_this_correction": False,
        },
        "audit_finding": {
            "finding_type": "unsupported_post_a002h_credential_rotation_attestation",
            "affected_artifact": {
                key: value
                for key, value in inadmissible_binding.items()
                if key != "preserved_byte_for_byte"
            },
            "unsupported_claims": [
                (
                    "All DeepSeek credentials exposed in the user-visible conversation "
                    "were revoked after A002h."
                ),
                (
                    "A distinct replacement DeepSeek credential was created after "
                    "A002h."
                ),
                (
                    "The distinct replacement credential was stored only in the local "
                    "DEEPSEEK_API_KEY environment variable after A002h."
                ),
                (
                    "A002i may serve as the credential-governance predecessor for A003."
                ),
            ],
            "audit_basis": (
                "The retained user-visible history after A002h contains continuation "
                "requests but no explicit confirmation that every exposed DeepSeek "
                "credential was revoked, that a distinct replacement was created, and "
                "that the replacement was stored only in the local environment. "
                "Environment-variable presence and earlier statements cannot establish "
                "those post-A002h facts."
            ),
            "research_integrity_effect": (
                "A002i is retained as an immutable audit artifact but is not admissible "
                "as the credential-governance predecessor for A003. No catalog, pilot, "
                "or future outcome may cure this provenance defect retroactively."
            ),
            "credential_value_read_compared_retained_or_hashed_during_this_audit": False,
        },
        "admissibility": {
            "a002i_credential_attestation_admissible": False,
            "a002i_may_directly_unlock_a003": False,
            "a002i_catalog_authorization_may_be_reused": False,
            "existing_excluded_pilots_reclassified_as_confirmatory": False,
            "required_next_credential_governance_artifact": (
                "q3_official_api_amendment_002k.json"
            ),
        },
        "credential_remediation": {
            "plaintext_credential_in_conversation_must_be_treated_as_exposed": True,
            "explicit_revocation_confirmation_received_after_a002j": False,
            "distinct_replacement_creation_confirmation_received_after_a002j": False,
            "replacement_local_only_storage_confirmation_received_after_a002j": False,
            "credential_value_must_not_be_sent_in_chat_or_persisted": True,
            "required_user_action": (
                "Revoke every DeepSeek credential exposed in the user-visible "
                "conversation, create a distinct replacement, set it only in the local "
                "DEEPSEEK_API_KEY environment variable, and explicitly confirm those "
                "actions after A002j without disclosing the value."
            ),
            "successor_rule": (
                "Only an explicit user confirmation made after this correction may "
                "support A002k. A002k must preserve A002i and A002j, must not retain or "
                "hash any credential value, and must not reclassify excluded pilot "
                "outcomes."
            ),
        },
        "authorization_scope": {
            "new_api_calls_authorized_by_this_correction": False,
            "authenticated_catalog_observation_calls_allowed": False,
            "new_excluded_pilot_generation_authorized": False,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
            "credential_values_retained": False,
        },
        "observability_at_correction": {
            "formal_official_api_generation_attempt_count_observed_in_workspace": 0,
            "formal_schedule_exists": False,
            "q3_a003_exists": False,
        },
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
        "status": catalog.A002K_STATUS,
        "created_date": "2026-07-19",
        "recorded_at_utc": "2026-07-19T23:59:59Z",
        "amends": {
            "official_api_amendment_002j": {
                "path": "paper/control_plane/fixture-a002j.json",
                "file_sha256": hashlib.sha256(predecessor.read_bytes()).hexdigest(),
                "self_sha256": predecessor_payload["amendment_sha256"],
                "preserved_byte_for_byte": True,
            }
        },
        "preserved_audit_history": {
            "official_api_amendment_002i": {
                **inadmissible_binding,
                "credential_attestation_admissible": False,
                "may_directly_unlock_a003": False,
            },
            "official_api_amendment_002j": {
                "audit_finding_preserved": True,
                "prior_credential_blocker_retroactively_erased": False,
                "superseded_only_by_post_a002j_confirmation": True,
            },
        },
        "post_a002j_user_confirmation": {
            "confirmation_received_after_a002j": True,
            "all_previously_exposed_deepseek_credentials_revoked_confirmed": True,
            "distinct_replacement_credential_created_confirmed": True,
            "replacement_credential_local_environment_only_confirmed": True,
            "replacement_environment_variable_name": "DEEPSEEK_API_KEY",
            "credential_value_received_in_confirmation": False,
            "credential_value_read_compared_retained_or_hashed_by_agent": False,
            "provider_side_revocation_independently_verified": False,
        },
        "non_retroactivity": {
            "prior_amendments_modified": False,
            "prior_catalog_or_pilot_evidence_modified_or_deleted": False,
            "excluded_pilots_reclassified_as_confirmatory": False,
            "formal_official_api_outcomes_observed_before_this_amendment": False,
            "authenticated_catalog_http_requests_observed_after_a002j_before_a002k": 0,
            "formal_schedule_existed_at_this_amendment": False,
            "q3_a003_existed_at_this_amendment": False,
        },
        "admissibility": {
            "a002i_credential_attestation_admissible": False,
            "a002j_correction_preserved": True,
            "a002k_may_serve_as_credential_governance_predecessor_for_a003": True,
            "a002k_alone_may_unlock_a003": False,
            "existing_excluded_pilots_retained_as_excluded_evidence": True,
            "existing_excluded_pilots_included_in_confirmatory_denominator": False,
        },
        "authorization_scope": {
            "preexisting_user_authorization_for_official_api_calls_and_fees_retained": True,
            "authenticated_catalog_observation_calls_allowed": True,
            "new_excluded_pilot_generation_authorized_by_this_artifact": False,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
            "formal_authorization_requires_q3_a003": True,
            "credential_values_retained": False,
        },
        "execution_freeze_gate": {
            "credential_provenance_ready": True,
            "fresh_pre_schedule_provider_catalogs_ready": False,
            "ready_for_external_preregistration": False,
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


def _write_self_hashed_json(
    path: Path,
    payload: Mapping[str, object],
    *,
    field: str,
) -> dict[str, object]:
    result = dict(payload)
    result.pop(field, None)
    result[field] = catalog._stable_hash(result)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result


def _post_campaign_fixture(
    tmp_path: Path,
    *,
    provider_id: str = "qwen_official",
) -> tuple[catalog.GovernancePaths, Path, Path]:
    governance = _governance(tmp_path)
    governance.schedule.write_text('{"schedule":"frozen"}\n', encoding="utf-8")
    collector_path = Path(catalog.__file__).resolve()
    provider_ids = ("deepseek_official", "qwen_official")
    post_catalog_paths = {
        item: (tmp_path / "post-campaign-catalogs" / f"{item}.json").resolve()
        for item in provider_ids
    }
    amendment = _write_self_hashed_json(
        governance.a003,
        {
            "amendment_id": "Q3-A003-post-campaign-catalog-fixture",
            "artifact_type": "q3_official_api_protocol_amendment",
            "schema_version": 1,
            "status": "frozen_for_execution",
            "frozen_at_utc": "2026-07-20T00:00:00Z",
            "amends": {
                "pilot_freeze_amendment": {
                    "path": str(governance.authorization_amendment.resolve()),
                    "file_sha256": hashlib.sha256(
                        governance.authorization_amendment.read_bytes()
                    ).hexdigest(),
                    "preserved_byte_for_byte": True,
                }
            },
            "authorization_scope": {
                "official_api_calls_authorized": True,
                "formal_api_experiment_authorized": True,
                "formal_generation_authorized": True,
                "post_campaign_catalog_observation_authorized": True,
            },
            "formal_execution": {
                "status": "frozen_for_execution",
                "provider_ids": list(provider_ids),
                "provider_identity_gate": dict(
                    catalog.POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
                ),
                "post_campaign_catalog_bindings": [
                    {
                        "provider_id": item,
                        "path": str(post_catalog_paths[item]),
                        "artifact_existed_at_a003_freeze": False,
                    }
                    for item in provider_ids
                ],
                "bindings": {
                    "catalog_collector": {
                        "path": str(collector_path),
                        "sha256": hashlib.sha256(collector_path.read_bytes()).hexdigest(),
                    }
                },
            },
        },
        field="amendment_sha256",
    )
    campaign_root = tmp_path / "campaign"
    manifest_path = campaign_root / "campaign_manifest.json"
    _write_self_hashed_json(
        manifest_path,
        {
            "artifact_type": "q3_official_api_formal_campaign_manifest",
            "schema_version": 1,
            "execution_mode": "official_formal",
            "formal_outcome_eligible": True,
            "formal_amendment": {
                "path": str(governance.a003.resolve()),
                "file_sha256": hashlib.sha256(governance.a003.read_bytes()).hexdigest(),
                "amendment_sha256": amendment["amendment_sha256"],
            },
            "derived_schedule": {
                "path": str(governance.schedule.resolve()),
                "file_sha256": hashlib.sha256(
                    governance.schedule.read_bytes()
                ).hexdigest(),
            },
            "providers": [{"provider_id": item} for item in provider_ids],
        },
        field="campaign_manifest_sha256",
    )
    for index, item in enumerate(provider_ids):
        attempt_path = (
            campaign_root / "cells" / item / "attempts" / "001" / "attempt.json"
        )
        attempt_path.parent.mkdir(parents=True, exist_ok=True)
        (attempt_path.parent / "request.json").write_text(
            json.dumps(
                {
                    "artifact_type": "q3_official_api_request",
                    "schema_version": 1,
                    "provider_configuration": {"provider_id": item},
                },
                ensure_ascii=True,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        attempt_path.write_text(
            json.dumps(
                {
                    "artifact_type": "q3_official_api_attempt",
                    "schema_version": 1,
                    "provider_id": item,
                    "started_at_utc": f"2026-07-20T00:00:0{index * 3 + 1}Z",
                    "finished_at_utc": f"2026-07-20T00:00:0{index * 3 + 2}Z",
                },
                ensure_ascii=True,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    manifest_file_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    one_shot = _write_self_hashed_json(
        campaign_root / "one_shot_stage.json",
        {
            "artifact_type": "q3_official_api_one_shot_stage",
            "schema_version": 1,
            "campaign_manifest_file_sha256": manifest_file_sha256,
            "execution_mode": "official_formal",
            "formal_outcome_eligible": True,
            "row_count": 480,
            "rows": [
                {"provider_id": item}
                for item in provider_ids
                for _ in range(240)
            ],
        },
        field="stage_sha256",
    )
    repair = _write_self_hashed_json(
        campaign_root / "repair_stage.json",
        {
            "artifact_type": "q3_official_api_repair_stage",
            "schema_version": 1,
            "campaign_manifest_file_sha256": manifest_file_sha256,
            "execution_mode": "official_formal",
            "formal_outcome_eligible": True,
            "row_count": 240,
            "rows": [
                {"provider_id": item}
                for item in provider_ids
                for _ in range(120)
            ],
        },
        field="stage_sha256",
    )
    _write_self_hashed_json(
        campaign_root / "generation_stage.json",
        {
            "artifact_type": "q3_official_api_generation_stage",
            "schema_version": 1,
            "campaign_manifest_file_sha256": manifest_file_sha256,
            "execution_mode": "official_formal",
            "dispatch_order": "block_provider_two_one_shots_then_bounded_repair",
            "scheduled_block_count": 120,
            "terminal_policy_cell_count": 720,
            "one_shot_stage_sha256": one_shot["stage_sha256"],
            "repair_stage_sha256": repair["stage_sha256"],
            "logical_generation_call_count": 480,
            "physical_http_attempt_count": 480,
        },
        field="stage_sha256",
    )
    return governance, campaign_root, post_catalog_paths[provider_id]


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
        FakeTransport(
            body=b'{"data":[{"id":"deepseek-v4-pro"}]}',
            headers={"Content-Type": "text/plain"},
        ),
        FakeTransport(
            body=b'{"data":[{"id":"deepseek-v4-pro"}]}',
            headers={"Content-Type": "application/jsonx"},
        ),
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


def test_successful_response_rejects_credential_echo_before_hashing(
    tmp_path: Path,
) -> None:
    secret = "SYNTHETIC-CREDENTIAL-ECHO-MUST-FAIL"
    body = json.dumps(
        {
            "data": [{"id": "deepseek-v4-pro"}],
            "debug_echo": secret,
        }
    ).encode("utf-8")
    transports = (
        FakeTransport(body=body),
        FakeTransport(
            body=b'{"data":[{"id":"deepseek-v4-pro"}]}',
            headers={"Content-Type": "application/json", "X-Echo": secret},
        ),
        FakeTransport(
            body=b'{"data":[{"id":"deepseek-v4-pro"}]}',
            headers={"Content-Type": "application/json", secret: "echo-name"},
        ),
    )
    for index, transport in enumerate(transports):
        output = tmp_path / f"credential-echo-{index}.json"
        with pytest.raises(catalog.CatalogSnapshotError, match="echoed") as caught:
            catalog.collect_catalog(
                provider_id="deepseek_official",
                output_path=output,
                transport=transport,
                environment={"DEEPSEEK_API_KEY": secret},
                clock=_clock(),
                monotonic=_monotonic(),
                governance_paths=_governance(tmp_path / f"governance-{index}"),
            )
        assert secret not in str(caught.value)
        assert not output.exists()


def test_atomic_publication_preserves_competing_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "catalog.json"
    original_link = catalog.os.link

    def competing_link(source: object, target: object) -> None:
        Path(target).write_text("competing evidence\n", encoding="utf-8")
        original_link(source, target)

    monkeypatch.setattr(catalog.os, "link", competing_link)
    with pytest.raises(catalog.CatalogSnapshotError, match="appeared during collection"):
        catalog._write_new_artifact(output, {"artifact_type": "fixture"})

    assert output.read_text(encoding="utf-8") == "competing evidence\n"
    assert not output.with_name(f".{output.name}.tmp").exists()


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


@pytest.mark.parametrize("credential", (None, "", "   ", b"not-a-string"))
def test_missing_or_invalid_environment_value_fails_without_request(
    tmp_path: Path,
    credential: object,
) -> None:
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')
    environment = {} if credential is None else {"DEEPSEEK_API_KEY": credential}
    with pytest.raises(catalog.CatalogSnapshotError, match="DEEPSEEK_API_KEY"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=tmp_path / "missing.json",
            transport=transport,
            environment=environment,  # type: ignore[arg-type]
            governance_paths=_governance(tmp_path),
        )
    assert transport.calls == []


def test_default_output_uses_observation_day_in_utc() -> None:
    observed_at = datetime(2026, 7, 21, 0, 30, tzinfo=timezone.utc)
    output = catalog._default_output("qwen_official", observed_at_utc=observed_at)
    assert output.name == "qwen_official_catalog_20260721.json"
    post_output = catalog._default_output(
        "qwen_official",
        observed_at_utc=observed_at,
        observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
    )
    assert post_output.name == "qwen_official_catalog_post_20260721.json"


def test_post_campaign_snapshot_binds_a003_and_postdates_provider_attempts(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    body = json.dumps(
        {
            "object": "list",
            "data": [
                {"id": "qwen3-coder-flash", "object": "model"},
                {"id": "qwen3-coder-plus-2025-09-23", "object": "model"},
            ],
        }
    ).encode("utf-8")
    transport = FakeTransport(body=body)
    times = iter(
        (
            "2026-07-20T00:00:06.000+00:00",
            "2026-07-20T00:00:07.000+00:00",
        )
    )
    result = catalog.collect_catalog(
        provider_id="qwen_official",
        output_path=output,
        transport=transport,
        environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
        clock=lambda: next(times),
        monotonic=_monotonic(),
        governance_paths=governance,
        observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
        campaign_root=campaign_root,
    )

    assert len(transport.calls) == 1
    assert result["observation_purpose"] == catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE
    assert result["authorization_amendment"]["amendment_id"] == (
        "Q3-A003-post-campaign-catalog-fixture"
    )
    assert result["authorization_amendment"]["recorded_at_utc"] == (
        "2026-07-20T00:00:00Z"
    )
    binding = result["post_campaign_binding"]
    assert set(binding) == {
        "campaign_manifest_file_sha256",
        "one_shot_stage",
        "repair_stage",
        "generation_stage",
        "request_attempt_file_count",
        "request_attempt_projection_sha256",
        "global_last_attempt_finished_at_utc",
        "state_sha256",
    }
    assert binding["campaign_manifest_file_sha256"] == hashlib.sha256(
        (campaign_root / "campaign_manifest.json").read_bytes()
    ).hexdigest()
    for name in ("one_shot", "repair", "generation"):
        stage_path = campaign_root / f"{name}_stage.json"
        stage = json.loads(stage_path.read_text(encoding="utf-8"))
        assert binding[f"{name}_stage"] == {
            "file_sha256": hashlib.sha256(stage_path.read_bytes()).hexdigest(),
            "stage_sha256": stage["stage_sha256"],
        }
    projection = [
        {
            "path": path.relative_to(campaign_root).as_posix(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        for path in sorted(
            (
                *campaign_root.rglob("request.json"),
                *campaign_root.rglob("attempt.json"),
            ),
            key=lambda path: (
                path.relative_to(campaign_root).as_posix().casefold(),
                path.relative_to(campaign_root).as_posix(),
            ),
        )
    ]
    assert binding["request_attempt_file_count"] == len(projection) == 4
    assert binding["request_attempt_projection_sha256"] == catalog._stable_hash(
        projection
    )
    assert binding["global_last_attempt_finished_at_utc"] == (
        "2026-07-20T00:00:05.000+00:00"
    )
    assert binding["state_sha256"] == catalog._stable_hash(
        {key: value for key, value in binding.items() if key != "state_sha256"}
    )
    assert output.is_file()
    assert (campaign_root / "generation_stage.json").is_file()
    assert not (campaign_root / "terminal_candidate_index.json").exists()
    assert not (campaign_root / "confirmation_stage.json").exists()


@pytest.mark.parametrize(
    "missing_stage",
    ("one_shot_stage.json", "repair_stage.json", "generation_stage.json"),
)
def test_post_campaign_snapshot_requires_frozen_generation_before_request(
    tmp_path: Path,
    missing_stage: str,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    (campaign_root / missing_stage).unlink()
    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
    )

    with pytest.raises(
        catalog.CatalogSnapshotError,
        match="frozen generation stages",
    ):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            clock=lambda: "2026-07-20T00:00:06.000+00:00",
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert transport.calls == []


@pytest.mark.parametrize(
    "downstream_name",
    (
        "terminal_candidate_index.json",
        "custodian_release.json",
        "campaign_incomplete.json",
        "provider_identity_gate.json",
        "confirmation_claims",
        "confirmation_stage.json",
        "campaign_completion.json",
        "evidence_manifest.json",
    ),
)
def test_post_campaign_snapshot_closes_after_downstream_evidence(
    tmp_path: Path,
    downstream_name: str,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    (campaign_root / downstream_name).write_text("{}\n", encoding="utf-8")
    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
    )

    with pytest.raises(catalog.CatalogSnapshotError, match="window is closed"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            clock=lambda: "2026-07-20T00:00:06.000+00:00",
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert transport.calls == []


def test_post_campaign_snapshot_rejects_campaign_change_during_request(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    attempt_path = (
        campaign_root
        / "cells"
        / "qwen_official"
        / "attempts"
        / "001"
        / "attempt.json"
    )

    def mutate_attempt() -> None:
        attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
        attempt["response_id"] = "changed-during-catalog-observation"
        attempt_path.write_text(
            json.dumps(attempt, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}',
        on_get=mutate_attempt,
    )
    times = iter(
        (
            "2026-07-20T00:00:06.000+00:00",
            "2026-07-20T00:00:07.000+00:00",
        )
    )

    with pytest.raises(catalog.CatalogSnapshotError, match="changed during observation"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            clock=lambda: next(times),
            monotonic=_monotonic(),
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert len(transport.calls) == 1
    assert not output.exists()


def test_post_campaign_snapshot_requires_paired_generation_evidence(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    request_path = (
        campaign_root
        / "cells"
        / "qwen_official"
        / "attempts"
        / "001"
        / "request.json"
    )
    request_path.unlink()
    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
    )

    with pytest.raises(catalog.CatalogSnapshotError, match="evidence is incomplete"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            clock=lambda: "2026-07-20T00:00:06.000+00:00",
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert transport.calls == []


def test_post_campaign_snapshot_validates_evidence_type_and_time(
    tmp_path: Path,
) -> None:
    cases = (
        ("request_type", "campaign request artifact differs"),
        ("attempt_time", "campaign attempt time order differs"),
    )
    for case, message in cases:
        case_root = tmp_path / case
        governance, campaign_root, output = _post_campaign_fixture(case_root)
        evidence_dir = (
            campaign_root / "cells" / "qwen_official" / "attempts" / "001"
        )
        if case == "request_type":
            path = evidence_dir / "request.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["artifact_type"] = "not_a_generation_request"
        else:
            path = evidence_dir / "attempt.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["started_at_utc"] = "2026-07-20T00:00:06Z"
        path.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        transport = FakeTransport(
            body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
        )

        with pytest.raises(catalog.CatalogSnapshotError, match=message):
            catalog.collect_catalog(
                provider_id="qwen_official",
                output_path=output,
                transport=transport,
                environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
                clock=lambda: "2026-07-20T00:00:07.000+00:00",
                governance_paths=governance,
                observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
                campaign_root=campaign_root,
            )
        assert transport.calls == []


def test_post_campaign_snapshot_rejects_early_time_without_request(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
    )

    with pytest.raises(
        catalog.CatalogSnapshotError,
        match="postdate all campaign attempts",
    ):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            clock=lambda: "2026-07-20T00:00:05.000+00:00",
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert transport.calls == []


def test_post_campaign_snapshot_uses_global_not_provider_local_last_attempt(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(
        tmp_path,
        provider_id="deepseek_official",
    )
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')

    with pytest.raises(
        catalog.CatalogSnapshotError,
        match="postdate all campaign attempts",
    ):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=output,
            transport=transport,
            environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
            clock=lambda: "2026-07-20T00:00:03.000+00:00",
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert transport.calls == []


def test_post_campaign_snapshot_requires_campaign_and_a003_authorization(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
    )
    with pytest.raises(catalog.CatalogSnapshotError, match="campaign root is required"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
        )
    with pytest.raises(catalog.CatalogSnapshotError, match="A003 frozen path"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=tmp_path / "wrong-post-output.json",
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )

    amendment = json.loads(governance.a003.read_text(encoding="utf-8"))
    amendment["authorization_scope"][
        "post_campaign_catalog_observation_authorized"
    ] = False
    _write_self_hashed_json(
        governance.a003,
        amendment,
        field="amendment_sha256",
    )
    with pytest.raises(catalog.CatalogSnapshotError, match="does not authorize"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
        )
    assert transport.calls == []


def test_post_campaign_snapshot_rejects_shared_provider_path_before_request(
    tmp_path: Path,
) -> None:
    governance, campaign_root, output = _post_campaign_fixture(tmp_path)
    amendment = json.loads(governance.a003.read_text(encoding="utf-8"))
    bindings = amendment["formal_execution"]["post_campaign_catalog_bindings"]
    bindings[0]["path"] = bindings[1]["path"]
    _write_self_hashed_json(
        governance.a003,
        amendment,
        field="amendment_sha256",
    )
    transport = FakeTransport(
        body=b'{"data":[{"id":"qwen3-coder-plus-2025-09-23"}]}'
    )

    with pytest.raises(catalog.CatalogSnapshotError, match="path bindings differ"):
        catalog.collect_catalog(
            provider_id="qwen_official",
            output_path=output,
            transport=transport,
            environment={"DASHSCOPE_API_KEY": "SYNTHETIC"},
            clock=lambda: "2026-07-20T00:00:06.000+00:00",
            governance_paths=governance,
            observation_purpose=catalog.POST_CAMPAIGN_OBSERVATION_PURPOSE,
            campaign_root=campaign_root,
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
    _write_self_hashed_json(
        governance.authorization_amendment,
        payload,
        field="amendment_sha256",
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


def test_governance_gate_rejects_rehashed_a002j_semantic_tamper(
    tmp_path: Path,
) -> None:
    governance = _governance(tmp_path)
    predecessor = json.loads(
        governance.predecessor_amendment.read_text(encoding="utf-8")
    )
    predecessor["admissibility"]["a002i_may_directly_unlock_a003"] = True
    predecessor = _write_self_hashed_json(
        governance.predecessor_amendment,
        predecessor,
        field="amendment_sha256",
    )
    authorization = json.loads(
        governance.authorization_amendment.read_text(encoding="utf-8")
    )
    binding = authorization["amends"]["official_api_amendment_002j"]
    binding["file_sha256"] = hashlib.sha256(
        governance.predecessor_amendment.read_bytes()
    ).hexdigest()
    binding["self_sha256"] = predecessor["amendment_sha256"]
    _write_self_hashed_json(
        governance.authorization_amendment,
        authorization,
        field="amendment_sha256",
    )
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')

    with pytest.raises(catalog.CatalogSnapshotError, match="does not authorize"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=tmp_path / "rehashed-a002j.json",
            transport=transport,
            environment={"DEEPSEEK_API_KEY": "SYNTHETIC"},
            governance_paths=governance,
        )
    assert transport.calls == []


def test_governance_gate_rejects_rehashed_a002k_date_inconsistency(
    tmp_path: Path,
) -> None:
    governance = _governance(tmp_path)
    payload = json.loads(governance.authorization_amendment.read_text(encoding="utf-8"))
    payload["created_date"] = "2026-07-18"
    _write_self_hashed_json(
        governance.authorization_amendment,
        payload,
        field="amendment_sha256",
    )
    transport = FakeTransport(body=b'{"data":[{"id":"deepseek-v4-pro"}]}')

    with pytest.raises(catalog.CatalogSnapshotError, match="does not authorize"):
        catalog.collect_catalog(
            provider_id="deepseek_official",
            output_path=tmp_path / "rehashed-date.json",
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
