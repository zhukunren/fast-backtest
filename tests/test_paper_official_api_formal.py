from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any, Mapping

import pytest

from tools import paper_official_api_experiment as api
from tools import paper_official_api_formal as formal
from tools import paper_q3_blinded_review as blinded_review
from tools import paper_q3_experiment as q3
from tools import paper_q3_preregistration_bundle as preregistration


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "paper" / "control_plane" / "q3_confirmatory_protocol.json"
TASKS = ROOT / "paper" / "control_plane" / "q3_tasks.json"
ORACLE = ROOT / "paper" / "control_plane" / "q3_oracle_manifest.json"
ANALYSIS = ROOT / "paper" / "control_plane" / "q3_analysis_plan.json"
ANALYSIS_ADDENDUM = ROOT / "paper" / "control_plane" / "q3_official_api_analysis_addendum_002.json"
RUBRIC = ROOT / "paper" / "control_plane" / "q3_task_semantic_rubric.json"
ADAPTER = Path(api.__file__).resolve()
RUNTIME_ORACLE = ROOT / "tools" / "paper_runtime_conformance.py"
FORMAL_RUNNER = Path(formal.__file__).resolve()
A002 = ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002.json"
A002G = ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002g.json"
RETAINED_A002K_FILE_SHA256 = (
    "ddc4e116620a6c6d8b9b92c859ea2510e7d175b5daca25989f95eed2a1adfa56"
)
RETAINED_A002K_SELF_SHA256 = (
    "7dc4ab4116d4dfd2b8ffa8b372c7a7737de8198d47732cb829d54a35ad9e6b06"
)
RETAINED_CATALOG_HASHES = {
    "deepseek_official": {
        "file_sha256": "210171a38b9ffbee0535cb701ec8cb6db4fcf7b2f20914c4848ab7a418628ba3",
        "manifest_sha256": "5814d8824df7a8ff46ee38c827516a5270b0b81020b165722daeb464a2ff4a72",
    },
    "qwen_official": {
        "file_sha256": "be46c7f2f8fee87075da2ca9594bf9ea656057ea01ee382a9a7c6201b9c1198b",
        "manifest_sha256": "7f74a258f45b02c2457246b23f54b0959f94eb94140f5e3fd574c8df41330d2a",
    },
}
TEST_A003_FROZEN_AT_UTC = "2026-07-19T13:00:00Z"
TEST_FIXTURE_COMMITMENT_SALT = hashlib.sha256(
    b"offline-formal-custodian-fixture-salt"
).digest()
TEST_CUSTODIAN_RSA_MODULUS = int(
    "e6d5a62115df2854e67eefa82f2427883336641980a5867bd57ae0ffe9abb237"
    "6500b55b0561b21811b772aaa9e07d5840eb33f75a47f12f42c387fa65bc7283"
    "4e76a13c4b94580becbbdc134a79cc203a6196655828a04737de7febbfc5a78f"
    "23e655b933ed8e502b6c3b1be5cddae6e92ee94c7be290bf0a211d4b90f4794"
    "46bfadb3b0e7a2784989f70a94f0a73c19be445e0edc2cad70a9b3161f50e26"
    "c8a5d9e3d860784b9459ffd2a48634e749d0ad7bed59462e281eea69ad13ee8e"
    "46fa3ecc33c4bad18d9576b967be76bc67d5e78dabd4c038c2983e951f88827c"
    "5651d69703d647715251d0139c852f6f1179f86cf14c9419df7a169f68a4697"
    "44b",
    16,
)
TEST_CUSTODIAN_RSA_PRIVATE_EXPONENT = int(
    "597fc8d3d72918f8220e6159723db05e2c8d102e9b249289fcf191bf67983c97"
    "21c02e90c5fb6513d3faaea8e108bb50b68afb31127e06536ead65517e949c49"
    "b0e86a0778be618cee12c077724edb083bda8e7768c107b3d5439d91885f586"
    "235671f2199b2a79509e102e2042dd68be5295d275c7931ea00416a9c5bed8d"
    "fe6ee5d3e0ada999b91c373f635e82a982a3897cdcfd0cedd9a09af0fbbf5e8"
    "b3f385a35ce75209a8a1a97f160d177956028c58f2c9e5e40e7efeb240efea"
    "54ec429a6eb7c6784987568771436f36f58948f3b75744eb494c7aaa6b5a867"
    "0b9ed48ff6aa8e163cff27cbf53fbe4d2fc2f9f809cb1275f6a0e0d11e6dc7"
    "b8794f71",
    16,
)
TEST_CUSTODIAN_RSA_PUBLIC_EXPONENT = 65537


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_canonical_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blinded_review._json_bytes(value))


def _binding(path: Path, **extra: object) -> dict[str, object]:
    return {"path": str(path.resolve()), "sha256": q3._sha256_file(path), **extra}


def _source_hash(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _unsigned_json_bytes(value: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _signed_custodian_commitment(unsigned: dict[str, object]) -> dict[str, object]:
    def integer_bytes(value: int) -> bytes:
        return value.to_bytes((value.bit_length() + 7) // 8, "big")

    public_key_jwk = {
        "e": _base64url(integer_bytes(TEST_CUSTODIAN_RSA_PUBLIC_EXPONENT)),
        "kty": "RSA",
        "n": _base64url(integer_bytes(TEST_CUSTODIAN_RSA_MODULUS)),
    }
    unsigned["public_key_fingerprint_sha256"] = q3._stable_hash(public_key_jwk)
    digest = hashlib.sha256(_unsigned_json_bytes(unsigned)).digest()
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + digest
    modulus_bytes = integer_bytes(TEST_CUSTODIAN_RSA_MODULUS)
    encoded = (
        b"\x00\x01"
        + b"\xff" * (len(modulus_bytes) - len(digest_info) - 3)
        + b"\x00"
        + digest_info
    )
    signature = pow(
        int.from_bytes(encoded, "big"),
        TEST_CUSTODIAN_RSA_PRIVATE_EXPONENT,
        TEST_CUSTODIAN_RSA_MODULUS,
    ).to_bytes(len(modulus_bytes), "big")
    payload = dict(unsigned)
    payload["signature_material"] = {
        "algorithm": formal.CUSTODIAN_SIGNATURE_ALGORITHM,
        "public_key_jwk": public_key_jwk,
        "signature_base64url": _base64url(signature),
        "signed_payload_sha256": q3._stable_hash(unsigned),
    }
    payload["commitment_sha256"] = q3._stable_hash(payload)
    return payload


def _report(
    source: str,
    endpoint: str = "diagnostic",
    **confirmation_context: object,
) -> dict[str, object]:
    passed = source.startswith("PASS")
    endpoint_checks = {
        name: {"passed": passed} for name in api.runtime_conformance.ENDPOINT_CHECK_NAMES
    }
    checks = {name: {"passed": passed} for name in api.runtime_conformance.CHECK_NAMES}
    report: dict[str, object] = {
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
    if endpoint == "confirmation":
        task_spec = confirmation_context.get("task_spec")
        report.update(
            {
                "task_id": confirmation_context.get("task_id"),
                "task_spec_sha256": q3._stable_hash(task_spec),
                "oracle_family": confirmation_context.get("oracle_family"),
                "confirmation_protocol_sha256": confirmation_context.get(
                    "confirmation_protocol_sha256"
                ),
                "confirmation_runner_file_sha256": confirmation_context.get(
                    "confirmation_runner_file_sha256"
                ),
                "confirmation_generator_file_sha256": confirmation_context.get(
                    "confirmation_generator_file_sha256"
                ),
                "confirmation_fixture_manifest_sha256": confirmation_context.get(
                    "confirmation_fixture_manifest_sha256"
                ),
            }
        )
    return report


def _body(
    model: str,
    source: str,
    response_id: str,
    *,
    system_fingerprint: str | None = None,
) -> bytes:
    payload: dict[str, object] = {
        "id": response_id,
        "model": model,
        "choices": [
            {
                "message": {"role": "assistant", "content": source},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
    }
    if system_fingerprint is not None:
        payload["system_fingerprint"] = system_fingerprint
    return json.dumps(payload).encode("utf-8")


class FakeTransport:
    def __init__(self) -> None:
        self.calls = 0

    def post(self, *, url, headers, payload, timeout_sec):
        self.calls += 1
        return api.HttpResult(
            status_code=200,
            headers={"x-request-id": str(self.calls)},
            body=_body(
                str(payload["model"]),
                "PASS_SHARED",
                f"response-{self.calls}",
                system_fingerprint=f"fp-{payload['model']}",
            ),
        )


def _provider_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for provider_id, base_url, model, env_name in (
        ("deepseek_official", "https://api.deepseek.com", "deepseek-v4-pro", "DEEPSEEK_API_KEY"),
        (
            "qwen_official",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen3-coder-plus-2025-09-23",
            "DASHSCOPE_API_KEY",
        ),
    ):
        row: dict[str, object] = {
            "provider_id": provider_id,
            "base_url": base_url,
            "model": model,
            "api_key_env": [env_name],
            "max_tokens": 4096,
            "temperature": 0.2,
            "top_p": 0.95,
            "timeout_sec": 30,
            "accepted_response_models": [model],
            "status": "frozen_for_execution",
        }
        provisional = {
            "providers": [row],
        }
        config = api.provider_config(provisional, provider_id)
        row["provider_configuration_sha256"] = config.identity_sha256
        rows.append(row)
    return rows


def _pilot_summary(path: Path, provider_row: dict[str, object]) -> dict[str, object]:
    config = api.provider_config({"providers": [provider_row]}, str(provider_row["provider_id"]))
    model_root = path.parent
    pilot_root = model_root
    for _part in Path(api._model_identity(config)).parts:
        pilot_root = pilot_root.parent
    block = q3.Block(sequence=1, task_id=api.PILOT_TASK["id"], replicate=1, order=q3.ONE_SHOT_ARMS)
    transport = FakeTransport()
    api_key = f"PILOT-{config.provider_id}-KEY-NOT-FOR-DISK"
    key_name = config.api_key_env[0]
    one_shot = api.run_one_shot_blocks(
        blocks=[block],
        tasks=[api.PILOT_TASK],
        output_root=pilot_root,
        config=config,
        api_key=api_key,
        api_key_env_used=key_name,
        transport=transport,
        evaluator=_report,
    )
    repair = api.run_repair_blocks(
        blocks=[block],
        tasks=[api.PILOT_TASK],
        output_root=pilot_root,
        config=config,
        api_key=api_key,
        api_key_env_used=key_name,
        transport=transport,
        evaluator=_report,
    )
    generic = api.run_pilot_generic_confirmation(
        blocks=[block],
        output_root=pilot_root,
        config=config,
        api_key=api_key,
        experiment_bindings={"excluded_test_fixture": "true"},
        evaluator=_report,
    )
    ledger = api._http_attempt_ledger(model_root)
    payload: dict[str, object] = {
        "artifact_type": "q3_official_api_excluded_pilot_summary",
        "schema_version": 1,
        "status": "completed_excluded",
        "execution_completed": True,
        "pilot_readiness_passed": True,
        "pilot_readiness_errors": [],
        "formal_unlock_allowed": False,
        "included_in_confirmatory_denominator": False,
        "provider_configuration": config.identity_payload,
        "provider_configuration_sha256": config.identity_sha256,
        "pilot_task": api.PILOT_TASK,
        "one_shot_rows": one_shot,
        "repair_rows": repair,
        "pilot_generic_confirmation_scope": api.PILOT_GENERIC_CONFIRMATION_SCOPE,
        "pilot_generic_confirmation_rows": generic,
        "amendment_file_sha256_at_pilot": "a" * 64,
        "runner_file_sha256": q3._sha256_file(ADAPTER),
        "http_attempt_ledger": ledger,
        "evidence_manifest": api._evidence_manifest(model_root, excluded={path}),
    }
    payload["summary_sha256"] = q3._stable_hash(payload)
    _write_json(path, payload)
    return payload


def _catalog_authorization(path: Path) -> dict[str, object]:
    payload: dict[str, object] = {
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "amendment_id": formal.CATALOG_AUTHORIZATION_AMENDMENT_ID,
        "recorded_at_utc": "2026-07-18T23:59:59Z",
        "authorization_scope": {
            "authenticated_catalog_observation_calls_allowed": True,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
        },
        "execution_freeze_gate": {
            "formal_model_generation_allowed": False,
        },
    }
    payload["amendment_sha256"] = q3._stable_hash(payload)
    _write_json(path, payload)
    return payload


def _catalog_payload(
    provider_id: str,
    model: str,
    *,
    authorization_path: Path,
    collector_path: Path = formal.DEFAULT_CATALOG_COLLECTOR,
    observation_purpose: str = formal.CATALOG_OBSERVATION_PURPOSE,
    request_started_at_utc: str = "2026-07-19T00:00:00.000+00:00",
    request_finished_at_utc: str = "2026-07-19T00:00:01.000+00:00",
    authorization_recorded_at_field: str = "recorded_at_utc",
    post_campaign_binding: Mapping[str, object] | None = None,
    response_date_header: str | None = None,
) -> dict[str, object]:
    provider_fields = {
        "qwen_official": (
            "Alibaba Cloud DashScope",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/models",
            "DASHSCOPE_API_KEY",
        ),
        "deepseek_official": (
            "DeepSeek",
            "https://api.deepseek.com/models",
            "DEEPSEEK_API_KEY",
        ),
    }
    try:
        organization, endpoint, environment_name = provider_fields[provider_id]
    except KeyError as exc:
        raise AssertionError(f"unsupported fixture provider: {provider_id}") from exc
    authorization = json.loads(authorization_path.read_text(encoding="utf-8"))
    response_date = response_date_header
    if response_date is None:
        parsed_response_date = datetime.fromisoformat(
            request_finished_at_utc.replace("Z", "+00:00")
        ).astimezone(timezone.utc)
        response_date = format_datetime(parsed_response_date, usegmt=True)
    payload: dict[str, object] = {
        "artifact_type": "q3_official_provider_catalog_manifest",
        "schema_version": 1,
        "provider_id": provider_id,
        "provider_organization": organization,
        "official_endpoint": endpoint,
        "request_method": "GET",
        "request_started_at_utc": request_started_at_utc,
        "request_finished_at_utc": request_finished_at_utc,
        "observed_at_utc": request_finished_at_utc,
        "elapsed_ms": 1000,
        "http_status": 200,
        "content_type": "application/json; charset=utf-8",
        "response_date_header": response_date,
        "response_body_bytes": 128,
        "response_body_size_limit_bytes": 2_000_000,
        "decoded_response_body_sha256": "b" * 64,
        "response_body_retained": False,
        "credential_environment_variable": environment_name,
        "credential_value_retained": False,
        "authorization_header_retained": False,
        "raw_request_or_response_headers_retained": False,
        "generation_performed_by_catalog_request": False,
        "retry_count": 0,
        "selected_request_model": model,
        "selected_request_model_observed": True,
        "catalog_refresh_after_excluded_pilots": True,
        "selection_changed_by_refresh": False,
        "selection_rule": "Retain the model identifier frozen before the excluded pilots.",
        "formal_identity_limit": "The catalog binds a request identifier, not provider weights.",
        "observation_purpose": observation_purpose,
        "pagination_complete": True,
        "authorization_amendment": {
            "amendment_id": authorization["amendment_id"],
            "path": str(authorization_path.resolve()),
            "file_sha256": q3._sha256_file(authorization_path),
            "self_sha256": authorization["amendment_sha256"],
            "recorded_at_utc": authorization[authorization_recorded_at_field],
        },
        "collector_file_sha256": q3._sha256_file(collector_path),
    }
    if provider_id == "qwen_official":
        payload.update(
            {
                "code_model_ids_observed": [model],
                "selection_made_before_generation_pilot": True,
            }
        )
    elif provider_id == "deepseek_official":
        payload.update(
            {
                "models_observed": [
                    {"id": model, "object": "model", "owned_by": "deepseek"}
                ],
                "selection_made_before_any_deepseek_generation": True,
            }
        )
    else:
        raise AssertionError(f"unsupported fixture provider: {provider_id}")
    if post_campaign_binding is not None:
        payload["post_campaign_binding"] = dict(post_campaign_binding)
    payload["manifest_sha256"] = q3._stable_hash(payload)
    return payload


def _catalog(
    path: Path,
    provider_id: str,
    model: str,
    *,
    authorization_path: Path,
) -> None:
    payload = _catalog_payload(
        provider_id,
        model,
        authorization_path=authorization_path,
    )
    _write_json(path, payload)


def _post_campaign_catalogs(
    context: formal.FormalContext,
    output_root: Path,
    *,
    model_overrides: Mapping[str, str] | None = None,
) -> dict[str, Path]:
    overrides = dict(model_overrides or {})
    post_campaign_binding = formal._post_campaign_binding(output_root)
    global_last_attempt = datetime.fromisoformat(
        str(post_campaign_binding["global_last_attempt_finished_at_utc"]).replace(
            "Z", "+00:00"
        )
    )
    paths: dict[str, Path] = {}
    formal_execution = context.amendment["formal_execution"]
    frozen_paths = {
        str(row["provider_id"]): Path(str(row["path"])).resolve()
        for row in formal_execution["post_campaign_catalog_bindings"]
    }
    for config in context.configs:
        started_at = global_last_attempt + timedelta(seconds=1)
        finished_at = started_at + timedelta(seconds=1)
        path = frozen_paths[config.provider_id]
        payload = _catalog_payload(
            config.provider_id,
            overrides.get(config.provider_id, config.model),
            authorization_path=context.amendment_path,
            observation_purpose=formal.POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE,
            request_started_at_utc=started_at.isoformat(timespec="milliseconds"),
            request_finished_at_utc=finished_at.isoformat(timespec="milliseconds"),
            authorization_recorded_at_field="frozen_at_utc",
            post_campaign_binding=post_campaign_binding,
        )
        _write_json(path, payload)
        paths[config.provider_id] = path
    return paths


def _minimal_post_campaign_state(
    context: formal.FormalContext,
    output_root: Path,
    *,
    finished_by_provider: Mapping[str, datetime],
) -> dict[str, datetime]:
    manifest = formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    manifest_path = output_root / "campaign_manifest.json"
    for filename, artifact_type in (
        ("one_shot_stage.json", "q3_official_api_one_shot_stage"),
        ("repair_stage.json", "q3_official_api_repair_stage"),
        ("generation_stage.json", "q3_official_api_generation_stage"),
    ):
        _write_json(
            output_root / filename,
            formal._stage_payload(artifact_type, [], manifest_path),
        )
    request_after: dict[str, datetime] = {}
    for config in context.configs:
        finished = finished_by_provider[config.provider_id].astimezone(timezone.utc)
        started = finished - timedelta(seconds=1)
        attempt_dir = (
            output_root
            / "minimal"
            / config.provider_id
            / "attempts"
            / "a01"
        )
        _write_json(
            attempt_dir / "request.json",
            {
                "artifact_type": "q3_official_api_request",
                "schema_version": 1,
                "provider_configuration": config.identity_payload,
            },
        )
        _write_json(
            attempt_dir / "attempt.json",
            {
                "artifact_type": "q3_official_api_attempt",
                "schema_version": 1,
                "provider_id": config.provider_id,
                "started_at_utc": started.isoformat(timespec="milliseconds"),
                "finished_at_utc": finished.isoformat(timespec="milliseconds"),
            },
        )
        request_after[config.provider_id] = finished
    assert manifest["campaign_manifest_sha256"]
    return request_after


def _preregistration_fixture(
    tmp_path: Path,
    sources: Mapping[str, tuple[Path, str]],
) -> dict[str, Path]:
    source_root = tmp_path / "preregistration-source"
    entries: list[preregistration.EntrySpec] = []
    for entry_id, (source_path, transform) in sorted(
        sources.items(), key=lambda item: item[0].casefold()
    ):
        suffix = source_path.suffix if source_path.suffix else ".bin"
        relative = f"frozen/{entry_id}{suffix}"
        staged = source_root / Path(relative)
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, staged)
        entries.append(
            preregistration.EntrySpec(
                entry_id=entry_id,
                source_path=relative,
                archive_path=relative,
                transform=transform,
            )
        )
    archive_path = tmp_path / "prerequisites" / "preregistration-bundle.zip"
    record_path = tmp_path / "prerequisites" / "preregistration_bundle.json"
    record = preregistration.build_bundle(
        source_root=source_root,
        entries=tuple(entries),
        archive_path=archive_path,
        record_path=record_path,
    )
    verification = preregistration.verify_bundle(
        archive_path=archive_path,
        record_path=record_path,
    )
    downloaded_path = (
        tmp_path / "prerequisites" / "external-preregistration-redownload.zip"
    )
    shutil.copyfile(archive_path, downloaded_path)
    metadata_path = (
        tmp_path / "prerequisites" / "external-preregistration-metadata.json"
    )
    _write_json(
        metadata_path,
        {
            "data": {
                "type": "registrations",
                "id": "abc12",
                "attributes": {
                    "date_registered": "2026-07-19T12:00:00Z",
                    "withdrawn": False,
                },
            }
        },
    )
    receipt: dict[str, object] = {
        "artifact_type": "q3_external_preregistration_receipt",
        "schema_version": 1,
        "service": "osf",
        "record_kind": "osf_registration",
        "record_status": "registered",
        "record_id": "abc12",
        "registered_at_utc": "2026-07-19T12:00:00Z",
        "public_record_url": "https://osf.io/abc12/",
        "metadata_url": "https://api.osf.io/v2/registrations/abc12/",
        "archive_download_url": "https://osf.io/abc12/files/osfstorage/preregistration-bundle.zip",
        "registration_metadata_sha256": q3._sha256_file(metadata_path),
        "bundle_binding": {
            "archive_sha256": verification["archive_sha256"],
            "archive_size_bytes": verification["archive_size_bytes"],
            "manifest_sha256": verification["manifest_sha256"],
            "manifest_entry_sha256": verification["manifest_entry_sha256"],
            "design_fingerprint_sha256": verification["design_fingerprint_sha256"],
            "bundle_record_sha256": record["bundle_record_sha256"],
        },
    }
    receipt["receipt_sha256"] = q3._stable_hash(receipt)
    receipt_path = tmp_path / "prerequisites" / "external_preregistration.json"
    _write_json(receipt_path, receipt)
    return {
        "external_preregistration": receipt_path,
        "preregistration_archive": archive_path,
        "external_preregistration_metadata": metadata_path,
        "external_preregistration_redownload": downloaded_path,
        "preregistration_bundle": record_path,
    }


def _reviewer_commitment(index: int, *, design_fingerprint_sha256: str) -> dict[str, object]:
    def fixture_hash(label: str) -> str:
        return hashlib.sha256(
            f"offline-formal-test:{label}".encode("utf-8")
        ).hexdigest()

    return blinded_review.build_reviewer_commitment(
        f"offline-test-reviewer-{index}",
        identity_commitment_sha256=fixture_hash(f"identity-{index}"),
        public_key_fingerprint_sha256=fixture_hash(f"public-key-{index}"),
        python_qualification=(
            "Synthetic Python qualification used only by the offline formal-runner test."
        ),
        quantitative_strategy_qualification=(
            "Synthetic quantitative-strategy qualification used only by the offline "
            "formal-runner test."
        ),
        not_manuscript_author=True,
        no_study_development_contribution=True,
        no_conflict_of_interest=True,
        design_fingerprint_sha256=design_fingerprint_sha256,
        task_corpus_file_sha256=q3._sha256_file(TASKS),
        rubric_file_sha256=q3._sha256_file(RUBRIC),
        blinded_review_runner_file_sha256=q3._sha256_file(
            formal.DEFAULT_BLINDED_REVIEW_RUNNER
        ),
        review_packet_not_accessed_before_commitment=True,
        independent_first_pass=True,
        discussion_before_first_pass_prohibited=True,
        signed_at_utc=f"2026-07-19T12:30:0{index}Z",
    )


def _fixture_context(
    tmp_path: Path,
) -> tuple[formal.FormalContext, Path, dict[str, Path]]:
    _protocol, tasks = q3.load_frozen_design(protocol_path=PROTOCOL, tasks_path=TASKS)
    schedule_path = tmp_path / "schedule.json"

    providers = _provider_rows()
    pilot_bindings: list[dict[str, object]] = []
    for row in providers:
        provider_id = str(row["provider_id"])
        config = api.provider_config({"providers": [row]}, provider_id)
        pilot_path = tmp_path / "pilots" / provider_id / api._model_identity(config) / "pilot_summary.json"
        summary = _pilot_summary(pilot_path, row)
        summary["runner_file_sha256"] = hashlib.sha256(
            f"historical-pilot-runner:{provider_id}".encode("utf-8")
        ).hexdigest()
        if provider_id == "qwen_official":
            historical_configuration = dict(summary["provider_configuration"])
            historical_configuration["api_key_env"] = ["QWEN_API_KEY"]
            summary["provider_configuration"] = historical_configuration
            summary["provider_configuration_sha256"] = q3._stable_hash(
                historical_configuration
            )
        summary.pop("summary_sha256")
        summary["summary_sha256"] = q3._stable_hash(summary)
        _write_json(pilot_path, summary)
        pilot_bindings.append(
            {
                "provider_id": provider_id,
                "path": str(pilot_path.resolve()),
                "sha256": q3._sha256_file(pilot_path),
                "summary_sha256": summary["summary_sha256"],
                "provider_configuration_sha256": summary[
                    "provider_configuration_sha256"
                ],
                "runner_file_sha256": summary["runner_file_sha256"],
                "amendment_file_sha256_at_pilot": summary[
                    "amendment_file_sha256_at_pilot"
                ],
            }
        )

    deepseek_catalog = tmp_path / "catalogs" / "deepseek_catalog.json"
    qwen_catalog = tmp_path / "catalogs" / "qwen_catalog.json"
    catalog_authorization = tmp_path / "prerequisites" / "a002k.json"
    _catalog_authorization(catalog_authorization)
    _catalog(
        deepseek_catalog,
        "deepseek_official",
        "deepseek-v4-pro",
        authorization_path=catalog_authorization,
    )
    _catalog(
        qwen_catalog,
        "qwen_official",
        "qwen3-coder-plus-2025-09-23",
        authorization_path=catalog_authorization,
    )
    frozen_source_paths: dict[str, Path] = {
        "pilot_freeze_amendment": catalog_authorization,
        "protocol": PROTOCOL,
        "tasks": TASKS,
        "oracle_manifest": ORACLE,
        "analysis_plan": ANALYSIS,
        "analysis_addendum": ANALYSIS_ADDENDUM,
        "semantic_rubric": RUBRIC,
        "official_api_adapter": ADAPTER,
        "official_api_adapter_tests": formal.DEFAULT_ADAPTER_TESTS,
        "runtime_oracle": RUNTIME_ORACLE,
        "runtime_oracle_tests": formal.DEFAULT_RUNTIME_ORACLE_TESTS,
        "formal_runner": FORMAL_RUNNER,
        "formal_runner_tests": formal.DEFAULT_FORMAL_RUNNER_TESTS,
        "analysis_runner": formal.DEFAULT_ANALYSIS_RUNNER,
        "analysis_runner_tests": formal.DEFAULT_ANALYSIS_RUNNER_TESTS,
        "blinded_review_runner": formal.DEFAULT_BLINDED_REVIEW_RUNNER,
        "blinded_review_runner_tests": formal.DEFAULT_BLINDED_REVIEW_RUNNER_TESTS,
        "local_model_adapter": formal.DEFAULT_LOCAL_MODEL_ADAPTER,
        "local_model_adapter_tests": formal.DEFAULT_LOCAL_MODEL_ADAPTER_TESTS,
        "preregistration_runner": formal.DEFAULT_PREREGISTRATION_RUNNER,
        "preregistration_runner_tests": formal.DEFAULT_PREREGISTRATION_RUNNER_TESTS,
        "catalog_collector": formal.DEFAULT_CATALOG_COLLECTOR,
        "catalog_collector_tests": formal.DEFAULT_CATALOG_COLLECTOR_TESTS,
        "qwen_catalog": qwen_catalog,
        "deepseek_catalog": deepseek_catalog,
        "schedule_generator": Path(q3.__file__).resolve(),
    }
    preregistration_sources = {
        binding_id: (frozen_source_paths[binding_id], transform)
        for binding_id, transform in formal.PREREGISTERED_BINDING_TRANSFORMS.items()
    }
    for pilot_binding in pilot_bindings:
        provider_id = str(pilot_binding["provider_id"])
        preregistration_sources[f"excluded_pilot_{provider_id}"] = (
            Path(str(pilot_binding["path"])),
            "pilot_summary_public",
        )
    preregistration_paths = _preregistration_fixture(
        tmp_path,
        preregistration_sources,
    )
    prerequisite_paths: dict[str, Path] = {
        "pilot_freeze_amendment": catalog_authorization,
        "deepseek_catalog": deepseek_catalog,
        "qwen_catalog": qwen_catalog,
        **preregistration_paths,
    }
    preregistration_record = json.loads(
        preregistration_paths["preregistration_bundle"].read_text(encoding="utf-8")
    )
    for index, binding_id in enumerate(
        (
            "independent_reviewer_commitment_1",
            "independent_reviewer_commitment_2",
        ),
        start=1,
    ):
        path = tmp_path / "prerequisites" / f"{binding_id}.json"
        blinded_review._immutable_write(
            path,
            _reviewer_commitment(
                index,
                design_fingerprint_sha256=str(
                    preregistration_record["design_fingerprint_sha256"]
                ),
            ),
        )
        prerequisite_paths[binding_id] = path
    commitment_path = (
        tmp_path / "prerequisites" / "hidden_fixture_custodian_commitment.json"
    )
    confirmation_materials = {
        "confirmation_runner_file_sha256": commitment_path.parent / "confirmation_runner.py",
        "confirmation_generator_file_sha256": commitment_path.parent / "confirmation_generator.py",
        "confirmation_fixture_manifest_sha256": commitment_path.parent / "confirmation_fixture_manifest.json",
    }
    for field, material_path in confirmation_materials.items():
        _write_json(
            material_path,
            {"artifact_type": f"test_{field}", "schema_version": 1},
        )
    sealed_package_path = commitment_path.parent / "hidden_fixture_sealed_package.bin"
    _write_json(
        sealed_package_path,
        {"artifact_type": "test_encrypted_hidden_fixture_package", "schema_version": 1},
    )
    fixture_manifest_path = confirmation_materials[
        "confirmation_fixture_manifest_sha256"
    ]
    unsigned_commitment: dict[str, object] = {
        "artifact_type": "q3_hidden_fixture_custodian_commitment",
        "schema_version": 2,
        "status": "frozen_before_formal_generation",
        "custodian_id_sha256": "b" * 64,
        "identity_commitment_sha256": hashlib.sha256(
            b"offline-formal-custodian-identity"
        ).hexdigest(),
        "independent_of_manuscript_authors_and_system_developers": True,
        "independent_of_semantic_reviewers": True,
        "no_conflict_of_interest": True,
        "design_fingerprint_sha256": str(
            preregistration_record["design_fingerprint_sha256"]
        ),
        "fixture_salted_commitment_sha256": hashlib.sha256(
            TEST_FIXTURE_COMMITMENT_SALT
            + b"\x00"
            + fixture_manifest_path.read_bytes()
        ).hexdigest(),
        "sealed_confirmation_package_sha256": q3._sha256_file(
            sealed_package_path
        ),
        **{
            field: q3._sha256_file(material_path)
            for field, material_path in confirmation_materials.items()
        },
        "release_conditions": dict(formal.CUSTODIAN_RELEASE_CONDITIONS),
        "post_release_generation_prohibited": True,
        "fixture_payload_released_before_terminal_index": False,
        "prepared_at_utc": "2026-07-19T12:30:00Z",
    }
    commitment = _signed_custodian_commitment(unsigned_commitment)
    blinded_review._immutable_write(commitment_path, commitment)
    prerequisite_paths["hidden_fixture_custodian_commitment"] = commitment_path
    prerequisite_paths["hidden_fixture_sealed_package"] = sealed_package_path

    binding_paths = {
        "protocol": _binding(PROTOCOL),
        "tasks": _binding(TASKS),
        "oracle_manifest": _binding(ORACLE),
        "analysis_plan": _binding(ANALYSIS),
        "analysis_addendum": _binding(ANALYSIS_ADDENDUM),
        "semantic_rubric": _binding(RUBRIC),
        "official_api_adapter": _binding(ADAPTER),
        "runtime_oracle": _binding(RUNTIME_ORACLE),
        "formal_runner": _binding(FORMAL_RUNNER),
        "schedule_generator": _binding(Path(q3.__file__).resolve()),
    }
    all_paths: dict[str, Path] = {
        "pilot_freeze_amendment": catalog_authorization,
        "official_api_adapter_tests": formal.DEFAULT_ADAPTER_TESTS,
        "runtime_oracle_tests": formal.DEFAULT_RUNTIME_ORACLE_TESTS,
        "formal_runner_tests": formal.DEFAULT_FORMAL_RUNNER_TESTS,
        "analysis_runner": formal.DEFAULT_ANALYSIS_RUNNER,
        "analysis_runner_tests": formal.DEFAULT_ANALYSIS_RUNNER_TESTS,
        "blinded_review_runner": formal.DEFAULT_BLINDED_REVIEW_RUNNER,
        "blinded_review_runner_tests": formal.DEFAULT_BLINDED_REVIEW_RUNNER_TESTS,
        "local_model_adapter": formal.DEFAULT_LOCAL_MODEL_ADAPTER,
        "local_model_adapter_tests": formal.DEFAULT_LOCAL_MODEL_ADAPTER_TESTS,
        "preregistration_runner": formal.DEFAULT_PREREGISTRATION_RUNNER,
        "preregistration_runner_tests": formal.DEFAULT_PREREGISTRATION_RUNNER_TESTS,
        "catalog_collector": formal.DEFAULT_CATALOG_COLLECTOR,
        "catalog_collector_tests": formal.DEFAULT_CATALOG_COLLECTOR_TESTS,
        **prerequisite_paths,
    }
    for binding_id, path in all_paths.items():
        binding_paths[binding_id] = _binding(path)
    amendment: dict[str, object] = {
        "amendment_id": "Q3-A003-offline-test-fixture",
        "artifact_type": "q3_official_api_protocol_amendment",
        "schema_version": 1,
        "status": "frozen_for_execution",
        "frozen_at_utc": TEST_A003_FROZEN_AT_UTC,
        "amends": {
            "pilot_freeze_amendment": {
                "path": str(catalog_authorization.resolve()),
                "file_sha256": q3._sha256_file(catalog_authorization),
                "preserved_byte_for_byte": True,
            }
        },
        "authorization_scope": {
            "official_api_calls_authorized": True,
            "formal_api_experiment_authorized": True,
            "formal_generation_authorized": True,
            "post_campaign_catalog_observation_authorized": True,
        },
        "execution_freeze_gate": {
            "formal_gate": True,
            "formal_model_generation_allowed": True,
            "ready_for_schedule": True,
            "ready_for_execution": True,
            "external_preregistration_verified": True,
            "hidden_fixture_custodian_commitment_frozen": True,
            "independent_reviewer_commitments_frozen": True,
            "formal_analysis_implementation_frozen": True,
            "provider_catalogs_frozen": True,
            "blocking_fields": [],
        },
        "providers": providers,
        "formal_execution": {
            "status": "frozen_for_execution",
            "formal_outcomes_observed_before_freeze": False,
            "schedule_frozen_before_generation": True,
            "provider_identity_gate": dict(
                formal.POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
            ),
            "post_campaign_catalog_bindings": [
                {
                    "provider_id": provider_id,
                    "path": str(
                        (
                            tmp_path
                            / "post-campaign-catalogs"
                            / f"{provider_id}.json"
                        ).resolve()
                    ),
                    "artifact_existed_at_a003_freeze": False,
                }
                for provider_id in formal.REQUIRED_PROVIDER_IDS
            ],
            "schedule_derivation": {
                "status": "frozen_for_post_a003_derivation",
                "path": str(schedule_path.resolve()),
                "seed": formal.FORMAL_SCHEDULE_SEED,
                "generator_symbol": formal.SCHEDULE_GENERATOR_SYMBOL,
                "generator_file_sha256": q3._sha256_file(Path(q3.__file__).resolve()),
                "amendment_binding": "a003_file_sha256",
                "block_count": 120,
                "one_shot_cell_count": 240,
                "schedule_file_prebound": False,
            },
            "provider_ids": list(formal.REQUIRED_PROVIDER_IDS),
            "bindings": binding_paths,
            "excluded_pilot_bindings": pilot_bindings,
            "budget": dict(formal.EXPECTED_BUDGET),
        },
    }
    amendment["amendment_sha256"] = q3._stable_hash(amendment)
    amendment_path = tmp_path / "amendment.json"
    _write_json(amendment_path, amendment)
    blocks = q3.generate_counterbalanced_schedule(
        tasks,
        replicates=2,
        seed=formal.FORMAL_SCHEDULE_SEED,
    )
    schedule = q3.schedule_payload(
        protocol_path=PROTOCOL,
        amendment_path=amendment_path,
        tasks_path=TASKS,
        blocks=blocks,
        seed=formal.FORMAL_SCHEDULE_SEED,
    )
    _write_json(schedule_path, schedule)
    context = formal.load_formal_context(
        amendment_path=amendment_path,
        schedule_path=schedule_path,
        protocol_path=PROTOCOL,
        tasks_path=TASKS,
        oracle_path=ORACLE,
        analysis_path=ANALYSIS,
        analysis_addendum_path=ANALYSIS_ADDENDUM,
        rubric_path=RUBRIC,
        adapter_path=ADAPTER,
        runtime_oracle_path=RUNTIME_ORACLE,
        formal_runner_path=FORMAL_RUNNER,
        binding_paths=prerequisite_paths,
    )
    return context, amendment_path, prerequisite_paths


class MixedTransport:
    def __init__(self) -> None:
        self.calls = 0
        self.prompt_attempts: dict[str, int] = {}
        self.prompt_kinds: dict[str, tuple[str, int]] = {}
        self.interface_count = 0
        self.contract_count = 0
        self.call_kinds: list[str] = []

    def post(
        self,
        *,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout_sec: int,
    ) -> api.HttpResult:
        del url, headers, timeout_sec
        self.calls += 1
        prompt = str(payload["messages"][-1]["content"])
        attempt = self.prompt_attempts.get(prompt, 0) + 1
        self.prompt_attempts[prompt] = attempt
        if prompt not in self.prompt_kinds:
            if "Repair number: 1" in prompt:
                self.prompt_kinds[prompt] = ("repair_1", 0)
            elif "Repair number: 2" in prompt:
                self.prompt_kinds[prompt] = ("repair_2", 0)
            elif "Follow this full authoring contract" in prompt:
                self.contract_count += 1
                self.prompt_kinds[prompt] = ("contract", self.contract_count)
            else:
                self.interface_count += 1
                self.prompt_kinds[prompt] = ("interface", self.interface_count)
        kind, ordinal = self.prompt_kinds[prompt]
        self.call_kinds.append(kind)
        if kind == "interface" and ordinal == 1 and attempt == 1:
            return api.HttpResult(
                status_code=503,
                headers={"retry-after": "0", "x-request-id": f"retry-{self.calls}"},
                body=b"service unavailable",
            )
        if kind == "contract" and ordinal == 1:
            source = "FAIL_TWO"
        elif kind == "contract" and ordinal == 2:
            source = "FAIL_ONE"
        elif kind == "repair_1" and "FAIL_TWO" in prompt:
            source = "FAIL_AFTER_REPAIR_1"
        elif kind == "repair_1":
            source = "PASS_REPAIR_1"
        elif kind == "repair_2":
            source = "PASS_REPAIR_2"
        else:
            source = "PASS_SHARED"
        return api.HttpResult(
            status_code=200,
            headers={"x-request-id": str(self.calls)},
            body=_body(
                str(payload["model"]),
                source,
                f"response-{self.calls}",
                system_fingerprint=f"fp-{payload['model']}",
            ),
        )


def _write_custodian_release(
    context: formal.FormalContext,
    output_root: Path,
    terminal_index: Mapping[str, Any],
) -> Path:
    payload = formal._custodian_release_fixed(context, output_root, terminal_index)
    commitment_dir = formal._binding_path(
        context.bindings["hidden_fixture_custodian_commitment"]
    ).parent
    payload.update(
        {
            "confirmation_runner_path": str(
                (commitment_dir / "confirmation_runner.py").resolve()
            ),
            "confirmation_generator_path": str(
                (commitment_dir / "confirmation_generator.py").resolve()
            ),
            "confirmation_fixture_manifest_path": str(
                (commitment_dir / "confirmation_fixture_manifest.json").resolve()
            ),
            "fixture_commitment_salt_base64url": _base64url(
                TEST_FIXTURE_COMMITMENT_SALT
            ),
        }
    )
    payload["released_at_utc"] = formal._utc_now()
    payload = formal._with_self_hash(payload, "release_sha256")
    path = output_root / "custodian_release.json"
    _write_json(path, payload)
    return path


def _credentials(context: formal.FormalContext) -> dict[str, formal.Credential]:
    return {
        config.provider_id: formal.Credential(
            api_key=f"CREDENTIAL-{config.provider_id.upper()}-NOT-FOR-DISK",
            environment_name=config.api_key_env[0],
        )
        for config in context.configs
    }


@pytest.mark.parametrize(
    ("provider_id", "case"),
    (
        ("qwen_official", "endpoint"),
        ("qwen_official", "method"),
        ("qwen_official", "numeric_type_smuggling"),
        ("qwen_official", "body_hash_format"),
        ("qwen_official", "non_utc_start"),
        ("qwen_official", "time_reversal"),
        ("qwen_official", "malformed_response_date"),
        ("qwen_official", "stale_response_date"),
        ("qwen_official", "response_retained"),
        ("qwen_official", "generation_performed"),
        ("qwen_official", "selected_not_observed"),
        ("qwen_official", "selected_model_alias"),
        ("qwen_official", "duplicate_models"),
        ("qwen_official", "unsorted_models"),
        ("deepseek_official", "duplicate_models"),
        ("deepseek_official", "unsorted_models"),
        ("deepseek_official", "provider_model_projection"),
    ),
)
def test_formal_catalog_binding_rejects_rehashed_semantic_tampering(
    tmp_path: Path,
    provider_id: str,
    case: str,
) -> None:
    provider_row = next(
        row for row in _provider_rows() if row["provider_id"] == provider_id
    )
    config = api.provider_config({"providers": [provider_row]}, provider_id)
    authorization_path = tmp_path / "a002k.json"
    _catalog_authorization(authorization_path)
    payload = _catalog_payload(
        provider_id,
        config.model,
        authorization_path=authorization_path,
    )
    if case == "endpoint":
        payload["official_endpoint"] = "https://example.invalid/models"
    elif case == "method":
        payload["request_method"] = "POST"
    elif case == "numeric_type_smuggling":
        payload["retry_count"] = 0.0
    elif case == "body_hash_format":
        payload["decoded_response_body_sha256"] = "B" * 64
    elif case == "non_utc_start":
        payload["request_started_at_utc"] = "2026-07-19T08:00:00+08:00"
    elif case == "time_reversal":
        payload["request_started_at_utc"] = "2026-07-19T00:00:02Z"
    elif case == "malformed_response_date":
        payload["response_date_header"] = "not-an-http-date"
    elif case == "stale_response_date":
        payload["response_date_header"] = "Sat, 18 Jul 2026 00:00:01 GMT"
    elif case == "response_retained":
        payload["response_body_retained"] = True
    elif case == "generation_performed":
        payload["generation_performed_by_catalog_request"] = True
    elif case == "selected_not_observed":
        payload["selected_request_model_observed"] = False
    elif case == "selected_model_alias":
        payload["selected_request_model"] = f"{config.model}-alias"
    elif case in {"duplicate_models", "unsorted_models"}:
        if provider_id == "qwen_official":
            other = "zz-test-coder"
            payload["code_model_ids_observed"] = (
                [config.model, config.model]
                if case == "duplicate_models"
                else [other, config.model]
            )
        else:
            selected = {"id": config.model, "object": "model"}
            other = {"id": "zz-test-model", "object": "model"}
            payload["models_observed"] = (
                [selected, selected]
                if case == "duplicate_models"
                else [other, selected]
            )
    elif case == "provider_model_projection":
        payload["code_model_ids_observed"] = [config.model]
        payload.pop("models_observed")
    else:
        raise AssertionError(f"unsupported catalog attack case: {case}")
    payload.pop("manifest_sha256")
    payload["manifest_sha256"] = q3._stable_hash(payload)
    catalog_path = tmp_path / f"{provider_id}.json"
    _write_json(catalog_path, payload)
    binding_id = (
        "qwen_catalog" if provider_id == "qwen_official" else "deepseek_catalog"
    )

    with pytest.raises(formal.FormalCampaignError, match="provider catalog"):
        formal._validate_catalog_bindings(
            (config,),
            {
                binding_id: {
                    "path": str(catalog_path.resolve()),
                    "sha256": q3._sha256_file(catalog_path),
                },
                "pilot_freeze_amendment": {
                    "path": str(authorization_path.resolve()),
                    "sha256": q3._sha256_file(authorization_path),
                },
                "catalog_collector": {
                    "path": str(formal.DEFAULT_CATALOG_COLLECTOR.resolve()),
                    "sha256": q3._sha256_file(formal.DEFAULT_CATALOG_COLLECTOR),
                },
            },
        )


def test_catalog_file_hash_and_parser_use_the_same_bytes(tmp_path: Path) -> None:
    provider_row = next(
        row for row in _provider_rows() if row["provider_id"] == "qwen_official"
    )
    config = api.provider_config(
        {"providers": [provider_row]},
        "qwen_official",
    )
    authorization_path = tmp_path / "a002k.json"
    _catalog_authorization(authorization_path)
    catalog_path = tmp_path / "qwen.json"
    payload = _catalog_payload(
        config.provider_id,
        config.model,
        authorization_path=authorization_path,
    )
    _write_json(catalog_path, payload)
    frozen_file_sha256 = q3._sha256_file(catalog_path)
    payload["selection_rule"] = "replaced after the file digest was captured"
    payload.pop("manifest_sha256")
    payload["manifest_sha256"] = q3._stable_hash(payload)
    _write_json(catalog_path, payload)

    with pytest.raises(formal.FormalCampaignError, match="file SHA-256 binding"):
        formal._validate_catalog_bindings(
            (config,),
            {
                "qwen_catalog": {
                    "path": str(catalog_path.resolve()),
                    "sha256": frozen_file_sha256,
                },
                "pilot_freeze_amendment": {
                    "path": str(authorization_path.resolve()),
                    "sha256": q3._sha256_file(authorization_path),
                },
                "catalog_collector": {
                    "path": str(formal.DEFAULT_CATALOG_COLLECTOR.resolve()),
                    "sha256": q3._sha256_file(formal.DEFAULT_CATALOG_COLLECTOR),
                },
            },
        )


def test_retained_deepseek_fresh_catalog_validates_after_collector_evolves() -> None:
    provider_row = next(
        row for row in _provider_rows() if row["provider_id"] == "deepseek_official"
    )
    config = api.provider_config({"providers": [provider_row]}, "deepseek_official")
    catalog_path = formal.DEFAULT_DEEPSEEK_CATALOG
    authorization_path = formal.DEFAULT_PILOT_FREEZE_AMENDMENT
    manifest = json.loads(catalog_path.read_text(encoding="utf-8"))

    assert catalog_path.name == "deepseek_official_catalog_20260720.json"
    assert q3._sha256_file(catalog_path) == RETAINED_CATALOG_HASHES[
        "deepseek_official"
    ]["file_sha256"]
    assert manifest["manifest_sha256"] == RETAINED_CATALOG_HASHES[
        "deepseek_official"
    ]["manifest_sha256"]
    assert manifest["collector_file_sha256"] != q3._sha256_file(
        formal.DEFAULT_CATALOG_COLLECTOR
    )
    validated = formal._validate_catalog_bindings(
        (config,),
        {
            "deepseek_catalog": {
                "path": str(catalog_path.resolve()),
                "sha256": q3._sha256_file(catalog_path),
            },
            "pilot_freeze_amendment": {
                "path": str(authorization_path.resolve()),
                "sha256": q3._sha256_file(authorization_path),
            },
            "catalog_collector": {
                "path": str(formal.DEFAULT_CATALOG_COLLECTOR.resolve()),
                "sha256": q3._sha256_file(formal.DEFAULT_CATALOG_COLLECTOR),
            },
        },
    )

    assert validated["deepseek_official"]["http_status"] == 200
    assert validated["deepseek_official"]["selected_request_model_observed"] is True


def test_retained_qwen_fresh_catalog_validates_with_current_collector() -> None:
    provider_row = next(
        row for row in _provider_rows() if row["provider_id"] == "qwen_official"
    )
    config = api.provider_config({"providers": [provider_row]}, "qwen_official")
    catalog_path = formal.DEFAULT_QWEN_CATALOG
    authorization_path = formal.DEFAULT_PILOT_FREEZE_AMENDMENT
    manifest = json.loads(catalog_path.read_text(encoding="utf-8"))

    assert catalog_path.name == "qwen_official_catalog_20260721.json"
    assert q3._sha256_file(catalog_path) == RETAINED_CATALOG_HASHES[
        "qwen_official"
    ]["file_sha256"]
    assert manifest["manifest_sha256"] == RETAINED_CATALOG_HASHES[
        "qwen_official"
    ]["manifest_sha256"]
    assert manifest["collector_file_sha256"] == q3._sha256_file(
        formal.DEFAULT_CATALOG_COLLECTOR
    )
    validated = formal._validate_catalog_bindings(
        (config,),
        {
            "qwen_catalog": {
                "path": str(catalog_path.resolve()),
                "sha256": q3._sha256_file(catalog_path),
            },
            "pilot_freeze_amendment": {
                "path": str(authorization_path.resolve()),
                "sha256": q3._sha256_file(authorization_path),
            },
            "catalog_collector": {
                "path": str(formal.DEFAULT_CATALOG_COLLECTOR.resolve()),
                "sha256": q3._sha256_file(formal.DEFAULT_CATALOG_COLLECTOR),
            },
        },
    )

    assert validated["qwen_official"]["http_status"] == 200
    assert validated["qwen_official"]["selected_request_model_observed"] is True


def test_retained_pre_schedule_catalog_pair_is_pinned_and_validates() -> None:
    configs = tuple(
        api.provider_config({"providers": [row]}, str(row["provider_id"]))
        for row in _provider_rows()
    )
    authorization_path = formal.DEFAULT_PILOT_FREEZE_AMENDMENT
    authorization = json.loads(authorization_path.read_text(encoding="utf-8"))
    assert q3._sha256_file(authorization_path) == RETAINED_A002K_FILE_SHA256
    assert authorization["amendment_sha256"] == RETAINED_A002K_SELF_SHA256
    assert authorization["amendment_sha256"] == q3._stable_hash(
        {
            key: value
            for key, value in authorization.items()
            if key != "amendment_sha256"
        }
    )

    catalog_paths = {
        "deepseek_official": formal.DEFAULT_DEEPSEEK_CATALOG,
        "qwen_official": formal.DEFAULT_QWEN_CATALOG,
    }
    frozen_sources: dict[str, dict[str, str]] = {
        "pilot_freeze_amendment": {
            "path": str(authorization_path.resolve()),
            "sha256": RETAINED_A002K_FILE_SHA256,
        },
        "catalog_collector": {
            "path": str(formal.DEFAULT_CATALOG_COLLECTOR.resolve()),
            "sha256": q3._sha256_file(formal.DEFAULT_CATALOG_COLLECTOR),
        },
    }
    for provider_id, catalog_path in catalog_paths.items():
        expected = RETAINED_CATALOG_HASHES[provider_id]
        manifest = json.loads(catalog_path.read_text(encoding="utf-8"))
        assert q3._sha256_file(catalog_path) == expected["file_sha256"]
        assert manifest["manifest_sha256"] == expected["manifest_sha256"]
        assert manifest["manifest_sha256"] == q3._stable_hash(
            {
                key: value
                for key, value in manifest.items()
                if key != "manifest_sha256"
            }
        )
        frozen_sources[f"{provider_id.removesuffix('_official')}_catalog"] = {
            "path": str(catalog_path.resolve()),
            "sha256": expected["file_sha256"],
        }

    validated = formal._validate_catalog_bindings(configs, frozen_sources)
    assert set(validated) == set(formal.REQUIRED_PROVIDER_IDS)
    assert all(
        manifest["http_status"] == 200
        and manifest["selected_request_model_observed"] is True
        for manifest in validated.values()
    )


def test_post_campaign_catalogs_must_postdate_the_global_last_attempt(
    tmp_path: Path,
) -> None:
    context, _amendment_path, _bindings = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    base = datetime(2026, 7, 21, 0, 0, tzinfo=timezone.utc)
    request_after = _minimal_post_campaign_state(
        context,
        output_root,
        finished_by_provider={
            "deepseek_official": base + timedelta(seconds=1),
            "qwen_official": base + timedelta(seconds=10),
        },
    )
    paths = _post_campaign_catalogs(context, output_root)
    deepseek_path = paths["deepseek_official"]
    payload = json.loads(deepseek_path.read_text(encoding="utf-8"))
    started = base + timedelta(seconds=2)
    finished = base + timedelta(seconds=3)
    payload["request_started_at_utc"] = started.isoformat(timespec="milliseconds")
    payload["request_finished_at_utc"] = finished.isoformat(timespec="milliseconds")
    payload["observed_at_utc"] = payload["request_finished_at_utc"]
    payload["response_date_header"] = format_datetime(finished, usegmt=True)
    payload.pop("manifest_sha256")
    payload["manifest_sha256"] = q3._stable_hash(payload)
    _write_json(deepseek_path, payload)

    with pytest.raises(formal.FormalCampaignError, match="request time order"):
        formal._validate_post_campaign_catalogs(
            context,
            output_root,
            paths=paths,
            request_after_by_provider=request_after,
        )


def test_post_campaign_catalog_rejects_rehashed_campaign_state_tamper(
    tmp_path: Path,
) -> None:
    context, _amendment_path, _bindings = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    base = datetime(2026, 7, 21, 0, 0, tzinfo=timezone.utc)
    request_after = _minimal_post_campaign_state(
        context,
        output_root,
        finished_by_provider={provider_id: base for provider_id in context.provider_ids},
    )
    paths = _post_campaign_catalogs(context, output_root)
    qwen_path = paths["qwen_official"]
    payload = json.loads(qwen_path.read_text(encoding="utf-8"))
    state = dict(payload["post_campaign_binding"])
    state["request_attempt_projection_sha256"] = "f" * 64
    state.pop("state_sha256")
    state["state_sha256"] = q3._stable_hash(state)
    payload["post_campaign_binding"] = state
    payload.pop("manifest_sha256")
    payload["manifest_sha256"] = q3._stable_hash(payload)
    _write_json(qwen_path, payload)

    with pytest.raises(formal.FormalCampaignError, match="post-campaign state binding"):
        formal._validate_post_campaign_catalogs(
            context,
            output_root,
            paths=paths,
            request_after_by_provider=request_after,
        )


def test_formal_token_ledger_rejects_total_smaller_than_component_sum(
    tmp_path: Path,
) -> None:
    attempt_dir = tmp_path / "logical" / "attempts" / "a01"
    _write_json(
        attempt_dir / "request.json",
        {
            "artifact_type": "q3_official_api_request",
            "schema_version": 1,
            "provider_configuration": {"provider_id": "qwen_official"},
        },
    )
    _write_json(
        attempt_dir / "attempt.json",
        {
            "artifact_type": "q3_official_api_attempt",
            "schema_version": 1,
            "provider_id": "qwen_official",
            "requested_model": "qwen3-coder-plus-2025-09-23",
            "response_model": "qwen3-coder-plus-2025-09-23",
            "response_id": "response-1",
            "system_fingerprint": None,
            "provider_request_ids": {
                field: None for field in api.PROVIDER_REQUEST_ID_HEADERS
            },
            "started_at_utc": "2026-07-21T00:00:00Z",
            "finished_at_utc": "2026-07-21T00:00:01Z",
            "http_status": 200,
            "transport_failure": False,
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 8,
                "total_tokens": 10,
            },
            "usage_binding_errors": [],
        },
    )

    with pytest.raises(formal.FormalCampaignError, match="component sum"):
        formal.build_token_ledger(tmp_path, ("qwen_official",))


@pytest.mark.parametrize(
    ("provider_id", "environment_names"),
    (
        ("qwen_official", ["QWEN_API_KEY"]),
        ("qwen_official", ["DASHSCOPE_API_KEY", "QWEN_API_KEY"]),
        ("deepseek_official", ["DEEPSEEK_LEGACY_API_KEY"]),
        ("deepseek_official", ["DEEPSEEK_API_KEY", "DEEPSEEK_LEGACY_API_KEY"]),
    ),
)
def test_formal_provider_credential_errors_use_the_formal_boundary(
    provider_id: str,
    environment_names: list[str],
) -> None:
    providers = _provider_rows()
    row = next(item for item in providers if item["provider_id"] == provider_id)
    row["api_key_env"] = environment_names
    amendment = {
        "providers": providers,
        "formal_execution": {"provider_ids": list(formal.REQUIRED_PROVIDER_IDS)},
    }
    with pytest.raises(formal.FormalCampaignError, match="configuration is invalid"):
        formal._validate_provider_configs(amendment)


def test_pending_amendment_cannot_start_formal_campaign(tmp_path: Path) -> None:
    with pytest.raises(formal.FormalCampaignError):
        formal.load_formal_context(amendment_path=A002, schedule_path=tmp_path / "missing.json")


def test_formal_context_preserves_historical_excluded_pilot_identity(
    tmp_path: Path,
) -> None:
    context, _amendment_path, _prerequisites = _fixture_context(tmp_path)
    qwen_config = next(
        config for config in context.configs if config.provider_id == "qwen_official"
    )
    qwen_pilot = next(
        row
        for row in context.pilot_bindings
        if row["provider_id"] == "qwen_official"
    )
    assert qwen_pilot["provider_configuration_sha256"] != qwen_config.identity_sha256
    assert qwen_pilot["runner_file_sha256"] != q3._sha256_file(ADAPTER)


def test_campaign_lock_is_exclusive_and_released(tmp_path: Path) -> None:
    root = tmp_path / "campaign"
    with formal._campaign_lock(root):
        with pytest.raises(formal.FormalCampaignError, match="locked by another process"):
            with formal._campaign_lock(root):
                pytest.fail("nested campaign lock must not be acquired")
    with formal._campaign_lock(root):
        pass


def test_formal_phase_rejects_linked_parent_before_campaign_access(
    tmp_path: Path,
) -> None:
    target = tmp_path / "external_campaign_parent"
    target.mkdir()
    linked_parent = tmp_path / "linked_campaign_parent"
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
        with pytest.raises(formal.FormalCampaignError, match="link or reparse point"):
            formal.run_formal_phase(
                phase="generation",
                context=object(),  # type: ignore[arg-type]
                output_root=linked_parent / "campaign",
            )
        assert list(target.iterdir()) == []
    finally:
        if os.name == "nt":
            linked_parent.rmdir()
        else:
            linked_parent.unlink()


@pytest.mark.parametrize(
    ("runner_name", "kwargs"),
    (
        ("run_one_shot_stage", {"credentials": {}, "transports": {}}),
        ("run_generation_stage", {"credentials": {}, "transports": {}}),
        ("run_repair_stage", {"credentials": {}, "transports": {}}),
        ("freeze_terminal_index_stage", {"credentials": {}}),
        ("run_confirmation_stage", {"credentials": {}}),
        ("finalize_campaign", {"credentials": {}}),
    ),
)
def test_direct_formal_stage_rejects_linked_parent_before_campaign_access(
    tmp_path: Path,
    runner_name: str,
    kwargs: dict[str, object],
) -> None:
    target = tmp_path / f"external_{runner_name}"
    target.mkdir()
    linked_parent = tmp_path / f"linked_{runner_name}"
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
        runner = getattr(formal, runner_name)
        with pytest.raises(formal.FormalCampaignError, match="link or reparse point"):
            runner(
                object(),
                linked_parent / "campaign",
                **kwargs,
            )
        assert list(target.iterdir()) == []
    finally:
        if os.name == "nt":
            linked_parent.rmdir()
        else:
            linked_parent.unlink()


def test_campaign_lock_does_not_remove_a_replacement_owner(tmp_path: Path) -> None:
    root = tmp_path / "campaign"
    lock_path = root.parent / f".{root.name}.campaign.lock"
    with pytest.raises(formal.FormalCampaignError, match="ownership changed"):
        with formal._campaign_lock(root):
            _write_json(
                lock_path,
                {
                    "artifact_type": "q3_official_api_campaign_lock",
                    "schema_version": 1,
                    "pid": 999999,
                    "owner_token": "replacement",
                    "created_at_utc": formal._utc_now(),
                },
            )
    assert lock_path.is_file()


def test_full_offline_formal_campaign_closes_all_barriers(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    credentials = _credentials(context)
    transports = {provider_id: MixedTransport() for provider_id in context.provider_ids}
    confirmation_sources: list[str] = []

    def evaluator(
        source: str,
        endpoint: str = "diagnostic",
        **confirmation_context: object,
    ) -> dict[str, object]:
        if endpoint == "confirmation":
            confirmation_sources.append(source)
        return _report(source, endpoint, **confirmation_context)

    manifest = formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    assert manifest["pre_network_manifest"] is True
    assert manifest["formal_outcome_eligible"] is False

    first_block = context.blocks[0]
    first_config = formal._provider_order(context, first_block)[0]
    first_arm = first_block.order[0]
    api.run_api_cell(
        cell_dir=formal._cell_dir(
            output_root,
            config=first_config,
            arm=first_arm,
            block=first_block,
        ),
        prompt=api.build_prompt(context.task_by_id[first_block.task_id], arm=first_arm),
        request_seed=formal.local._stable_seed(
            first_config.identity_sha256,
            first_block.task_id,
            first_block.replicate,
            first_arm,
        ),
        config=first_config,
        api_key=credentials[first_config.provider_id].api_key,
        api_key_env_used=credentials[first_config.provider_id].environment_name,
        transport=transports[first_config.provider_id],
        evaluator=evaluator,
    )
    generation = formal.run_generation_stage(
        context,
        output_root,
        credentials=credentials,
        transports=transports,
        evaluator=evaluator,
    )
    assert generation["terminal_policy_cell_count"] == 720
    assert generation["dispatch_order"] == "block_provider_two_one_shots_then_bounded_repair"
    assert sum(transport.calls for transport in transports.values()) == 494
    assert any(
        transport.call_kinds[index : index + 3] == ["contract", "repair_1", "repair_2"]
        for transport in transports.values()
        for index in range(max(0, len(transport.call_kinds) - 2))
    )

    resumed = formal.run_generation_stage(
        context,
        output_root,
        credentials=credentials,
        transports=transports,
        evaluator=evaluator,
    )
    assert resumed == generation
    assert sum(transport.calls for transport in transports.values()) == 494
    repair = json.loads((output_root / "repair_stage.json").read_text(encoding="utf-8"))
    assert repair["row_count"] == 240
    assert sorted(row["repairs_used"] for row in repair["rows"])[-4:] == [2, 2, 2, 2]
    deviations = formal.freeze_campaign_deviations(
        context,
        output_root,
        campaign_incomplete=False,
    )
    assert deviations["deviation_count"] == 0
    assert deviations["campaign_incomplete"] is False

    identity_ledger = formal.build_token_ledger(output_root, context.provider_ids)
    _identity_summary, request_after = formal._validate_provider_attempt_identity(
        context,
        identity_ledger["attempts"],
    )
    with pytest.raises(formal.FormalCampaignError, match="post-campaign provider catalogs"):
        formal._validate_post_campaign_catalogs(
            context,
            output_root,
            paths=None,
            request_after_by_provider=request_after,
        )
    drifted_catalogs = _post_campaign_catalogs(
        context,
        output_root,
        model_overrides={"qwen_official": "qwen3-coder-drifted-alias"},
    )
    with pytest.raises(formal.FormalCampaignError, match="selected model binding"):
        formal._validate_post_campaign_catalogs(
            context,
            output_root,
            paths=drifted_catalogs,
            request_after_by_provider=request_after,
        )
    post_campaign_catalogs = _post_campaign_catalogs(context, output_root)
    terminal_index = formal.freeze_terminal_index_stage(
        context,
        output_root,
        credentials=credentials,
        evaluator=evaluator,
        post_campaign_catalog_paths=post_campaign_catalogs,
    )
    calls_at_terminal_freeze = sum(transport.calls for transport in transports.values())
    with pytest.raises(formal.FormalCampaignError, match="downstream evidence"):
        formal.run_generation_stage(
            context,
            output_root,
            credentials=credentials,
            transports=transports,
            evaluator=evaluator,
        )
    assert sum(transport.calls for transport in transports.values()) == calls_at_terminal_freeze
    with pytest.raises(formal.FormalCampaignError, match="custodian release"):
        formal.run_confirmation_stage(
            context,
            output_root,
            credentials=credentials,
            evaluator=evaluator,
            post_campaign_catalog_paths=post_campaign_catalogs,
        )
    assert confirmation_sources == []
    release_path = _write_custodian_release(context, output_root, terminal_index)

    confirmation = formal.run_confirmation_stage(
        context,
        output_root,
        credentials=credentials,
        evaluator=evaluator,
        custodian_release_path=release_path,
        post_campaign_catalog_paths=post_campaign_catalogs,
    )
    assert confirmation["candidate_count"] == 720
    assert confirmation["unique_claim_count"] >= 60
    assert confirmation_sources
    assert not all(row["all_required_endpoints_passed"] for row in confirmation["rows"])
    first_report_path = sorted(
        (output_root / "confirmation_claims").rglob("report.json"),
        key=lambda path: path.as_posix().casefold(),
    )[0]
    first_report = json.loads(first_report_path.read_text(encoding="utf-8"))
    assert first_report["task_id"]
    assert first_report["oracle_family"]
    commitment = json.loads(
        formal._binding_path(
            context.bindings["hidden_fixture_custodian_commitment"]
        ).read_text(encoding="utf-8")
    )
    assert first_report["confirmation_fixture_manifest_sha256"] == commitment[
        "confirmation_fixture_manifest_sha256"
    ]
    confirmed_source_count = len(confirmation_sources)

    evidence = formal.finalize_campaign(
        context,
        output_root,
        credentials=credentials,
        evaluator=evaluator,
        custodian_release_path=release_path,
        post_campaign_catalog_paths=post_campaign_catalogs,
    )
    assert len(confirmation_sources) == confirmed_source_count
    assert evidence["files"]
    assert evidence["formal_outcome_eligible"] is False
    completion = json.loads((output_root / "campaign_completion.json").read_text(encoding="utf-8"))
    assert completion["planned_policy_cell_count"] == 720
    assert completion["confirmed_policy_cell_count"] == 720
    assert completion["status"] == "test_only_complete"
    assert completion["formal_outcome_eligible"] is False
    ledger = json.loads((output_root / "token_ledger.json").read_text(encoding="utf-8"))
    assert ledger["usage_complete"] is False
    assert ledger["logical_generation_call_count"] == 492
    assert ledger["physical_http_attempt_count"] == 494
    assert ledger["token_totals"] == {
        "prompt_tokens": 4920,
        "completion_tokens": 984,
        "total_tokens": 5904,
    }
    assert all(
        {
            "response_model",
            "response_id",
            "system_fingerprint",
            "provider_request_ids",
            "started_at_utc",
            "finished_at_utc",
        }
        <= set(attempt)
        for attempt in ledger["attempts"]
    )
    identity_gate = json.loads(
        (output_root / "provider_identity_gate.json").read_text(encoding="utf-8")
    )
    assert identity_gate["gate_passed"] is True
    assert identity_gate["identity_interrupted"] is False
    assert set(identity_gate["post_campaign_catalogs"]) == set(context.provider_ids)
    for phase in ("pre_campaign_catalogs", "post_campaign_catalogs"):
        for provider_id, row in identity_gate[phase].items():
            evidence_path = output_root / row["evidence_path"]
            assert provider_id in context.provider_ids
            assert not Path(row["evidence_path"]).is_absolute()
            assert evidence_path.is_file()
            assert row["evidence_file_sha256"] == q3._sha256_file(evidence_path)
            assert row["source_file_sha256"] != ""
            assert row["selected_request_model_observed"] is True
    assert all(
        row["system_fingerprint_status"] == "continuous"
        for row in identity_gate["provider_identity"].values()
    )
    with pytest.raises(formal.FormalCampaignError, match="downstream evidence"):
        formal.run_generation_stage(
            context,
            output_root,
            credentials=credentials,
            transports=transports,
            evaluator=evaluator,
        )


@pytest.mark.parametrize(
    ("mutation", "expected_error"),
    (
        ({"response_model": "unexpected-response-model"}, "response-model"),
        ({"response_id": ""}, "response-model or response-id"),
        ({"system_fingerprint": "fp-interrupted"}, "system_fingerprint"),
        ({"system_fingerprint": None}, "system_fingerprint"),
    ),
)
def test_provider_identity_gate_rejects_response_and_fingerprint_interruption(
    tmp_path: Path,
    mutation: Mapping[str, object],
    expected_error: str,
) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    attempts: list[dict[str, object]] = []
    for config in context.configs:
        for index in range(2):
            attempts.append(
                {
                    "provider_id": config.provider_id,
                    "requested_model": config.model,
                    "response_model": config.model,
                    "response_id": f"{config.provider_id}-{index}",
                    "system_fingerprint": f"fp-{config.model}",
                    "http_status": 200,
                    "transport_failure": False,
                    "started_at_utc": f"2026-07-21T00:00:0{index}Z",
                    "finished_at_utc": f"2026-07-21T00:00:0{index}Z",
                }
            )
    target = next(
        attempt
        for attempt in attempts
        if attempt["provider_id"] == "qwen_official"
        and attempt["response_id"] == "qwen_official-1"
    )
    target.update(mutation)
    with pytest.raises(formal.FormalCampaignError, match=expected_error):
        formal._validate_provider_attempt_identity(context, attempts)


def test_provider_identity_gate_requires_a_successful_identity_response(
    tmp_path: Path,
) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    attempts = [
        {
            "provider_id": config.provider_id,
            "requested_model": config.model,
            "response_model": "",
            "response_id": "",
            "system_fingerprint": None,
            "http_status": 503,
            "transport_failure": True,
            "started_at_utc": "2026-07-21T00:00:00Z",
            "finished_at_utc": "2026-07-21T00:00:01Z",
        }
        for config in context.configs
    ]

    with pytest.raises(formal.FormalCampaignError, match="no successful response identity"):
        formal._validate_provider_attempt_identity(context, attempts)


def test_a003_must_freeze_post_campaign_identity_gate(tmp_path: Path) -> None:
    context, amendment_path, binding_paths = _fixture_context(tmp_path / "design")
    payload = json.loads(amendment_path.read_text(encoding="utf-8"))
    payload["formal_execution"].pop("provider_identity_gate")
    payload.pop("amendment_sha256")
    payload["amendment_sha256"] = q3._stable_hash(payload)
    _write_json(amendment_path, payload)
    with pytest.raises(formal.FormalCampaignError, match="provider identity gate"):
        formal.load_formal_context(
            amendment_path=amendment_path,
            schedule_path=context.schedule_path,
            protocol_path=PROTOCOL,
            tasks_path=TASKS,
            oracle_path=ORACLE,
            analysis_path=ANALYSIS,
            analysis_addendum_path=ANALYSIS_ADDENDUM,
            rubric_path=RUBRIC,
            adapter_path=ADAPTER,
            runtime_oracle_path=RUNTIME_ORACLE,
            formal_runner_path=FORMAL_RUNNER,
            binding_paths=binding_paths,
        )


def test_formal_context_rejects_pilot_summary_tamper(tmp_path: Path) -> None:
    context, amendment_path, binding_paths = _fixture_context(tmp_path / "design")
    pilot_path = formal._binding_path(context.pilot_bindings[0])
    payload = json.loads(pilot_path.read_text(encoding="utf-8"))
    payload["status"] = "tampered"
    _write_json(pilot_path, payload)
    with pytest.raises(formal.FormalCampaignError, match="excluded pilot file binding differs"):
        formal.load_formal_context(
            amendment_path=amendment_path,
            schedule_path=context.schedule_path,
            protocol_path=PROTOCOL,
            tasks_path=TASKS,
            oracle_path=ORACLE,
            analysis_path=ANALYSIS,
            analysis_addendum_path=ANALYSIS_ADDENDUM,
            rubric_path=RUBRIC,
            adapter_path=ADAPTER,
            runtime_oracle_path=RUNTIME_ORACLE,
            formal_runner_path=FORMAL_RUNNER,
            binding_paths=binding_paths,
        )


def test_schedule_is_post_a003_deterministic_and_not_prebound(tmp_path: Path) -> None:
    context, amendment_path, binding_paths = _fixture_context(tmp_path / "design")
    assert "schedule" not in context.bindings
    assert context.schedule["seed"] == formal.FORMAL_SCHEDULE_SEED
    assert context.schedule["amendment_sha256"] == q3._sha256_file(amendment_path)
    assert formal._binding_path(context.bindings["blinded_review_runner"]) == (
        formal.DEFAULT_BLINDED_REVIEW_RUNNER.resolve()
    )

    payload = json.loads(context.schedule_path.read_text(encoding="utf-8"))
    payload.pop("allocation_sha256")
    payload["blocks"][0], payload["blocks"][1] = payload["blocks"][1], payload["blocks"][0]
    for sequence, row in enumerate(payload["blocks"], start=1):
        row["sequence"] = sequence
        row["block_id"] = q3.Block(
            sequence=sequence,
            task_id=row["task_id"],
            replicate=row["replicate"],
            order=tuple(row["condition_order"]),
        ).block_id
    payload["allocation_sha256"] = q3._stable_hash(payload)
    _write_json(context.schedule_path, payload)
    with pytest.raises(formal.FormalCampaignError, match="deterministic post-A003"):
        formal.load_formal_context(
            amendment_path=amendment_path,
            schedule_path=context.schedule_path,
            protocol_path=PROTOCOL,
            tasks_path=TASKS,
            oracle_path=ORACLE,
            analysis_path=ANALYSIS,
            analysis_addendum_path=ANALYSIS_ADDENDUM,
            rubric_path=RUBRIC,
            binding_paths=binding_paths,
        )


def test_a003_rejects_missing_registered_prerequisite(tmp_path: Path) -> None:
    context, amendment_path, binding_paths = _fixture_context(tmp_path / "design")
    payload = json.loads(amendment_path.read_text(encoding="utf-8"))
    del payload["formal_execution"]["bindings"]["analysis_runner"]
    payload.pop("amendment_sha256")
    payload["amendment_sha256"] = q3._stable_hash(payload)
    _write_json(amendment_path, payload)
    with pytest.raises(formal.FormalCampaignError, match="binding is missing: analysis_runner"):
        formal.load_formal_context(
            amendment_path=amendment_path,
            schedule_path=context.schedule_path,
            protocol_path=PROTOCOL,
            tasks_path=TASKS,
            oracle_path=ORACLE,
            analysis_path=ANALYSIS,
            analysis_addendum_path=ANALYSIS_ADDENDUM,
            rubric_path=RUBRIC,
            binding_paths=binding_paths,
        )


def test_formal_gate_rejects_duplicate_reviewer_commitments(tmp_path: Path) -> None:
    commitment = _reviewer_commitment(
        1,
        design_fingerprint_sha256="d" * 64,
    )
    paths = []
    for index in (1, 2):
        path = tmp_path / f"reviewer-{index}.json"
        blinded_review._immutable_write(path, commitment)
        paths.append(path)
    bindings = {
        "independent_reviewer_commitment_1": _binding(paths[0]),
        "independent_reviewer_commitment_2": _binding(paths[1]),
        "tasks": _binding(TASKS),
        "blinded_review_runner": _binding(formal.DEFAULT_BLINDED_REVIEW_RUNNER),
    }
    with pytest.raises(formal.FormalCampaignError, match="not independent"):
        formal._validate_reviewer_commitments(
            bindings,
            rubric_path=RUBRIC,
            design_fingerprint_sha256="d" * 64,
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_formal_gate_rejects_changed_preregistration_redownload(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    _write_json(source, {"artifact_type": "test_source", "schema_version": 1})
    paths = _preregistration_fixture(tmp_path, {"test_source": (source, "raw")})
    paths["external_preregistration_redownload"].write_bytes(b"changed-after-download")
    bindings = {binding_id: _binding(path) for binding_id, path in paths.items()}
    with pytest.raises(formal.FormalCampaignError, match="external preregistration evidence"):
        formal._validate_external_preregistration(
            bindings,
            pilot_bindings=(),
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_formal_gate_rejects_custodian_signature_tamper(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    commitment_path = formal._binding_path(
        context.bindings["hidden_fixture_custodian_commitment"]
    )
    commitment = blinded_review.read_strict_json(commitment_path)
    signature = str(commitment["signature_material"]["signature_base64url"])
    commitment["signature_material"]["signature_base64url"] = (
        ("A" if signature[0] != "A" else "B") + signature[1:]
    )
    commitment.pop("commitment_sha256")
    commitment["commitment_sha256"] = q3._stable_hash(commitment)
    _write_canonical_json(commitment_path, commitment)

    with pytest.raises(formal.FormalCampaignError, match="signature"):
        formal._hidden_fixture_commitment(
            context.bindings,
            design_fingerprint_sha256=str(
                context.preregistration_verification["design_fingerprint_sha256"]
            ),
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_formal_gate_rejects_custodian_schema_extension(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    commitment_path = formal._binding_path(
        context.bindings["hidden_fixture_custodian_commitment"]
    )
    commitment = blinded_review.read_strict_json(commitment_path)
    commitment["unfrozen_claim"] = True
    commitment.pop("commitment_sha256")
    commitment["commitment_sha256"] = q3._stable_hash(commitment)
    _write_canonical_json(commitment_path, commitment)

    with pytest.raises(formal.FormalCampaignError, match="commitment is invalid"):
        formal._hidden_fixture_commitment(context.bindings)


def test_formal_gate_rejects_custodian_contract_drift(tmp_path: Path) -> None:
    invalid_cases = (
        ("identity_commitment_sha256", "not-a-sha256"),
        ("independent_of_manuscript_authors_and_system_developers", False),
        ("no_conflict_of_interest", False),
        ("post_release_generation_prohibited", False),
        ("sealed_confirmation_package_sha256", "f" * 64),
        (
            "release_conditions",
            {
                **formal.CUSTODIAN_RELEASE_CONDITIONS,
                "terminal_index_validated_before_release": False,
            },
        ),
    )
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    commitment_path = formal._binding_path(
        context.bindings["hidden_fixture_custodian_commitment"]
    )
    original = blinded_review.read_strict_json(commitment_path)
    for field, invalid_value in invalid_cases:
        commitment = json.loads(json.dumps(original))
        commitment[field] = invalid_value
        commitment.pop("commitment_sha256")
        commitment["commitment_sha256"] = q3._stable_hash(commitment)
        _write_canonical_json(commitment_path, commitment)
        with pytest.raises(
            formal.FormalCampaignError,
            match="commitment is invalid",
        ):
            formal._hidden_fixture_commitment(context.bindings)


def test_formal_gate_rejects_custodian_after_a003(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    commitment_path = formal._binding_path(
        context.bindings["hidden_fixture_custodian_commitment"]
    )
    commitment = blinded_review.read_strict_json(commitment_path)
    commitment["prepared_at_utc"] = TEST_A003_FROZEN_AT_UTC
    commitment.pop("commitment_sha256")
    commitment["commitment_sha256"] = q3._stable_hash(commitment)
    _write_canonical_json(commitment_path, commitment)

    with pytest.raises(formal.FormalCampaignError, match="strictly before A003"):
        formal._hidden_fixture_commitment(
            context.bindings,
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_formal_gate_rejects_preregistration_source_omission(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    bindings = {key: dict(value) for key, value in context.bindings.items()}
    bindings["protocol"]["sha256"] = "f" * 64

    with pytest.raises(formal.FormalCampaignError, match="does not cover frozen formal sources"):
        formal._validate_external_preregistration(
            bindings,
            pilot_bindings=context.pilot_bindings,
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_formal_gate_rejects_registration_at_a003_time(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    metadata_path = formal._binding_path(
        context.bindings["external_preregistration_metadata"]
    )
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["data"]["attributes"]["date_registered"] = TEST_A003_FROZEN_AT_UTC
    _write_json(metadata_path, metadata)
    receipt_path = formal._binding_path(context.bindings["external_preregistration"])
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["registered_at_utc"] = TEST_A003_FROZEN_AT_UTC
    receipt["registration_metadata_sha256"] = q3._sha256_file(metadata_path)
    receipt.pop("receipt_sha256")
    receipt["receipt_sha256"] = q3._stable_hash(receipt)
    _write_json(receipt_path, receipt)

    with pytest.raises(formal.FormalCampaignError, match="strictly before A003"):
        formal._validate_external_preregistration(
            context.bindings,
            pilot_bindings=context.pilot_bindings,
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_formal_gate_rejects_reviewer_signed_after_a003(tmp_path: Path) -> None:
    paths: list[Path] = []
    for index in (1, 2):
        commitment = _reviewer_commitment(
            index,
            design_fingerprint_sha256="d" * 64,
        )
        if index == 1:
            commitment["signed_at_utc"] = TEST_A003_FROZEN_AT_UTC
            commitment.pop(blinded_review.COMMITMENT_HASH_FIELD)
            commitment[blinded_review.COMMITMENT_HASH_FIELD] = q3._stable_hash(
                commitment
            )
        path = tmp_path / f"reviewer-{index}.json"
        _write_canonical_json(path, commitment)
        paths.append(path)
    bindings = {
        "independent_reviewer_commitment_1": _binding(paths[0]),
        "independent_reviewer_commitment_2": _binding(paths[1]),
        "tasks": _binding(TASKS),
        "blinded_review_runner": _binding(formal.DEFAULT_BLINDED_REVIEW_RUNNER),
    }

    with pytest.raises(formal.FormalCampaignError, match="strictly before A003"):
        formal._validate_reviewer_commitments(
            bindings,
            rubric_path=RUBRIC,
            design_fingerprint_sha256="d" * 64,
            a003_frozen_at=formal._parse_frozen_utc(
                TEST_A003_FROZEN_AT_UTC,
                label="test A003 freeze time",
            ),
        )


def test_campaign_manifest_rejects_creation_at_a003_time(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    manifest_path = output_root / "campaign_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest.pop("campaign_manifest_sha256")
    manifest["created_at_utc"] = TEST_A003_FROZEN_AT_UTC
    manifest["campaign_manifest_sha256"] = q3._stable_hash(manifest)
    _write_json(manifest_path, manifest)

    with pytest.raises(formal.FormalCampaignError, match="preregistration < A003"):
        formal._campaign_manifest(output_root)


def test_official_manifest_rejects_injected_runtime_dependencies(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(context, output_root)
    transports = {provider_id: FakeTransport() for provider_id in context.provider_ids}
    with pytest.raises(formal.FormalCampaignError, match="injected runtime evaluator"):
        formal.run_generation_stage(
            context,
            output_root,
            credentials=_credentials(context),
            transports=transports,
            evaluator=_report,
        )
    assert sum(transport.calls for transport in transports.values()) == 0


def test_unscheduled_logical_request_root_is_rejected(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    config = context.configs[0]
    _write_json(
        output_root / "rogue" / "attempts" / "a01" / "request.json",
        {
            "artifact_type": "q3_official_api_request",
            "schema_version": 1,
            "provider_configuration": config.identity_payload,
        },
    )
    with pytest.raises(formal.FormalCampaignError, match="outside the frozen schedule"):
        formal._assert_no_unscheduled_generation_requests(context, output_root)


def test_campaign_window_expires_after_72_hours(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    manifest_path = output_root / "campaign_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    created_at = datetime.fromisoformat(str(manifest["created_at_utc"]))
    with pytest.raises(formal.FormalCampaignError, match="72-hour"):
        formal._assert_campaign_window(
            output_root,
            now=created_at + timedelta(hours=73),
        )
    marker = json.loads((output_root / "campaign_incomplete.json").read_text(encoding="utf-8"))
    formal._validate_self_hash(marker, "incomplete_sha256", "test incomplete marker")
    assert marker["campaign_incomplete"] is True


def test_incomplete_deviation_declaration_blocks_confirmation(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    generation = formal._with_self_hash(
        {
            "artifact_type": "q3_official_api_generation_stage",
            "schema_version": 1,
            "terminal_policy_cell_count": 720,
        },
        "stage_sha256",
    )
    _write_json(output_root / "generation_stage.json", generation)
    deviations = formal.freeze_campaign_deviations(
        context,
        output_root,
        campaign_incomplete=True,
        deviations=[{"deviation_id": "D1", "reason": "identity interrupted"}],
    )
    formal._validate_self_hash(deviations, "deviations_sha256", "test deviations")
    with pytest.raises(formal.FormalCampaignError, match="incomplete campaign"):
        formal._validate_campaign_deviations(context, output_root)


def test_deviations_phase_freezes_explicit_declaration_without_credentials(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(context, output_root)
    generation = formal._with_self_hash(
        {
            "artifact_type": "q3_official_api_generation_stage",
            "schema_version": 1,
            "terminal_policy_cell_count": 720,
        },
        "stage_sha256",
    )
    _write_json(output_root / "generation_stage.json", generation)
    monkeypatch.setattr(
        formal,
        "_credentials",
        lambda *_args, **_kwargs: pytest.fail(
            "deviations phase must not resolve provider credentials"
        ),
    )

    result = formal.run_formal_phase(
        phase="deviations",
        context=context,
        output_root=output_root,
        deviation_declaration={
            "artifact_type": "q3_official_api_campaign_deviation_declaration",
            "schema_version": 1,
            "campaign_incomplete": False,
            "deviations": [{"deviation_id": "D1", "reason": "recorded"}],
            "interruption_intervals": [
                {"started_at_utc": "2026-07-20T00:00:00Z", "ended_at_utc": "2026-07-20T00:01:00Z"}
            ],
        },
    )

    assert result["campaign_incomplete"] is False
    assert result["deviation_count"] == 1
    assert result["interruption_interval_count"] == 1
    assert (output_root / "campaign_deviations.json").is_file()


def test_deviations_phase_rejects_non_strict_declaration(tmp_path: Path) -> None:
    declaration = {
        "artifact_type": "q3_official_api_campaign_deviation_declaration",
        "schema_version": 1,
        "campaign_incomplete": False,
        "deviations": [],
        "interruption_intervals": [],
        "unreviewed_extra": True,
    }
    with pytest.raises(formal.FormalCampaignError, match="declaration is invalid"):
        formal._campaign_deviation_declaration_rows(declaration)


@pytest.mark.parametrize("consumer", ("inventory", "ledger", "manifest"))
def test_formal_recursive_consumers_reject_linked_evidence(
    tmp_path: Path,
    consumer: str,
) -> None:
    root = tmp_path / "campaign"
    target = tmp_path / "external_evidence"
    root.mkdir()
    target.mkdir()
    (target / "evidence.txt").write_text("external", encoding="utf-8")
    link = root / "linked_evidence"
    if os.name == "nt":
        completed = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            pytest.skip("Windows junction creation is unavailable")
    else:
        try:
            link.symlink_to(target, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            pytest.skip(f"symbolic links are unavailable: {type(exc).__name__}")
    try:
        with pytest.raises(formal.FormalCampaignError, match="link or reparse point"):
            if consumer == "inventory":
                formal._generation_inventory(root, ("provider",))
            elif consumer == "ledger":
                formal.build_token_ledger(root, ("provider",))
            else:
                formal._recursive_manifest(root, set())
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()


def test_five_transport_failures_create_owned_pause_receipt(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    output_root = tmp_path / "campaign"
    formal.prepare_campaign(
        context,
        output_root,
        execution_mode=formal.TEST_EXECUTION_MODE,
    )
    slept: list[float] = []
    state = formal._FailureState(
        count_since_pause_or_success=5,
        trigger_terminal_sha256="c" * 64,
    )
    started = datetime.now(timezone.utc)
    with pytest.raises(formal.FormalCampaignPaused, match="paused formal dispatch"):
        formal._pause_before_dispatch_if_due(
            output_root,
            provider_id=context.provider_ids[0],
            phase="generation",
            state=state,
            next_cell_is_new=True,
            sleeper=slept.append,
            now=started,
        )
    assert slept == []
    receipts = list((output_root / "interruption_receipts").rglob("*.json"))
    assert len(receipts) == 1
    receipt = json.loads(receipts[0].read_text(encoding="utf-8"))
    assert receipt["terminal_failures_before_pause"] == 5
    assert "next_eligible_at_utc" in receipt
    with pytest.raises(formal.FormalCampaignPaused, match="durably paused"):
        formal._pause_before_dispatch_if_due(
            output_root,
            provider_id=context.provider_ids[0],
            phase="generation",
            state=state,
            next_cell_is_new=True,
            now=started + timedelta(minutes=5),
        )
    formal._pause_before_dispatch_if_due(
        output_root,
        provider_id=context.provider_ids[0],
        phase="generation",
        state=state,
        next_cell_is_new=True,
        now=started + timedelta(minutes=16),
    )
    assert state.count_since_pause_or_success == 0
    resumes = list((output_root / "interruption_receipts").rglob("*.resume.json"))
    assert len(resumes) == 1


def test_confirmation_projection_rejects_truthy_nonboolean_pass(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    _write_json(evidence, {"retained": True})
    projection = formal._formal_claim_projection(
        request_path=evidence,
        report_path=evidence,
        source_hash="d" * 64,
        task_id="task",
        task_spec={"id": "task", "category": "test", "oracle_family": "family", "request": "test"},
        oracle_family="family",
        protocol_hash="e" * 64,
        confirmation_bindings={
            "confirmation_runner_file_sha256": "1" * 64,
            "confirmation_generator_file_sha256": "2" * 64,
            "confirmation_fixture_manifest_sha256": "3" * 64,
        },
        candidate_bindings=[],
        report={
            "endpoint": "confirmation",
            "source_sha256": "d" * 64,
            "passed": "false",
        },
        evaluation_invoked=True,
    )
    assert projection["report_binding_errors"]
    assert projection["confirmation_passed"] is False


def test_budget_snapshot_enforces_logical_and_physical_reservations(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    provider = context.provider_ids[0]
    snapshot = formal.BudgetSnapshot(
        logical_by_provider={provider: 480, context.provider_ids[1]: 0},
        physical_by_provider={provider: 959, context.provider_ids[1]: 0},
        logical_total=480,
        physical_total=959,
    )
    with pytest.raises(formal.FormalCampaignError, match="logical request budget"):
        formal._assert_budget_snapshot(
            context,
            snapshot,
            provider_id=provider,
            reserve_logical=1,
        )
    with pytest.raises(formal.FormalCampaignError, match="physical request budget"):
        formal._assert_budget_snapshot(
            context,
            snapshot,
            provider_id=provider,
            reserve_physical=2,
        )


def test_unusable_contract_source_is_not_repair_eligible(tmp_path: Path) -> None:
    context, _amendment_path, _binding_paths = _fixture_context(tmp_path / "design")
    config = context.configs[0]
    block = context.blocks[0]
    cell_dir = formal._cell_dir(
        tmp_path / "campaign",
        config=config,
        arm="contract_one_shot",
        block=block,
    )
    _write_json(
        cell_dir / "cell.json",
        {
            "usable_terminal_record": False,
            "response": {"code": "FAIL_MODEL_IDENTITY"},
            "diagnostic_report": {"passed": False},
        },
    )
    assert formal._repair_limit(
        context,
        tmp_path / "campaign",
        config=config,
        block=block,
    ) == 0
