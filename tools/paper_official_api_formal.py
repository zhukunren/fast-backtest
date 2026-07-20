"""Execute a frozen, resumable official-API Q3 campaign.

This control-plane runner deliberately sits above
``paper_official_api_experiment``.  The lower-level adapter owns individual
HTTP attempts and candidate validation; this module owns the formal freeze,
global phase barriers, budgets, and campaign-wide evidence closure.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import inspect
import json
import os
import secrets
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import paper_local_model_experiment as local
from tools import paper_official_api_experiment as api
from tools import paper_q3_blinded_review as blinded_review
from tools import paper_q3_experiment as q3
from tools import paper_q3_preregistration_bundle as preregistration
from tools import paper_runtime_conformance as runtime_conformance


DEFAULT_AMENDMENT = ROOT / "paper" / "control_plane" / "q3_official_api_amendment_003.json"
DEFAULT_SCHEDULE = ROOT / "paper" / "control_plane" / "q3_official_api_execution_schedule.json"
DEFAULT_PROTOCOL = ROOT / "paper" / "control_plane" / "q3_confirmatory_protocol.json"
DEFAULT_TASKS = ROOT / "paper" / "control_plane" / "q3_tasks.json"
DEFAULT_ORACLE = ROOT / "paper" / "control_plane" / "q3_oracle_manifest.json"
DEFAULT_ANALYSIS = ROOT / "paper" / "control_plane" / "q3_analysis_plan.json"
DEFAULT_ANALYSIS_ADDENDUM = (
    ROOT / "paper" / "control_plane" / "q3_official_api_analysis_addendum_002.json"
)
DEFAULT_RUBRIC = ROOT / "paper" / "control_plane" / "q3_task_semantic_rubric.json"
DEFAULT_ADAPTER = Path(api.__file__).resolve()
DEFAULT_RUNTIME_ORACLE = Path(runtime_conformance.__file__).resolve()
DEFAULT_FORMAL_RUNNER = Path(__file__).resolve()
DEFAULT_ADAPTER_TESTS = ROOT / "tests" / "test_paper_official_api_experiment.py"
DEFAULT_RUNTIME_ORACLE_TESTS = ROOT / "tests" / "test_paper_runtime_conformance.py"
DEFAULT_FORMAL_RUNNER_TESTS = ROOT / "tests" / "test_paper_official_api_formal.py"
DEFAULT_ANALYSIS_RUNNER = ROOT / "tools" / "paper_q3_official_analysis.py"
DEFAULT_ANALYSIS_RUNNER_TESTS = ROOT / "tests" / "test_paper_q3_official_analysis.py"
DEFAULT_BLINDED_REVIEW_RUNNER = ROOT / "tools" / "paper_q3_blinded_review.py"
DEFAULT_BLINDED_REVIEW_RUNNER_TESTS = ROOT / "tests" / "test_paper_q3_blinded_review.py"
DEFAULT_LOCAL_MODEL_ADAPTER = Path(local.__file__).resolve()
DEFAULT_LOCAL_MODEL_ADAPTER_TESTS = (
    ROOT / "tests" / "test_paper_local_model_experiment.py"
)
DEFAULT_PREREGISTRATION_RUNNER = Path(preregistration.__file__).resolve()
DEFAULT_PREREGISTRATION_RUNNER_TESTS = (
    ROOT / "tests" / "test_paper_q3_preregistration_bundle.py"
)
DEFAULT_CATALOG_COLLECTOR = ROOT / "tools" / "paper_provider_catalog_snapshot.py"
DEFAULT_CATALOG_COLLECTOR_TESTS = (
    ROOT / "tests" / "test_paper_provider_catalog_snapshot.py"
)
DEFAULT_PILOT_FREEZE_AMENDMENT = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002k.json"
)
DEFAULT_QWEN_CATALOG = (
    ROOT / "paper" / "control_plane" / "provider_manifests" / "qwen_official_catalog.json"
)
DEFAULT_DEEPSEEK_CATALOG = (
    ROOT / "paper" / "control_plane" / "provider_manifests" / "deepseek_official_catalog.json"
)
DEFAULT_EXTERNAL_PREREGISTRATION = (
    ROOT / "paper" / "control_plane" / "q3_official_api_external_preregistration.json"
)
DEFAULT_PREREGISTRATION_ARCHIVE = (
    ROOT / "paper" / "control_plane" / "q3_official_api_preregistration_bundle.zip"
)
DEFAULT_EXTERNAL_PREREGISTRATION_METADATA = (
    ROOT / "paper" / "control_plane" / "q3_official_api_external_preregistration_metadata.json"
)
DEFAULT_EXTERNAL_PREREGISTRATION_REDOWNLOAD = (
    ROOT / "paper" / "control_plane" / "q3_official_api_external_preregistration_bundle.zip"
)
DEFAULT_HIDDEN_FIXTURE_CUSTODIAN_COMMITMENT = (
    ROOT / "paper" / "control_plane" / "q3_hidden_fixture_custodian_commitment.json"
)
DEFAULT_HIDDEN_FIXTURE_SEALED_PACKAGE = (
    ROOT / "paper" / "control_plane" / "q3_hidden_fixture_sealed_package.bin"
)
DEFAULT_REVIEWER_COMMITMENT_1 = (
    ROOT / "paper" / "control_plane" / "q3_semantic_reviewer_commitment_1.json"
)
DEFAULT_REVIEWER_COMMITMENT_2 = (
    ROOT / "paper" / "control_plane" / "q3_semantic_reviewer_commitment_2.json"
)
DEFAULT_PREREGISTRATION_BUNDLE = (
    ROOT / "paper" / "control_plane" / "q3_official_api_preregistration_bundle.json"
)
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "paper_control_plane" / "q3_official_api_formal"

REQUIRED_PROVIDER_IDS = ("deepseek_official", "qwen_official")
CATALOG_RESPONSE_BODY_SIZE_LIMIT_BYTES = 2_000_000
CATALOG_OBSERVATION_PURPOSE = "fresh_pre_schedule_revalidation"
CATALOG_AUTHORIZATION_AMENDMENT_ID = (
    "Q3-A002k-post-a002j-credential-rotation-confirmation"
)
CATALOG_COMMON_KEYS = frozenset(
    {
        "artifact_type",
        "schema_version",
        "provider_id",
        "provider_organization",
        "official_endpoint",
        "request_method",
        "request_started_at_utc",
        "request_finished_at_utc",
        "observed_at_utc",
        "elapsed_ms",
        "http_status",
        "content_type",
        "response_date_header",
        "response_body_bytes",
        "response_body_size_limit_bytes",
        "decoded_response_body_sha256",
        "response_body_retained",
        "credential_environment_variable",
        "credential_value_retained",
        "authorization_header_retained",
        "raw_request_or_response_headers_retained",
        "generation_performed_by_catalog_request",
        "retry_count",
        "selected_request_model",
        "selected_request_model_observed",
        "catalog_refresh_after_excluded_pilots",
        "selection_changed_by_refresh",
        "selection_rule",
        "formal_identity_limit",
        "observation_purpose",
        "pagination_complete",
        "authorization_amendment",
        "collector_file_sha256",
        "manifest_sha256",
    }
)
CATALOG_PROVIDER_CONTRACTS: dict[str, dict[str, str]] = {
    "qwen_official": {
        "provider_organization": "Alibaba Cloud DashScope",
        "official_endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1/models",
        "credential_environment_variable": "DASHSCOPE_API_KEY",
        "selected_request_model": "qwen3-coder-plus-2025-09-23",
        "model_list_field": "code_model_ids_observed",
        "selection_flag": "selection_made_before_generation_pilot",
    },
    "deepseek_official": {
        "provider_organization": "DeepSeek",
        "official_endpoint": "https://api.deepseek.com/models",
        "credential_environment_variable": "DEEPSEEK_API_KEY",
        "selected_request_model": "deepseek-v4-pro",
        "model_list_field": "models_observed",
        "selection_flag": "selection_made_before_any_deepseek_generation",
    },
}
REQUIRED_AMENDMENT_ID_PREFIX = "Q3-A003-"
FORMAL_EXECUTION_MODE = "official_formal"
TEST_EXECUTION_MODE = "test_only_nonconfirmatory"
MAX_CAMPAIGN_WINDOW_HOURS = 72
TRANSPORT_FAILURE_PAUSE_THRESHOLD = 5
TRANSPORT_FAILURE_PAUSE_SECONDS = 15 * 60
FORMAL_SCHEDULE_SEED = 20260719
SCHEDULE_GENERATOR_SYMBOL = "tools.paper_q3_experiment.generate_counterbalanced_schedule"
CUSTODIAN_SIGNATURE_ALGORITHM = "RSASSA-PKCS1-v1_5-SHA256"
CUSTODIAN_RELEASE_CONDITIONS = {
    "campaign_deviations_frozen_before_release": True,
    "confirmation_material_released_only_after_all_conditions": True,
    "terminal_index_covers_all_720_policy_cells": True,
    "terminal_index_validated_before_release": True,
}
CUSTODIAN_COMMITMENT_KEYS = {
    "artifact_type",
    "schema_version",
    "status",
    "custodian_id_sha256",
    "identity_commitment_sha256",
    "public_key_fingerprint_sha256",
    "independent_of_manuscript_authors_and_system_developers",
    "independent_of_semantic_reviewers",
    "no_conflict_of_interest",
    "design_fingerprint_sha256",
    "fixture_salted_commitment_sha256",
    "sealed_confirmation_package_sha256",
    "confirmation_runner_file_sha256",
    "confirmation_generator_file_sha256",
    "confirmation_fixture_manifest_sha256",
    "release_conditions",
    "post_release_generation_prohibited",
    "fixture_payload_released_before_terminal_index",
    "prepared_at_utc",
    "signature_material",
    "commitment_sha256",
}
PREREGISTERED_BINDING_TRANSFORMS = {
    "pilot_freeze_amendment": "raw",
    "protocol": "raw",
    "tasks": "raw",
    "oracle_manifest": "raw",
    "analysis_plan": "raw",
    "analysis_addendum": "raw",
    "semantic_rubric": "raw",
    "official_api_adapter": "raw",
    "official_api_adapter_tests": "raw",
    "runtime_oracle": "raw",
    "runtime_oracle_tests": "raw",
    "formal_runner": "raw",
    "formal_runner_tests": "raw",
    "analysis_runner": "raw",
    "analysis_runner_tests": "raw",
    "blinded_review_runner": "raw",
    "blinded_review_runner_tests": "raw",
    "local_model_adapter": "raw",
    "local_model_adapter_tests": "raw",
    "preregistration_runner": "raw",
    "preregistration_runner_tests": "raw",
    "catalog_collector": "raw",
    "catalog_collector_tests": "raw",
    "qwen_catalog": "provider_catalog_public",
    "deepseek_catalog": "provider_catalog_public",
    "schedule_generator": "raw",
}
REQUIRED_BINDINGS = (
    "pilot_freeze_amendment",
    "protocol",
    "tasks",
    "oracle_manifest",
    "analysis_plan",
    "analysis_addendum",
    "semantic_rubric",
    "official_api_adapter",
    "official_api_adapter_tests",
    "runtime_oracle",
    "runtime_oracle_tests",
    "formal_runner",
    "formal_runner_tests",
    "analysis_runner",
    "analysis_runner_tests",
    "blinded_review_runner",
    "blinded_review_runner_tests",
    "local_model_adapter",
    "local_model_adapter_tests",
    "preregistration_runner",
    "preregistration_runner_tests",
    "catalog_collector",
    "catalog_collector_tests",
    "qwen_catalog",
    "deepseek_catalog",
    "external_preregistration",
    "preregistration_archive",
    "external_preregistration_metadata",
    "external_preregistration_redownload",
    "hidden_fixture_custodian_commitment",
    "hidden_fixture_sealed_package",
    "independent_reviewer_commitment_1",
    "independent_reviewer_commitment_2",
    "preregistration_bundle",
    "schedule_generator",
)
DEFAULT_BINDING_PATHS = {
    "pilot_freeze_amendment": DEFAULT_PILOT_FREEZE_AMENDMENT,
    "official_api_adapter_tests": DEFAULT_ADAPTER_TESTS,
    "runtime_oracle_tests": DEFAULT_RUNTIME_ORACLE_TESTS,
    "formal_runner_tests": DEFAULT_FORMAL_RUNNER_TESTS,
    "analysis_runner": DEFAULT_ANALYSIS_RUNNER,
    "analysis_runner_tests": DEFAULT_ANALYSIS_RUNNER_TESTS,
    "blinded_review_runner": DEFAULT_BLINDED_REVIEW_RUNNER,
    "blinded_review_runner_tests": DEFAULT_BLINDED_REVIEW_RUNNER_TESTS,
    "local_model_adapter": DEFAULT_LOCAL_MODEL_ADAPTER,
    "local_model_adapter_tests": DEFAULT_LOCAL_MODEL_ADAPTER_TESTS,
    "preregistration_runner": DEFAULT_PREREGISTRATION_RUNNER,
    "preregistration_runner_tests": DEFAULT_PREREGISTRATION_RUNNER_TESTS,
    "catalog_collector": DEFAULT_CATALOG_COLLECTOR,
    "catalog_collector_tests": DEFAULT_CATALOG_COLLECTOR_TESTS,
    "qwen_catalog": DEFAULT_QWEN_CATALOG,
    "deepseek_catalog": DEFAULT_DEEPSEEK_CATALOG,
    "external_preregistration": DEFAULT_EXTERNAL_PREREGISTRATION,
    "preregistration_archive": DEFAULT_PREREGISTRATION_ARCHIVE,
    "external_preregistration_metadata": DEFAULT_EXTERNAL_PREREGISTRATION_METADATA,
    "external_preregistration_redownload": DEFAULT_EXTERNAL_PREREGISTRATION_REDOWNLOAD,
    "hidden_fixture_custodian_commitment": DEFAULT_HIDDEN_FIXTURE_CUSTODIAN_COMMITMENT,
    "hidden_fixture_sealed_package": DEFAULT_HIDDEN_FIXTURE_SEALED_PACKAGE,
    "independent_reviewer_commitment_1": DEFAULT_REVIEWER_COMMITMENT_1,
    "independent_reviewer_commitment_2": DEFAULT_REVIEWER_COMMITMENT_2,
    "preregistration_bundle": DEFAULT_PREREGISTRATION_BUNDLE,
    "schedule_generator": Path(q3.__file__).resolve(),
}
EXPECTED_BUDGET = {
    "provider_count": 2,
    "planned_task_count": 60,
    "replicates_per_task": 2,
    "one_shot_arms_per_block": 2,
    "maximum_repairs_per_block": 2,
    "transport_retries_per_logical_call": 1,
    "planned_blocks_per_provider": 120,
    "planned_policy_cells_per_provider": 360,
    "planned_policy_cells_total": 720,
    "logical_generation_calls_per_provider": 480,
    "logical_generation_calls_total": 960,
    "physical_http_attempts_per_provider": 960,
    "physical_http_attempts_total": 1920,
}


class FormalCampaignError(ValueError):
    """Raised when formal execution or retained evidence fails closed."""


class FormalCampaignPaused(FormalCampaignError):
    """Raised after a durable transport-pause receipt has stopped dispatch."""


@dataclass(frozen=True)
class FrozenBudget:
    provider_count: int
    planned_task_count: int
    replicates_per_task: int
    one_shot_arms_per_block: int
    maximum_repairs_per_block: int
    transport_retries_per_logical_call: int
    planned_blocks_per_provider: int
    planned_policy_cells_per_provider: int
    planned_policy_cells_total: int
    logical_generation_calls_per_provider: int
    logical_generation_calls_total: int
    physical_http_attempts_per_provider: int
    physical_http_attempts_total: int

    @property
    def payload(self) -> dict[str, int]:
        return {key: int(getattr(self, key)) for key in EXPECTED_BUDGET}


@dataclass(frozen=True)
class FormalContext:
    amendment_path: Path
    amendment: dict[str, Any]
    protocol_path: Path
    tasks_path: Path
    oracle_path: Path
    analysis_path: Path
    analysis_addendum_path: Path
    rubric_path: Path
    adapter_path: Path
    runtime_oracle_path: Path
    formal_runner_path: Path
    schedule_path: Path
    schedule: dict[str, Any]
    protocol: dict[str, Any]
    tasks: tuple[dict[str, str], ...]
    blocks: tuple[q3.Block, ...]
    configs: tuple[api.ProviderConfig, ...]
    pilot_bindings: tuple[dict[str, Any], ...]
    bindings: dict[str, dict[str, Any]]
    budget: FrozenBudget
    preregistration_verification: dict[str, Any]
    a003_frozen_at_utc: str

    @property
    def task_by_id(self) -> dict[str, dict[str, str]]:
        return {task["id"]: task for task in self.tasks}

    @property
    def provider_ids(self) -> tuple[str, ...]:
        return tuple(config.provider_id for config in self.configs)


@dataclass(frozen=True)
class Credential:
    api_key: str
    environment_name: str


@dataclass(frozen=True)
class BudgetSnapshot:
    logical_by_provider: dict[str, int]
    physical_by_provider: dict[str, int]
    logical_total: int
    physical_total: int


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def _stable_hash(value: Any) -> str:
    return q3._stable_hash(value)


def _json_artifact_bytes(value: Mapping[str, Any]) -> bytes:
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


def _parse_frozen_utc(value: object, *, label: str) -> datetime:
    if not isinstance(value, str) or len(value) != 20 or not value.endswith("Z"):
        raise FormalCampaignError(
            f"{label} must use canonical YYYY-MM-DDTHH:MM:SSZ UTC form"
        )
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc
        )
    except ValueError as exc:
        raise FormalCampaignError(f"{label} is not a valid UTC timestamp") from exc


def _decode_base64url(
    value: object,
    *,
    label: str,
    minimum_bytes: int = 1,
    maximum_bytes: int = 2048,
) -> bytes:
    if not isinstance(value, str) or not value or "=" in value:
        raise FormalCampaignError(f"{label} is not canonical unpadded base64url")
    try:
        raw = base64.b64decode(
            value + "=" * (-len(value) % 4),
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError) as exc:
        raise FormalCampaignError(f"{label} is not valid base64url") from exc
    if (
        not minimum_bytes <= len(raw) <= maximum_bytes
        or base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != value
    ):
        raise FormalCampaignError(f"{label} is not canonical base64url")
    return raw


def _verify_custodian_signature(commitment: Mapping[str, Any]) -> None:
    material = commitment.get("signature_material")
    if not isinstance(material, Mapping) or set(material) != {
        "algorithm",
        "public_key_jwk",
        "signature_base64url",
        "signed_payload_sha256",
    }:
        raise FormalCampaignError("custodian signature material schema differs")
    if material.get("algorithm") != CUSTODIAN_SIGNATURE_ALGORITHM:
        raise FormalCampaignError("custodian signature algorithm differs")
    public_key = material.get("public_key_jwk")
    if (
        not isinstance(public_key, Mapping)
        or set(public_key) != {"e", "kty", "n"}
        or public_key.get("kty") != "RSA"
    ):
        raise FormalCampaignError("custodian signing public key schema differs")
    if _stable_hash(public_key) != commitment.get("public_key_fingerprint_sha256"):
        raise FormalCampaignError("custodian public-key fingerprint differs")
    modulus_bytes = _decode_base64url(
        public_key.get("n"),
        label="custodian RSA modulus",
        minimum_bytes=256,
        maximum_bytes=1024,
    )
    exponent_bytes = _decode_base64url(
        public_key.get("e"),
        label="custodian RSA exponent",
        minimum_bytes=1,
        maximum_bytes=4,
    )
    if modulus_bytes[0] == 0 or exponent_bytes[0] == 0:
        raise FormalCampaignError("custodian RSA key integers are not minimally encoded")
    modulus = int.from_bytes(modulus_bytes, "big")
    exponent = int.from_bytes(exponent_bytes, "big")
    if modulus.bit_length() < 2048 or modulus % 2 != 1 or exponent != 65537:
        raise FormalCampaignError("custodian RSA public key is outside the frozen profile")

    unsigned = {
        key: value
        for key, value in commitment.items()
        if key not in {"commitment_sha256", "signature_material"}
    }
    signed_payload_sha256 = _stable_hash(unsigned)
    if material.get("signed_payload_sha256") != signed_payload_sha256:
        raise FormalCampaignError("custodian signed payload binding differs")
    signature = _decode_base64url(
        material.get("signature_base64url"),
        label="custodian RSA signature",
        minimum_bytes=len(modulus_bytes),
        maximum_bytes=len(modulus_bytes),
    )
    signature_value = int.from_bytes(signature, "big")
    if signature_value >= modulus:
        raise FormalCampaignError("custodian RSA signature is outside the modulus")
    encoded = pow(signature_value, exponent, modulus).to_bytes(
        len(modulus_bytes), "big"
    )
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + bytes.fromhex(
        signed_payload_sha256
    )
    padding_length = len(modulus_bytes) - len(digest_info) - 3
    expected = b"\x00\x01" + b"\xff" * padding_length + b"\x00" + digest_info
    if padding_length < 8 or encoded != expected:
        raise FormalCampaignError("custodian commitment signature verification failed")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = api._strict_json_loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise FormalCampaignError(f"invalid JSON artifact: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FormalCampaignError(f"JSON artifact must be an object: {path}")
    return value


def _write_bytes_atomic(path: Path, value: bytes) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.tmp")
    if temporary.exists():
        raise FormalCampaignError(f"stale temporary evidence file requires audit: {temporary}")
    try:
        with temporary.open("xb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        if temporary.exists():
            temporary.unlink()
        raise


def _write_json_atomic(path: Path, value: Mapping[str, Any]) -> None:
    payload = (
        json.dumps(
            dict(value),
            allow_nan=False,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    _write_bytes_atomic(Path(path), payload)


def _write_immutable_json(path: Path, value: Mapping[str, Any]) -> dict[str, Any]:
    expected = dict(value)
    destination = Path(path)
    if destination.is_file():
        observed = _read_json(destination)
        if observed != expected:
            raise FormalCampaignError(f"immutable formal artifact differs: {destination}")
        return observed
    if destination.exists():
        raise FormalCampaignError(f"formal artifact path is not a file: {destination}")
    _write_json_atomic(destination, expected)
    return expected


@contextmanager
def _campaign_lock(output_root: Path) -> Iterator[None]:
    root = Path(output_root).resolve()
    root.parent.mkdir(parents=True, exist_ok=True)
    lock_path = root.parent / f".{root.name}.campaign.lock"
    owner_token = secrets.token_hex(32)
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise FormalCampaignError(f"formal campaign is locked by another process: {lock_path}") from exc
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(
                json.dumps(
                    {
                        "artifact_type": "q3_official_api_campaign_lock",
                        "schema_version": 1,
                        "pid": os.getpid(),
                        "owner_token": owner_token,
                        "created_at_utc": _utc_now(),
                    },
                    allow_nan=False,
                    ensure_ascii=True,
                    sort_keys=True,
                )
                + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())
        yield
    finally:
        if not lock_path.is_file():
            raise FormalCampaignError(f"formal campaign lock disappeared while held: {lock_path}")
        observed = _read_json(lock_path)
        if observed.get("owner_token") != owner_token or observed.get("pid") != os.getpid():
            raise FormalCampaignError(f"formal campaign lock ownership changed while held: {lock_path}")
        lock_path.unlink()


def _with_self_hash(payload: Mapping[str, Any], field: str) -> dict[str, Any]:
    result = dict(payload)
    result[field] = _stable_hash(result)
    return result


def _validate_self_hash(payload: Mapping[str, Any], field: str, label: str) -> None:
    claimed = str(payload.get(field) or "")
    projection = {key: value for key, value in payload.items() if key != field}
    if claimed != _stable_hash(projection):
        raise FormalCampaignError(f"{label} self-hash is invalid")


def _is_sha256(value: object) -> bool:
    text = str(value or "").casefold()
    return len(text) == 64 and all(character in "0123456789abcdef" for character in text)


def _binding_path(binding: Mapping[str, Any]) -> Path:
    raw = str(binding.get("path") or "")
    if not raw:
        raise FormalCampaignError("formal artifact binding path is empty")
    candidate = Path(raw)
    return candidate.resolve() if candidate.is_absolute() else (ROOT / candidate).resolve()


def _validate_file_binding(binding_id: str, binding: Any, expected_path: Path) -> dict[str, Any]:
    if not isinstance(binding, Mapping):
        raise FormalCampaignError(f"formal execution binding is missing: {binding_id}")
    path = Path(expected_path).resolve()
    if _binding_path(binding) != path:
        raise FormalCampaignError(f"formal execution binding path differs: {binding_id}")
    if not path.is_file():
        raise FormalCampaignError(f"formal execution artifact is missing: {binding_id}: {path}")
    expected_hash = str(binding.get("sha256") or "").casefold()
    actual_hash = _sha256_file(path)
    if expected_hash != actual_hash:
        raise FormalCampaignError(
            f"formal execution binding hash mismatch: {binding_id}: "
            f"expected {expected_hash}, observed {actual_hash}"
        )
    return dict(binding)


def _validate_a003_freeze(
    amendment: Mapping[str, Any],
    *,
    formal: Mapping[str, Any],
    gate: Mapping[str, Any],
    bindings: Mapping[str, Mapping[str, Any]],
    schedule_path: Path,
) -> datetime:
    amendment_id = str(amendment.get("amendment_id") or "")
    if not amendment_id.startswith(REQUIRED_AMENDMENT_ID_PREFIX):
        raise FormalCampaignError("formal amendment is not an explicit Q3-A003 successor")
    frozen_at = _parse_frozen_utc(
        amendment.get("frozen_at_utc"),
        label="A003 freeze time",
    )
    if frozen_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise FormalCampaignError("A003 freeze time is in the future")
    if formal.get("status") != "frozen_for_execution":
        raise FormalCampaignError("formal execution section is not frozen for execution")
    if formal.get("formal_outcomes_observed_before_freeze") is not False:
        raise FormalCampaignError("A003 does not attest that formal outcomes were unobserved")
    if formal.get("schedule_frozen_before_generation") is not True:
        raise FormalCampaignError("A003 does not attest that the schedule preceded generation")
    derivation = formal.get("schedule_derivation")
    if not isinstance(derivation, Mapping):
        raise FormalCampaignError("A003 schedule derivation commitment is missing")
    generator_binding = bindings["schedule_generator"]
    if (
        derivation.get("status") != "frozen_for_post_a003_derivation"
        or _binding_path(derivation) != Path(schedule_path).resolve()
        or derivation.get("seed") != FORMAL_SCHEDULE_SEED
        or derivation.get("generator_symbol") != SCHEDULE_GENERATOR_SYMBOL
        or str(derivation.get("generator_file_sha256") or "").casefold()
        != str(generator_binding.get("sha256") or "").casefold()
        or derivation.get("amendment_binding") != "a003_file_sha256"
        or derivation.get("block_count") != 120
        or derivation.get("one_shot_cell_count") != 240
        or derivation.get("schedule_file_prebound") is not False
    ):
        raise FormalCampaignError("A003 schedule derivation commitment differs")
    required_gate_flags = (
        "ready_for_execution",
        "external_preregistration_verified",
        "hidden_fixture_custodian_commitment_frozen",
        "independent_reviewer_commitments_frozen",
        "formal_analysis_implementation_frozen",
        "provider_catalogs_frozen",
    )
    missing_flags = [key for key in required_gate_flags if gate.get(key) is not True]
    if missing_flags:
        raise FormalCampaignError(
            "formal A003 prerequisite flags are incomplete: " + ", ".join(missing_flags)
        )
    amends = amendment.get("amends")
    predecessor = amends.get("pilot_freeze_amendment") if isinstance(amends, Mapping) else None
    expected = bindings["pilot_freeze_amendment"]
    if (
        not isinstance(predecessor, Mapping)
        or _binding_path(predecessor) != _binding_path(expected)
        or str(predecessor.get("file_sha256") or "").casefold()
        != str(expected.get("sha256") or "").casefold()
        or predecessor.get("preserved_byte_for_byte") is not True
    ):
        raise FormalCampaignError(
            "formal A003 predecessor binding differs from the frozen pilot-governance amendment"
        )
    return frozen_at


def _hidden_fixture_commitment(
    bindings: Mapping[str, Mapping[str, Any]],
    *,
    design_fingerprint_sha256: str | None = None,
    a003_frozen_at: datetime | None = None,
) -> dict[str, Any]:
    path = _binding_path(bindings["hidden_fixture_custodian_commitment"])
    commitment = _read_json(path)
    if path.read_bytes() != _json_artifact_bytes(commitment):
        raise FormalCampaignError(
            "hidden-fixture custodian commitment is not canonically serialized"
        )
    _validate_self_hash(
        commitment,
        "commitment_sha256",
        "hidden-fixture custodian commitment",
    )
    required_hashes = (
        "confirmation_runner_file_sha256",
        "confirmation_generator_file_sha256",
        "confirmation_fixture_manifest_sha256",
        "fixture_salted_commitment_sha256",
        "sealed_confirmation_package_sha256",
        "identity_commitment_sha256",
        "public_key_fingerprint_sha256",
        "design_fingerprint_sha256",
    )
    if (
        set(commitment) != CUSTODIAN_COMMITMENT_KEYS
        or commitment.get("artifact_type")
        != "q3_hidden_fixture_custodian_commitment"
        or commitment.get("schema_version") != 2
        or commitment.get("status") != "frozen_before_formal_generation"
        or not _is_sha256(commitment.get("custodian_id_sha256"))
        or any(not _is_sha256(commitment.get(key)) for key in required_hashes)
        or commitment.get(
            "independent_of_manuscript_authors_and_system_developers"
        )
        is not True
        or commitment.get("independent_of_semantic_reviewers") is not True
        or commitment.get("no_conflict_of_interest") is not True
        or commitment.get("release_conditions") != CUSTODIAN_RELEASE_CONDITIONS
        or commitment.get("post_release_generation_prohibited") is not True
        or commitment.get("fixture_payload_released_before_terminal_index") is not False
        or commitment.get("sealed_confirmation_package_sha256")
        != str(bindings["hidden_fixture_sealed_package"].get("sha256") or "").casefold()
        or (
            design_fingerprint_sha256 is not None
            and commitment.get("design_fingerprint_sha256")
            != design_fingerprint_sha256
        )
    ):
        raise FormalCampaignError("hidden-fixture custodian commitment is invalid")
    prepared_at = _parse_frozen_utc(
        commitment.get("prepared_at_utc"),
        label="custodian commitment preparation time",
    )
    if prepared_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise FormalCampaignError("custodian commitment preparation time is in the future")
    if a003_frozen_at is not None and prepared_at >= a003_frozen_at:
        raise FormalCampaignError(
            "custodian commitment was not prepared strictly before A003"
        )
    _verify_custodian_signature(commitment)
    return commitment


def _validate_reviewer_commitments(
    bindings: Mapping[str, Mapping[str, Any]],
    *,
    rubric_path: Path,
    design_fingerprint_sha256: str,
    a003_frozen_at: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    expected_rubric_sha256 = _sha256_file(rubric_path)
    expected_bindings = {
        "design_fingerprint_sha256": design_fingerprint_sha256,
        "task_corpus_file_sha256": bindings["tasks"].get("sha256"),
        "blinded_review_runner_file_sha256": bindings[
            "blinded_review_runner"
        ].get("sha256"),
    }
    commitments: list[dict[str, Any]] = []
    file_hashes: list[str] = []
    for binding_id in (
        "independent_reviewer_commitment_1",
        "independent_reviewer_commitment_2",
    ):
        path = _binding_path(bindings[binding_id])
        try:
            commitment = blinded_review.read_strict_json(path)
            if path.read_bytes() != blinded_review._json_bytes(commitment):
                raise blinded_review.BlindedReviewError(
                    "reviewer commitment is not canonically serialized"
                )
            blinded_review._validate_commitment(
                commitment,
                rubric_file_sha256=expected_rubric_sha256,
            )
            mismatches = [
                field
                for field, expected in expected_bindings.items()
                if commitment.get(field) != expected
            ]
            if mismatches:
                raise blinded_review.BlindedReviewError(
                    f"reviewer commitment frozen binding differs: {mismatches[0]}"
                )
        except (OSError, blinded_review.BlindedReviewError) as exc:
            raise FormalCampaignError(
                f"formal reviewer commitment is invalid: {binding_id}: {exc}"
            ) from exc
        signed_at = _parse_frozen_utc(
            commitment.get("signed_at_utc"),
            label=f"{binding_id} signature time",
        )
        if signed_at >= a003_frozen_at:
            raise FormalCampaignError(
                f"{binding_id} was not signed strictly before A003"
            )
        commitments.append(commitment)
        file_hashes.append(_sha256_file(path))
    try:
        blinded_review._validate_distinct_reviewer_commitments(
            commitments[0], commitments[1]
        )
    except blinded_review.BlindedReviewError as exc:
        raise FormalCampaignError(
            f"formal reviewer commitments are not independent: {exc}"
        ) from exc
    if file_hashes[0] == file_hashes[1]:
        raise FormalCampaignError(
            "formal reviewer commitments do not identify two distinct frozen first passes"
        )
    return commitments[0], commitments[1]


def _validate_external_preregistration(
    bindings: Mapping[str, Mapping[str, Any]],
    *,
    pilot_bindings: Sequence[Mapping[str, Any]],
    a003_frozen_at: datetime,
) -> dict[str, Any]:
    try:
        result = preregistration.verify_registration(
            archive_path=_binding_path(bindings["preregistration_archive"]),
            record_path=_binding_path(bindings["preregistration_bundle"]),
            receipt_path=_binding_path(bindings["external_preregistration"]),
            downloaded_archive_path=_binding_path(
                bindings["external_preregistration_redownload"]
            ),
            metadata_response_path=_binding_path(
                bindings["external_preregistration_metadata"]
            ),
        )
    except preregistration.PreregistrationBundleError as exc:
        raise FormalCampaignError(
            f"external preregistration evidence is invalid: {exc}"
        ) from exc
    if (
        result.get("verified") is not True
        or result.get("metadata_verified") is not True
        or result.get("independent_archive_redownload_verified") is not True
    ):
        raise FormalCampaignError("external preregistration verification is incomplete")
    receipt = _read_json(_binding_path(bindings["external_preregistration"]))
    try:
        registered_at = preregistration._parse_utc(
            receipt.get("registered_at_utc"),
            "receipt registered_at_utc",
        )
    except preregistration.PreregistrationBundleError as exc:
        raise FormalCampaignError(
            f"external preregistration timestamp is invalid: {exc}"
        ) from exc
    if registered_at >= a003_frozen_at:
        raise FormalCampaignError(
            "external preregistration was not completed strictly before A003"
        )

    archive_path = _binding_path(bindings["preregistration_archive"])
    try:
        observed = preregistration._inspect_archive_bytes(
            preregistration._read_bounded(
                archive_path,
                preregistration.MAX_ARCHIVE_BYTES,
                "bundle archive",
            )
        )
    except preregistration.PreregistrationBundleError as exc:
        raise FormalCampaignError(
            f"deterministic preregistration archive is invalid: {exc}"
        ) from exc
    manifest = observed.get("manifest")
    rows = manifest.get("entries") if isinstance(manifest, Mapping) else None
    if not isinstance(rows, list) or any(not isinstance(row, Mapping) for row in rows):
        raise FormalCampaignError("preregistration design manifest entries are invalid")
    unmatched = [dict(row) for row in rows]
    required_sources = [
        (
            binding_id,
            str(bindings[binding_id]["sha256"]).casefold(),
            transform,
        )
        for binding_id, transform in PREREGISTERED_BINDING_TRANSFORMS.items()
    ]
    required_sources.extend(
        (
            f"excluded_pilot:{binding.get('provider_id')}",
            str(binding.get("sha256") or "").casefold(),
            "pilot_summary_public",
        )
        for binding in pilot_bindings
    )
    missing_sources: list[str] = []
    for source_id, expected_hash, expected_transform in required_sources:
        match_index = next(
            (
                index
                for index, row in enumerate(unmatched)
                if str(row.get("source_sha256") or "").casefold() == expected_hash
                and row.get("transform") == expected_transform
            ),
            None,
        )
        if match_index is None:
            missing_sources.append(source_id)
        else:
            unmatched.pop(match_index)
    if missing_sources:
        raise FormalCampaignError(
            "preregistration bundle does not cover frozen formal sources: "
            + ", ".join(sorted(missing_sources, key=str.casefold))
        )
    if result.get("design_fingerprint_sha256") != manifest.get(
        "design_fingerprint_sha256"
    ):
        raise FormalCampaignError("preregistration design fingerprint differs")
    verified = dict(result)
    verified["registered_at_utc"] = str(receipt["registered_at_utc"])
    verified["receipt_sha256"] = str(receipt["receipt_sha256"])
    return verified


def _catalog_error(provider_id: str, detail: str) -> FormalCampaignError:
    return FormalCampaignError(
        f"authenticated provider catalog is invalid ({detail}): {provider_id}"
    )


def _parse_catalog_utc(value: Any, *, provider_id: str, field: str) -> datetime:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or "T" not in value
        or not value.endswith(("Z", "+00:00"))
    ):
        raise _catalog_error(provider_id, f"{field} is not UTC ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise _catalog_error(provider_id, f"{field} is not UTC ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise _catalog_error(provider_id, f"{field} is not UTC ISO-8601")
    return parsed


def _valid_catalog_model_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= 256
        and all(33 <= ord(character) <= 126 for character in value)
    )


def _catalog_model_ids(
    manifest: Mapping[str, Any],
    *,
    provider_id: str,
) -> list[str]:
    contract = CATALOG_PROVIDER_CONTRACTS[provider_id]
    field = contract["model_list_field"]
    raw_models = manifest.get(field)
    if not isinstance(raw_models, list) or not raw_models:
        raise _catalog_error(provider_id, f"{field} is empty or not a list")
    if provider_id == "qwen_official":
        if not all(
            _valid_catalog_model_id(model_id)
            and "coder" in model_id.casefold()
            for model_id in raw_models
        ):
            raise _catalog_error(provider_id, "Qwen coder model list is invalid")
        model_ids = list(raw_models)
    else:
        model_ids: list[str] = []
        for row in raw_models:
            if (
                not isinstance(row, Mapping)
                or "id" not in row
                or not set(row).issubset({"id", "object", "owned_by"})
                or not _valid_catalog_model_id(row.get("id"))
                or any(
                    not isinstance(row.get(optional), str) or not row.get(optional)
                    for optional in ("object", "owned_by")
                    if optional in row
                )
            ):
                raise _catalog_error(provider_id, "DeepSeek model row is invalid")
            model_ids.append(str(row["id"]))
    expected_order = sorted(model_ids, key=lambda item: (item.casefold(), item))
    if model_ids != expected_order or len(model_ids) != len(set(model_ids)):
        raise _catalog_error(provider_id, "model identifiers are not sorted and unique")
    return model_ids


def _validate_catalog_bindings(
    configs: Sequence[api.ProviderConfig],
    bindings: Mapping[str, Mapping[str, Any]],
) -> None:
    binding_ids = {
        "qwen_official": "qwen_catalog",
        "deepseek_official": "deepseek_catalog",
    }
    authorization_path = _binding_path(bindings["pilot_freeze_amendment"])
    authorization_manifest = _read_json(authorization_path)
    _validate_self_hash(
        authorization_manifest,
        "amendment_sha256",
        "catalog authorization amendment",
    )
    authorization_scope = authorization_manifest.get("authorization_scope")
    authorization_gate = authorization_manifest.get("execution_freeze_gate")
    if (
        authorization_manifest.get("artifact_type")
        != "q3_official_api_protocol_amendment"
        or authorization_manifest.get("schema_version") != 1
        or authorization_manifest.get("amendment_id")
        != CATALOG_AUTHORIZATION_AMENDMENT_ID
        or not isinstance(authorization_scope, Mapping)
        or authorization_scope.get("authenticated_catalog_observation_calls_allowed")
        is not True
        or authorization_scope.get("formal_generation_authorized") is not False
        or authorization_scope.get("schedule_creation_authorized") is not False
        or not isinstance(authorization_gate, Mapping)
        or authorization_gate.get("formal_model_generation_allowed") is not False
    ):
        raise FormalCampaignError(
            "catalog authorization amendment does not preserve the pre-formal gate"
        )
    authorization_recorded = _parse_catalog_utc(
        authorization_manifest.get("recorded_at_utc"),
        provider_id="catalog_authorization",
        field="recorded_at_utc",
    )
    authorization_self_sha256 = str(
        authorization_manifest.get("amendment_sha256") or ""
    )
    authorization_file_sha256 = str(
        bindings["pilot_freeze_amendment"].get("sha256") or ""
    ).casefold()
    collector_file_sha256 = str(
        bindings["catalog_collector"].get("sha256") or ""
    ).casefold()
    for config in configs:
        contract = CATALOG_PROVIDER_CONTRACTS.get(config.provider_id)
        if contract is None:
            raise _catalog_error(config.provider_id, "provider is unsupported")
        binding_id = binding_ids[config.provider_id]
        manifest = _read_json(_binding_path(bindings[binding_id]))
        expected_keys = CATALOG_COMMON_KEYS | {
            contract["model_list_field"],
            contract["selection_flag"],
        }
        if set(manifest) != expected_keys:
            raise _catalog_error(config.provider_id, "schema keys differ")
        _validate_self_hash(manifest, "manifest_sha256", f"{config.provider_id} catalog")
        manifest_sha256 = manifest.get("manifest_sha256")
        body_sha256 = manifest.get("decoded_response_body_sha256")
        observed_collector_sha256 = manifest.get("collector_file_sha256")
        if (
            not isinstance(manifest_sha256, str)
            or not _is_sha256(manifest_sha256)
            or manifest_sha256 != manifest_sha256.casefold()
            or not isinstance(body_sha256, str)
            or not _is_sha256(body_sha256)
            or body_sha256 != body_sha256.casefold()
            or not isinstance(observed_collector_sha256, str)
            or not _is_sha256(observed_collector_sha256)
            or observed_collector_sha256 != collector_file_sha256
        ):
            raise _catalog_error(config.provider_id, "SHA-256 field format differs")
        if (
            manifest.get("artifact_type") != "q3_official_provider_catalog_manifest"
            or type(manifest.get("schema_version")) is not int
            or manifest.get("schema_version") != 1
            or manifest.get("provider_id") != config.provider_id
            or manifest.get("provider_organization")
            != contract["provider_organization"]
            or manifest.get("official_endpoint") != contract["official_endpoint"]
            or manifest.get("request_method") != "GET"
            or manifest.get("credential_environment_variable")
            != contract["credential_environment_variable"]
        ):
            raise _catalog_error(config.provider_id, "provider or request identity differs")
        started = _parse_catalog_utc(
            manifest.get("request_started_at_utc"),
            provider_id=config.provider_id,
            field="request_started_at_utc",
        )
        finished = _parse_catalog_utc(
            manifest.get("request_finished_at_utc"),
            provider_id=config.provider_id,
            field="request_finished_at_utc",
        )
        _parse_catalog_utc(
            manifest.get("observed_at_utc"),
            provider_id=config.provider_id,
            field="observed_at_utc",
        )
        if (
            finished < started
            or manifest.get("observed_at_utc")
            != manifest.get("request_finished_at_utc")
            or started <= authorization_recorded
        ):
            raise _catalog_error(config.provider_id, "request time order differs")
        elapsed_ms = manifest.get("elapsed_ms")
        response_body_bytes = manifest.get("response_body_bytes")
        content_type = manifest.get("content_type")
        response_date = manifest.get("response_date_header")
        if (
            type(elapsed_ms) is not int
            or elapsed_ms < 0
            or type(response_body_bytes) is not int
            or not 0 < response_body_bytes <= CATALOG_RESPONSE_BODY_SIZE_LIMIT_BYTES
            or type(manifest.get("response_body_size_limit_bytes")) is not int
            or manifest.get("response_body_size_limit_bytes")
            != CATALOG_RESPONSE_BODY_SIZE_LIMIT_BYTES
            or not isinstance(content_type, str)
            or content_type.split(";", 1)[0].strip().casefold() != "application/json"
            or not isinstance(response_date, str)
            or len(response_date) > 512
            or any(ord(character) < 32 for character in response_date)
        ):
            raise _catalog_error(config.provider_id, "bounded response metadata differs")
        if (
            type(manifest.get("http_status")) is not int
            or manifest.get("http_status") != 200
            or manifest.get("response_body_retained") is not False
            or manifest.get("credential_value_retained") is not False
            or manifest.get("authorization_header_retained") is not False
            or manifest.get("raw_request_or_response_headers_retained") is not False
            or manifest.get("generation_performed_by_catalog_request") is not False
            or type(manifest.get("retry_count")) is not int
            or manifest.get("retry_count") != 0
            or manifest.get("catalog_refresh_after_excluded_pilots") is not True
            or manifest.get("selection_changed_by_refresh") is not False
            or manifest.get("observation_purpose")
            != CATALOG_OBSERVATION_PURPOSE
            or manifest.get("pagination_complete") is not True
            or manifest.get(contract["selection_flag"]) is not True
        ):
            raise _catalog_error(config.provider_id, "status or retention flags differ")
        authorization_binding = manifest.get("authorization_amendment")
        authorization_public_path = (
            authorization_binding.get("path")
            if isinstance(authorization_binding, Mapping)
            else None
        )
        authorization_candidate = (
            (
                Path(authorization_public_path).resolve()
                if Path(authorization_public_path).is_absolute()
                else (ROOT / Path(authorization_public_path)).resolve()
            )
            if isinstance(authorization_public_path, str)
            and authorization_public_path
            and ".." not in Path(authorization_public_path).parts
            else None
        )
        if (
            not isinstance(authorization_binding, Mapping)
            or set(authorization_binding)
            != {
                "amendment_id",
                "path",
                "file_sha256",
                "self_sha256",
                "recorded_at_utc",
            }
            or authorization_binding.get("amendment_id")
            != CATALOG_AUTHORIZATION_AMENDMENT_ID
            or authorization_candidate != authorization_path.resolve()
            or str(authorization_binding.get("file_sha256") or "").casefold()
            != authorization_file_sha256
            or authorization_binding.get("self_sha256")
            != authorization_self_sha256
            or authorization_binding.get("recorded_at_utc")
            != authorization_manifest.get("recorded_at_utc")
        ):
            raise _catalog_error(
                config.provider_id,
                "catalog authorization binding differs",
            )
        expected_model = contract["selected_request_model"]
        model_ids = _catalog_model_ids(manifest, provider_id=config.provider_id)
        if (
            config.model != expected_model
            or manifest.get("selected_request_model") != expected_model
            or manifest.get("selected_request_model_observed") is not True
            or expected_model not in model_ids
        ):
            raise _catalog_error(config.provider_id, "selected model binding differs")
        if not all(
            isinstance(manifest.get(field), str) and str(manifest[field]).strip()
            for field in ("selection_rule", "formal_identity_limit")
        ):
            raise _catalog_error(config.provider_id, "catalog scope statements are missing")


def _load_budget(value: Any) -> FrozenBudget:
    if not isinstance(value, Mapping):
        raise FormalCampaignError("formal budget is missing")
    observed: dict[str, int] = {}
    for key, expected in EXPECTED_BUDGET.items():
        item = value.get(key)
        if not isinstance(item, int) or isinstance(item, bool):
            raise FormalCampaignError(f"formal budget field is not an integer: {key}")
        observed[key] = item
        if item != expected:
            raise FormalCampaignError(
                f"formal budget field differs from the registered design: {key}: {item} != {expected}"
            )
    return FrozenBudget(**observed)


def _validate_provider_configs(amendment: Mapping[str, Any]) -> tuple[api.ProviderConfig, ...]:
    formal = amendment.get("formal_execution")
    provider_ids = formal.get("provider_ids") if isinstance(formal, Mapping) else None
    if not isinstance(provider_ids, list) or sorted(provider_ids, key=str.casefold) != sorted(
        REQUIRED_PROVIDER_IDS, key=str.casefold
    ):
        raise FormalCampaignError("formal execution must bind exactly the two official providers")
    configs: list[api.ProviderConfig] = []
    raw_providers = amendment.get("providers")
    if not isinstance(raw_providers, list) or len(raw_providers) != len(REQUIRED_PROVIDER_IDS):
        raise FormalCampaignError("formal amendment provider list is incomplete")
    for provider_id in sorted(REQUIRED_PROVIDER_IDS, key=str.casefold):
        rows = [
            row
            for row in raw_providers
            if isinstance(row, Mapping) and str(row.get("provider_id")) == provider_id
        ]
        if len(rows) != 1:
            raise FormalCampaignError(f"formal provider is not uniquely bound: {provider_id}")
        row = rows[0]
        if row.get("status") != "frozen_for_execution":
            raise FormalCampaignError(f"formal provider is not frozen for execution: {provider_id}")
        config = api.provider_config(amendment, provider_id)
        if row.get("accepted_response_models") != [config.model]:
            raise FormalCampaignError(f"accepted response model is not exact: {provider_id}")
        if str(row.get("provider_configuration_sha256") or "") != config.identity_sha256:
            raise FormalCampaignError(f"provider configuration identity hash differs: {provider_id}")
        configs.append(config)
    return tuple(configs)


def _validate_excluded_pilots(
    formal: Mapping[str, Any],
    configs: Sequence[api.ProviderConfig],
    *,
    adapter_sha256: str,
) -> tuple[dict[str, Any], ...]:
    raw = formal.get("excluded_pilot_bindings")
    if not isinstance(raw, list) or len(raw) != len(configs):
        raise FormalCampaignError("formal execution must bind one excluded pilot per provider")
    rows: list[dict[str, Any]] = []
    for config in sorted(configs, key=lambda item: item.provider_id.casefold()):
        matches = [
            item
            for item in raw
            if isinstance(item, Mapping) and item.get("provider_id") == config.provider_id
        ]
        if len(matches) != 1:
            raise FormalCampaignError(f"excluded pilot is not uniquely bound: {config.provider_id}")
        row = dict(matches[0])
        path = _binding_path(row)
        if not path.is_file() or str(row.get("sha256") or "") != _sha256_file(path):
            raise FormalCampaignError(f"excluded pilot file binding differs: {config.provider_id}")
        summary = _read_json(path)
        if (
            summary.get("artifact_type") != "q3_official_api_excluded_pilot_summary"
            or summary.get("schema_version") != 1
            or summary.get("status") != "completed_excluded"
            or summary.get("execution_completed") is not True
            or summary.get("pilot_readiness_passed") is not True
            or summary.get("pilot_readiness_errors") != []
            or summary.get("formal_unlock_allowed") is not False
            or summary.get("included_in_confirmatory_denominator") is not False
            or summary.get("provider_configuration") != config.identity_payload
            or summary.get("provider_configuration_sha256") != config.identity_sha256
            or summary.get("pilot_task") != api.PILOT_TASK
            or summary.get("runner_file_sha256") != adapter_sha256
        ):
            raise FormalCampaignError(f"excluded pilot summary is invalid: {config.provider_id}")
        projection = {key: value for key, value in summary.items() if key != "summary_sha256"}
        if (
            summary.get("summary_sha256") != _stable_hash(projection)
            or row.get("summary_sha256") != summary.get("summary_sha256")
            or row.get("runner_file_sha256") != adapter_sha256
            or row.get("runner_file_sha256") != summary.get("runner_file_sha256")
            or row.get("amendment_file_sha256_at_pilot")
            != summary.get("amendment_file_sha256_at_pilot")
        ):
            raise FormalCampaignError(f"excluded pilot summary hash differs: {config.provider_id}")
        if summary.get("evidence_manifest") != api._evidence_manifest(
            path.parent,
            excluded={path},
        ):
            raise FormalCampaignError(f"excluded pilot evidence closure differs: {config.provider_id}")
        ledger = summary.get("http_attempt_ledger")
        if ledger != api._http_attempt_ledger(path.parent):
            raise FormalCampaignError(f"excluded pilot attempt ledger differs: {config.provider_id}")
        attempts = ledger.get("attempts") if isinstance(ledger, Mapping) else None
        physical_count = ledger.get("physical_http_attempt_count") if isinstance(ledger, Mapping) else None
        if (
            ledger.get("usage_complete") is not True
            or not isinstance(attempts, list)
            or not isinstance(physical_count, int)
            or isinstance(physical_count, bool)
            or physical_count != len(attempts)
            or not 2 <= physical_count <= 8
        ):
            raise FormalCampaignError(f"excluded pilot attempt ledger is invalid: {config.provider_id}")
        for attempt in attempts:
            if not isinstance(attempt, Mapping):
                raise FormalCampaignError(f"excluded pilot attempt row is invalid: {config.provider_id}")
            if attempt.get("requested_model") != config.model:
                raise FormalCampaignError(f"excluded pilot requested model differs: {config.provider_id}")
            if attempt.get("transport_failure") is not True and (
                attempt.get("response_model") != config.model
                or not str(attempt.get("response_id") or "")
                or not 200 <= int(attempt.get("http_status") or 0) < 300
            ):
                raise FormalCampaignError(f"excluded pilot response identity differs: {config.provider_id}")
        one_shot = summary.get("one_shot_rows")
        if (
            not isinstance(one_shot, list)
            or {row.get("arm") for row in one_shot if isinstance(row, Mapping)}
            != set(q3.ONE_SHOT_ARMS)
            or len(one_shot) != 2
            or any(
                not isinstance(item, Mapping)
                or item.get("task_id") != api.PILOT_TASK["id"]
                or item.get("replicate") != 1
                or item.get("usable") is not True
                or type(item.get("diagnostic_passed")) is not bool
                for item in one_shot
            )
        ):
            raise FormalCampaignError(f"excluded pilot one-shot rows are invalid: {config.provider_id}")
        repair = summary.get("repair_rows")
        repairs_used = repair[0].get("repairs_used") if isinstance(repair, list) and len(repair) == 1 and isinstance(repair[0], Mapping) else None
        if (
            not isinstance(repairs_used, int)
            or isinstance(repairs_used, bool)
            or not 0 <= repairs_used <= 2
            or repair[0].get("task_id") != api.PILOT_TASK["id"]
            or repair[0].get("replicate") != 1
            or type(repair[0].get("diagnostic_passed")) is not bool
        ):
            raise FormalCampaignError(f"excluded pilot repair row is invalid: {config.provider_id}")
        generic = summary.get("pilot_generic_confirmation_rows")
        expected_arms = {*q3.ONE_SHOT_ARMS, q3.REPAIR_ARM}
        if (
            summary.get("pilot_generic_confirmation_scope")
            != api.PILOT_GENERIC_CONFIRMATION_SCOPE
            or not isinstance(generic, list)
            or len(generic) != 3
            or {item.get("arm") for item in generic if isinstance(item, Mapping)} != expected_arms
            or any(
                not isinstance(item, Mapping)
                or item.get("task_id") != api.PILOT_TASK["id"]
                or item.get("replicate") != 1
                or item.get("pilot_generic_evidence_valid") is not True
                or type(item.get("pilot_generic_confirmation_passed")) is not bool
                or type(item.get("pilot_generic_chain_passed")) is not bool
                for item in generic
            )
        ):
            raise FormalCampaignError(
                f"excluded pilot generic confirmation evidence is invalid: {config.provider_id}"
            )
        rows.append(row)
    return tuple(rows)


def _validate_design_artifacts(
    *,
    protocol_path: Path,
    tasks_path: Path,
    oracle_path: Path,
    analysis_path: Path,
    analysis_addendum_path: Path,
    rubric_path: Path,
) -> tuple[dict[str, Any], tuple[dict[str, str], ...]]:
    try:
        protocol, tasks = q3.load_frozen_design(
            protocol_path=Path(protocol_path),
            tasks_path=Path(tasks_path),
        )
    except q3.ExperimentContractError as exc:
        raise FormalCampaignError(str(exc)) from exc
    if len(tasks) != 60 or int(protocol.get("task_design", {}).get("replicates_per_task", -1)) != 2:
        raise FormalCampaignError("formal design must contain exactly 60 tasks and two replicates")

    oracle = _read_json(oracle_path)
    if (
        oracle.get("artifact_type") != "q3_runtime_oracle_manifest"
        or oracle.get("schema_version") != 1
        or not str(oracle.get("status") or "").startswith("frozen")
    ):
        raise FormalCampaignError("runtime oracle manifest is not frozen")
    analysis = _read_json(analysis_path)
    if (
        analysis.get("artifact_type") != "q3_confirmatory_analysis_plan"
        or analysis.get("schema_version") != 1
        or not str(analysis.get("status") or "").startswith("frozen")
    ):
        raise FormalCampaignError("analysis plan is not frozen")
    addendum = _read_json(analysis_addendum_path)
    if (
        addendum.get("artifact_type") != "q3_official_api_analysis_addendum"
        or addendum.get("schema_version") != 1
        or not str(addendum.get("status") or "").startswith("frozen")
    ):
        raise FormalCampaignError("official API analysis addendum is not frozen")
    _validate_self_hash(addendum, "addendum_sha256", "official API analysis addendum")
    rubric = _read_json(rubric_path)
    if (
        rubric.get("artifact_type") != "q3_task_semantic_review_rubric"
        or rubric.get("schema_version") != 1
        or not str(rubric.get("status") or "").startswith("frozen")
    ):
        raise FormalCampaignError("semantic rubric is not frozen")
    return protocol, tuple(tasks)


def _load_formal_schedule(
    path: Path,
    *,
    amendment_path: Path,
    protocol_path: Path,
    tasks_path: Path,
    tasks: Sequence[dict[str, str]],
) -> tuple[dict[str, Any], tuple[q3.Block, ...]]:
    payload = _read_json(path)
    if (
        payload.get("artifact_type") != "q3_counterbalanced_execution_schedule"
        or payload.get("schema_version") != 2
    ):
        raise FormalCampaignError("unsupported formal execution schedule artifact or schema")
    _validate_self_hash(payload, "allocation_sha256", "formal execution schedule")
    if str(payload.get("protocol_sha256") or "") != _sha256_file(protocol_path):
        raise FormalCampaignError("formal schedule protocol hash differs")
    if str(payload.get("tasks_sha256") or "") != _sha256_file(tasks_path):
        raise FormalCampaignError("formal schedule task hash differs")
    if payload.get("seed") != FORMAL_SCHEDULE_SEED:
        raise FormalCampaignError("formal schedule seed differs")
    if str(payload.get("amendment_sha256") or "") != _sha256_file(amendment_path):
        raise FormalCampaignError("formal schedule does not bind the frozen A003 file")

    raw_blocks = payload.get("blocks")
    if not isinstance(raw_blocks, list) or len(raw_blocks) != 120:
        raise FormalCampaignError("formal schedule must contain exactly 120 blocks")
    blocks: list[q3.Block] = []
    for raw in raw_blocks:
        if not isinstance(raw, Mapping):
            raise FormalCampaignError("formal schedule block must be an object")
        order = raw.get("condition_order")
        if not isinstance(order, list) or tuple(order) not in {
            q3.ONE_SHOT_ARMS,
            tuple(reversed(q3.ONE_SHOT_ARMS)),
        }:
            raise FormalCampaignError("formal schedule condition order is invalid")
        try:
            block = q3.Block(
                sequence=int(raw["sequence"]),
                task_id=str(raw["task_id"]),
                replicate=int(raw["replicate"]),
                order=(str(order[0]), str(order[1])),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise FormalCampaignError("formal schedule block fields are invalid") from exc
        if raw.get("block_id") != block.block_id:
            raise FormalCampaignError("formal schedule block id differs")
        blocks.append(block)
    if [block.sequence for block in blocks] != list(range(1, 121)):
        raise FormalCampaignError("formal schedule sequence is not contiguous")
    task_ids = {task["id"] for task in tasks}
    expected_pairs = {(task_id, replicate) for task_id in task_ids for replicate in (1, 2)}
    observed_pairs = {(block.task_id, block.replicate) for block in blocks}
    if len(observed_pairs) != 120 or observed_pairs != expected_pairs:
        raise FormalCampaignError("formal schedule task/replicate coverage differs")
    for task_id in sorted(task_ids, key=str.casefold):
        orders = {block.order for block in blocks if block.task_id == task_id}
        if orders != {q3.ONE_SHOT_ARMS, tuple(reversed(q3.ONE_SHOT_ARMS))}:
            raise FormalCampaignError(f"formal schedule is not counterbalanced: {task_id}")
    if payload.get("block_count") != 120 or payload.get("one_shot_cell_count") != 240:
        raise FormalCampaignError("formal schedule count fields differ")
    expected_blocks = q3.generate_counterbalanced_schedule(
        tasks,
        replicates=2,
        seed=FORMAL_SCHEDULE_SEED,
    )
    expected_payload = q3.schedule_payload(
        protocol_path=protocol_path,
        amendment_path=amendment_path,
        tasks_path=tasks_path,
        blocks=expected_blocks,
        seed=FORMAL_SCHEDULE_SEED,
    )
    if payload != expected_payload:
        raise FormalCampaignError(
            "formal schedule differs from the deterministic post-A003 derivation"
        )
    if blocks != expected_blocks:
        raise FormalCampaignError("formal schedule block projection differs after derivation")
    return payload, tuple(blocks)


def load_formal_context(
    *,
    amendment_path: Path = DEFAULT_AMENDMENT,
    schedule_path: Path = DEFAULT_SCHEDULE,
    protocol_path: Path = DEFAULT_PROTOCOL,
    tasks_path: Path = DEFAULT_TASKS,
    oracle_path: Path = DEFAULT_ORACLE,
    analysis_path: Path = DEFAULT_ANALYSIS,
    analysis_addendum_path: Path = DEFAULT_ANALYSIS_ADDENDUM,
    rubric_path: Path = DEFAULT_RUBRIC,
    adapter_path: Path = DEFAULT_ADAPTER,
    runtime_oracle_path: Path = DEFAULT_RUNTIME_ORACLE,
    formal_runner_path: Path = DEFAULT_FORMAL_RUNNER,
    binding_paths: Mapping[str, Path] | None = None,
) -> FormalContext:
    implementation_paths = {
        "official_api_adapter": DEFAULT_ADAPTER,
        "runtime_oracle": DEFAULT_RUNTIME_ORACLE,
        "formal_runner": DEFAULT_FORMAL_RUNNER,
        "official_api_adapter_tests": DEFAULT_ADAPTER_TESTS,
        "runtime_oracle_tests": DEFAULT_RUNTIME_ORACLE_TESTS,
        "formal_runner_tests": DEFAULT_FORMAL_RUNNER_TESTS,
        "analysis_runner": DEFAULT_ANALYSIS_RUNNER,
        "analysis_runner_tests": DEFAULT_ANALYSIS_RUNNER_TESTS,
        "blinded_review_runner": DEFAULT_BLINDED_REVIEW_RUNNER,
        "blinded_review_runner_tests": DEFAULT_BLINDED_REVIEW_RUNNER_TESTS,
        "schedule_generator": Path(q3.__file__).resolve(),
    }
    supplied_implementation_paths = {
        "official_api_adapter": Path(adapter_path).resolve(),
        "runtime_oracle": Path(runtime_oracle_path).resolve(),
        "formal_runner": Path(formal_runner_path).resolve(),
    }
    for binding_id, supplied in supplied_implementation_paths.items():
        if supplied != Path(implementation_paths[binding_id]).resolve():
            raise FormalCampaignError(
                f"formal implementation override is prohibited: {binding_id}: {supplied}"
            )
    paths = {
        "protocol": Path(protocol_path).resolve(),
        "tasks": Path(tasks_path).resolve(),
        "oracle_manifest": Path(oracle_path).resolve(),
        "analysis_plan": Path(analysis_path).resolve(),
        "analysis_addendum": Path(analysis_addendum_path).resolve(),
        "semantic_rubric": Path(rubric_path).resolve(),
        "official_api_adapter": Path(adapter_path).resolve(),
        "runtime_oracle": Path(runtime_oracle_path).resolve(),
        "formal_runner": Path(formal_runner_path).resolve(),
        "schedule": Path(schedule_path).resolve(),
    }
    paths.update(
        {key: Path(value).resolve() for key, value in DEFAULT_BINDING_PATHS.items()}
    )
    overrides = dict(binding_paths or {})
    unknown_overrides = set(overrides) - set(DEFAULT_BINDING_PATHS)
    if unknown_overrides:
        raise FormalCampaignError(
            "unknown formal binding path overrides: "
            + ", ".join(sorted(unknown_overrides, key=str.casefold))
        )
    forbidden_overrides = set(overrides) & set(implementation_paths)
    if forbidden_overrides:
        raise FormalCampaignError(
            "formal implementation binding overrides are prohibited: "
            + ", ".join(sorted(forbidden_overrides, key=str.casefold))
        )
    paths.update({key: Path(value).resolve() for key, value in overrides.items()})
    try:
        amendment = api.load_api_amendment(Path(amendment_path), require_frozen=True)
    except api.OfficialApiContractError as exc:
        raise FormalCampaignError(str(exc)) from exc
    gate = amendment.get("execution_freeze_gate")
    authorization = amendment.get("authorization_scope")
    formal = amendment.get("formal_execution")
    if (
        amendment.get("status") != "frozen_for_execution"
        or not isinstance(gate, Mapping)
        or gate.get("formal_gate") is not True
        or gate.get("formal_model_generation_allowed") is not True
        or gate.get("ready_for_schedule") is not True
        or gate.get("blocking_fields") != []
    ):
        raise FormalCampaignError("formal amendment execution gate is not fully frozen")
    if (
        not isinstance(authorization, Mapping)
        or authorization.get("official_api_calls_authorized") is not True
        or authorization.get("formal_api_experiment_authorized") is not True
        or authorization.get("formal_generation_authorized") is not True
    ):
        raise FormalCampaignError("formal official-API execution is not explicitly authorized")
    if not isinstance(formal, Mapping):
        raise FormalCampaignError("formal execution section is missing")
    raw_bindings = formal.get("bindings")
    if not isinstance(raw_bindings, Mapping):
        raise FormalCampaignError("formal execution artifact bindings are missing")
    bindings: dict[str, dict[str, Any]] = {}
    for binding_id in REQUIRED_BINDINGS:
        bindings[binding_id] = _validate_file_binding(
            binding_id,
            raw_bindings.get(binding_id),
            paths[binding_id],
        )
    a003_frozen_at = _validate_a003_freeze(
        amendment,
        formal=formal,
        gate=gate,
        bindings=bindings,
        schedule_path=paths["schedule"],
    )
    budget = _load_budget(formal.get("budget"))
    configs = _validate_provider_configs(amendment)
    _validate_catalog_bindings(configs, bindings)
    pilot_bindings = _validate_excluded_pilots(
        formal,
        configs,
        adapter_sha256=str(bindings["official_api_adapter"]["sha256"]),
    )
    protocol, tasks = _validate_design_artifacts(
        protocol_path=paths["protocol"],
        tasks_path=paths["tasks"],
        oracle_path=paths["oracle_manifest"],
        analysis_path=paths["analysis_plan"],
        analysis_addendum_path=paths["analysis_addendum"],
        rubric_path=paths["semantic_rubric"],
    )
    preregistration_verification = _validate_external_preregistration(
        bindings,
        pilot_bindings=pilot_bindings,
        a003_frozen_at=a003_frozen_at,
    )
    design_fingerprint_sha256 = str(
        preregistration_verification["design_fingerprint_sha256"]
    )
    custodian_commitment = _hidden_fixture_commitment(
        bindings,
        design_fingerprint_sha256=design_fingerprint_sha256,
        a003_frozen_at=a003_frozen_at,
    )
    reviewer_commitments = _validate_reviewer_commitments(
        bindings,
        rubric_path=paths["semantic_rubric"],
        design_fingerprint_sha256=design_fingerprint_sha256,
        a003_frozen_at=a003_frozen_at,
    )
    for field in ("identity_commitment_sha256", "public_key_fingerprint_sha256"):
        if any(
            custodian_commitment.get(field) == reviewer.get(field)
            for reviewer in reviewer_commitments
        ):
            raise FormalCampaignError(
                "custodian and semantic reviewer governance identities overlap: "
                + field
            )
    schedule, blocks = _load_formal_schedule(
        paths["schedule"],
        amendment_path=Path(amendment_path).resolve(),
        protocol_path=paths["protocol"],
        tasks_path=paths["tasks"],
        tasks=tasks,
    )
    return FormalContext(
        amendment_path=Path(amendment_path).resolve(),
        amendment=amendment,
        protocol_path=paths["protocol"],
        tasks_path=paths["tasks"],
        oracle_path=paths["oracle_manifest"],
        analysis_path=paths["analysis_plan"],
        analysis_addendum_path=paths["analysis_addendum"],
        rubric_path=paths["semantic_rubric"],
        adapter_path=paths["official_api_adapter"],
        runtime_oracle_path=paths["runtime_oracle"],
        formal_runner_path=paths["formal_runner"],
        schedule_path=paths["schedule"],
        schedule=schedule,
        protocol=protocol,
        tasks=tasks,
        blocks=blocks,
        configs=configs,
        pilot_bindings=pilot_bindings,
        bindings=bindings,
        budget=budget,
        preregistration_verification=preregistration_verification,
        a003_frozen_at_utc=str(amendment["frozen_at_utc"]),
    )


def _campaign_manifest_fixed(
    context: FormalContext,
    *,
    execution_mode: str,
) -> dict[str, Any]:
    if execution_mode not in {FORMAL_EXECUTION_MODE, TEST_EXECUTION_MODE}:
        raise FormalCampaignError(f"unsupported campaign execution mode: {execution_mode}")
    binding_hashes = {
        key: {
            "path": str(value["path"]),
            "sha256": str(value["sha256"]),
        }
        for key, value in sorted(context.bindings.items(), key=lambda item: item[0].casefold())
    }
    provider_rows = [
        {
            "provider_id": config.provider_id,
            "requested_model": config.model,
            "provider_configuration": config.identity_payload,
            "provider_configuration_sha256": config.identity_sha256,
        }
        for config in context.configs
    ]
    campaign_identity = {
        "amendment_file_sha256": _sha256_file(context.amendment_path),
        "schedule_file_sha256": _sha256_file(context.schedule_path),
        "providers": [row["provider_configuration_sha256"] for row in provider_rows],
        "execution_mode": execution_mode,
    }
    return {
        "artifact_type": "q3_official_api_formal_campaign_manifest",
        "schema_version": 1,
        "campaign_id": _stable_hash(campaign_identity)[:24],
        "execution_mode": execution_mode,
        "formal_outcome_eligible": execution_mode == FORMAL_EXECUTION_MODE,
        "pre_network_manifest": True,
        "network_dispatch_had_not_started_when_written": True,
        "formal_amendment": {
            "path": str(context.amendment_path),
            "file_sha256": _sha256_file(context.amendment_path),
            "amendment_sha256": str(context.amendment.get("amendment_sha256") or ""),
        },
        "derived_schedule": {
            "path": str(context.schedule_path),
            "file_sha256": _sha256_file(context.schedule_path),
            "allocation_sha256": str(context.schedule["allocation_sha256"]),
            "seed": FORMAL_SCHEDULE_SEED,
            "generator_symbol": SCHEDULE_GENERATOR_SYMBOL,
            "generator_file_sha256": str(
                context.bindings["schedule_generator"]["sha256"]
            ),
            "amendment_file_sha256": _sha256_file(context.amendment_path),
        },
        "bindings": binding_hashes,
        "providers": provider_rows,
        "excluded_pilot_bindings": [dict(row) for row in context.pilot_bindings],
        "governance_freeze": {
            "a003_frozen_at_utc": context.a003_frozen_at_utc,
            "external_preregistration_registered_at_utc": str(
                context.preregistration_verification["registered_at_utc"]
            ),
            "external_preregistration_receipt_sha256": str(
                context.preregistration_verification["receipt_sha256"]
            ),
            "preregistration_design_fingerprint_sha256": str(
                context.preregistration_verification["design_fingerprint_sha256"]
            ),
        },
        "budget": context.budget.payload,
        "dispatch_policy": {
            "single_generation_phase": True,
            "within_block_provider_one_shots_then_bounded_repair": True,
            "repair_global_barrier_before_confirmation": True,
            "provider_order": (
                "For each task/replicate block, provider order follows the one-shot arm-order "
                "orientation and reverses with the counterbalanced replicate."
            ),
            "confirmation_is_local_only": True,
            "independent_custodian_release_required": True,
            "campaign_window_limit_hours": MAX_CAMPAIGN_WINDOW_HOURS,
            "transport_failure_pause_threshold": TRANSPORT_FAILURE_PAUSE_THRESHOLD,
            "transport_failure_pause_seconds": TRANSPORT_FAILURE_PAUSE_SECONDS,
        },
    }


def _validate_campaign_governance_order(manifest: Mapping[str, Any]) -> None:
    governance = manifest.get("governance_freeze")
    if (
        not isinstance(governance, Mapping)
        or set(governance)
        != {
            "a003_frozen_at_utc",
            "external_preregistration_receipt_sha256",
            "external_preregistration_registered_at_utc",
            "preregistration_design_fingerprint_sha256",
        }
        or not _is_sha256(
            governance.get("external_preregistration_receipt_sha256")
        )
        or not _is_sha256(
            governance.get("preregistration_design_fingerprint_sha256")
        )
    ):
        raise FormalCampaignError("campaign governance freeze evidence is missing")
    try:
        registered_at = preregistration._parse_utc(
            governance.get("external_preregistration_registered_at_utc"),
            "campaign preregistration time",
        )
    except preregistration.PreregistrationBundleError as exc:
        raise FormalCampaignError(f"campaign preregistration time is invalid: {exc}") from exc
    a003_frozen_at = _parse_frozen_utc(
        governance.get("a003_frozen_at_utc"),
        label="campaign A003 freeze time",
    )
    created_at = _parse_utc(
        manifest.get("created_at_utc"),
        label="campaign creation time",
    )
    if not registered_at < a003_frozen_at < created_at:
        raise FormalCampaignError(
            "campaign governance order must be preregistration < A003 < campaign creation"
        )


def prepare_campaign(
    context: FormalContext,
    output_root: Path,
    *,
    execution_mode: str = FORMAL_EXECUTION_MODE,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    manifest_path = root / "campaign_manifest.json"
    fixed = _campaign_manifest_fixed(context, execution_mode=execution_mode)
    if manifest_path.is_file():
        observed = _read_json(manifest_path)
        _validate_self_hash(observed, "campaign_manifest_sha256", "formal campaign manifest")
        projection = {
            key: value
            for key, value in observed.items()
            if key not in {"created_at_utc", "campaign_manifest_sha256"}
        }
        if projection != fixed:
            raise FormalCampaignError("formal campaign manifest differs from the frozen context")
        _validate_campaign_governance_order(observed)
        return observed
    if root.exists() and any(root.iterdir()):
        raise FormalCampaignError("formal campaign evidence exists without a pre-network manifest")
    payload = dict(fixed)
    payload["created_at_utc"] = _utc_now()
    payload = _with_self_hash(payload, "campaign_manifest_sha256")
    _validate_campaign_governance_order(payload)
    _write_json_atomic(manifest_path, payload)
    return payload


def _campaign_manifest(output_root: Path) -> dict[str, Any]:
    path = Path(output_root) / "campaign_manifest.json"
    if not path.is_file():
        raise FormalCampaignError("pre-network campaign manifest is missing")
    manifest = _read_json(path)
    _validate_self_hash(manifest, "campaign_manifest_sha256", "formal campaign manifest")
    if manifest.get("execution_mode") not in {FORMAL_EXECUTION_MODE, TEST_EXECUTION_MODE}:
        raise FormalCampaignError("campaign manifest execution mode is invalid")
    _validate_campaign_governance_order(manifest)
    return manifest


def _parse_utc(value: object, *, label: str) -> datetime:
    text = str(value or "")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise FormalCampaignError(f"{label} is not a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise FormalCampaignError(f"{label} is not timezone-aware")
    return parsed.astimezone(timezone.utc)


def _assert_campaign_window(output_root: Path, *, now: datetime | None = None) -> None:
    manifest = _campaign_manifest(output_root)
    created = _parse_utc(manifest.get("created_at_utc"), label="campaign creation time")
    observed = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if observed < created:
        raise FormalCampaignError("campaign clock precedes the frozen manifest")
    if observed - created > timedelta(hours=MAX_CAMPAIGN_WINDOW_HOURS):
        marker_path = Path(output_root) / "campaign_incomplete.json"
        if not marker_path.is_file():
            marker = {
                "artifact_type": "q3_official_api_campaign_incomplete",
                "schema_version": 1,
                "campaign_manifest_file_sha256": _sha256_file(
                    Path(output_root) / "campaign_manifest.json"
                ),
                "reason": "campaign_window_exceeded",
                "campaign_incomplete": True,
                "observed_at_utc": observed.isoformat(timespec="milliseconds"),
            }
            marker = _with_self_hash(marker, "incomplete_sha256")
            _write_json_atomic(marker_path, marker)
        else:
            marker = _read_json(marker_path)
            _validate_self_hash(marker, "incomplete_sha256", "campaign incomplete marker")
        raise FormalCampaignError("formal campaign exceeded its frozen 72-hour execution window")


def _assert_execution_dependencies(
    output_root: Path,
    *,
    evaluator: Callable[..., dict[str, Any]],
    transports: Mapping[str, api.ApiTransport] | None = None,
    cell_runner: Callable[..., dict[str, Any]] = api.run_api_cell,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    repair_runner: Callable[..., list[dict[str, Any]]] = api.run_repair_blocks,
    sleeper: Callable[[float], None] = time.sleep,
) -> str:
    mode = str(_campaign_manifest(output_root)["execution_mode"])
    if mode == TEST_EXECUTION_MODE:
        return mode
    if evaluator is not runtime_conformance.evaluate_source:
        raise FormalCampaignError("formal execution prohibits an injected runtime evaluator")
    if cell_runner is not api.run_api_cell or cell_validator is not api._validate_api_cell:
        raise FormalCampaignError("formal execution prohibits an injected API cell implementation")
    if repair_runner is not api.run_repair_blocks:
        raise FormalCampaignError("formal execution prohibits an injected repair implementation")
    if sleeper is not time.sleep:
        raise FormalCampaignError("formal execution prohibits an injected interruption sleeper")
    if transports is not None and any(
        type(transport) is not api.HttpxTransport for transport in transports.values()
    ):
        raise FormalCampaignError("formal execution prohibits a non-official API transport")
    return mode


def _provider_order(context: FormalContext, block: q3.Block) -> tuple[api.ProviderConfig, ...]:
    if block.order == q3.ONE_SHOT_ARMS:
        return context.configs
    return tuple(reversed(context.configs))


def _credentials(context: FormalContext) -> dict[str, Credential]:
    result: dict[str, Credential] = {}
    for config in context.configs:
        try:
            key, environment_name = api.load_api_key(config)
        except api.OfficialApiContractError as exc:
            raise FormalCampaignError(str(exc)) from exc
        result[config.provider_id] = Credential(key, environment_name)
    return result


def _generation_inventory(
    output_root: Path,
    provider_ids: Sequence[str],
) -> tuple[BudgetSnapshot, dict[str, set[str]]]:
    root = Path(output_root)
    logical: dict[str, set[str]] = {provider_id: set() for provider_id in provider_ids}
    physical: dict[str, int] = {provider_id: 0 for provider_id in provider_ids}
    for path in sorted(root.rglob("request.json"), key=lambda item: item.as_posix().casefold()):
        request = _read_json(path)
        if request.get("artifact_type") != "q3_official_api_request":
            continue
        provider = str((request.get("provider_configuration") or {}).get("provider_id") or "")
        if provider not in logical:
            raise FormalCampaignError(f"generation request has an unbound provider: {path}")
        if path.parent.parent.name != "attempts":
            raise FormalCampaignError(f"generation request path does not identify a logical call: {path}")
        logical_root = path.parent.parent.parent
        logical[provider].add(logical_root.resolve().as_posix())
        physical[provider] += 1
    logical_counts = {key: len(value) for key, value in logical.items()}
    snapshot = BudgetSnapshot(
        logical_by_provider=logical_counts,
        physical_by_provider=physical,
        logical_total=sum(logical_counts.values()),
        physical_total=sum(physical.values()),
    )
    return snapshot, logical


def _generation_requests(output_root: Path, provider_ids: Sequence[str]) -> BudgetSnapshot:
    return _generation_inventory(output_root, provider_ids)[0]


def _scheduled_generation_roots(
    context: FormalContext,
    output_root: Path,
) -> dict[str, set[str]]:
    roots = {provider_id: set() for provider_id in context.provider_ids}
    for block in context.blocks:
        for config in context.configs:
            for arm in q3.ONE_SHOT_ARMS:
                roots[config.provider_id].add(
                    _cell_dir(output_root, config=config, arm=arm, block=block)
                    .resolve()
                    .as_posix()
                )
            repair_dir = _cell_dir(
                output_root,
                config=config,
                arm=q3.REPAIR_ARM,
                block=block,
            )
            for number in range(1, context.budget.maximum_repairs_per_block + 1):
                roots[config.provider_id].add(
                    (repair_dir / "repairs" / f"r{number:02d}").resolve().as_posix()
                )
    return roots


def _assert_no_unscheduled_generation_requests(
    context: FormalContext,
    output_root: Path,
    *,
    inventory: tuple[BudgetSnapshot, dict[str, set[str]]] | None = None,
) -> BudgetSnapshot:
    observed_snapshot, observed_roots = inventory or _generation_inventory(
        output_root,
        context.provider_ids,
    )
    scheduled = _scheduled_generation_roots(context, output_root)
    for provider_id in context.provider_ids:
        unexpected = observed_roots[provider_id] - scheduled[provider_id]
        if unexpected:
            first = sorted(unexpected, key=str.casefold)[0]
            raise FormalCampaignError(
                f"generation request is outside the frozen schedule: {provider_id}: {first}"
            )
    return observed_snapshot


def _expected_generation_roots(
    context: FormalContext,
    output_root: Path,
    *,
    include_repairs: bool,
) -> dict[str, set[str]]:
    expected = {provider_id: set() for provider_id in context.provider_ids}
    for block in context.blocks:
        for config in context.configs:
            for arm in q3.ONE_SHOT_ARMS:
                expected[config.provider_id].add(
                    _cell_dir(output_root, config=config, arm=arm, block=block)
                    .resolve()
                    .as_posix()
                )
            if not include_repairs:
                continue
            repair_dir = _cell_dir(
                output_root,
                config=config,
                arm=q3.REPAIR_ARM,
                block=block,
            )
            terminal = _read_json(repair_dir / "cell.json")
            repairs_used = terminal.get("repairs_used")
            if (
                not isinstance(repairs_used, int)
                or isinstance(repairs_used, bool)
                or not 0 <= repairs_used <= context.budget.maximum_repairs_per_block
            ):
                raise FormalCampaignError(f"repair terminal count is invalid: {repair_dir}")
            for number in range(1, repairs_used + 1):
                expected[config.provider_id].add(
                    (repair_dir / "repairs" / f"r{number:02d}").resolve().as_posix()
                )
    return expected


def _assert_generation_root_closure(
    context: FormalContext,
    output_root: Path,
    *,
    include_repairs: bool,
) -> BudgetSnapshot:
    snapshot, observed = _generation_inventory(output_root, context.provider_ids)
    expected = _expected_generation_roots(
        context,
        output_root,
        include_repairs=include_repairs,
    )
    for provider_id in context.provider_ids:
        if observed[provider_id] != expected[provider_id]:
            missing = expected[provider_id] - observed[provider_id]
            extra = observed[provider_id] - expected[provider_id]
            raise FormalCampaignError(
                "generation logical-root closure differs for "
                f"{provider_id}: missing={len(missing)}, extra={len(extra)}"
            )
    return snapshot


def _has_evidence(path: Path) -> bool:
    return path.is_file() or (path.is_dir() and any(path.iterdir()))


def _assert_generation_phase_state(
    context: FormalContext,
    output_root: Path,
    *,
    phase: str,
) -> None:
    root = Path(output_root)
    common_downstream = (
        root / "terminal_candidate_index.json",
        root / "custodian_release.json",
        root / "campaign_deviations.json",
        root / "campaign_incomplete.json",
        root / "confirmation_claims",
        root / "confirmation_stage.json",
        root / "campaign_completion.json",
        root / "evidence_manifest.json",
    )
    if phase != "generation":
        raise FormalCampaignError(
            "separate one-shot/repair generation phases are disabled; use generation"
        )
    for path in common_downstream:
        if _has_evidence(path):
            raise FormalCampaignError(
                f"{phase} generation is prohibited after downstream evidence exists: {path}"
            )


def _assert_budget(
    context: FormalContext,
    output_root: Path,
    *,
    provider_id: str,
    reserve_logical: int = 0,
    reserve_physical: int = 0,
) -> BudgetSnapshot:
    snapshot = _generation_requests(output_root, context.provider_ids)
    _assert_budget_snapshot(
        context,
        snapshot,
        provider_id=provider_id,
        reserve_logical=reserve_logical,
        reserve_physical=reserve_physical,
    )
    return snapshot


def _assert_budget_snapshot(
    context: FormalContext,
    snapshot: BudgetSnapshot,
    *,
    provider_id: str,
    reserve_logical: int = 0,
    reserve_physical: int = 0,
) -> None:
    limits = context.budget
    if snapshot.logical_by_provider[provider_id] + reserve_logical > limits.logical_generation_calls_per_provider:
        raise FormalCampaignError(f"logical request budget would be exceeded: {provider_id}")
    if snapshot.physical_by_provider[provider_id] + reserve_physical > limits.physical_http_attempts_per_provider:
        raise FormalCampaignError(f"physical request budget would be exceeded: {provider_id}")
    if snapshot.logical_total + reserve_logical > limits.logical_generation_calls_total:
        raise FormalCampaignError("campaign logical request budget would be exceeded")
    if snapshot.physical_total + reserve_physical > limits.physical_http_attempts_total:
        raise FormalCampaignError("campaign physical request budget would be exceeded")


def _add_budget_usage(
    snapshot: BudgetSnapshot,
    *,
    provider_id: str,
    logical: int,
    physical: int,
) -> BudgetSnapshot:
    logical_by_provider = dict(snapshot.logical_by_provider)
    physical_by_provider = dict(snapshot.physical_by_provider)
    logical_by_provider[provider_id] += int(logical)
    physical_by_provider[provider_id] += int(physical)
    return BudgetSnapshot(
        logical_by_provider=logical_by_provider,
        physical_by_provider=physical_by_provider,
        logical_total=snapshot.logical_total + int(logical),
        physical_total=snapshot.physical_total + int(physical),
    )


def _cell_dir(
    output_root: Path,
    *,
    config: api.ProviderConfig,
    arm: str,
    block: q3.Block,
) -> Path:
    return q3._cell_dir(
        Path(output_root),
        model_id=api._model_identity(config),
        arm=arm,
        task_id=block.task_id,
        replicate=block.replicate,
    )


def _reserve_new_cell(
    context: FormalContext,
    output_root: Path,
    *,
    config: api.ProviderConfig,
    cell_dir: Path,
    snapshot: BudgetSnapshot,
) -> bool:
    if (cell_dir / "cell.json").is_file():
        return False
    if cell_dir.exists() and any(cell_dir.iterdir()):
        raise FormalCampaignError(f"incomplete formal logical call requires audit: {cell_dir}")
    retries = context.budget.transport_retries_per_logical_call
    _assert_budget_snapshot(
        context,
        snapshot,
        provider_id=config.provider_id,
        reserve_logical=1,
        reserve_physical=1 + retries,
    )
    return True


@dataclass
class _FailureState:
    count_since_pause_or_success: int = 0
    trigger_terminal_sha256: str = ""


def _terminal_transport_failure(cell_dir: Path) -> bool:
    terminal = _read_json(Path(cell_dir) / "cell.json")
    attempts = terminal.get("attempts")
    if not isinstance(attempts, list) or not attempts or not isinstance(attempts[-1], Mapping):
        raise FormalCampaignError(f"terminal transport state is missing: {cell_dir}")
    value = attempts[-1].get("transport_failure")
    if type(value) is not bool:
        raise FormalCampaignError(f"terminal transport state is not boolean: {cell_dir}")
    return value


def _advance_failure_state(state: _FailureState, cell_dir: Path) -> None:
    if _terminal_transport_failure(cell_dir):
        state.count_since_pause_or_success += 1
        state.trigger_terminal_sha256 = _sha256_file(Path(cell_dir) / "cell.json")
    else:
        state.count_since_pause_or_success = 0
        state.trigger_terminal_sha256 = ""


def _pause_receipt_path(
    output_root: Path,
    *,
    provider_id: str,
    trigger_terminal_sha256: str,
) -> Path:
    key = _stable_hash(
        {
            "provider_id": provider_id,
            "trigger_terminal_sha256": trigger_terminal_sha256,
            "pause_seconds": TRANSPORT_FAILURE_PAUSE_SECONDS,
        }
    )
    return Path(output_root) / "interruption_receipts" / provider_id / f"{key}.json"


def _pause_before_dispatch_if_due(
    output_root: Path,
    *,
    provider_id: str,
    phase: str,
    state: _FailureState,
    next_cell_is_new: bool,
    sleeper: Callable[[float], None] | None = None,
    now: datetime | None = None,
) -> None:
    # Kept as an ignored compatibility argument so old callers cannot cause a
    # 900-second blocking sleep.  A durable receipt and process exit implement
    # the registered interruption instead.
    del sleeper
    if state.count_since_pause_or_success < TRANSPORT_FAILURE_PAUSE_THRESHOLD:
        return
    receipt_path = _pause_receipt_path(
        output_root,
        provider_id=provider_id,
        trigger_terminal_sha256=state.trigger_terminal_sha256,
    )
    manifest = _campaign_manifest(output_root)
    fixed = {
        "artifact_type": "q3_official_api_transport_failure_pause_receipt",
        "schema_version": 1,
        "campaign_manifest_file_sha256": _sha256_file(
            Path(output_root) / "campaign_manifest.json"
        ),
        "execution_mode": manifest["execution_mode"],
        "provider_id": provider_id,
        "phase_of_next_dispatch": phase,
        "terminal_failures_before_pause": state.count_since_pause_or_success,
        "trigger_terminal_sha256": state.trigger_terminal_sha256,
        "pause_seconds": TRANSPORT_FAILURE_PAUSE_SECONDS,
    }
    observed_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    resume_path = receipt_path.with_name(f"{receipt_path.stem}.resume.json")
    if receipt_path.is_file():
        receipt = _read_json(receipt_path)
        _validate_self_hash(receipt, "receipt_sha256", "transport-failure pause receipt")
        projection = {
            key: value
            for key, value in receipt.items()
            if key not in {"pause_started_at_utc", "next_eligible_at_utc", "receipt_sha256"}
        }
        if projection != fixed:
            raise FormalCampaignError(f"transport-failure pause receipt differs: {receipt_path}")
        started = _parse_utc(
            receipt.get("pause_started_at_utc"),
            label="transport pause start",
        )
        eligible = _parse_utc(
            receipt.get("next_eligible_at_utc"),
            label="transport pause eligibility",
        )
        if eligible != started + timedelta(seconds=TRANSPORT_FAILURE_PAUSE_SECONDS):
            raise FormalCampaignError(f"transport-failure pause duration differs: {receipt_path}")
        if resume_path.is_file():
            resume = _read_json(resume_path)
            _validate_self_hash(resume, "resume_sha256", "transport-failure resume receipt")
            if (
                resume.get("artifact_type")
                != "q3_official_api_transport_failure_resume_receipt"
                or resume.get("schema_version") != 1
                or resume.get("pause_receipt_file_sha256") != _sha256_file(receipt_path)
                or resume.get("pause_receipt_sha256") != receipt.get("receipt_sha256")
                or resume.get("provider_id") != provider_id
                or _parse_utc(
                    resume.get("resumed_at_utc"),
                    label="transport resume time",
                )
                < eligible
            ):
                raise FormalCampaignError(
                    f"transport-failure resume receipt differs: {resume_path}"
                )
            state.count_since_pause_or_success = 0
            state.trigger_terminal_sha256 = ""
            return
        if observed_now < eligible:
            raise FormalCampaignPaused(
                "formal dispatch is durably paused until "
                f"{eligible.isoformat()}: {receipt_path}"
            )
        resume = {
            "artifact_type": "q3_official_api_transport_failure_resume_receipt",
            "schema_version": 1,
            "provider_id": provider_id,
            "pause_receipt_file_sha256": _sha256_file(receipt_path),
            "pause_receipt_sha256": receipt["receipt_sha256"],
            "resumed_at_utc": observed_now.isoformat(timespec="milliseconds"),
        }
        resume = _with_self_hash(resume, "resume_sha256")
        _write_json_atomic(resume_path, resume)
    elif not next_cell_is_new:
        raise FormalCampaignError(
            "retained generation evidence crossed a five-failure boundary without a pause receipt"
        )
    else:
        _assert_campaign_window(output_root)
        started = observed_now
        eligible = started + timedelta(seconds=TRANSPORT_FAILURE_PAUSE_SECONDS)
        receipt = dict(fixed)
        receipt["pause_started_at_utc"] = started.isoformat(timespec="milliseconds")
        receipt["next_eligible_at_utc"] = eligible.isoformat(timespec="milliseconds")
        receipt = _with_self_hash(receipt, "receipt_sha256")
        _write_json_atomic(receipt_path, receipt)
        raise FormalCampaignPaused(
            "five consecutive terminal transport failures paused formal dispatch until "
            f"{eligible.isoformat()}: {receipt_path}"
        )
    state.count_since_pause_or_success = 0
    state.trigger_terminal_sha256 = ""


def _repair_limit(
    context: FormalContext,
    output_root: Path,
    *,
    config: api.ProviderConfig,
    block: q3.Block,
) -> int:
    initial_dir = _cell_dir(
        output_root,
        config=config,
        arm="contract_one_shot",
        block=block,
    )
    initial = _read_json(initial_dir / "cell.json")
    report = initial.get("diagnostic_report")
    if (
        initial.get("usable_terminal_record") is True
        and isinstance(report, Mapping)
        and report.get("passed") is False
    ):
        return context.budget.maximum_repairs_per_block
    return 0


def _one_shot_rows(
    context: FormalContext,
    output_root: Path,
    credentials: Mapping[str, Credential],
    *,
    validator: Callable[..., dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    tasks = context.task_by_id
    retries = context.budget.transport_retries_per_logical_call
    for block in context.blocks:
        for config in _provider_order(context, block):
            credential = credentials[config.provider_id]
            for arm in block.order:
                cell_dir = _cell_dir(output_root, config=config, arm=arm, block=block)
                if not (cell_dir / "cell.json").is_file():
                    raise FormalCampaignError(f"one-shot terminal is missing: {cell_dir}")
                prompt = api.build_prompt(tasks[block.task_id], arm=arm)
                seed = local._stable_seed(config.identity_sha256, block.task_id, block.replicate, arm)
                terminal = validator(
                    cell_dir=cell_dir,
                    prompt=prompt,
                    request_seed=seed,
                    config=config,
                    api_key=credential.api_key,
                    api_key_env_used=credential.environment_name,
                    transport_retries=retries,
                )
                rows.append(
                    {
                        "sequence": block.sequence,
                        "block_id": block.block_id,
                        "provider_id": config.provider_id,
                        "provider_configuration_sha256": config.identity_sha256,
                        "task_id": block.task_id,
                        "replicate": block.replicate,
                        "arm": arm,
                        "terminal_file_sha256": _sha256_file(cell_dir / "cell.json"),
                        "attempt_count": int(terminal["attempt_count"]),
                        "usable_terminal_record": bool(terminal["usable_terminal_record"]),
                        "diagnostic_passed": bool(terminal["diagnostic_report"].get("passed")),
                    }
                )
    if len(rows) != 480:
        raise FormalCampaignError("one-shot stage does not contain all 480 provider cells")
    return rows


def _stage_payload(artifact_type: str, rows: list[dict[str, Any]], manifest_path: Path) -> dict[str, Any]:
    manifest = _campaign_manifest(manifest_path.parent)
    projection = {
        "artifact_type": artifact_type,
        "schema_version": 1,
        "campaign_manifest_file_sha256": _sha256_file(manifest_path),
        "execution_mode": manifest["execution_mode"],
        "formal_outcome_eligible": manifest["formal_outcome_eligible"],
        "row_count": len(rows),
        "rows": rows,
    }
    return _with_self_hash(projection, "stage_sha256")


def _validate_stage_file(path: Path, expected: Mapping[str, Any]) -> dict[str, Any]:
    observed = _read_json(path)
    _validate_self_hash(observed, "stage_sha256", path.name)
    if observed != dict(expected):
        raise FormalCampaignError(f"formal stage binding differs: {path}")
    return observed


def run_one_shot_stage(
    context: FormalContext,
    output_root: Path,
    *,
    credentials: Mapping[str, Credential],
    transports: Mapping[str, api.ApiTransport],
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    cell_runner: Callable[..., dict[str, Any]] = api.run_api_cell,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    manifest_path = root / "campaign_manifest.json"
    _assert_execution_dependencies(
        root,
        evaluator=evaluator,
        transports=transports,
        cell_runner=cell_runner,
        cell_validator=cell_validator,
        sleeper=sleeper,
    )
    _assert_generation_phase_state(context, root, phase="one-shot")
    _assert_campaign_window(root)
    tasks = context.task_by_id
    retries = context.budget.transport_retries_per_logical_call
    inventory = _generation_inventory(root, context.provider_ids)
    budget_snapshot = _assert_no_unscheduled_generation_requests(
        context,
        root,
        inventory=inventory,
    )
    frozen_stage_exists = (root / "one_shot_stage.json").is_file()
    failure_states = {provider_id: _FailureState() for provider_id in context.provider_ids}
    for block in context.blocks:
        for config in _provider_order(context, block):
            credential = credentials[config.provider_id]
            for arm in block.order:
                cell_dir = _cell_dir(root, config=config, arm=arm, block=block)
                is_new = _reserve_new_cell(
                    context,
                    root,
                    config=config,
                    cell_dir=cell_dir,
                    snapshot=budget_snapshot,
                )
                if is_new and frozen_stage_exists:
                    raise FormalCampaignError(
                        f"one-shot stage is frozen; regeneration is prohibited: {cell_dir}"
                    )
                _pause_before_dispatch_if_due(
                    root,
                    provider_id=config.provider_id,
                    phase="one-shot",
                    state=failure_states[config.provider_id],
                    next_cell_is_new=is_new,
                    sleeper=sleeper,
                )
                if is_new:
                    _assert_campaign_window(root)
                terminal = cell_runner(
                    cell_dir=cell_dir,
                    prompt=api.build_prompt(tasks[block.task_id], arm=arm),
                    request_seed=local._stable_seed(
                        config.identity_sha256, block.task_id, block.replicate, arm
                    ),
                    config=config,
                    api_key=credential.api_key,
                    api_key_env_used=credential.environment_name,
                    transport=transports[config.provider_id],
                    transport_retries=retries,
                    evaluator=evaluator,
                )
                if is_new:
                    budget_snapshot = _add_budget_usage(
                        budget_snapshot,
                        provider_id=config.provider_id,
                        logical=1,
                        physical=int(terminal["attempt_count"]),
                    )
                _assert_budget_snapshot(
                    context,
                    budget_snapshot,
                    provider_id=config.provider_id,
                )
                _advance_failure_state(failure_states[config.provider_id], cell_dir)
    rows = _one_shot_rows(context, root, credentials, validator=cell_validator)
    _assert_generation_root_closure(context, root, include_repairs=False)
    payload = _stage_payload("q3_official_api_one_shot_stage", rows, manifest_path)
    return _write_immutable_json(root / "one_shot_stage.json", payload)


class _NoNetworkTransport:
    def post(self, **_kwargs: Any) -> api.HttpResult:
        raise FormalCampaignError("stage validation attempted an unauthorized network request")


def _precheck_repair_terminal(repair_dir: Path, maximum_repairs: int) -> None:
    terminal_path = repair_dir / "cell.json"
    if not terminal_path.is_file():
        raise FormalCampaignError(f"repair-policy terminal is missing: {repair_dir}")
    terminal = _read_json(terminal_path)
    count = terminal.get("repairs_used")
    chain = terminal.get("repair_chain")
    if (
        not isinstance(count, int)
        or isinstance(count, bool)
        or not 0 <= count <= maximum_repairs
        or not isinstance(chain, list)
        or len(chain) != count
    ):
        raise FormalCampaignError(f"repair-policy chain is invalid: {repair_dir}")
    for number in range(1, count + 1):
        if not (repair_dir / "repairs" / f"r{number:02d}" / "cell.json").is_file():
            raise FormalCampaignError(f"repair logical-call terminal is missing: {repair_dir}: r{number:02d}")


def _repair_rows(
    context: FormalContext,
    output_root: Path,
    credentials: Mapping[str, Credential],
    *,
    evaluator: Callable[..., dict[str, Any]],
    repair_validator: Callable[..., list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    maximum = context.budget.maximum_repairs_per_block
    for block in context.blocks:
        for config in _provider_order(context, block):
            repair_dir = _cell_dir(output_root, config=config, arm=q3.REPAIR_ARM, block=block)
            _precheck_repair_terminal(repair_dir, maximum)
            credential = credentials[config.provider_id]
            validated = repair_validator(
                blocks=[block],
                tasks=list(context.tasks),
                output_root=Path(output_root),
                config=config,
                api_key=credential.api_key,
                api_key_env_used=credential.environment_name,
                transport=_NoNetworkTransport(),
                maximum_repairs=_repair_limit(
                    context,
                    output_root,
                    config=config,
                    block=block,
                ),
                evaluator=evaluator,
            )
            if len(validated) != 1:
                raise FormalCampaignError(f"repair validator returned an invalid row count: {repair_dir}")
            terminal = _read_json(repair_dir / "cell.json")
            rows.append(
                {
                    "sequence": block.sequence,
                    "block_id": block.block_id,
                    "provider_id": config.provider_id,
                    "provider_configuration_sha256": config.identity_sha256,
                    "task_id": block.task_id,
                    "replicate": block.replicate,
                    "arm": q3.REPAIR_ARM,
                    "terminal_file_sha256": _sha256_file(repair_dir / "cell.json"),
                    "repairs_used": int(terminal["repairs_used"]),
                    "diagnostic_passed": bool(terminal["diagnostic_passed"]),
                }
            )
    if len(rows) != 240:
        raise FormalCampaignError("repair stage does not contain all 240 policy cells")
    return rows


def _reserve_repair_block(
    context: FormalContext,
    output_root: Path,
    *,
    config: api.ProviderConfig,
    block: q3.Block,
    snapshot: BudgetSnapshot,
) -> BudgetSnapshot:
    repair_dir = _cell_dir(output_root, config=config, arm=q3.REPAIR_ARM, block=block)
    if (repair_dir / "cell.json").is_file():
        return snapshot
    possible = _repair_limit(
        context,
        output_root,
        config=config,
        block=block,
    )
    started = 0
    for number in range(1, possible + 1):
        child = repair_dir / "repairs" / f"r{number:02d}"
        if (child / "cell.json").is_file():
            started += 1
        elif child.exists() and any(child.iterdir()):
            raise FormalCampaignError(f"incomplete repair logical call requires audit: {child}")
    remaining = max(0, possible - started)
    retries = context.budget.transport_retries_per_logical_call
    _assert_budget_snapshot(
        context,
        snapshot,
        provider_id=config.provider_id,
        reserve_logical=remaining,
        reserve_physical=remaining * (1 + retries),
    )
    return snapshot


def _repair_terminal_payload(
    *,
    config: api.ProviderConfig,
    block: q3.Block,
    initial: Mapping[str, Any],
    source: str,
    report: Mapping[str, Any],
    chain: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "artifact_type": "q3_official_api_repair_cell",
        "schema_version": 1,
        "provider_id": config.provider_id,
        "provider_configuration_sha256": config.identity_sha256,
        "block_id": block.block_id,
        "task_id": block.task_id,
        "replicate": block.replicate,
        "initial_source_sha256": str(initial.get("source_sha256") or ""),
        "repairs_used": len(chain),
        "repair_chain": chain,
        "final_source": source,
        "final_source_sha256": _sha256_bytes(source.encode("utf-8")),
        "diagnostic_report": dict(report),
        "diagnostic_passed": bool(report.get("passed")),
    }


def _run_or_validate_repair_policy(
    context: FormalContext,
    output_root: Path,
    *,
    config: api.ProviderConfig,
    block: q3.Block,
    credential: Credential,
    transport: api.ApiTransport,
    evaluator: Callable[..., dict[str, Any]],
    cell_runner: Callable[..., dict[str, Any]],
    repair_validator: Callable[..., list[dict[str, Any]]],
    failure_state: _FailureState,
    budget_snapshot: BudgetSnapshot,
    frozen_stage_exists: bool,
) -> BudgetSnapshot:
    root = Path(output_root)
    repair_dir = _cell_dir(root, config=config, arm=q3.REPAIR_ARM, block=block)
    terminal_path = repair_dir / "cell.json"
    initial_dir = _cell_dir(
        root,
        config=config,
        arm="contract_one_shot",
        block=block,
    )
    initial = _read_json(initial_dir / "cell.json")
    source = str((initial.get("response") or {}).get("code") or "")
    report = initial.get("diagnostic_report")
    if not isinstance(report, Mapping) or report.get("endpoint") != "diagnostic":
        raise FormalCampaignError(f"initial diagnostic report is invalid: {initial_dir}")
    if source and report.get("source_sha256") != _sha256_bytes(source.encode("utf-8")):
        raise FormalCampaignError(f"initial diagnostic source binding differs: {initial_dir}")
    limit = _repair_limit(context, root, config=config, block=block)
    existing = _read_json(terminal_path) if terminal_path.is_file() else None
    execution_limit = int(existing.get("repairs_used", -1)) if existing is not None else limit
    if not 0 <= execution_limit <= limit:
        raise FormalCampaignError(f"repair-policy terminal count is invalid: {repair_dir}")

    chain: list[dict[str, Any]] = []
    if source and report.get("passed") is False:
        for repair_number in range(1, execution_limit + 1):
            child = repair_dir / "repairs" / f"r{repair_number:02d}"
            is_new = _reserve_new_cell(
                context,
                root,
                config=config,
                cell_dir=child,
                snapshot=budget_snapshot,
            )
            if is_new and frozen_stage_exists:
                raise FormalCampaignError(
                    f"generation stage is frozen; repair regeneration is prohibited: {child}"
                )
            _pause_before_dispatch_if_due(
                root,
                provider_id=config.provider_id,
                phase="generation",
                state=failure_state,
                next_cell_is_new=is_new,
            )
            prompt = api.build_repair_prompt(
                context.task_by_id[block.task_id],
                source=source,
                diagnostics=local.diagnostics_from_report(report),
                repair_number=repair_number,
            )
            seed = local._stable_seed(
                config.identity_sha256,
                block.task_id,
                block.replicate,
                q3.REPAIR_ARM,
                repair_number,
            )
            if is_new:
                _assert_campaign_window(root)
            terminal = cell_runner(
                cell_dir=child,
                prompt=prompt,
                request_seed=seed,
                config=config,
                api_key=credential.api_key,
                api_key_env_used=credential.environment_name,
                transport=transport,
                transport_retries=context.budget.transport_retries_per_logical_call,
                evaluator=evaluator,
            )
            if is_new:
                budget_snapshot = _add_budget_usage(
                    budget_snapshot,
                    provider_id=config.provider_id,
                    logical=1,
                    physical=int(terminal["attempt_count"]),
                )
            _assert_budget_snapshot(
                context,
                budget_snapshot,
                provider_id=config.provider_id,
            )
            chain.append(
                {
                    "repair_number": repair_number,
                    "cell_file_sha256": _sha256_file(child / "cell.json"),
                    "usable_source": bool(terminal["usable_terminal_record"]),
                    "diagnostic_passed": bool(
                        terminal["diagnostic_report"].get("passed")
                    ),
                }
            )
            _advance_failure_state(failure_state, child)
            if terminal["usable_terminal_record"]:
                source = str((terminal.get("response") or {}).get("code") or "")
                report = terminal["diagnostic_report"]
            if report.get("passed") is True:
                break

    terminal_payload = _repair_terminal_payload(
        config=config,
        block=block,
        initial=initial,
        source=source,
        report=report,
        chain=chain,
    )
    if existing is not None:
        if existing != terminal_payload:
            raise FormalCampaignError(f"repair-policy terminal binding differs: {repair_dir}")
    else:
        if frozen_stage_exists:
            raise FormalCampaignError(
                f"generation stage is frozen; repair terminal is missing: {repair_dir}"
            )
        _write_json_atomic(terminal_path, terminal_payload)

    validated = repair_validator(
        blocks=[block],
        tasks=list(context.tasks),
        output_root=root,
        config=config,
        api_key=credential.api_key,
        api_key_env_used=credential.environment_name,
        transport=_NoNetworkTransport(),
        maximum_repairs=limit,
        evaluator=evaluator,
    )
    if len(validated) != 1:
        raise FormalCampaignError(f"repair validator returned an invalid row count: {repair_dir}")
    return budget_snapshot


def run_generation_stage(
    context: FormalContext,
    output_root: Path,
    *,
    credentials: Mapping[str, Credential],
    transports: Mapping[str, api.ApiTransport],
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    cell_runner: Callable[..., dict[str, Any]] = api.run_api_cell,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    repair_validator: Callable[..., list[dict[str, Any]]] = api.run_repair_blocks,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    manifest_path = root / "campaign_manifest.json"
    _assert_execution_dependencies(
        root,
        evaluator=evaluator,
        transports=transports,
        cell_runner=cell_runner,
        cell_validator=cell_validator,
        repair_runner=repair_validator,
    )
    _assert_generation_phase_state(context, root, phase="generation")
    _assert_campaign_window(root)
    inventory = _generation_inventory(root, context.provider_ids)
    budget_snapshot = _assert_no_unscheduled_generation_requests(
        context,
        root,
        inventory=inventory,
    )
    frozen_stage_exists = any(
        (root / name).is_file()
        for name in ("one_shot_stage.json", "repair_stage.json", "generation_stage.json")
    )
    failure_states = {provider_id: _FailureState() for provider_id in context.provider_ids}
    retries = context.budget.transport_retries_per_logical_call
    tasks = context.task_by_id

    for block in context.blocks:
        for config in _provider_order(context, block):
            credential = credentials[config.provider_id]
            state = failure_states[config.provider_id]
            for arm in block.order:
                cell_dir = _cell_dir(root, config=config, arm=arm, block=block)
                is_new = _reserve_new_cell(
                    context,
                    root,
                    config=config,
                    cell_dir=cell_dir,
                    snapshot=budget_snapshot,
                )
                if is_new and frozen_stage_exists:
                    raise FormalCampaignError(
                        f"generation stage is frozen; regeneration is prohibited: {cell_dir}"
                    )
                _pause_before_dispatch_if_due(
                    root,
                    provider_id=config.provider_id,
                    phase="generation",
                    state=state,
                    next_cell_is_new=is_new,
                )
                if is_new:
                    _assert_campaign_window(root)
                terminal = cell_runner(
                    cell_dir=cell_dir,
                    prompt=api.build_prompt(tasks[block.task_id], arm=arm),
                    request_seed=local._stable_seed(
                        config.identity_sha256,
                        block.task_id,
                        block.replicate,
                        arm,
                    ),
                    config=config,
                    api_key=credential.api_key,
                    api_key_env_used=credential.environment_name,
                    transport=transports[config.provider_id],
                    transport_retries=retries,
                    evaluator=evaluator,
                )
                if is_new:
                    budget_snapshot = _add_budget_usage(
                        budget_snapshot,
                        provider_id=config.provider_id,
                        logical=1,
                        physical=int(terminal["attempt_count"]),
                    )
                _assert_budget_snapshot(
                    context,
                    budget_snapshot,
                    provider_id=config.provider_id,
                )
                _advance_failure_state(state, cell_dir)
            budget_snapshot = _run_or_validate_repair_policy(
                context,
                root,
                config=config,
                block=block,
                credential=credential,
                transport=transports[config.provider_id],
                evaluator=evaluator,
                cell_runner=cell_runner,
                repair_validator=repair_validator,
                failure_state=state,
                budget_snapshot=budget_snapshot,
                frozen_stage_exists=frozen_stage_exists,
            )

    one_rows = _one_shot_rows(context, root, credentials, validator=cell_validator)
    repair_rows = _repair_rows(
        context,
        root,
        credentials,
        evaluator=evaluator,
        repair_validator=repair_validator,
    )
    _assert_generation_root_closure(context, root, include_repairs=True)
    one_stage = _write_immutable_json(
        root / "one_shot_stage.json",
        _stage_payload("q3_official_api_one_shot_stage", one_rows, manifest_path),
    )
    repair_stage = _write_immutable_json(
        root / "repair_stage.json",
        _stage_payload("q3_official_api_repair_stage", repair_rows, manifest_path),
    )
    payload = {
        "artifact_type": "q3_official_api_generation_stage",
        "schema_version": 1,
        "campaign_manifest_file_sha256": _sha256_file(manifest_path),
        "execution_mode": _campaign_manifest(root)["execution_mode"],
        "dispatch_order": "block_provider_two_one_shots_then_bounded_repair",
        "scheduled_block_count": len(context.blocks),
        "terminal_policy_cell_count": len(one_rows) + len(repair_rows),
        "one_shot_stage_sha256": one_stage["stage_sha256"],
        "repair_stage_sha256": repair_stage["stage_sha256"],
        "logical_generation_call_count": budget_snapshot.logical_total,
        "physical_http_attempt_count": budget_snapshot.physical_total,
    }
    payload = _with_self_hash(payload, "stage_sha256")
    return _write_immutable_json(root / "generation_stage.json", payload)


def run_repair_stage(
    context: FormalContext,
    output_root: Path,
    *,
    credentials: Mapping[str, Credential],
    transports: Mapping[str, api.ApiTransport],
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    repair_runner: Callable[..., list[dict[str, Any]]] = api.run_repair_blocks,
    sleeper: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    manifest_path = root / "campaign_manifest.json"
    _assert_execution_dependencies(
        root,
        evaluator=evaluator,
        transports=transports,
        cell_validator=cell_validator,
        repair_runner=repair_runner,
        sleeper=sleeper,
    )
    _assert_generation_phase_state(context, root, phase="repair")
    _assert_campaign_window(root)
    one_shot_rows = _one_shot_rows(context, root, credentials, validator=cell_validator)
    one_shot_expected = _stage_payload("q3_official_api_one_shot_stage", one_shot_rows, manifest_path)
    _validate_stage_file(root / "one_shot_stage.json", one_shot_expected)
    inventory = _generation_inventory(root, context.provider_ids)
    budget_snapshot = _assert_no_unscheduled_generation_requests(
        context,
        root,
        inventory=inventory,
    )
    frozen_stage_exists = (root / "repair_stage.json").is_file()
    failure_states = {provider_id: _FailureState() for provider_id in context.provider_ids}
    for block in context.blocks:
        for config in _provider_order(context, block):
            state = failure_states[config.provider_id]
            for arm in block.order:
                cell_dir = _cell_dir(root, config=config, arm=arm, block=block)
                _pause_before_dispatch_if_due(
                    root,
                    provider_id=config.provider_id,
                    phase="one-shot",
                    state=state,
                    next_cell_is_new=False,
                    sleeper=sleeper,
                )
                _advance_failure_state(state, cell_dir)
    for block in context.blocks:
        for config in _provider_order(context, block):
            repair_dir = _cell_dir(root, config=config, arm=q3.REPAIR_ARM, block=block)
            before = _generation_requests(repair_dir, (config.provider_id,))
            budget_snapshot = _reserve_repair_block(
                context,
                root,
                config=config,
                block=block,
                snapshot=budget_snapshot,
            )
            repair_limit = _repair_limit(
                context,
                root,
                config=config,
                block=block,
            )
            is_new = not (repair_dir / "cell.json").is_file()
            if is_new and frozen_stage_exists:
                raise FormalCampaignError(
                    f"repair stage is frozen; regeneration is prohibited: {repair_dir}"
                )
            _pause_before_dispatch_if_due(
                root,
                provider_id=config.provider_id,
                phase="repair",
                state=failure_states[config.provider_id],
                next_cell_is_new=bool(is_new and repair_limit),
                sleeper=sleeper,
            )
            if is_new and repair_limit:
                _assert_campaign_window(root)
            credential = credentials[config.provider_id]
            repair_runner(
                blocks=[block],
                tasks=list(context.tasks),
                output_root=root,
                config=config,
                api_key=credential.api_key,
                api_key_env_used=credential.environment_name,
                transport=transports[config.provider_id],
                maximum_repairs=repair_limit,
                evaluator=evaluator,
            )
            after = _generation_requests(repair_dir, (config.provider_id,))
            budget_snapshot = _add_budget_usage(
                budget_snapshot,
                provider_id=config.provider_id,
                logical=after.logical_total - before.logical_total,
                physical=after.physical_total - before.physical_total,
            )
            _assert_budget_snapshot(
                context,
                budget_snapshot,
                provider_id=config.provider_id,
            )
            terminal = _read_json(repair_dir / "cell.json")
            repairs_used = int(terminal["repairs_used"])
            for number in range(1, repairs_used + 1):
                _advance_failure_state(
                    failure_states[config.provider_id],
                    repair_dir / "repairs" / f"r{number:02d}",
                )
    rows = _repair_rows(
        context,
        root,
        credentials,
        evaluator=evaluator,
        repair_validator=repair_runner,
    )
    _assert_generation_root_closure(context, root, include_repairs=True)
    payload = _stage_payload("q3_official_api_repair_stage", rows, manifest_path)
    return _write_immutable_json(root / "repair_stage.json", payload)


def _experiment_bindings(context: FormalContext, output_root: Path) -> dict[str, str]:
    return {
        "campaign_manifest_file_sha256": _sha256_file(Path(output_root) / "campaign_manifest.json"),
        "formal_amendment_file_sha256": _sha256_file(context.amendment_path),
        "schedule_file_sha256": _sha256_file(context.schedule_path),
        "schedule_allocation_sha256": str(context.schedule["allocation_sha256"]),
        "schedule_generator_file_sha256": str(
            context.bindings["schedule_generator"]["sha256"]
        ),
        "protocol_sha256": _sha256_file(context.protocol_path),
        "tasks_sha256": _sha256_file(context.tasks_path),
        "oracle_manifest_sha256": _sha256_file(context.oracle_path),
        "analysis_plan_sha256": _sha256_file(context.analysis_path),
        "analysis_addendum_sha256": _sha256_file(context.analysis_addendum_path),
        "semantic_rubric_sha256": _sha256_file(context.rubric_path),
        "official_api_adapter_sha256": _sha256_file(context.adapter_path),
        "runtime_oracle_sha256": _sha256_file(context.runtime_oracle_path),
        "formal_runner_sha256": _sha256_file(context.formal_runner_path),
        "campaign_deviations_file_sha256": _sha256_file(
            Path(output_root) / "campaign_deviations.json"
        ),
    }


def _candidate_rows(context: FormalContext, output_root: Path) -> list[dict[str, Any]]:
    tasks = context.task_by_id
    rows: list[dict[str, Any]] = []
    for config in context.configs:
        candidates = api._terminal_candidates(
            blocks=list(context.blocks),
            output_root=Path(output_root),
            config=config,
        )
        if len(candidates) != 360:
            raise FormalCampaignError(f"provider terminal candidate count differs: {config.provider_id}")
        for candidate in candidates:
            task = tasks[str(candidate["task_id"])]
            diagnostic = _read_json(Path(candidate["cell_dir"]) / "cell.json").get(
                "diagnostic_report"
            )
            rows.append(
                {
                    "provider_id": config.provider_id,
                    "provider_configuration_sha256": config.identity_sha256,
                    "arm": str(candidate["arm"]),
                    "block_id": str(candidate["block_id"]),
                    "task_id": str(candidate["task_id"]),
                    "oracle_family": str(task.get("oracle_family") or ""),
                    "replicate": int(candidate["replicate"]),
                    "terminal_sha256": str(candidate["terminal_sha256"]),
                    "source": str(candidate["source"]),
                    "source_sha256": str(candidate["source_sha256"]),
                    "diagnostic_report_sha256": _stable_hash(diagnostic),
                    "diagnostic_passed": bool(candidate["diagnostic_passed"]),
                    "cell_dir": Path(candidate["cell_dir"]),
                }
            )
    rows.sort(
        key=lambda row: (
            str(row["task_id"]).casefold(),
            int(row["replicate"]),
            str(row["provider_id"]).casefold(),
            str(row["arm"]).casefold(),
        )
    )
    if len(rows) != 720:
        raise FormalCampaignError("terminal candidate index must contain exactly 720 cells")
    return rows


def _freeze_terminal_index(
    context: FormalContext,
    output_root: Path,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    root = Path(output_root)
    index_path = root / "terminal_candidate_index.json"
    public_rows = [
        {key: value for key, value in row.items() if key not in {"source", "cell_dir"}}
        for row in candidates
    ]
    payload = {
        "artifact_type": "q3_official_api_terminal_candidate_index",
        "schema_version": 1,
        "execution_mode": _campaign_manifest(root)["execution_mode"],
        "experiment_bindings": _experiment_bindings(context, root),
        "candidate_count": len(public_rows),
        "candidates": public_rows,
    }
    payload = _with_self_hash(payload, "terminal_index_sha256")
    if not index_path.exists():
        premature = sorted(root.rglob("confirmation.json"), key=lambda item: item.as_posix().casefold())
        claim_root = root / "confirmation_claims"
        if premature or (claim_root.exists() and any(claim_root.iterdir())):
            raise FormalCampaignError("confirmation evidence predates the terminal candidate index")
    return _write_immutable_json(index_path, payload)


def freeze_campaign_deviations(
    context: FormalContext,
    output_root: Path,
    *,
    campaign_incomplete: bool,
    deviations: Sequence[Mapping[str, Any]] = (),
    interruption_intervals: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    if type(campaign_incomplete) is not bool:
        raise FormalCampaignError("campaign_incomplete declaration must be boolean")
    root = Path(output_root).resolve()
    if (root / "terminal_candidate_index.json").exists() or (root / "custodian_release.json").exists():
        raise FormalCampaignError("campaign deviations must be frozen before terminal-index release")
    generation_path = root / "generation_stage.json"
    if not generation_path.is_file():
        raise FormalCampaignError("complete generation stage is required before deviation freeze")
    generation = _read_json(generation_path)
    _validate_self_hash(generation, "stage_sha256", "formal generation stage")
    if generation.get("terminal_policy_cell_count") != context.budget.planned_policy_cells_total:
        raise FormalCampaignError("generation stage is incomplete at deviation freeze")
    if any(not isinstance(row, Mapping) for row in deviations):
        raise FormalCampaignError("campaign deviation rows must be objects")
    if any(not isinstance(row, Mapping) for row in interruption_intervals):
        raise FormalCampaignError("campaign interruption rows must be objects")
    retained_receipts = _recursive_manifest(
        root / "interruption_receipts",
        set(),
    ) if (root / "interruption_receipts").is_dir() else []
    payload = {
        "artifact_type": "q3_official_api_campaign_deviations",
        "schema_version": 1,
        "campaign_manifest_file_sha256": _sha256_file(root / "campaign_manifest.json"),
        "generation_stage_file_sha256": _sha256_file(generation_path),
        "generation_stage_sha256": generation["stage_sha256"],
        "terminal_generation_complete": True,
        "planned_policy_cell_count": context.budget.planned_policy_cells_total,
        "terminal_policy_cell_count": generation["terminal_policy_cell_count"],
        "campaign_incomplete": campaign_incomplete,
        "deviation_count": len(deviations),
        "deviations": [dict(row) for row in deviations],
        "interruption_interval_count": len(interruption_intervals),
        "interruption_intervals": [dict(row) for row in interruption_intervals],
        "transport_pause_receipts": retained_receipts,
    }
    payload = _with_self_hash(payload, "deviations_sha256")
    return _write_immutable_json(root / "campaign_deviations.json", payload)


def _validate_campaign_deviations(
    context: FormalContext,
    output_root: Path,
) -> dict[str, Any]:
    root = Path(output_root)
    path = root / "campaign_deviations.json"
    if not path.is_file():
        raise FormalCampaignError(
            "self-hashed campaign_deviations.json is required before terminal-index freeze"
        )
    payload = _read_json(path)
    _validate_self_hash(payload, "deviations_sha256", "campaign deviations")
    generation = _read_json(root / "generation_stage.json")
    if (
        payload.get("artifact_type") != "q3_official_api_campaign_deviations"
        or payload.get("schema_version") != 1
        or payload.get("campaign_manifest_file_sha256")
        != _sha256_file(root / "campaign_manifest.json")
        or payload.get("generation_stage_file_sha256")
        != _sha256_file(root / "generation_stage.json")
        or payload.get("generation_stage_sha256") != generation.get("stage_sha256")
        or payload.get("terminal_generation_complete") is not True
        or payload.get("terminal_policy_cell_count")
        != context.budget.planned_policy_cells_total
        or payload.get("planned_policy_cell_count")
        != context.budget.planned_policy_cells_total
        or not isinstance(payload.get("deviations"), list)
        or payload.get("deviation_count") != len(payload.get("deviations"))
        or not isinstance(payload.get("interruption_intervals"), list)
        or payload.get("interruption_interval_count")
        != len(payload.get("interruption_intervals"))
    ):
        raise FormalCampaignError("campaign deviations binding differs")
    expected_receipts = _recursive_manifest(
        root / "interruption_receipts",
        set(),
    ) if (root / "interruption_receipts").is_dir() else []
    if payload.get("transport_pause_receipts") != expected_receipts:
        raise FormalCampaignError("campaign transport-pause receipt closure differs")
    if payload.get("campaign_incomplete") is not False or (root / "campaign_incomplete.json").exists():
        raise FormalCampaignError("incomplete campaign cannot enter confirmatory completion")
    return payload


def freeze_terminal_index_stage(
    context: FormalContext,
    output_root: Path,
    *,
    credentials: Mapping[str, Credential],
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    repair_validator: Callable[..., list[dict[str, Any]]] = api.run_repair_blocks,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    _assert_execution_dependencies(
        root,
        evaluator=evaluator,
        cell_validator=cell_validator,
        repair_runner=repair_validator,
    )
    _assert_campaign_window(root)
    _validate_campaign_deviations(context, root)
    manifest_path = root / "campaign_manifest.json"
    generation = _read_json(root / "generation_stage.json")
    _validate_self_hash(generation, "stage_sha256", "formal generation stage")
    if generation.get("terminal_policy_cell_count") != context.budget.planned_policy_cells_total:
        raise FormalCampaignError("formal generation stage is incomplete")
    one_rows = _one_shot_rows(context, root, credentials, validator=cell_validator)
    _validate_stage_file(
        root / "one_shot_stage.json",
        _stage_payload("q3_official_api_one_shot_stage", one_rows, manifest_path),
    )
    repair_rows = _repair_rows(
        context,
        root,
        credentials,
        evaluator=evaluator,
        repair_validator=repair_validator,
    )
    _validate_stage_file(
        root / "repair_stage.json",
        _stage_payload("q3_official_api_repair_stage", repair_rows, manifest_path),
    )
    _assert_generation_root_closure(context, root, include_repairs=True)
    return _freeze_terminal_index(context, root, _candidate_rows(context, root))


def _confirmation_commitment_sha256(context: FormalContext) -> str:
    commitment = _hidden_fixture_commitment(context.bindings)
    return _stable_hash(
        {
            "oracle_manifest_sha256": _sha256_file(context.oracle_path),
            "runtime_oracle_sha256": _sha256_file(context.runtime_oracle_path),
            "custodian_commitment_file_sha256": str(
                context.bindings["hidden_fixture_custodian_commitment"]["sha256"]
            ),
            "custodian_commitment_sha256": commitment["commitment_sha256"],
            "confirmation_runner_file_sha256": commitment[
                "confirmation_runner_file_sha256"
            ],
            "confirmation_generator_file_sha256": commitment[
                "confirmation_generator_file_sha256"
            ],
            "confirmation_fixture_manifest_sha256": commitment[
                "confirmation_fixture_manifest_sha256"
            ],
            "endpoint": "confirmation",
        }
    )


def _confirmation_protocol_sha256(
    context: FormalContext,
    output_root: Path,
    release: Mapping[str, Any],
) -> str:
    commitment = _hidden_fixture_commitment(context.bindings)
    return _stable_hash(
        {
            "confirmation_commitment_sha256": _confirmation_commitment_sha256(context),
            "custodian_release_file_sha256": _sha256_file(
                Path(output_root) / "custodian_release.json"
            ),
            "custodian_release_sha256": str(release["release_sha256"]),
            "confirmation_runner_file_sha256": commitment[
                "confirmation_runner_file_sha256"
            ],
            "confirmation_generator_file_sha256": commitment[
                "confirmation_generator_file_sha256"
            ],
            "confirmation_fixture_manifest_sha256": commitment[
                "confirmation_fixture_manifest_sha256"
            ],
            "endpoint": "confirmation",
        }
    )


def _custodian_release_fixed(
    context: FormalContext,
    output_root: Path,
    terminal_index: Mapping[str, Any],
) -> dict[str, Any]:
    root = Path(output_root)
    manifest = _campaign_manifest(root)
    commitment = _hidden_fixture_commitment(context.bindings)
    return {
        "artifact_type": "q3_official_api_confirmation_custodian_release",
        "schema_version": 2,
        "status": "released_after_terminal_index_validation",
        "execution_mode": manifest["execution_mode"],
        "campaign_manifest_file_sha256": _sha256_file(root / "campaign_manifest.json"),
        "terminal_index_file_sha256": _sha256_file(root / "terminal_candidate_index.json"),
        "terminal_index_sha256": str(terminal_index["terminal_index_sha256"]),
        "campaign_deviations_file_sha256": _sha256_file(
            root / "campaign_deviations.json"
        ),
        "confirmation_commitment_sha256": _confirmation_commitment_sha256(context),
        "custodian_commitment_file_sha256": str(
            context.bindings["hidden_fixture_custodian_commitment"]["sha256"]
        ),
        "custodian_commitment_sha256": commitment["commitment_sha256"],
        "custodian_id_sha256": commitment["custodian_id_sha256"],
        "identity_commitment_sha256": commitment["identity_commitment_sha256"],
        "public_key_fingerprint_sha256": commitment[
            "public_key_fingerprint_sha256"
        ],
        "design_fingerprint_sha256": commitment["design_fingerprint_sha256"],
        "fixture_salted_commitment_sha256": commitment[
            "fixture_salted_commitment_sha256"
        ],
        "sealed_confirmation_package_sha256": commitment[
            "sealed_confirmation_package_sha256"
        ],
        "sealed_confirmation_package_file_sha256": str(
            context.bindings["hidden_fixture_sealed_package"]["sha256"]
        ),
        "confirmation_runner_file_sha256": commitment[
            "confirmation_runner_file_sha256"
        ],
        "confirmation_generator_file_sha256": commitment[
            "confirmation_generator_file_sha256"
        ],
        "confirmation_fixture_manifest_sha256": commitment[
            "confirmation_fixture_manifest_sha256"
        ],
        "release_conditions": dict(CUSTODIAN_RELEASE_CONDITIONS),
        "post_release_generation_prohibited": True,
        "confirmation_material_released": True,
        "attestation": (
            "The independent custodian validated the frozen terminal index before releasing "
            "confirmation material."
        ),
    }


def _validate_custodian_release(
    context: FormalContext,
    output_root: Path,
    *,
    terminal_index: Mapping[str, Any],
    release_path: Path,
) -> dict[str, Any]:
    path = Path(release_path).resolve()
    if not path.is_file():
        raise FormalCampaignError(
            "independent custodian release is required after terminal-index freeze"
        )
    release = _read_json(path)
    _validate_self_hash(release, "release_sha256", "confirmation custodian release")
    fixed = _custodian_release_fixed(context, output_root, terminal_index)
    projection = {
        key: value
        for key, value in release.items()
        if key
        not in {
            "released_at_utc",
            "release_sha256",
            "confirmation_runner_path",
            "confirmation_generator_path",
            "confirmation_fixture_manifest_path",
            "fixture_commitment_salt_base64url",
        }
    }
    if (
        projection != fixed
    ):
        raise FormalCampaignError("independent custodian release binding differs")
    material_paths = {
        "confirmation_runner_path": "confirmation_runner_file_sha256",
        "confirmation_generator_path": "confirmation_generator_file_sha256",
        "confirmation_fixture_manifest_path": "confirmation_fixture_manifest_sha256",
    }
    for path_field, hash_field in material_paths.items():
        raw_path = str(release.get(path_field) or "")
        material_path = Path(raw_path).resolve() if raw_path else Path()
        if (
            not raw_path
            or not material_path.is_file()
            or _sha256_file(material_path) != fixed[hash_field]
        ):
            raise FormalCampaignError(
                f"released confirmation material differs: {path_field}"
            )
    salt = _decode_base64url(
        release.get("fixture_commitment_salt_base64url"),
        label="released fixture commitment salt",
        minimum_bytes=16,
        maximum_bytes=64,
    )
    fixture_manifest_path = Path(
        str(release["confirmation_fixture_manifest_path"])
    ).resolve()
    salted_commitment = _sha256_bytes(
        salt + b"\x00" + fixture_manifest_path.read_bytes()
    )
    if salted_commitment != fixed["fixture_salted_commitment_sha256"]:
        raise FormalCampaignError("released fixture salted commitment differs")
    released_at = _parse_utc(
        release.get("released_at_utc"),
        label="custodian release time",
    )
    campaign_created = _parse_utc(
        _campaign_manifest(output_root).get("created_at_utc"),
        label="campaign creation time",
    )
    if released_at < campaign_created or released_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise FormalCampaignError("independent custodian release time is outside the campaign window")
    retained_path = Path(output_root) / "custodian_release.json"
    return _write_immutable_json(retained_path, release)


def _claim_key(row: Mapping[str, Any], protocol_hash: str) -> str:
    return _stable_hash(
        {
            "source_sha256": str(row["source_sha256"]),
            "task_id": str(row["task_id"]),
            "oracle_family": str(row["oracle_family"]),
            "confirmation_protocol_sha256": protocol_hash,
        }
    )


def _formal_claim_projection(
    *,
    request_path: Path,
    report_path: Path,
    source_hash: str,
    task_id: str,
    task_spec: Mapping[str, str],
    oracle_family: str,
    protocol_hash: str,
    confirmation_bindings: Mapping[str, str],
    candidate_bindings: list[dict[str, Any]],
    report: Mapping[str, Any],
    evaluation_invoked: bool,
) -> dict[str, Any]:
    errors = api._runtime_report_binding_errors(
        report,
        source_hash=source_hash,
        endpoint="confirmation",
    )
    expected_report_bindings = {
        "task_id": task_id,
        "task_spec_sha256": _stable_hash(dict(task_spec)),
        "oracle_family": oracle_family,
        "confirmation_protocol_sha256": protocol_hash,
        **dict(confirmation_bindings),
    }
    for key, expected in expected_report_bindings.items():
        if report.get(key) != expected:
            errors.append(f"confirmation report {key} binding differs")
    return {
        "artifact_type": "q3_official_api_formal_confirmation_claim",
        "schema_version": 1,
        "source_sha256": source_hash,
        "task_id": task_id,
        "task_spec_sha256": _stable_hash(dict(task_spec)),
        "oracle_family": oracle_family,
        "confirmation_protocol_sha256": protocol_hash,
        "confirmation_bindings": dict(confirmation_bindings),
        "candidate_bindings": candidate_bindings,
        "request_file_sha256": _sha256_file(request_path),
        "report_file_sha256": _sha256_file(report_path),
        "evaluation_invoked": evaluation_invoked,
        "report_binding_errors": errors,
        "confirmation_passed": bool(
            evaluation_invoked and not errors and report.get("passed") is True
        ),
    }


def _run_or_validate_claim(
    *,
    claim_dir: Path,
    source: str,
    source_hash: str,
    task_id: str,
    task_spec: Mapping[str, str],
    oracle_family: str,
    protocol_hash: str,
    confirmation_bindings: Mapping[str, str],
    candidate_bindings: list[dict[str, Any]],
    experiment_bindings: Mapping[str, str],
    evaluator: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    request_path = claim_dir / "request.json"
    report_path = claim_dir / "report.json"
    claim_path = claim_dir / "claim.json"
    request = {
        "artifact_type": "q3_official_api_formal_confirmation_request",
        "schema_version": 1,
        "endpoint": "confirmation",
        "source": source,
        "source_sha256": source_hash,
        "task_id": task_id,
        "task_spec": dict(task_spec),
        "task_spec_sha256": _stable_hash(dict(task_spec)),
        "oracle_family": oracle_family,
        "confirmation_protocol_sha256": protocol_hash,
        "confirmation_bindings": dict(confirmation_bindings),
        "candidate_bindings": candidate_bindings,
        "experiment_bindings": dict(experiment_bindings),
    }
    if claim_path.is_file():
        if _read_json(request_path) != request:
            raise FormalCampaignError(f"formal confirmation request differs: {claim_dir}")
        report = _read_json(report_path)
        claim = _read_json(claim_path)
        evaluation_invoked = bool(claim.get("evaluation_invoked"))
        projection = _formal_claim_projection(
            request_path=request_path,
            report_path=report_path,
            source_hash=source_hash,
            task_id=task_id,
            task_spec=task_spec,
            oracle_family=oracle_family,
            protocol_hash=protocol_hash,
            confirmation_bindings=confirmation_bindings,
            candidate_bindings=candidate_bindings,
            report=report,
            evaluation_invoked=evaluation_invoked,
        )
        if claim != _with_self_hash(projection, "claim_sha256"):
            raise FormalCampaignError(f"formal confirmation claim differs: {claim_dir}")
        return claim
    if claim_dir.exists() and any(claim_dir.iterdir()):
        raise FormalCampaignError(f"incomplete formal confirmation claim requires audit: {claim_dir}")
    _write_json_atomic(request_path, request)
    evaluation_invoked = bool(source)
    if source:
        try:
            raw_report = evaluator(
                source,
                endpoint="confirmation",
                task_id=task_id,
                task_spec=dict(task_spec),
                oracle_family=oracle_family,
                confirmation_protocol_sha256=protocol_hash,
                **dict(confirmation_bindings),
            )
        except Exception as exc:
            raw_report = api._failed_report(
                f"confirmation evaluator failed: {type(exc).__name__}: {exc}", source
            )
            raw_report["endpoint"] = "confirmation"
            raw_report["task_id"] = task_id
            raw_report["task_spec_sha256"] = _stable_hash(dict(task_spec))
            raw_report["oracle_family"] = oracle_family
            raw_report["confirmation_protocol_sha256"] = protocol_hash
            raw_report.update(dict(confirmation_bindings))
        report = dict(raw_report) if isinstance(raw_report, Mapping) else {}
    else:
        report = api._failed_report("empty terminal source is a confirmation failure", source)
        report["endpoint"] = "confirmation"
        report["task_id"] = task_id
        report["task_spec_sha256"] = _stable_hash(dict(task_spec))
        report["oracle_family"] = oracle_family
        report["confirmation_protocol_sha256"] = protocol_hash
        report.update(dict(confirmation_bindings))
    _write_json_atomic(report_path, report)
    projection = _formal_claim_projection(
        request_path=request_path,
        report_path=report_path,
        source_hash=source_hash,
        task_id=task_id,
        task_spec=task_spec,
        oracle_family=oracle_family,
        protocol_hash=protocol_hash,
        confirmation_bindings=confirmation_bindings,
        candidate_bindings=candidate_bindings,
        report=report,
        evaluation_invoked=evaluation_invoked,
    )
    claim = _with_self_hash(projection, "claim_sha256")
    _write_json_atomic(claim_path, claim)
    return claim


def _validate_confirmation_evaluator(
    context: FormalContext,
    output_root: Path,
    evaluator: Callable[..., dict[str, Any]],
) -> None:
    if _campaign_manifest(output_root)["execution_mode"] == TEST_EXECUTION_MODE:
        return
    source_path = inspect.getsourcefile(evaluator)
    commitment = _hidden_fixture_commitment(context.bindings)
    if (
        not source_path
        or not Path(source_path).is_file()
        or _sha256_file(Path(source_path))
        != commitment["confirmation_runner_file_sha256"]
    ):
        raise FormalCampaignError(
            "formal confirmation evaluator does not match the committed hidden runner"
        )


def run_confirmation_stage(
    context: FormalContext,
    output_root: Path,
    *,
    credentials: Mapping[str, Credential],
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    confirmation_evaluator: Callable[..., dict[str, Any]] | None = None,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    repair_validator: Callable[..., list[dict[str, Any]]] = api.run_repair_blocks,
    custodian_release_path: Path | None = None,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    manifest_path = root / "campaign_manifest.json"
    terminal_index = freeze_terminal_index_stage(
        context,
        root,
        credentials=credentials,
        evaluator=evaluator,
        cell_validator=cell_validator,
        repair_validator=repair_validator,
    )
    release = _validate_custodian_release(
        context,
        root,
        terminal_index=terminal_index,
        release_path=custodian_release_path or (root / "custodian_release.json"),
    )
    claim_evaluator = confirmation_evaluator or evaluator
    _validate_confirmation_evaluator(context, root, claim_evaluator)
    candidates = _candidate_rows(context, root)
    protocol_hash = _confirmation_protocol_sha256(context, root, release)
    commitment = _hidden_fixture_commitment(context.bindings)
    confirmation_bindings = {
        key: str(commitment[key])
        for key in (
            "confirmation_runner_file_sha256",
            "confirmation_generator_file_sha256",
            "confirmation_fixture_manifest_sha256",
        )
    }
    experiment_bindings = _experiment_bindings(context, root)
    experiment_bindings["terminal_index_file_sha256"] = _sha256_file(
        root / "terminal_candidate_index.json"
    )
    experiment_bindings["custodian_release_file_sha256"] = _sha256_file(
        root / "custodian_release.json"
    )

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in candidates:
        grouped.setdefault(_claim_key(row, protocol_hash), []).append(row)
    claims: dict[str, dict[str, Any]] = {}
    for key in sorted(grouped, key=str.casefold):
        group = grouped[key]
        first = group[0]
        if any(str(row["source"]) != str(first["source"]) for row in group):
            raise FormalCampaignError("confirmation group contains different source bytes")
        bindings = [
            {
                "provider_id": str(row["provider_id"]),
                "provider_configuration_sha256": str(row["provider_configuration_sha256"]),
                "arm": str(row["arm"]),
                "block_id": str(row["block_id"]),
                "task_id": str(row["task_id"]),
                "replicate": int(row["replicate"]),
                "terminal_sha256": str(row["terminal_sha256"]),
            }
            for row in group
        ]
        claim = _run_or_validate_claim(
            claim_dir=root / "confirmation_claims" / key,
            source=str(first["source"]),
            source_hash=str(first["source_sha256"]),
            task_id=str(first["task_id"]),
            task_spec=context.task_by_id[str(first["task_id"])],
            oracle_family=str(first["oracle_family"]),
            protocol_hash=protocol_hash,
            confirmation_bindings=confirmation_bindings,
            candidate_bindings=bindings,
            experiment_bindings=experiment_bindings,
            evaluator=claim_evaluator,
        )
        if claim.get("report_binding_errors"):
            raise FormalCampaignError(
                f"formal confirmation report binding differs: {key}: "
                + "; ".join(str(item) for item in claim["report_binding_errors"])
            )
        claims[key] = claim

    result_rows: list[dict[str, Any]] = []
    for row in candidates:
        key = _claim_key(row, protocol_hash)
        claim = claims[key]
        record = {
            "artifact_type": "q3_official_api_candidate_confirmation",
            "schema_version": 2,
            "provider_id": row["provider_id"],
            "provider_configuration_sha256": row["provider_configuration_sha256"],
            "arm": row["arm"],
            "block_id": row["block_id"],
            "task_id": row["task_id"],
            "oracle_family": row["oracle_family"],
            "replicate": row["replicate"],
            "source_sha256": row["source_sha256"],
            "terminal_sha256": row["terminal_sha256"],
            "diagnostic_passed": row["diagnostic_passed"],
            "confirmation_passed": bool(claim["confirmation_passed"]),
            "all_required_endpoints_passed": bool(
                row["diagnostic_passed"] and claim["confirmation_passed"]
            ),
            "confirmation_claim_key": key,
            "confirmation_claim_sha256": claim["claim_sha256"],
            "terminal_index_sha256": terminal_index["terminal_index_sha256"],
            "custodian_release_sha256": release["release_sha256"],
        }
        confirmation_path = Path(row["cell_dir"]) / "confirmation.json"
        _write_immutable_json(confirmation_path, record)
        result_rows.append(
            {
                key: record[key]
                for key in (
                    "provider_id",
                    "arm",
                    "block_id",
                    "task_id",
                    "replicate",
                    "diagnostic_passed",
                    "confirmation_passed",
                    "all_required_endpoints_passed",
                    "confirmation_claim_key",
                )
            }
        )
    payload = {
        "artifact_type": "q3_official_api_confirmation_stage",
        "schema_version": 1,
        "execution_mode": _campaign_manifest(root)["execution_mode"],
        "formal_outcome_eligible": _campaign_manifest(root)["formal_outcome_eligible"],
        "campaign_manifest_file_sha256": _sha256_file(manifest_path),
        "terminal_index_file_sha256": _sha256_file(root / "terminal_candidate_index.json"),
        "custodian_release_file_sha256": _sha256_file(root / "custodian_release.json"),
        "candidate_count": len(result_rows),
        "unique_claim_count": len(claims),
        "rows": result_rows,
    }
    payload = _with_self_hash(payload, "stage_sha256")
    return _write_immutable_json(root / "confirmation_stage.json", payload)


def build_token_ledger(output_root: Path, provider_ids: Sequence[str]) -> dict[str, Any]:
    root = Path(output_root)
    provider_set = set(provider_ids)
    totals = {key: 0 for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
    by_provider = {
        provider: {
            "logical_generation_call_count": 0,
            "physical_http_attempt_count": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        for provider in provider_ids
    }
    logical: dict[str, set[str]] = {provider: set() for provider in provider_ids}
    rows: list[dict[str, Any]] = []
    request_dirs: set[Path] = set()
    for request_path in sorted(root.rglob("request.json"), key=lambda item: item.as_posix().casefold()):
        request = _read_json(request_path)
        if request.get("artifact_type") == "q3_official_api_request":
            request_dirs.add(request_path.parent.resolve())
    attempt_dirs: set[Path] = set()
    usage_complete = True
    for path in sorted(root.rglob("attempt.json"), key=lambda item: item.as_posix().casefold()):
        attempt_dirs.add(path.parent.resolve())
        attempt = _read_json(path)
        provider = str(attempt.get("provider_id") or "")
        if provider not in provider_set:
            raise FormalCampaignError(f"attempt ledger contains an unbound provider: {path}")
        if path.parent.parent.name != "attempts":
            raise FormalCampaignError(f"attempt path does not identify a logical call: {path}")
        logical_root = path.parent.parent.parent.resolve().as_posix()
        logical[provider].add(logical_root)
        usage = attempt.get("usage")
        errors = attempt.get("usage_binding_errors")
        normalized: dict[str, int] = {}
        if isinstance(usage, Mapping) and not errors:
            for key in totals:
                value = usage.get(key)
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    usage_complete = False
                    normalized = {}
                    break
                normalized[key] = value
        else:
            usage_complete = False
        for key, value in normalized.items():
            totals[key] += value
            by_provider[provider][key] += value
        by_provider[provider]["physical_http_attempt_count"] += 1
        rows.append(
            {
                "path": path.relative_to(root).as_posix(),
                "provider_id": provider,
                "requested_model": str(attempt.get("requested_model") or ""),
                "response_model": str(attempt.get("response_model") or ""),
                "http_status": int(attempt.get("http_status") or 0),
                "transport_failure": bool(attempt.get("transport_failure")),
                "usage": normalized,
                "usage_binding_errors": list(errors)
                if isinstance(errors, list)
                else ["usage record missing"],
            }
        )
    orphan_requests = sorted(
        (path.relative_to(root).as_posix() for path in request_dirs - attempt_dirs),
        key=str.casefold,
    )
    orphan_attempts = sorted(
        (path.relative_to(root).as_posix() for path in attempt_dirs - request_dirs),
        key=str.casefold,
    )
    if orphan_requests or orphan_attempts:
        raise FormalCampaignError("request/attempt evidence is incomplete; token ledger cannot close")
    for provider in provider_ids:
        by_provider[provider]["logical_generation_call_count"] = len(logical[provider])
    payload = {
        "artifact_type": "q3_official_api_formal_token_ledger",
        "schema_version": 1,
        "usage_complete": usage_complete,
        "logical_generation_call_count": sum(len(value) for value in logical.values()),
        "physical_http_attempt_count": len(rows),
        "token_totals": totals,
        "by_provider": by_provider,
        "attempts": rows,
    }
    return _with_self_hash(payload, "token_ledger_sha256")


def _recursive_manifest(root: Path, excluded: set[Path]) -> list[dict[str, Any]]:
    excluded_resolved = {path.resolve() for path in excluded}
    rows: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().casefold()):
        if not path.is_file() or path.resolve() in excluded_resolved:
            continue
        rows.append(
            {
                "path": path.relative_to(root).as_posix(),
                "size_bytes": path.stat().st_size,
                "sha256": _sha256_file(path),
            }
        )
    return rows


def finalize_campaign(
    context: FormalContext,
    output_root: Path,
    *,
    credentials: Mapping[str, Credential],
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    confirmation_evaluator: Callable[..., dict[str, Any]] | None = None,
    cell_validator: Callable[..., dict[str, Any]] = api._validate_api_cell,
    repair_validator: Callable[..., list[dict[str, Any]]] = api.run_repair_blocks,
    custodian_release_path: Path | None = None,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    _assert_campaign_window(root)
    confirmation = run_confirmation_stage(
        context,
        root,
        credentials=credentials,
        evaluator=evaluator,
        confirmation_evaluator=confirmation_evaluator,
        cell_validator=cell_validator,
        repair_validator=repair_validator,
        custodian_release_path=custodian_release_path,
    )
    budget_snapshot = _assert_generation_root_closure(
        context,
        root,
        include_repairs=True,
    )
    ledger = build_token_ledger(root, context.provider_ids)
    for provider_id in context.provider_ids:
        _assert_budget_snapshot(context, budget_snapshot, provider_id=provider_id)
    _write_immutable_json(root / "token_ledger.json", ledger)
    manifest = _campaign_manifest(root)
    formal_eligible = manifest["execution_mode"] == FORMAL_EXECUTION_MODE
    completion = {
        "artifact_type": "q3_official_api_formal_campaign_completion",
        "schema_version": 1,
        "status": "complete" if formal_eligible else "test_only_complete",
        "execution_mode": manifest["execution_mode"],
        "formal_outcome_eligible": formal_eligible,
        "campaign_manifest_file_sha256": _sha256_file(root / "campaign_manifest.json"),
        "generation_stage_file_sha256": _sha256_file(root / "generation_stage.json"),
        "one_shot_stage_file_sha256": _sha256_file(root / "one_shot_stage.json"),
        "repair_stage_file_sha256": _sha256_file(root / "repair_stage.json"),
        "campaign_deviations_file_sha256": _sha256_file(
            root / "campaign_deviations.json"
        ),
        "terminal_index_file_sha256": _sha256_file(root / "terminal_candidate_index.json"),
        "custodian_release_file_sha256": _sha256_file(root / "custodian_release.json"),
        "confirmation_stage_file_sha256": _sha256_file(root / "confirmation_stage.json"),
        "token_ledger_file_sha256": _sha256_file(root / "token_ledger.json"),
        "planned_policy_cell_count": context.budget.planned_policy_cells_total,
        "confirmed_policy_cell_count": int(confirmation["candidate_count"]),
    }
    completion = _with_self_hash(completion, "completion_sha256")
    _write_immutable_json(root / "campaign_completion.json", completion)

    manifest_path = root / "evidence_manifest.json"
    evidence = {
        "artifact_type": "q3_official_api_formal_recursive_evidence_manifest",
        "schema_version": 1,
        "execution_mode": manifest["execution_mode"],
        "formal_outcome_eligible": formal_eligible,
        "excluded_paths": ["evidence_manifest.json"],
        "files": _recursive_manifest(root, {manifest_path}),
    }
    evidence = _with_self_hash(evidence, "evidence_manifest_sha256")
    _write_immutable_json(manifest_path, evidence)
    return evidence


def _run_formal_phase_unlocked(
    *,
    phase: str,
    context: FormalContext,
    output_root: Path,
    transports: Mapping[str, api.ApiTransport] | None = None,
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    confirmation_evaluator: Callable[..., dict[str, Any]] | None = None,
    custodian_release_path: Path | None = None,
) -> dict[str, Any]:
    root = Path(output_root).resolve()
    prepare_campaign(context, root)
    if (root / "evidence_manifest.json").is_file() and phase != "finalize":
        raise FormalCampaignError("formal campaign is already finalized")
    credentials = _credentials(context)
    active_transports = dict(transports or {})
    if phase == "generation":
        for config in context.configs:
            active_transports.setdefault(config.provider_id, api.HttpxTransport())
    if phase == "generation":
        return run_generation_stage(
            context,
            root,
            credentials=credentials,
            transports=active_transports,
            evaluator=evaluator,
        )
    if phase == "confirmation":
        return run_confirmation_stage(
            context,
            root,
            credentials=credentials,
            evaluator=evaluator,
            confirmation_evaluator=confirmation_evaluator,
            custodian_release_path=custodian_release_path,
        )
    if phase == "terminal-index":
        return freeze_terminal_index_stage(
            context,
            root,
            credentials=credentials,
            evaluator=evaluator,
        )
    if phase == "finalize":
        return finalize_campaign(
            context,
            root,
            credentials=credentials,
            evaluator=evaluator,
            confirmation_evaluator=confirmation_evaluator,
            custodian_release_path=custodian_release_path,
        )
    raise FormalCampaignError(f"unknown formal phase: {phase}")


def run_formal_phase(
    *,
    phase: str,
    context: FormalContext,
    output_root: Path,
    transports: Mapping[str, api.ApiTransport] | None = None,
    evaluator: Callable[..., dict[str, Any]] = runtime_conformance.evaluate_source,
    confirmation_evaluator: Callable[..., dict[str, Any]] | None = None,
    custodian_release_path: Path | None = None,
) -> dict[str, Any]:
    with _campaign_lock(output_root):
        return _run_formal_phase_unlocked(
            phase=phase,
            context=context,
            output_root=output_root,
            transports=transports,
            evaluator=evaluator,
            confirmation_evaluator=confirmation_evaluator,
            custodian_release_path=custodian_release_path,
        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase",
        required=True,
        choices=("generation", "terminal-index", "confirmation", "finalize"),
    )
    parser.add_argument("--execute-frozen-formal-campaign", action="store_true")
    parser.add_argument("--amendment", type=Path, default=DEFAULT_AMENDMENT)
    parser.add_argument("--schedule", type=Path, default=DEFAULT_SCHEDULE)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--tasks", type=Path, default=DEFAULT_TASKS)
    parser.add_argument("--oracle", type=Path, default=DEFAULT_ORACLE)
    parser.add_argument("--analysis", type=Path, default=DEFAULT_ANALYSIS)
    parser.add_argument("--analysis-addendum", type=Path, default=DEFAULT_ANALYSIS_ADDENDUM)
    parser.add_argument("--rubric", type=Path, default=DEFAULT_RUBRIC)
    parser.add_argument("--adapter", type=Path, default=DEFAULT_ADAPTER)
    parser.add_argument("--runtime-oracle", type=Path, default=DEFAULT_RUNTIME_ORACLE)
    parser.add_argument("--formal-runner", type=Path, default=DEFAULT_FORMAL_RUNNER)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--custodian-release", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.phase == "generation" and not args.execute_frozen_formal_campaign:
        raise FormalCampaignError(
            "generation phases require --execute-frozen-formal-campaign after reviewing the frozen manifest"
        )
    context = load_formal_context(
        amendment_path=args.amendment,
        schedule_path=args.schedule,
        protocol_path=args.protocol,
        tasks_path=args.tasks,
        oracle_path=args.oracle,
        analysis_path=args.analysis,
        analysis_addendum_path=args.analysis_addendum,
        rubric_path=args.rubric,
        adapter_path=args.adapter,
        runtime_oracle_path=args.runtime_oracle,
        formal_runner_path=args.formal_runner,
    )
    result = run_formal_phase(
        phase=args.phase,
        context=context,
        output_root=args.output_root,
        custodian_release_path=args.custodian_release,
    )
    print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
