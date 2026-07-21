"""Freeze bounded, authenticated provider-catalog observations.

This utility performs GET requests only against pinned official ``/models``
endpoints. It never accepts a credential value on the command line and never
retains request headers, response bodies, or credential values.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

import httpx


ROOT = Path(__file__).resolve().parents[1]
MAX_RESPONSE_BODY_BYTES = 2_000_000
DEFAULT_TIMEOUT_SEC = 30
MODEL_ID_MAX_CHARS = 256
AUTHORIZATION_AMENDMENT_ID = "Q3-A002k-post-a002j-credential-rotation-confirmation"
PRE_SCHEDULE_OBSERVATION_PURPOSE = "fresh_pre_schedule_revalidation"
POST_CAMPAIGN_OBSERVATION_PURPOSE = "post_campaign_identity_revalidation"
POST_CAMPAIGN_IDENTITY_GATE_CONTRACT = {
    "post_campaign_catalogs_required": True,
    "catalog_observation_purpose": POST_CAMPAIGN_OBSERVATION_PURPOSE,
    "catalogs_must_postdate_provider_attempts": True,
    "requested_and_response_models_must_match_frozen_model": True,
    "system_fingerprint_must_be_continuous_when_observed": True,
    "terminal_index_release_requires_identity_gate": True,
}
DEFAULT_AUTHORIZATION_AMENDMENT = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002k.json"
)
DEFAULT_PREDECESSOR_AMENDMENT = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002j.json"
)
PREDECESSOR_AMENDMENT_ID = "Q3-A002j-unsupported-a002i-attestation-audit-correction"
INADMISSIBLE_AMENDMENT_ID = "Q3-A002i-post-correction-credential-rotation-confirmation"
A002J_STATUS = "blocked_pending_explicit_post_a002j_credential_rotation_confirmation"
A002K_STATUS = "credential_governance_remediated_catalog_only_formal_generation_locked"
DEFAULT_A003 = ROOT / "paper" / "control_plane" / "q3_official_api_amendment_003.json"
DEFAULT_SCHEDULE = (
    ROOT / "paper" / "control_plane" / "q3_official_api_execution_schedule.json"
)


class CatalogSnapshotError(ValueError):
    """Raised when a catalog observation cannot be frozen safely."""


@dataclass(frozen=True)
class ProviderSpec:
    provider_id: str
    provider_organization: str
    official_endpoint: str
    credential_environment_variable: str
    selected_request_model: str


@dataclass(frozen=True)
class GovernancePaths:
    authorization_amendment: Path
    predecessor_amendment: Path
    a003: Path
    schedule: Path
    authorization_amendment_public_path: str
    predecessor_amendment_public_path: str


@dataclass(frozen=True)
class CatalogAuthorization:
    amendment_id: str
    amendment_public_path: str
    amendment_file_sha256: str
    amendment_self_sha256: str
    recorded_at_utc: str

    @property
    def identity_payload(self) -> dict[str, str]:
        return {
            "amendment_id": self.amendment_id,
            "path": self.amendment_public_path,
            "file_sha256": self.amendment_file_sha256,
            "self_sha256": self.amendment_self_sha256,
            "recorded_at_utc": self.recorded_at_utc,
        }


DEFAULT_GOVERNANCE_PATHS = GovernancePaths(
    authorization_amendment=DEFAULT_AUTHORIZATION_AMENDMENT,
    predecessor_amendment=DEFAULT_PREDECESSOR_AMENDMENT,
    a003=DEFAULT_A003,
    schedule=DEFAULT_SCHEDULE,
    authorization_amendment_public_path=(
        "paper/control_plane/q3_official_api_amendment_002k.json"
    ),
    predecessor_amendment_public_path=(
        "paper/control_plane/q3_official_api_amendment_002j.json"
    ),
)


PROVIDERS = {
    "deepseek_official": ProviderSpec(
        provider_id="deepseek_official",
        provider_organization="DeepSeek",
        official_endpoint="https://api.deepseek.com/models",
        credential_environment_variable="DEEPSEEK_API_KEY",
        selected_request_model="deepseek-v4-pro",
    ),
    "qwen_official": ProviderSpec(
        provider_id="qwen_official",
        provider_organization="Alibaba Cloud DashScope",
        official_endpoint="https://dashscope.aliyuncs.com/compatible-mode/v1/models",
        credential_environment_variable="DASHSCOPE_API_KEY",
        selected_request_model="qwen3-coder-plus-2025-09-23",
    ),
}


@dataclass(frozen=True)
class HttpResult:
    status_code: int
    headers: Mapping[str, str]
    body: bytes


class CatalogTransport(Protocol):
    def get(
        self,
        *,
        url: str,
        headers: Mapping[str, str],
        timeout_sec: int,
        max_response_body_bytes: int,
    ) -> HttpResult:
        """Perform one bounded, non-redirecting GET request."""


class HttpxCatalogTransport:
    def get(
        self,
        *,
        url: str,
        headers: Mapping[str, str],
        timeout_sec: int,
        max_response_body_bytes: int,
    ) -> HttpResult:
        chunks: list[bytes] = []
        size = 0
        try:
            with httpx.Client(
                timeout=max(1, int(timeout_sec)),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                with client.stream("GET", url, headers=dict(headers)) as response:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > max_response_body_bytes:
                            raise CatalogSnapshotError("catalog response exceeded the byte limit")
                        chunks.append(bytes(chunk))
                    return HttpResult(
                        status_code=int(response.status_code),
                        headers={
                            str(key): str(value)
                            for key, value in response.headers.items()
                        },
                        body=b"".join(chunks),
                    )
        except CatalogSnapshotError:
            raise
        except httpx.HTTPError as exc:
            raise CatalogSnapshotError(
                f"catalog transport failed: {type(exc).__name__}"
            ) from None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def _stable_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return _sha256_bytes(encoded)


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant is forbidden: {value}")


def _strict_json_loads(value: bytes) -> Any:
    return json.loads(
        value.decode("utf-8"),
        object_pairs_hook=_strict_object,
        parse_constant=_reject_json_constant,
    )


def _read_hashed_json_object(
    path: Path,
    *,
    label: str = "authorization amendment",
) -> tuple[dict[str, Any], str]:
    try:
        raw = Path(path).read_bytes()
        payload = _strict_json_loads(raw)
    except (OSError, UnicodeError, ValueError) as exc:
        raise CatalogSnapshotError(
            f"{label} is not strict JSON: {type(exc).__name__}"
        ) from None
    if not isinstance(payload, dict):
        raise CatalogSnapshotError(f"{label} must be a JSON object")
    return payload, _sha256_bytes(raw)


def _read_json_object(
    path: Path,
    *,
    label: str = "authorization amendment",
) -> dict[str, Any]:
    return _read_hashed_json_object(path, label=label)[0]


def _parse_utc(value: object, *, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise CatalogSnapshotError(f"{label} is missing")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        raise CatalogSnapshotError(f"{label} is not an ISO-8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CatalogSnapshotError(f"{label} is not UTC")
    return parsed


def _validate_public_relative_path(value: str) -> None:
    candidate = Path(value)
    if (
        not value
        or candidate.is_absolute()
        or ".." in candidate.parts
        or candidate.as_posix() != value
    ):
        raise CatalogSnapshotError("authorization amendment public path is invalid")


def _validate_self_hash(
    payload: Mapping[str, Any],
    *,
    field: str,
    label: str,
) -> str:
    claimed = payload.get(field)
    projection = {key: value for key, value in payload.items() if key != field}
    if not isinstance(claimed, str) or claimed != _stable_hash(projection):
        raise CatalogSnapshotError(f"{label} self-hash is invalid")
    return claimed


def _resolve_bound_path(value: object, *, label: str) -> Path:
    if not isinstance(value, str) or not value or ".." in Path(value).parts:
        raise CatalogSnapshotError(f"{label} path is invalid")
    candidate = Path(value)
    return candidate.resolve() if candidate.is_absolute() else (ROOT / candidate).resolve()


def _parse_created_date(value: object, *, label: str) -> date:
    if not isinstance(value, str):
        raise CatalogSnapshotError(f"{label} is missing")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise CatalogSnapshotError(f"{label} is not an ISO-8601 date") from None
    if parsed.isoformat() != value:
        raise CatalogSnapshotError(f"{label} is not an ISO-8601 date")
    return parsed


def authorize_catalog_observation(
    paths: GovernancePaths = DEFAULT_GOVERNANCE_PATHS,
) -> CatalogAuthorization:
    amendment_path = Path(paths.authorization_amendment)
    if not amendment_path.is_file():
        raise CatalogSnapshotError("A002k catalog authorization amendment is missing")
    if Path(paths.a003).exists():
        raise CatalogSnapshotError("A003 already exists; catalog refresh is closed")
    if Path(paths.schedule).exists():
        raise CatalogSnapshotError("formal schedule already exists; catalog refresh is closed")
    _validate_public_relative_path(paths.authorization_amendment_public_path)
    _validate_public_relative_path(paths.predecessor_amendment_public_path)
    predecessor_path = Path(paths.predecessor_amendment)
    if not predecessor_path.is_file():
        raise CatalogSnapshotError("A002j predecessor amendment is missing")
    amendment_names = sorted(
        (
            candidate.name
            for candidate in amendment_path.parent.glob(
                "q3_official_api_amendment_002*.json"
            )
            if candidate.is_file()
        ),
        key=str.casefold,
    )
    if amendment_names and amendment_names[-1] != amendment_path.name:
        raise CatalogSnapshotError("A002k is not the latest credential-governance amendment")
    payload = _read_json_object(amendment_path)
    claimed = _validate_self_hash(
        payload,
        field="amendment_sha256",
        label="A002k amendment",
    )
    authorization = payload.get("authorization_scope")
    gate = payload.get("execution_freeze_gate")
    observability = payload.get("observability_at_freeze")
    confirmation = payload.get("post_a002j_user_confirmation")
    admissibility = payload.get("admissibility")
    non_retroactivity = payload.get("non_retroactivity")
    preserved_history = payload.get("preserved_audit_history")
    amends = payload.get("amends")
    predecessor_binding = (
        amends.get("official_api_amendment_002j")
        if isinstance(amends, Mapping)
        else None
    )
    predecessor_payload = _read_json_object(predecessor_path)
    predecessor_claimed = _validate_self_hash(
        predecessor_payload,
        field="amendment_sha256",
        label="A002j amendment",
    )
    predecessor_amends = predecessor_payload.get("amends")
    inadmissible_binding = (
        predecessor_amends.get("official_api_amendment_002i")
        if isinstance(predecessor_amends, Mapping)
        else None
    )
    if not isinstance(inadmissible_binding, Mapping):
        raise CatalogSnapshotError("A002j does not preserve the inadmissible A002i")
    inadmissible_path = _resolve_bound_path(
        inadmissible_binding.get("path"),
        label="A002j A002i binding",
    )
    if not inadmissible_path.is_file():
        raise CatalogSnapshotError("A002j-bound A002i amendment is missing")
    inadmissible_payload = _read_json_object(
        inadmissible_path,
        label="A002i amendment",
    )
    inadmissible_claimed = _validate_self_hash(
        inadmissible_payload,
        field="amendment_sha256",
        label="A002i amendment",
    )
    predecessor_audit = predecessor_payload.get("audit_finding")
    predecessor_admissibility = predecessor_payload.get("admissibility")
    predecessor_remediation = predecessor_payload.get("credential_remediation")
    predecessor_authorization = predecessor_payload.get("authorization_scope")
    predecessor_non_retroactivity = predecessor_payload.get("non_retroactivity")
    predecessor_observability = predecessor_payload.get("observability_at_correction")
    expected_inadmissible_identity = {
        "path": inadmissible_binding.get("path"),
        "file_sha256": inadmissible_binding.get("file_sha256"),
        "self_sha256": inadmissible_binding.get("self_sha256"),
    }
    expected_predecessor_audit = {
        "finding_type": "unsupported_post_a002h_credential_rotation_attestation",
        "affected_artifact": expected_inadmissible_identity,
        "unsupported_claims": [
            (
                "All DeepSeek credentials exposed in the user-visible conversation "
                "were revoked after A002h."
            ),
            (
                "A distinct replacement DeepSeek credential was created after A002h."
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
    }
    predecessor_created = _parse_created_date(
        predecessor_payload.get("created_date"),
        label="A002j created_date",
    )
    created = _parse_created_date(
        payload.get("created_date"),
        label="A002k created_date",
    )
    recorded_at_utc = str(payload.get("recorded_at_utc") or "")
    recorded_at = _parse_utc(recorded_at_utc, label="A002k recorded_at_utc")
    if (
        payload.get("artifact_type") != "q3_official_api_protocol_amendment"
        or payload.get("schema_version") != 1
        or payload.get("amendment_id") != AUTHORIZATION_AMENDMENT_ID
        or payload.get("status") != A002K_STATUS
        or created != recorded_at.date()
        or predecessor_created > created
        or predecessor_payload.get("artifact_type")
        != "q3_official_api_protocol_amendment"
        or predecessor_payload.get("schema_version") != 1
        or predecessor_payload.get("amendment_id") != PREDECESSOR_AMENDMENT_ID
        or predecessor_payload.get("status") != A002J_STATUS
        or inadmissible_payload.get("artifact_type")
        != "q3_official_api_protocol_amendment"
        or inadmissible_payload.get("schema_version") != 1
        or inadmissible_payload.get("amendment_id") != INADMISSIBLE_AMENDMENT_ID
        or inadmissible_binding.get("file_sha256") != _sha256_file(inadmissible_path)
        or inadmissible_binding.get("self_sha256") != inadmissible_claimed
        or inadmissible_binding.get("preserved_byte_for_byte") is not True
        or predecessor_audit != expected_predecessor_audit
        or predecessor_admissibility
        != {
            "a002i_credential_attestation_admissible": False,
            "a002i_may_directly_unlock_a003": False,
            "a002i_catalog_authorization_may_be_reused": False,
            "existing_excluded_pilots_reclassified_as_confirmatory": False,
            "required_next_credential_governance_artifact": (
                "q3_official_api_amendment_002k.json"
            ),
        }
        or predecessor_remediation
        != {
            "plaintext_credential_in_conversation_must_be_treated_as_exposed": True,
            "explicit_revocation_confirmation_received_after_a002j": False,
            "distinct_replacement_creation_confirmation_received_after_a002j": False,
            "replacement_local_only_storage_confirmation_received_after_a002j": False,
            "credential_value_must_not_be_sent_in_chat_or_persisted": True,
            "required_user_action": (
                "Revoke every DeepSeek credential exposed in the user-visible "
                "conversation, create a distinct replacement, set it only in the "
                "local DEEPSEEK_API_KEY environment variable, and explicitly confirm "
                "those actions after A002j without disclosing the value."
            ),
            "successor_rule": (
                "Only an explicit user confirmation made after this correction may "
                "support A002k. A002k must preserve A002i and A002j, must not retain "
                "or hash any credential value, and must not reclassify excluded pilot "
                "outcomes."
            ),
        }
        or predecessor_authorization
        != {
            "new_api_calls_authorized_by_this_correction": False,
            "authenticated_catalog_observation_calls_allowed": False,
            "new_excluded_pilot_generation_authorized": False,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
            "credential_values_retained": False,
        }
        or predecessor_non_retroactivity
        != {
            "prior_amendments_modified": False,
            "prior_catalog_or_pilot_evidence_modified_or_deleted": False,
            "formal_official_api_outcomes_observed_before_this_correction": False,
            "formal_schedule_existed_at_this_correction": False,
            "q3_a003_existed_at_this_correction": False,
        }
        or predecessor_observability
        != {
            "formal_official_api_generation_attempt_count_observed_in_workspace": 0,
            "formal_schedule_exists": False,
            "q3_a003_exists": False,
        }
        or not isinstance(predecessor_binding, Mapping)
        or predecessor_binding.get("path")
        != paths.predecessor_amendment_public_path
        or predecessor_binding.get("file_sha256") != _sha256_file(predecessor_path)
        or predecessor_binding.get("self_sha256") != predecessor_claimed
        or predecessor_binding.get("preserved_byte_for_byte") is not True
        or preserved_history
        != {
            "official_api_amendment_002i": {
                **dict(inadmissible_binding),
                "credential_attestation_admissible": False,
                "may_directly_unlock_a003": False,
            },
            "official_api_amendment_002j": {
                "audit_finding_preserved": True,
                "prior_credential_blocker_retroactively_erased": False,
                "superseded_only_by_post_a002j_confirmation": True,
            },
        }
        or not isinstance(confirmation, Mapping)
        or confirmation.get("confirmation_received_after_a002j") is not True
        or confirmation.get(
            "all_previously_exposed_deepseek_credentials_revoked_confirmed"
        )
        is not True
        or confirmation.get("distinct_replacement_credential_created_confirmed")
        is not True
        or confirmation.get("replacement_credential_local_environment_only_confirmed")
        is not True
        or confirmation.get("replacement_environment_variable_name")
        != "DEEPSEEK_API_KEY"
        or confirmation.get("credential_value_received_in_confirmation") is not False
        or confirmation.get(
            "credential_value_read_compared_retained_or_hashed_by_agent"
        )
        is not False
        or confirmation.get("provider_side_revocation_independently_verified") is not False
        or authorization
        != {
            "preexisting_user_authorization_for_official_api_calls_and_fees_retained": True,
            "authenticated_catalog_observation_calls_allowed": True,
            "new_excluded_pilot_generation_authorized_by_this_artifact": False,
            "formal_generation_authorized": False,
            "schedule_creation_authorized": False,
            "formal_authorization_requires_q3_a003": True,
            "credential_values_retained": False,
        }
        or admissibility
        != {
            "a002i_credential_attestation_admissible": False,
            "a002j_correction_preserved": True,
            "a002k_may_serve_as_credential_governance_predecessor_for_a003": True,
            "a002k_alone_may_unlock_a003": False,
            "existing_excluded_pilots_retained_as_excluded_evidence": True,
            "existing_excluded_pilots_included_in_confirmatory_denominator": False,
        }
        or non_retroactivity
        != {
            "prior_amendments_modified": False,
            "prior_catalog_or_pilot_evidence_modified_or_deleted": False,
            "excluded_pilots_reclassified_as_confirmatory": False,
            "formal_official_api_outcomes_observed_before_this_amendment": False,
            "authenticated_catalog_http_requests_observed_after_a002j_before_a002k": 0,
            "formal_schedule_existed_at_this_amendment": False,
            "q3_a003_existed_at_this_amendment": False,
        }
        or not isinstance(gate, Mapping)
        or gate.get("credential_provenance_ready") is not True
        or gate.get("fresh_pre_schedule_provider_catalogs_ready") is not False
        or gate.get("ready_for_external_preregistration") is not False
        or gate.get("formal_model_generation_allowed") is not False
        or gate.get("schedule_creation_allowed") is not False
        or gate.get("ready_for_schedule") is not False
        or not isinstance(observability, Mapping)
        or observability.get(
            "formal_official_api_generation_attempt_count_observed_in_workspace"
        )
        != 0
        or observability.get("formal_schedule_exists") is not False
        or observability.get("q3_a003_exists") is not False
    ):
        raise CatalogSnapshotError("A002k does not authorize this catalog observation")
    return CatalogAuthorization(
        amendment_id=AUTHORIZATION_AMENDMENT_ID,
        amendment_public_path=paths.authorization_amendment_public_path,
        amendment_file_sha256=_sha256_file(amendment_path),
        amendment_self_sha256=claimed,
        recorded_at_utc=recorded_at_utc,
    )


def _validate_frozen_generation_rows(
    path: Path,
    *,
    artifact_type: str,
    expected_row_count: int,
    manifest_file_sha256: str,
    execution_mode: str,
    provider_ids: Sequence[str],
) -> tuple[dict[str, Any], str]:
    if not path.is_file():
        raise CatalogSnapshotError(
            "frozen generation stages are required before post-campaign catalog"
        )
    stage, file_sha256 = _read_hashed_json_object(path, label=path.name)
    _validate_self_hash(
        stage,
        field="stage_sha256",
        label=path.name,
    )
    rows = stage.get("rows")
    if (
        stage.get("artifact_type") != artifact_type
        or stage.get("schema_version") != 1
        or stage.get("campaign_manifest_file_sha256") != manifest_file_sha256
        or stage.get("execution_mode") != execution_mode
        or stage.get("formal_outcome_eligible") is not True
        or stage.get("row_count") != expected_row_count
        or not isinstance(rows, list)
        or len(rows) != expected_row_count
    ):
        raise CatalogSnapshotError(f"frozen generation stage differs: {path.name}")
    counts = {provider: 0 for provider in provider_ids}
    for row in rows:
        row_provider = row.get("provider_id") if isinstance(row, Mapping) else None
        if not isinstance(row_provider, str) or row_provider not in counts:
            raise CatalogSnapshotError(f"frozen generation stage differs: {path.name}")
        counts[row_provider] += 1
    if expected_row_count % len(provider_ids) != 0 or set(counts.values()) != {
        expected_row_count // len(provider_ids)
    }:
        raise CatalogSnapshotError(f"frozen generation stage differs: {path.name}")
    return stage, file_sha256


def _post_campaign_authorization(
    paths: GovernancePaths,
    *,
    provider_id: str,
    campaign_root: Path,
    output_path: Path,
) -> tuple[CatalogAuthorization, datetime, dict[str, Any]]:
    amendment_path = Path(paths.a003).resolve()
    schedule_path = Path(paths.schedule).resolve()
    if not amendment_path.is_file():
        raise CatalogSnapshotError("A003 post-campaign catalog authorization is missing")
    if not schedule_path.is_file():
        raise CatalogSnapshotError("formal schedule is missing for post-campaign catalog")
    amendment = _read_json_object(amendment_path, label="A003 amendment")
    amendment_sha256 = _validate_self_hash(
        amendment,
        field="amendment_sha256",
        label="A003 amendment",
    )
    authorization = amendment.get("authorization_scope")
    formal = amendment.get("formal_execution")
    provider_ids = formal.get("provider_ids") if isinstance(formal, Mapping) else None
    post_catalog_bindings = (
        formal.get("post_campaign_catalog_bindings")
        if isinstance(formal, Mapping)
        else None
    )
    bindings = formal.get("bindings") if isinstance(formal, Mapping) else None
    collector_binding = (
        bindings.get("catalog_collector") if isinstance(bindings, Mapping) else None
    )
    amends = amendment.get("amends")
    predecessor_binding = (
        amends.get("pilot_freeze_amendment") if isinstance(amends, Mapping) else None
    )
    if (
        amendment.get("artifact_type") != "q3_official_api_protocol_amendment"
        or amendment.get("schema_version") != 1
        or amendment.get("status") != "frozen_for_execution"
        or not isinstance(amendment.get("amendment_id"), str)
        or not amendment["amendment_id"]
        or not isinstance(authorization, Mapping)
        or authorization.get("official_api_calls_authorized") is not True
        or authorization.get("formal_api_experiment_authorized") is not True
        or authorization.get("formal_generation_authorized") is not True
        or authorization.get("post_campaign_catalog_observation_authorized") is not True
        or not isinstance(formal, Mapping)
        or formal.get("status") != "frozen_for_execution"
        or formal.get("provider_identity_gate")
        != POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
        or not isinstance(provider_ids, list)
        or not provider_ids
        or any(not isinstance(item, str) or not item for item in provider_ids)
        or len(set(provider_ids)) != len(provider_ids)
        or provider_id not in provider_ids
        or not isinstance(post_catalog_bindings, list)
        or len(post_catalog_bindings) != len(provider_ids)
        or any(not isinstance(row, Mapping) for row in post_catalog_bindings)
        or not isinstance(collector_binding, Mapping)
        or not isinstance(predecessor_binding, Mapping)
        or predecessor_binding.get("file_sha256")
        != _sha256_file(Path(paths.authorization_amendment))
        or predecessor_binding.get("preserved_byte_for_byte") is not True
    ):
        raise CatalogSnapshotError("A003 does not authorize post-campaign catalog observation")
    frozen_post_paths: dict[str, Path] = {}
    for raw_row in post_catalog_bindings:
        row = dict(raw_row)
        frozen_provider_id = row.get("provider_id")
        if (
            set(row) != {
                "provider_id",
                "path",
                "artifact_existed_at_a003_freeze",
            }
            or not isinstance(frozen_provider_id, str)
            or frozen_provider_id not in provider_ids
            or frozen_provider_id in frozen_post_paths
            or row.get("artifact_existed_at_a003_freeze") is not False
        ):
            raise CatalogSnapshotError("A003 post-campaign catalog path bindings differ")
        frozen_post_paths[frozen_provider_id] = _resolve_bound_path(
            row.get("path"),
            label="A003 post-campaign catalog binding",
        )
    if (
        set(frozen_post_paths) != set(provider_ids)
        or len(set(frozen_post_paths.values())) != len(frozen_post_paths)
    ):
        raise CatalogSnapshotError("A003 post-campaign catalog path bindings differ")
    if frozen_post_paths[provider_id] != Path(output_path).resolve():
        raise CatalogSnapshotError(
            "post-campaign catalog output differs from the A003 frozen path"
        )
    collector_path = _resolve_bound_path(
        collector_binding.get("path"),
        label="A003 catalog collector binding",
    )
    if (
        collector_path != Path(__file__).resolve()
        or collector_binding.get("sha256") != _sha256_file(collector_path)
    ):
        raise CatalogSnapshotError("A003 catalog collector binding differs")
    frozen_at_utc = str(amendment.get("frozen_at_utc") or "")
    _parse_utc(frozen_at_utc, label="A003 frozen_at_utc")

    root = Path(campaign_root).resolve()
    downstream_paths = (
        root / "terminal_candidate_index.json",
        root / "custodian_release.json",
        root / "campaign_incomplete.json",
        root / "provider_identity_gate.json",
        root / "confirmation_claims",
        root / "confirmation_stage.json",
        root / "campaign_completion.json",
        root / "evidence_manifest.json",
    )
    if any(path.exists() for path in downstream_paths):
        raise CatalogSnapshotError(
            "post-campaign catalog window is closed by downstream evidence"
        )
    manifest_path = root / "campaign_manifest.json"
    if not manifest_path.is_file():
        raise CatalogSnapshotError(
            "campaign manifest is required before post-campaign catalog"
        )
    manifest, manifest_file_sha256 = _read_hashed_json_object(
        manifest_path,
        label="campaign manifest",
    )
    _validate_self_hash(
        manifest,
        field="campaign_manifest_sha256",
        label="campaign manifest",
    )
    formal_amendment = manifest.get("formal_amendment")
    derived_schedule = manifest.get("derived_schedule")
    manifest_providers = manifest.get("providers")
    manifest_provider_ids = (
        [row.get("provider_id") for row in manifest_providers]
        if isinstance(manifest_providers, list)
        and all(isinstance(row, Mapping) for row in manifest_providers)
        else []
    )
    if (
        manifest.get("artifact_type")
        != "q3_official_api_formal_campaign_manifest"
        or manifest.get("schema_version") != 1
        or manifest.get("execution_mode") != "official_formal"
        or manifest.get("formal_outcome_eligible") is not True
        or not isinstance(formal_amendment, Mapping)
        or _resolve_bound_path(
            formal_amendment.get("path"),
            label="campaign A003 binding",
        )
        != amendment_path
        or formal_amendment.get("file_sha256") != _sha256_file(amendment_path)
        or formal_amendment.get("amendment_sha256") != amendment_sha256
        or not isinstance(derived_schedule, Mapping)
        or _resolve_bound_path(
            derived_schedule.get("path"),
            label="campaign schedule binding",
        )
        != schedule_path
        or derived_schedule.get("file_sha256") != _sha256_file(schedule_path)
        or len(manifest_provider_ids) != len(provider_ids)
        or set(manifest_provider_ids) != set(provider_ids)
    ):
        raise CatalogSnapshotError("campaign manifest differs from A003 or provider")

    execution_mode = str(manifest.get("execution_mode") or "")
    one_shot_path = root / "one_shot_stage.json"
    one_shot_stage, one_shot_file_sha256 = _validate_frozen_generation_rows(
        one_shot_path,
        artifact_type="q3_official_api_one_shot_stage",
        expected_row_count=480,
        manifest_file_sha256=manifest_file_sha256,
        execution_mode=execution_mode,
        provider_ids=provider_ids,
    )
    repair_path = root / "repair_stage.json"
    repair_stage, repair_file_sha256 = _validate_frozen_generation_rows(
        repair_path,
        artifact_type="q3_official_api_repair_stage",
        expected_row_count=240,
        manifest_file_sha256=manifest_file_sha256,
        execution_mode=execution_mode,
        provider_ids=provider_ids,
    )
    generation_path = root / "generation_stage.json"
    if not generation_path.is_file():
        raise CatalogSnapshotError(
            "frozen generation stages are required before post-campaign catalog"
        )
    generation, generation_file_sha256 = _read_hashed_json_object(
        generation_path,
        label="generation stage",
    )
    _validate_self_hash(
        generation,
        field="stage_sha256",
        label="generation stage",
    )
    logical_calls = generation.get("logical_generation_call_count")
    physical_attempts = generation.get("physical_http_attempt_count")
    if (
        generation.get("artifact_type") != "q3_official_api_generation_stage"
        or generation.get("schema_version") != 1
        or generation.get("campaign_manifest_file_sha256") != manifest_file_sha256
        or generation.get("execution_mode") != execution_mode
        or generation.get("dispatch_order")
        != "block_provider_two_one_shots_then_bounded_repair"
        or generation.get("scheduled_block_count") != 120
        or generation.get("terminal_policy_cell_count") != 720
        or generation.get("one_shot_stage_sha256")
        != one_shot_stage["stage_sha256"]
        or generation.get("repair_stage_sha256") != repair_stage["stage_sha256"]
        or not isinstance(logical_calls, int)
        or isinstance(logical_calls, bool)
        or logical_calls < 480
        or not isinstance(physical_attempts, int)
        or isinstance(physical_attempts, bool)
        or physical_attempts < logical_calls
    ):
        raise CatalogSnapshotError("formal generation stage is not complete and frozen")

    request_paths = sorted(
        root.rglob("request.json"),
        key=lambda item: (item.as_posix().casefold(), item.as_posix()),
    )
    attempt_paths = sorted(
        root.rglob("attempt.json"),
        key=lambda item: (item.as_posix().casefold(), item.as_posix()),
    )
    request_providers: dict[Path, str] = {}
    attempt_providers: dict[Path, str] = {}
    projection: list[dict[str, str]] = []
    for request_path in request_paths:
        request, file_sha256 = _read_hashed_json_object(
            request_path,
            label="campaign request",
        )
        provider_configuration = request.get("provider_configuration")
        request_provider = (
            provider_configuration.get("provider_id")
            if isinstance(provider_configuration, Mapping)
            else None
        )
        if (
            request.get("artifact_type") != "q3_official_api_request"
            or request.get("schema_version") != 1
            or not isinstance(request_provider, str)
            or request_provider not in provider_ids
        ):
            raise CatalogSnapshotError("campaign request artifact differs")
        request_providers[request_path.parent.resolve()] = request_provider
        projection.append(
            {
                "path": request_path.relative_to(root).as_posix(),
                "file_sha256": file_sha256,
            }
        )

    finished_times: list[datetime] = []
    provider_attempt_counts = {item: 0 for item in provider_ids}
    for attempt_path in attempt_paths:
        attempt, file_sha256 = _read_hashed_json_object(
            attempt_path,
            label="campaign attempt",
        )
        if (
            attempt.get("artifact_type") != "q3_official_api_attempt"
            or attempt.get("schema_version") != 1
        ):
            raise CatalogSnapshotError("campaign attempt artifact type differs")
        attempt_provider = attempt.get("provider_id")
        if attempt_provider not in provider_attempt_counts:
            raise CatalogSnapshotError("campaign attempt provider differs")
        started = _parse_utc(
            attempt.get("started_at_utc"),
            label="campaign attempt started_at_utc",
        )
        finished = _parse_utc(
            attempt.get("finished_at_utc"),
            label="campaign attempt finished_at_utc",
        )
        if finished < started:
            raise CatalogSnapshotError("campaign attempt time order differs")
        provider_attempt_counts[attempt_provider] += 1
        attempt_providers[attempt_path.parent.resolve()] = attempt_provider
        projection.append(
            {
                "path": attempt_path.relative_to(root).as_posix(),
                "file_sha256": file_sha256,
            }
        )
        finished_times.append(finished)
    if set(request_providers) != set(attempt_providers) or any(
        request_providers[path] != attempt_providers[path]
        for path in request_providers.keys() & attempt_providers.keys()
    ):
        raise CatalogSnapshotError("campaign request/attempt evidence is incomplete")
    if any(count == 0 for count in provider_attempt_counts.values()):
        raise CatalogSnapshotError(
            "campaign has no attempts for every A003-bound provider"
        )
    if not finished_times:
        raise CatalogSnapshotError("campaign has no post-campaign-bound attempts")
    projection.sort(key=lambda row: (row["path"].casefold(), row["path"]))
    global_last_attempt_finished = max(finished_times)
    post_campaign_binding: dict[str, Any] = {
        "campaign_manifest_file_sha256": manifest_file_sha256,
        "one_shot_stage": {
            "file_sha256": one_shot_file_sha256,
            "stage_sha256": one_shot_stage["stage_sha256"],
        },
        "repair_stage": {
            "file_sha256": repair_file_sha256,
            "stage_sha256": repair_stage["stage_sha256"],
        },
        "generation_stage": {
            "file_sha256": generation_file_sha256,
            "stage_sha256": generation["stage_sha256"],
        },
        "request_attempt_file_count": len(projection),
        "request_attempt_projection_sha256": _stable_hash(projection),
        "global_last_attempt_finished_at_utc": (
            global_last_attempt_finished.isoformat(timespec="milliseconds")
        ),
    }
    post_campaign_binding["state_sha256"] = _stable_hash(post_campaign_binding)
    try:
        public_path = amendment_path.relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        public_path = str(amendment_path)
    return (
        CatalogAuthorization(
            amendment_id=str(amendment["amendment_id"]),
            amendment_public_path=public_path,
            amendment_file_sha256=_sha256_file(amendment_path),
            amendment_self_sha256=amendment_sha256,
            recorded_at_utc=frozen_at_utc,
        ),
        global_last_attempt_finished,
        post_campaign_binding,
    )


def _artifact_bytes(value: Mapping[str, Any]) -> bytes:
    return (
        json.dumps(
            dict(value),
            allow_nan=False,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")


def _write_new_artifact(path: Path, value: Mapping[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    if path.exists():
        raise CatalogSnapshotError(f"catalog artifact already exists: {path}")
    if temporary.exists():
        raise CatalogSnapshotError(
            f"stale temporary catalog artifact requires audit: {temporary}"
        )
    try:
        with temporary.open("xb") as handle:
            handle.write(_artifact_bytes(value))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise CatalogSnapshotError(
                f"catalog artifact appeared during collection: {path}"
            ) from None
    finally:
        if temporary.exists():
            temporary.unlink()


def _header(headers: Mapping[str, str], name: str) -> str:
    values = [
        str(value).strip()
        for key, value in headers.items()
        if str(key).casefold() == name.casefold()
    ]
    if not values:
        return ""
    if len(values) != 1:
        raise CatalogSnapshotError(f"catalog response repeated the {name} header")
    value = values[0]
    if len(value) > 512 or any(ord(character) < 32 for character in value):
        raise CatalogSnapshotError(f"catalog response {name} header is invalid")
    return value


def _response_echoes_credential(response: HttpResult, credential: str) -> bool:
    credential_bytes = credential.encode("utf-8")
    if credential_bytes in response.body:
        return True
    return any(
        credential in str(key) or credential in str(value)
        for key, value in response.headers.items()
    )


def _model_rows(body: bytes) -> list[dict[str, str]]:
    try:
        payload = _strict_json_loads(body)
    except (UnicodeError, ValueError) as exc:
        raise CatalogSnapshotError(
            f"catalog response is not strict UTF-8 JSON: {type(exc).__name__}"
        ) from None
    if not isinstance(payload, Mapping) or not isinstance(payload.get("data"), list):
        raise CatalogSnapshotError("catalog response must contain a data array")
    if payload.get("has_more") not in (None, False):
        raise CatalogSnapshotError("catalog response indicates another page")
    for field in ("next", "next_page", "after"):
        if payload.get(field) not in (None, "", []):
            raise CatalogSnapshotError("catalog response contains an unconsumed page cursor")
    rows: list[dict[str, str]] = []
    for index, item in enumerate(payload["data"]):
        if not isinstance(item, Mapping):
            raise CatalogSnapshotError(f"catalog model row {index} is not an object")
        model_id = item.get("id")
        if (
            not isinstance(model_id, str)
            or not model_id
            or len(model_id) > MODEL_ID_MAX_CHARS
            or any(ord(character) < 33 or ord(character) > 126 for character in model_id)
        ):
            raise CatalogSnapshotError(f"catalog model row {index} has an invalid id")
        row = {"id": model_id}
        for field in ("object", "owned_by"):
            candidate = item.get(field)
            if candidate is not None:
                if (
                    not isinstance(candidate, str)
                    or len(candidate) > MODEL_ID_MAX_CHARS
                    or any(ord(character) < 32 or ord(character) > 126 for character in candidate)
                ):
                    raise CatalogSnapshotError(
                        f"catalog model row {index} has an invalid {field}"
                    )
                row[field] = candidate
        rows.append(row)
    rows.sort(key=lambda row: (row["id"].casefold(), row["id"]))
    identifiers = [row["id"] for row in rows]
    if not rows:
        raise CatalogSnapshotError("catalog response contains no models")
    if len(set(identifiers)) != len(identifiers):
        raise CatalogSnapshotError("catalog response contains duplicate model ids")
    return rows


def _provider_observation(
    spec: ProviderSpec,
    rows: Sequence[Mapping[str, str]],
) -> tuple[dict[str, Any], bool]:
    all_ids = [str(row["id"]) for row in rows]
    selected_observed = spec.selected_request_model in all_ids
    if spec.provider_id == "qwen_official":
        code_ids = [model_id for model_id in all_ids if "coder" in model_id.casefold()]
        if not code_ids:
            raise CatalogSnapshotError("Qwen catalog contains no coder model identifiers")
        return (
            {
                "code_model_ids_observed": code_ids,
                "selection_made_before_generation_pilot": True,
            },
            selected_observed,
        )
    if spec.provider_id == "deepseek_official":
        return (
            {
                "models_observed": [
                    {
                        key: str(row[key])
                        for key in ("id", "object", "owned_by")
                        if key in row
                    }
                    for row in rows
                ],
                "selection_made_before_any_deepseek_generation": True,
            },
            selected_observed,
        )
    raise CatalogSnapshotError(f"unsupported provider: {spec.provider_id}")


def collect_catalog(
    *,
    provider_id: str,
    output_path: Path,
    transport: CatalogTransport,
    environment: Mapping[str, str] = os.environ,
    clock: Callable[[], str] = _utc_now,
    monotonic: Callable[[], float] = time.perf_counter,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    governance_paths: GovernancePaths = DEFAULT_GOVERNANCE_PATHS,
    observation_purpose: str = PRE_SCHEDULE_OBSERVATION_PURPOSE,
    campaign_root: Path | None = None,
) -> dict[str, Any]:
    spec = PROVIDERS.get(provider_id)
    if spec is None:
        raise CatalogSnapshotError(f"unsupported provider: {provider_id}")
    output_path = Path(output_path)
    if output_path.exists():
        raise CatalogSnapshotError(f"catalog artifact already exists: {output_path}")
    global_last_attempt_finished: datetime | None = None
    post_campaign_binding: dict[str, Any] | None = None
    if observation_purpose == PRE_SCHEDULE_OBSERVATION_PURPOSE:
        if campaign_root is not None:
            raise CatalogSnapshotError(
                "campaign root is forbidden for pre-schedule catalog observation"
            )
        authorization = authorize_catalog_observation(governance_paths)
    elif observation_purpose == POST_CAMPAIGN_OBSERVATION_PURPOSE:
        if campaign_root is None:
            raise CatalogSnapshotError(
                "campaign root is required for post-campaign catalog observation"
            )
        (
            authorization,
            global_last_attempt_finished,
            post_campaign_binding,
        ) = _post_campaign_authorization(
            governance_paths,
            provider_id=provider_id,
            campaign_root=campaign_root,
            output_path=output_path,
        )
    else:
        raise CatalogSnapshotError(
            f"unsupported catalog observation purpose: {observation_purpose}"
        )
    credential = environment.get(spec.credential_environment_variable)
    if not isinstance(credential, str) or not credential.strip():
        raise CatalogSnapshotError(
            f"required credential environment variable is unavailable: "
            f"{spec.credential_environment_variable}"
        )
    credential = credential.strip()
    request_started_at_utc = clock()
    request_started = _parse_utc(
        request_started_at_utc,
        label="catalog request_started_at_utc",
    )
    if request_started <= _parse_utc(
        authorization.recorded_at_utc,
        label="catalog authorization time",
    ):
        raise CatalogSnapshotError("catalog observation does not postdate its authorization")
    if (
        global_last_attempt_finished is not None
        and request_started <= global_last_attempt_finished
    ):
        raise CatalogSnapshotError(
            "post-campaign catalog observation does not postdate all campaign attempts"
        )
    started = monotonic()
    try:
        response = transport.get(
            url=spec.official_endpoint,
            headers={"Authorization": f"Bearer {credential}", "Accept": "application/json"},
            timeout_sec=timeout_sec,
            max_response_body_bytes=MAX_RESPONSE_BODY_BYTES,
        )
    except Exception as exc:
        raise CatalogSnapshotError(
            f"catalog request failed for {provider_id}: {type(exc).__name__}"
        ) from None
    elapsed_ms = max(0, round((monotonic() - started) * 1000))
    request_finished_at_utc = clock()
    request_finished = _parse_utc(
        request_finished_at_utc,
        label="catalog request_finished_at_utc",
    )
    if request_finished < request_started:
        raise CatalogSnapshotError("catalog request timestamps are reversed")
    if not isinstance(response.status_code, int) or isinstance(response.status_code, bool):
        raise CatalogSnapshotError("catalog response status is invalid")
    if response.status_code != 200:
        raise CatalogSnapshotError(
            f"catalog request failed for {provider_id}: HTTP {response.status_code}"
        )
    if len(response.body) > MAX_RESPONSE_BODY_BYTES:
        raise CatalogSnapshotError("catalog response exceeded the byte limit")
    if _response_echoes_credential(response, credential):
        raise CatalogSnapshotError("catalog response echoed credential material")
    content_type = _header(response.headers, "content-type")
    media_type = content_type.partition(";")[0].strip().casefold()
    if media_type != "application/json":
        raise CatalogSnapshotError("catalog response content type is not application/json")
    rows = _model_rows(response.body)
    provider_fields, selected_observed = _provider_observation(spec, rows)
    if observation_purpose == PRE_SCHEDULE_OBSERVATION_PURPOSE:
        postflight_authorization = authorize_catalog_observation(governance_paths)
        postflight_global_last_attempt = None
        postflight_binding = None
    else:
        (
            postflight_authorization,
            postflight_global_last_attempt,
            postflight_binding,
        ) = (
            _post_campaign_authorization(
                governance_paths,
                provider_id=provider_id,
                campaign_root=Path(campaign_root),
                output_path=output_path,
            )
        )
    if (
        postflight_authorization != authorization
        or postflight_global_last_attempt != global_last_attempt_finished
        or postflight_binding != post_campaign_binding
    ):
        raise CatalogSnapshotError("catalog authorization changed during observation")
    payload: dict[str, Any] = {
        "artifact_type": "q3_official_provider_catalog_manifest",
        "schema_version": 1,
        "provider_id": spec.provider_id,
        "provider_organization": spec.provider_organization,
        "official_endpoint": spec.official_endpoint,
        "request_method": "GET",
        "request_started_at_utc": request_started_at_utc,
        "request_finished_at_utc": request_finished_at_utc,
        "observed_at_utc": request_finished_at_utc,
        "elapsed_ms": elapsed_ms,
        "http_status": response.status_code,
        "content_type": content_type,
        "response_date_header": _header(response.headers, "date"),
        "response_body_bytes": len(response.body),
        "response_body_size_limit_bytes": MAX_RESPONSE_BODY_BYTES,
        "decoded_response_body_sha256": _sha256_bytes(response.body),
        "response_body_retained": False,
        "credential_environment_variable": spec.credential_environment_variable,
        "credential_value_retained": False,
        "authorization_header_retained": False,
        "raw_request_or_response_headers_retained": False,
        "generation_performed_by_catalog_request": False,
        "retry_count": 0,
        "selected_request_model": spec.selected_request_model,
        "selected_request_model_observed": selected_observed,
        "observation_purpose": observation_purpose,
        "pagination_complete": True,
        "authorization_amendment": authorization.identity_payload,
        "collector_file_sha256": _sha256_file(Path(__file__).resolve()),
        "catalog_refresh_after_excluded_pilots": True,
        "selection_changed_by_refresh": False,
        "selection_rule": (
            "Retain the model identifier frozen before the excluded pilots. This "
            "refresh only checks continued catalog availability and does not use "
            "pilot or outcome data to select or replace a model."
        ),
        "formal_identity_limit": (
            "This authenticated catalog observation binds only a provider-exposed "
            "request identifier. It does not expose hidden weight hashes or prove "
            "bitwise-stable provider behavior."
        ),
    }
    if post_campaign_binding is not None:
        payload["post_campaign_binding"] = post_campaign_binding
    payload.update(provider_fields)
    payload["manifest_sha256"] = _stable_hash(payload)
    _write_new_artifact(output_path, payload)
    return payload


def _default_output(
    provider_id: str,
    *,
    observed_at_utc: datetime | None = None,
    observation_purpose: str = PRE_SCHEDULE_OBSERVATION_PURPOSE,
) -> Path:
    spec = PROVIDERS.get(provider_id)
    if spec is None:
        raise CatalogSnapshotError(f"unsupported provider: {provider_id}")
    observed_at = observed_at_utc or datetime.now(timezone.utc)
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise CatalogSnapshotError("default catalog output time must be timezone-aware")
    if observation_purpose not in {
        PRE_SCHEDULE_OBSERVATION_PURPOSE,
        POST_CAMPAIGN_OBSERVATION_PURPOSE,
    }:
        raise CatalogSnapshotError(
            f"unsupported catalog observation purpose: {observation_purpose}"
        )
    date_stamp = observed_at.astimezone(timezone.utc).strftime("%Y%m%d")
    phase = (
        "_post"
        if observation_purpose == POST_CAMPAIGN_OBSERVATION_PURPOSE
        else ""
    )
    output_name = f"{spec.provider_id}_catalog{phase}_{date_stamp}.json"
    return ROOT / "paper" / "control_plane" / "provider_manifests" / output_name


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Freeze one authenticated official /models catalog observation."
    )
    parser.add_argument("--provider", required=True, choices=sorted(PROVIDERS, key=str.casefold))
    parser.add_argument(
        "--output",
        type=Path,
        help="Immutable output path; defaults to the dated provider-manifest path.",
    )
    parser.add_argument(
        "--observation-purpose",
        choices=(PRE_SCHEDULE_OBSERVATION_PURPOSE, POST_CAMPAIGN_OBSERVATION_PURPOSE),
        default=PRE_SCHEDULE_OBSERVATION_PURPOSE,
    )
    parser.add_argument(
        "--campaign-root",
        type=Path,
        help="Required only for post-campaign identity revalidation.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    output_path = args.output or _default_output(
        args.provider,
        observation_purpose=args.observation_purpose,
    )
    try:
        payload = collect_catalog(
            provider_id=args.provider,
            output_path=output_path,
            transport=HttpxCatalogTransport(),
            observation_purpose=args.observation_purpose,
            campaign_root=args.campaign_root,
        )
    except CatalogSnapshotError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"provider={args.provider}")
    print(f"artifact={output_path}")
    print(f"manifest_sha256={payload['manifest_sha256']}")
    print(f"selected_request_model_observed={str(payload['selected_request_model_observed']).lower()}")
    return 0 if payload["selected_request_model_observed"] is True else 3


if __name__ == "__main__":
    raise SystemExit(main())
