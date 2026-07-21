"""Analyze the frozen Q3 official-provider study.

The analyzer can validate and normalize a completed formal-campaign evidence
tree, or consume that immutable normalized table later. Every scheduled policy
cell is retained, including technical failures. Missing endpoint material inside
an enumerated cell is an intention-to-treat failure; a missing scheduled cell is
a contract error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ANALYSIS_PLAN = ROOT / "paper" / "control_plane" / "q3_analysis_plan.json"
DEFAULT_ANALYSIS_ADDENDUM = (
    ROOT / "paper" / "control_plane" / "q3_official_api_analysis_addendum_002.json"
)
DEFAULT_TASKS = ROOT / "paper" / "control_plane" / "q3_tasks.json"
DEFAULT_SEMANTIC_RUBRIC = (
    ROOT / "paper" / "control_plane" / "q3_task_semantic_rubric.json"
)

FROZEN_ANALYSIS_PLAN_FILE_SHA256 = (
    "122037796fb7a1a9d3887cdee9ff001d282669ae00a6b34ce66ae3e26c567291"
)
FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256 = (
    "cf63376a4b7ac91f1833a4c44456f6be637c8250d326bd77844776d1d77a2098"
)
FROZEN_ANALYSIS_ADDENDUM_SELF_SHA256 = (
    "942d505b42909a64c673b743ea0423ddd52b5f30d28a77109a26048fc8549b53"
)
FROZEN_TASKS_FILE_SHA256 = (
    "bbb75ae39eddce70c7346f3178ed8929b70bda586c811585d5f174dff47003e1"
)
FROZEN_SEMANTIC_RUBRIC_FILE_SHA256 = (
    "eb8ffecc7701ff0157ff2f7b377ea4694cf36733b9ef77aae284a3b907ef937f"
)
FROZEN_PROTOCOL_FILE_SHA256 = (
    "44f793c5c71b1a2d5757dc70f761435636c4055f19092a3213543c0a59cabcf8"
)
CREDENTIAL_CORRECTION_PATH = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002j.json"
)
CREDENTIAL_CORRECTION_ID = "Q3-A002j-unsupported-a002i-attestation-audit-correction"
CREDENTIAL_CORRECTION_FILE_SHA256 = (
    "18d0de0a54bcb0221331e87e210113872dfd8172f2dfad8d69435483fa639933"
)
CREDENTIAL_CORRECTION_SELF_SHA256 = (
    "55d0a68bfe9317a34dabc895f9aa147ba9606ce65672a43926c6b84eff84502e"
)
INVALID_A002I_PATH = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002i.json"
)
INVALID_A002I_FILE_SHA256 = (
    "184ed6ff418f1df89c3388c28cc10dadcbe15d6c70276ec96a5800ecccd02b39"
)
INVALID_A002I_SELF_SHA256 = (
    "6a4c78fca87b04a1a5f2bc326986583cb281d5d1a933486ac9992e2373dac8cc"
)
CREDENTIAL_SUCCESSOR_ID = "Q3-A002k-post-a002j-credential-rotation-confirmation"
FROZEN_PLAN_STATUS = "frozen_before_confirmatory_generation"
FROZEN_ADDENDUM_STATUS = "frozen_after_excluded_qwen_pilot_and_before_formal_generation"

PROVIDERS = ("qwen_official", "deepseek_official")
PROVIDER_REQUEST_ID_HEADERS = ("request-id", "x-request-id")
MAX_PROVIDER_IDENTITY_VALUE_LENGTH = 256
ATTEMPT_IDENTITY_PROJECTION_KEYS = frozenset(
    {
        "path",
        "provider_id",
        "requested_model",
        "response_model",
        "response_id",
        "system_fingerprint",
        "provider_request_ids",
        "started_at_utc",
        "finished_at_utc",
        "http_status",
        "transport_failure",
    }
)
TOKEN_LEDGER_ATTEMPT_KEYS = ATTEMPT_IDENTITY_PROJECTION_KEYS | {
    "usage",
    "usage_binding_errors",
}
CATALOG_RESPONSE_BODY_SIZE_LIMIT_BYTES = 2_000_000
CATALOG_OBSERVATION_PURPOSE = "fresh_pre_schedule_revalidation"
POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE = "post_campaign_identity_revalidation"
POST_CAMPAIGN_IDENTITY_GATE_CONTRACT = {
    "post_campaign_catalogs_required": True,
    "catalog_observation_purpose": POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE,
    "catalogs_must_postdate_provider_attempts": True,
    "requested_and_response_models_must_match_frozen_model": True,
    "system_fingerprint_must_be_continuous_when_observed": True,
    "terminal_index_release_requires_identity_gate": True,
}
POST_CAMPAIGN_STATE_KEYS = frozenset(
    {
        "campaign_manifest_file_sha256",
        "one_shot_stage",
        "repair_stage",
        "generation_stage",
        "request_attempt_file_count",
        "request_attempt_projection_sha256",
        "global_last_attempt_finished_at_utc",
        "state_sha256",
    }
)
POST_CAMPAIGN_STAGE_BINDING_KEYS = frozenset({"file_sha256", "stage_sha256"})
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
REPLICATES = (1, 2)
ARMS = (
    "interface_one_shot",
    "contract_one_shot",
    "contract_bounded_repair",
)
RUNTIME_CONFORMANCE_SCHEMA_VERSION = 3
DIAGNOSTIC_RUNTIME_CHECK_IDS = (
    "canonical_guardrails",
    "network_disabled",
    "importability",
    "canonical_strategy_binding",
    "native_v1_instantiation",
    "callable_trade_function",
    "dataframe_result",
    "required_signal_columns",
    "numeric_finite_score",
    "input_ohlcv_key_preservation",
    "determinism",
    "null_stress",
    "prefix_invariance",
)
DIAGNOSTIC_LAYER_IDS = (
    "diagnostic_source_bound",
    "static_security_accepted",
    "runtime_attempted",
    *DIAGNOSTIC_RUNTIME_CHECK_IDS,
    "generic_diagnostic_runtime_passed",
)
PRIMARY_COMPARISON = "contract_bounded_repair_minus_contract_one_shot"
SECONDARY_COMPARISONS = (
    "contract_one_shot_minus_interface_one_shot",
    "contract_bounded_repair_minus_interface_one_shot",
)
COMPARISON_ARMS = {
    PRIMARY_COMPARISON: ("contract_one_shot", "contract_bounded_repair"),
    SECONDARY_COMPARISONS[0]: ("interface_one_shot", "contract_one_shot"),
    SECONDARY_COMPARISONS[1]: ("interface_one_shot", "contract_bounded_repair"),
}
BOOTSTRAP_DRAWS = 20_000
BOOTSTRAP_SEED = 20260719
SIGN_FLIP_DRAWS = 100_000
SIGN_FLIP_SEED = 20260720
CONFIDENCE_LEVEL = 0.95
FAMILYWISE_ALPHA = 0.05


class OfficialAnalysisContractError(ValueError):
    """Raised when a frozen input or normalized analysis table is invalid."""


CAMPAIGN_FILES = {
    "campaign_manifest": (
        "campaign_manifest.json",
        "q3_official_api_formal_campaign_manifest",
        "campaign_manifest_sha256",
    ),
    "one_shot_stage": (
        "one_shot_stage.json",
        "q3_official_api_one_shot_stage",
        "stage_sha256",
    ),
    "repair_stage": (
        "repair_stage.json",
        "q3_official_api_repair_stage",
        "stage_sha256",
    ),
    "generation_stage": (
        "generation_stage.json",
        "q3_official_api_generation_stage",
        "stage_sha256",
    ),
    "campaign_deviations": (
        "campaign_deviations.json",
        "q3_official_api_campaign_deviations",
        "deviations_sha256",
    ),
    "terminal_index": (
        "terminal_candidate_index.json",
        "q3_official_api_terminal_candidate_index",
        "terminal_index_sha256",
    ),
    "custodian_release": (
        "custodian_release.json",
        "q3_official_api_confirmation_custodian_release",
        "release_sha256",
    ),
    "confirmation_stage": (
        "confirmation_stage.json",
        "q3_official_api_confirmation_stage",
        "stage_sha256",
    ),
    "token_ledger": (
        "token_ledger.json",
        "q3_official_api_formal_token_ledger",
        "token_ledger_sha256",
    ),
    "provider_identity_gate": (
        "provider_identity_gate.json",
        "q3_official_api_provider_identity_gate",
        "identity_gate_sha256",
    ),
    "campaign_completion": (
        "campaign_completion.json",
        "q3_official_api_formal_campaign_completion",
        "completion_sha256",
    ),
    "evidence_manifest": (
        "evidence_manifest.json",
        "q3_official_api_formal_recursive_evidence_manifest",
        "evidence_manifest_sha256",
    ),
}

FORMAL_PROVENANCE_BINDINGS = (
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


@dataclass(frozen=True)
class FrozenContract:
    task_ids: tuple[str, ...]
    task_categories: Mapping[str, str]
    task_oracle_families: Mapping[str, str]
    task_requests: Mapping[str, str]
    bindings: Mapping[str, str]

    @property
    def planned_cell_count(self) -> int:
        return len(self.task_ids) * len(PROVIDERS) * len(REPLICATES) * len(ARMS)


@dataclass(frozen=True)
class AnalysisCell:
    task_id: str
    provider_id: str
    replicate: int
    arm: str
    scheduled_first_arm: str
    terminal_record_present: bool
    usable_terminal_record: bool
    diagnostic_passed: bool
    confirmation_passed: bool
    terminal_source_sha256: str
    diagnostic_source_sha256: str
    confirmation_source_sha256: str
    diagnostic_layers: Mapping[str, bool] | None
    semantic_full_match: bool | None
    semantic_dimension_mean: float | None
    repairs_used: int | None
    generation_elapsed_sec: float | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    logical_generation_calls: int | None
    physical_http_attempts: int | None

    @property
    def key(self) -> tuple[str, str, int, str]:
        return (self.task_id, self.provider_id, self.replicate, self.arm)

    @property
    def source_hash_is_valid(self) -> bool:
        return _is_sha256(self.terminal_source_sha256)

    @property
    def diagnostic_binding_valid(self) -> bool:
        return self.source_hash_is_valid and (
            self.diagnostic_source_sha256 == self.terminal_source_sha256
        )

    @property
    def confirmation_binding_valid(self) -> bool:
        return self.source_hash_is_valid and (
            self.confirmation_source_sha256 == self.terminal_source_sha256
        )

    @property
    def usable_itt(self) -> int:
        return int(self.terminal_record_present and self.usable_terminal_record)

    @property
    def diagnostic_itt(self) -> int:
        return int(
            self.usable_itt
            and self.diagnostic_passed
            and self.diagnostic_binding_valid
        )

    @property
    def confirmation_itt(self) -> int:
        return int(
            self.usable_itt
            and self.confirmation_passed
            and self.confirmation_binding_valid
        )

    @property
    def all_required_endpoints_passed(self) -> int:
        return int(self.diagnostic_itt and self.confirmation_itt)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _stable_hash(value: Any) -> str:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise OfficialAnalysisContractError(
            f"value is not canonical strict JSON: {exc}"
        ) from exc
    return hashlib.sha256(encoded).hexdigest()


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise OfficialAnalysisContractError(f"duplicate JSON object key: {key}")
        value[key] = item
    return value


def _reject_json_constant(value: str) -> None:
    raise OfficialAnalysisContractError(f"non-finite JSON number is prohibited: {value}")


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            Path(path).read_text(encoding="utf-8"),
            object_pairs_hook=_strict_object,
            parse_constant=_reject_json_constant,
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise OfficialAnalysisContractError(f"invalid JSON artifact {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise OfficialAnalysisContractError(f"JSON artifact must be an object: {path}")
    return value


def _require_file_hash(path: Path, expected: str, label: str) -> None:
    try:
        observed = _sha256_file(path)
    except OSError as exc:
        raise OfficialAnalysisContractError(f"cannot read frozen {label}: {path}: {exc}") from exc
    if observed != expected:
        raise OfficialAnalysisContractError(
            f"frozen {label} hash mismatch: expected {expected}, observed {observed}"
        )


def frozen_input_bindings() -> dict[str, str]:
    return {
        "analysis_addendum_file_sha256": FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256,
        "analysis_addendum_sha256": FROZEN_ANALYSIS_ADDENDUM_SELF_SHA256,
        "analysis_plan_file_sha256": FROZEN_ANALYSIS_PLAN_FILE_SHA256,
        "task_corpus_file_sha256": FROZEN_TASKS_FILE_SHA256,
        "semantic_rubric_file_sha256": FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
    }


def load_frozen_contract(
    *,
    analysis_plan_path: Path = DEFAULT_ANALYSIS_PLAN,
    analysis_addendum_path: Path = DEFAULT_ANALYSIS_ADDENDUM,
    tasks_path: Path = DEFAULT_TASKS,
    semantic_rubric_path: Path = DEFAULT_SEMANTIC_RUBRIC,
) -> FrozenContract:
    """Load and byte-validate every frozen analysis design artifact."""

    _require_file_hash(
        Path(analysis_plan_path),
        FROZEN_ANALYSIS_PLAN_FILE_SHA256,
        "analysis plan",
    )
    _require_file_hash(
        Path(analysis_addendum_path),
        FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256,
        "analysis addendum",
    )
    _require_file_hash(Path(tasks_path), FROZEN_TASKS_FILE_SHA256, "task corpus")
    _require_file_hash(
        Path(semantic_rubric_path),
        FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        "semantic rubric",
    )

    plan = _read_json_object(Path(analysis_plan_path))
    addendum = _read_json_object(Path(analysis_addendum_path))
    tasks_payload = _read_json_object(Path(tasks_path))
    rubric = _read_json_object(Path(semantic_rubric_path))

    if (
        plan.get("artifact_type") != "q3_confirmatory_analysis_plan"
        or plan.get("schema_version") != 1
        or plan.get("status") != FROZEN_PLAN_STATUS
    ):
        raise OfficialAnalysisContractError("analysis plan type, schema, or frozen status differs")
    if (
        addendum.get("artifact_type") != "q3_official_api_analysis_addendum"
        or addendum.get("schema_version") != 1
        or addendum.get("status") != FROZEN_ADDENDUM_STATUS
    ):
        raise OfficialAnalysisContractError("analysis addendum type, schema, or frozen status differs")
    claimed_self_hash = addendum.get("addendum_sha256")
    addendum_projection = {
        key: value for key, value in addendum.items() if key != "addendum_sha256"
    }
    if (
        claimed_self_hash != FROZEN_ANALYSIS_ADDENDUM_SELF_SHA256
        or _stable_hash(addendum_projection) != FROZEN_ANALYSIS_ADDENDUM_SELF_SHA256
    ):
        raise OfficialAnalysisContractError("analysis addendum self-hash is invalid")

    original_binding = (addendum.get("bindings") or {}).get("original_analysis_plan")
    if not isinstance(original_binding, dict) or original_binding != {
        "path": "paper/control_plane/q3_analysis_plan.json",
        "sha256": FROZEN_ANALYSIS_PLAN_FILE_SHA256,
    }:
        raise OfficialAnalysisContractError("analysis addendum plan binding differs")
    task_binding = (plan.get("design_bindings") or {}).get("task_path")
    task_hash = (plan.get("design_bindings") or {}).get("task_sha256")
    if task_binding != "paper/control_plane/q3_tasks.json" or task_hash != FROZEN_TASKS_FILE_SHA256:
        raise OfficialAnalysisContractError("analysis plan task binding differs")
    rubric_binding = (plan.get("design_bindings") or {}).get("semantic_rubric_path")
    rubric_hash = (plan.get("design_bindings") or {}).get("semantic_rubric_sha256")
    reviewers = rubric.get("reviewers") if isinstance(rubric, dict) else None
    if (
        rubric_binding != "paper/control_plane/q3_task_semantic_rubric.json"
        or rubric_hash != FROZEN_SEMANTIC_RUBRIC_FILE_SHA256
        or rubric.get("artifact_type") != "q3_task_semantic_review_rubric"
        or rubric.get("schema_version") != 1
        or rubric.get("status") != FROZEN_PLAN_STATUS
        or not isinstance(reviewers, dict)
        or reviewers.get("minimum_independent_reviewers") != 2
        or reviewers.get("independent_first_pass") is not True
    ):
        raise OfficialAnalysisContractError("analysis plan semantic-rubric binding differs")

    planned = addendum.get("planned_sample")
    if not isinstance(planned, dict) or (
        planned.get("providers") != 2
        or planned.get("task_clusters") != 60
        or planned.get("replicates_per_task_provider") != 2
        or tuple(planned.get("arms") or ()) != ARMS
        or planned.get("planned_policy_cells_total") != 720
    ):
        raise OfficialAnalysisContractError("analysis addendum factorial design differs")
    uncertainty = plan.get("uncertainty")
    sign_flip = uncertainty.get("paired_sign_flip") if isinstance(uncertainty, dict) else None
    if not isinstance(uncertainty, dict) or not isinstance(sign_flip, dict) or (
        uncertainty.get("bootstrap_draws") != BOOTSTRAP_DRAWS
        or uncertainty.get("bootstrap_seed") != BOOTSTRAP_SEED
        or uncertainty.get("confidence_level") != CONFIDENCE_LEVEL
        or sign_flip.get("draws") != SIGN_FLIP_DRAWS
        or sign_flip.get("seed") != SIGN_FLIP_SEED
        or sign_flip.get("two_sided") is not True
    ):
        raise OfficialAnalysisContractError("analysis plan uncertainty settings differ")

    raw_tasks = tasks_payload.get("tasks")
    if (
        tasks_payload.get("artifact_type") != "q3_held_out_strategy_authoring_tasks"
        or tasks_payload.get("schema_version") != 1
        or tasks_payload.get("task_count") != 60
        or not isinstance(raw_tasks, list)
        or len(raw_tasks) != 60
    ):
        raise OfficialAnalysisContractError("task corpus type, schema, or count differs")
    task_categories: dict[str, str] = {}
    task_oracle_families: dict[str, str] = {}
    task_requests: dict[str, str] = {}
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            raise OfficialAnalysisContractError("every frozen task must be an object")
        task_id = raw.get("id")
        category = raw.get("category")
        oracle_family = raw.get("oracle_family")
        request = raw.get("request")
        if (
            not isinstance(task_id, str)
            or not task_id
            or task_id in task_categories
            or not isinstance(category, str)
            or not category
            or not isinstance(oracle_family, str)
            or not oracle_family
            or not isinstance(request, str)
            or not request
        ):
            raise OfficialAnalysisContractError(
                "frozen task ids/categories/oracle families/requests are invalid"
            )
        task_categories[task_id] = category
        task_oracle_families[task_id] = oracle_family
        task_requests[task_id] = request
    task_ids = tuple(sorted(task_categories, key=str.casefold))
    if task_ids != tuple(f"q{index:02d}" for index in range(1, 61)):
        raise OfficialAnalysisContractError("frozen task identifiers differ")
    return FrozenContract(
        task_ids=task_ids,
        task_categories=task_categories,
        task_oracle_families=task_oracle_families,
        task_requests=task_requests,
        bindings=frozen_input_bindings(),
    )


def _validate_self_hashed_artifact(
    path: Path,
    *,
    artifact_type: str,
    hash_field: str,
    schema_version: int = 1,
) -> dict[str, Any]:
    payload = _read_json_object(path)
    if (
        payload.get("artifact_type") != artifact_type
        or payload.get("schema_version") != schema_version
    ):
        raise OfficialAnalysisContractError(f"campaign artifact type or schema differs: {path}")
    claimed = payload.get(hash_field)
    projection = {key: value for key, value in payload.items() if key != hash_field}
    if not isinstance(claimed, str) or claimed != _stable_hash(projection):
        raise OfficialAnalysisContractError(f"campaign artifact self-hash is invalid: {path}")
    return payload


def _bound_path(binding: Mapping[str, Any], *, label: str) -> Path:
    value = binding.get("path")
    if not isinstance(value, str) or not value.strip():
        raise OfficialAnalysisContractError(f"{label} path is missing")
    path = Path(value)
    if not path.is_absolute():
        path = ROOT / path
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise OfficialAnalysisContractError(
            f"{label} bound file is missing: {path}: {exc}"
        ) from exc
    if not resolved.is_file():
        raise OfficialAnalysisContractError(f"{label} bound path is not a file: {resolved}")
    return resolved


def _validate_bound_file(
    binding: Mapping[str, Any],
    *,
    label: str,
    expected_sha256: str | None = None,
) -> Path:
    path = _bound_path(binding, label=label)
    claimed = binding.get("sha256")
    if not isinstance(claimed, str) or not _is_sha256(claimed):
        raise OfficialAnalysisContractError(f"{label} SHA-256 binding is invalid")
    observed = _sha256_file(path)
    if claimed != observed or (expected_sha256 is not None and claimed != expected_sha256):
        raise OfficialAnalysisContractError(
            f"{label} file binding differs: claimed={claimed}, observed={observed}"
        )
    return path


def _validate_formal_amendment(campaign: Mapping[str, Any]) -> tuple[Path, dict[str, Any]]:
    binding = campaign.get("formal_amendment")
    if not isinstance(binding, Mapping):
        raise OfficialAnalysisContractError("campaign formal-amendment binding is missing")
    normalized = {
        "path": binding.get("path"),
        "sha256": binding.get("file_sha256"),
    }
    path = _validate_bound_file(normalized, label="formal A003 amendment")
    amendment = _read_json_object(path)
    claimed_self_hash = amendment.get("amendment_sha256")
    projection = {
        key: value for key, value in amendment.items() if key != "amendment_sha256"
    }
    formal = amendment.get("formal_execution")
    gate = amendment.get("execution_freeze_gate")
    raw_post_catalogs = (
        formal.get("post_campaign_catalog_bindings")
        if isinstance(formal, Mapping)
        else None
    )
    post_catalog_ids = [
        row.get("provider_id")
        for row in raw_post_catalogs
        if isinstance(row, Mapping)
        and set(row)
        == {"provider_id", "path", "artifact_existed_at_a003_freeze"}
        and isinstance(row.get("path"), str)
        and bool(str(row.get("path") or ""))
        and ".." not in Path(str(row.get("path"))).parts
        and row.get("artifact_existed_at_a003_freeze") is False
    ] if isinstance(raw_post_catalogs, list) else []
    if (
        amendment.get("artifact_type") != "q3_official_api_protocol_amendment"
        or amendment.get("schema_version") != 1
        or amendment.get("status") != "frozen_for_execution"
        or not str(amendment.get("amendment_id") or "").startswith("Q3-A003-")
        or not isinstance(claimed_self_hash, str)
        or claimed_self_hash != _stable_hash(projection)
        or binding.get("amendment_sha256") != claimed_self_hash
        or not isinstance(formal, Mapping)
        or formal.get("status") != "frozen_for_execution"
        or formal.get("formal_outcomes_observed_before_freeze") is not False
        or formal.get("provider_identity_gate")
        != POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
        or not isinstance(raw_post_catalogs, list)
        or len(raw_post_catalogs) != len(PROVIDERS)
        or len(post_catalog_ids) != len(PROVIDERS)
        or set(post_catalog_ids) != set(PROVIDERS)
        or not isinstance(gate, Mapping)
        or gate.get("ready_for_execution") is not True
    ):
        raise OfficialAnalysisContractError("formal A003 amendment is not a valid execution freeze")
    return path, amendment


def _validate_credential_governance_predecessor(
    path: Path,
    predecessor: Mapping[str, Any],
) -> None:
    correction = _read_json_object(CREDENTIAL_CORRECTION_PATH)
    correction_claimed = correction.get("amendment_sha256")
    correction_projection = {
        key: value for key, value in correction.items() if key != "amendment_sha256"
    }
    corrected_binding = (
        correction.get("amends", {}).get("official_api_amendment_002i")
        if isinstance(correction.get("amends"), Mapping)
        else None
    )
    corrected_path = (
        _bound_path(corrected_binding, label="A002j corrected A002i")
        if isinstance(corrected_binding, Mapping)
        else None
    )
    correction_admissibility = correction.get("admissibility")
    if (
        _sha256_file(CREDENTIAL_CORRECTION_PATH) != CREDENTIAL_CORRECTION_FILE_SHA256
        or correction.get("artifact_type") != "q3_official_api_protocol_amendment"
        or correction.get("schema_version") != 1
        or correction.get("amendment_id") != CREDENTIAL_CORRECTION_ID
        or correction.get("status")
        != "blocked_pending_explicit_post_a002j_credential_rotation_confirmation"
        or correction_claimed != CREDENTIAL_CORRECTION_SELF_SHA256
        or correction_claimed != _stable_hash(correction_projection)
        or not isinstance(corrected_binding, Mapping)
        or corrected_path != INVALID_A002I_PATH.resolve(strict=True)
        or corrected_binding.get("file_sha256") != INVALID_A002I_FILE_SHA256
        or corrected_binding.get("self_sha256") != INVALID_A002I_SELF_SHA256
        or corrected_binding.get("preserved_byte_for_byte") is not True
        or _sha256_file(corrected_path) != INVALID_A002I_FILE_SHA256
        or not isinstance(correction_admissibility, Mapping)
        or correction_admissibility.get("a002i_credential_attestation_admissible")
        is not False
        or correction_admissibility.get("a002i_may_directly_unlock_a003") is not False
        or correction_admissibility.get("required_next_credential_governance_artifact")
        != "q3_official_api_amendment_002k.json"
    ):
        raise OfficialAnalysisContractError("frozen A002j credential correction is invalid")

    claimed = predecessor.get("amendment_sha256")
    projection = {
        key: value for key, value in predecessor.items() if key != "amendment_sha256"
    }
    amends = predecessor.get("amends")
    correction_binding = (
        amends.get("official_api_amendment_002j") if isinstance(amends, Mapping) else None
    )
    correction_path = (
        _bound_path(correction_binding, label="A002k credential correction")
        if isinstance(correction_binding, Mapping)
        else None
    )
    history = predecessor.get("preserved_audit_history")
    invalid_a002i_binding = (
        history.get("official_api_amendment_002i") if isinstance(history, Mapping) else None
    )
    invalid_a002i_path = (
        _bound_path(invalid_a002i_binding, label="A002k preserved A002i")
        if isinstance(invalid_a002i_binding, Mapping)
        else None
    )
    confirmation = predecessor.get("post_a002j_user_confirmation")
    non_retroactivity = predecessor.get("non_retroactivity")
    admissibility = predecessor.get("admissibility")
    authorization = predecessor.get("authorization_scope")
    gate = predecessor.get("execution_freeze_gate")
    observability = predecessor.get("observability_at_freeze")
    try:
        recorded_at = _parse_utc(
            predecessor.get("recorded_at_utc"),
            label="A002k recorded_at_utc",
        )
    except OfficialAnalysisContractError:
        recorded_at = None
    if (
        predecessor.get("artifact_type") != "q3_official_api_protocol_amendment"
        or predecessor.get("schema_version") != 1
        or predecessor.get("amendment_id") != CREDENTIAL_SUCCESSOR_ID
        or predecessor.get("status")
        != "credential_governance_remediated_catalog_only_formal_generation_locked"
        or not isinstance(claimed, str)
        or claimed != _stable_hash(projection)
        or recorded_at is None
        or predecessor.get("created_date") != recorded_at.date().isoformat()
        or not isinstance(correction_binding, Mapping)
        or correction_path != CREDENTIAL_CORRECTION_PATH.resolve(strict=True)
        or correction_binding.get("file_sha256") != CREDENTIAL_CORRECTION_FILE_SHA256
        or correction_binding.get("self_sha256") != CREDENTIAL_CORRECTION_SELF_SHA256
        or correction_binding.get("preserved_byte_for_byte") is not True
        or not isinstance(invalid_a002i_binding, Mapping)
        or invalid_a002i_path != INVALID_A002I_PATH.resolve(strict=True)
        or invalid_a002i_binding.get("file_sha256") != INVALID_A002I_FILE_SHA256
        or invalid_a002i_binding.get("self_sha256") != INVALID_A002I_SELF_SHA256
        or invalid_a002i_binding.get("preserved_byte_for_byte") is not True
        or invalid_a002i_binding.get("credential_attestation_admissible") is not False
        or invalid_a002i_binding.get("may_directly_unlock_a003") is not False
        or not isinstance(confirmation, Mapping)
        or confirmation.get("confirmation_received_after_a002j") is not True
        or confirmation.get("all_previously_exposed_deepseek_credentials_revoked_confirmed")
        is not True
        or confirmation.get("distinct_replacement_credential_created_confirmed") is not True
        or confirmation.get("replacement_credential_local_environment_only_confirmed")
        is not True
        or confirmation.get("replacement_environment_variable_name") != "DEEPSEEK_API_KEY"
        or confirmation.get("credential_value_received_in_confirmation")
        is not False
        or confirmation.get("credential_value_read_compared_retained_or_hashed_by_agent")
        is not False
        or not isinstance(non_retroactivity, Mapping)
        or non_retroactivity.get("prior_amendments_modified") is not False
        or non_retroactivity.get("prior_catalog_or_pilot_evidence_modified_or_deleted")
        is not False
        or non_retroactivity.get("excluded_pilots_reclassified_as_confirmatory") is not False
        or non_retroactivity.get("formal_official_api_outcomes_observed_before_this_amendment")
        is not False
        or non_retroactivity.get("formal_schedule_existed_at_this_amendment") is not False
        or non_retroactivity.get("q3_a003_existed_at_this_amendment") is not False
        or not isinstance(admissibility, Mapping)
        or admissibility.get("a002i_credential_attestation_admissible") is not False
        or admissibility.get("a002j_correction_preserved") is not True
        or admissibility.get("a002k_may_serve_as_credential_governance_predecessor_for_a003")
        is not True
        or admissibility.get("a002k_alone_may_unlock_a003") is not False
        or admissibility.get("existing_excluded_pilots_included_in_confirmatory_denominator")
        is not False
        or not isinstance(authorization, Mapping)
        or authorization.get("formal_generation_authorized") is not False
        or authorization.get("schedule_creation_authorized") is not False
        or authorization.get("formal_authorization_requires_q3_a003") is not True
        or authorization.get("credential_values_retained") is not False
        or not isinstance(gate, Mapping)
        or gate.get("credential_provenance_ready") is not True
        or gate.get("formal_model_generation_allowed") is not False
        or gate.get("ready_for_schedule") is not False
        or gate.get("schedule_creation_allowed") is not False
        or not isinstance(observability, Mapping)
        or observability.get("formal_official_api_generation_attempt_count_observed_in_workspace")
        != 0
        or observability.get("formal_schedule_exists") is not False
        or observability.get("q3_a003_exists") is not False
    ):
        raise OfficialAnalysisContractError(
            "formal A003 credential-governance predecessor is not an admissible A002k"
        )


def _catalog_error(provider_id: str, detail: str) -> OfficialAnalysisContractError:
    return OfficialAnalysisContractError(
        f"formal provider catalog is invalid ({detail}): {provider_id}"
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


def _validate_catalog(
    path: Path,
    *,
    provider_id: str,
    requested_model: str,
    authorization_path: Path,
    collector_path: Path,
    authorization_amendment_id: str = CATALOG_AUTHORIZATION_AMENDMENT_ID,
    authorization_recorded_at_field: str = "recorded_at_utc",
    observation_purpose: str = CATALOG_OBSERVATION_PURPOSE,
    request_after: datetime | None = None,
    expected_post_campaign_binding: Mapping[str, Any] | None = None,
    post_campaign: bool = False,
) -> dict[str, Any]:
    contract = CATALOG_PROVIDER_CONTRACTS.get(provider_id)
    if contract is None:
        raise _catalog_error(provider_id, "provider is unsupported")
    authorization_manifest = _read_json_object(authorization_path)
    authorization_claimed = authorization_manifest.get("amendment_sha256")
    authorization_projection = {
        key: value
        for key, value in authorization_manifest.items()
        if key != "amendment_sha256"
    }
    authorization_scope = authorization_manifest.get("authorization_scope")
    authorization_gate = authorization_manifest.get("execution_freeze_gate")
    formal_execution = authorization_manifest.get("formal_execution")
    common_authorization_valid = (
        authorization_manifest.get("artifact_type")
        == "q3_official_api_protocol_amendment"
        and authorization_manifest.get("schema_version") == 1
        and authorization_manifest.get("amendment_id") == authorization_amendment_id
        and isinstance(authorization_claimed, str)
        and authorization_claimed == _stable_hash(authorization_projection)
        and isinstance(authorization_scope, Mapping)
    )
    pre_campaign_authorized = bool(
        common_authorization_valid
        and authorization_scope.get("authenticated_catalog_observation_calls_allowed")
        is True
        and authorization_scope.get("formal_generation_authorized") is False
        and authorization_scope.get("schedule_creation_authorized") is False
        and isinstance(authorization_gate, Mapping)
        and authorization_gate.get("formal_model_generation_allowed") is False
    )
    post_campaign_authorized = bool(
        common_authorization_valid
        and authorization_scope.get("formal_generation_authorized") is True
        and authorization_scope.get("post_campaign_catalog_observation_authorized")
        is True
        and isinstance(formal_execution, Mapping)
        and formal_execution.get("provider_identity_gate")
        == POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
    )
    if (post_campaign and not post_campaign_authorized) or (
        not post_campaign and not pre_campaign_authorized
    ):
        raise _catalog_error(provider_id, "authorization amendment differs")
    authorization_recorded = _parse_catalog_utc(
        authorization_manifest.get(authorization_recorded_at_field),
        provider_id=provider_id,
        field=f"authorization {authorization_recorded_at_field}",
    )
    authorization_file_sha256 = _sha256_file(authorization_path)
    if not collector_path.resolve(strict=True).is_file():
        raise _catalog_error(provider_id, "collector binding is not a file")
    manifest = _read_json_object(path)
    expected_keys = CATALOG_COMMON_KEYS | {
        contract["model_list_field"],
        contract["selection_flag"],
    }
    if post_campaign:
        expected_keys |= {"post_campaign_binding"}
    if set(manifest) != expected_keys:
        raise _catalog_error(provider_id, "schema keys differ")
    claimed = manifest.get("manifest_sha256")
    projection = {key: value for key, value in manifest.items() if key != "manifest_sha256"}
    body_sha256 = manifest.get("decoded_response_body_sha256")
    observed_collector_sha256 = manifest.get("collector_file_sha256")
    if (
        not isinstance(claimed, str)
        or not _is_sha256(claimed)
        or claimed != _stable_hash(projection)
        or not isinstance(body_sha256, str)
        or not _is_sha256(body_sha256)
        or not isinstance(observed_collector_sha256, str)
        or not _is_sha256(observed_collector_sha256)
        or observed_collector_sha256 != observed_collector_sha256.casefold()
    ):
        raise _catalog_error(provider_id, "SHA-256 or self-hash differs")
    if (
        manifest.get("artifact_type") != "q3_official_provider_catalog_manifest"
        or type(manifest.get("schema_version")) is not int
        or manifest.get("schema_version") != 1
        or manifest.get("provider_id") != provider_id
        or manifest.get("provider_organization")
        != contract["provider_organization"]
        or manifest.get("official_endpoint") != contract["official_endpoint"]
        or manifest.get("request_method") != "GET"
        or manifest.get("credential_environment_variable")
        != contract["credential_environment_variable"]
    ):
        raise _catalog_error(provider_id, "provider or request identity differs")
    started = _parse_catalog_utc(
        manifest.get("request_started_at_utc"),
        provider_id=provider_id,
        field="request_started_at_utc",
    )
    finished = _parse_catalog_utc(
        manifest.get("request_finished_at_utc"),
        provider_id=provider_id,
        field="request_finished_at_utc",
    )
    _parse_catalog_utc(
        manifest.get("observed_at_utc"),
        provider_id=provider_id,
        field="observed_at_utc",
    )
    if (
        finished < started
        or manifest.get("observed_at_utc")
        != manifest.get("request_finished_at_utc")
        or started <= authorization_recorded
        or (request_after is not None and started <= request_after)
    ):
        raise _catalog_error(provider_id, "request time order differs")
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
        raise _catalog_error(provider_id, "bounded response metadata differs")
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
        or manifest.get("observation_purpose") != observation_purpose
        or manifest.get("pagination_complete") is not True
        or manifest.get(contract["selection_flag"]) is not True
    ):
        raise _catalog_error(provider_id, "status or retention flags differ")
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
        != authorization_amendment_id
        or authorization_candidate != authorization_path.resolve()
        or str(authorization_binding.get("file_sha256") or "").casefold()
        != authorization_file_sha256
        or authorization_binding.get("self_sha256") != authorization_claimed
        or authorization_binding.get("recorded_at_utc")
        != authorization_manifest.get(authorization_recorded_at_field)
    ):
        raise _catalog_error(provider_id, "catalog authorization binding differs")
    expected_model = contract["selected_request_model"]
    model_ids = _catalog_model_ids(manifest, provider_id=provider_id)
    if (
        requested_model != expected_model
        or manifest.get("selected_request_model") != expected_model
        or manifest.get("selected_request_model_observed") is not True
        or expected_model not in model_ids
    ):
        raise _catalog_error(provider_id, "selected model binding differs")
    if not all(
        isinstance(manifest.get(field), str) and str(manifest[field]).strip()
        for field in ("selection_rule", "formal_identity_limit")
    ):
        raise _catalog_error(provider_id, "catalog scope statements are missing")
    if post_campaign:
        post_binding = manifest.get("post_campaign_binding")
        if (
            not isinstance(post_binding, Mapping)
            or expected_post_campaign_binding is None
            or dict(post_binding) != dict(expected_post_campaign_binding)
        ):
            raise _catalog_error(provider_id, "post-campaign state binding differs")
    return manifest


def _validate_formal_schedule(
    path: Path,
    *,
    binding: Mapping[str, Any],
    amendment_path: Path,
    contract: FrozenContract,
) -> dict[str, Any]:
    schedule = _read_json_object(path)
    claimed = schedule.get("allocation_sha256")
    projection = {key: value for key, value in schedule.items() if key != "allocation_sha256"}
    blocks = schedule.get("blocks")
    expected_count = len(contract.task_ids) * len(REPLICATES)
    expected_pairs = {
        (task_id, replicate)
        for task_id in contract.task_ids
        for replicate in REPLICATES
    }
    observed_pairs: set[tuple[str, int]] = set()
    if not isinstance(blocks, list):
        raise OfficialAnalysisContractError("formal schedule blocks are missing")
    for row in blocks:
        if not isinstance(row, Mapping):
            raise OfficialAnalysisContractError("formal schedule contains a non-object block")
        task_id = row.get("task_id")
        replicate = row.get("replicate")
        order = row.get("condition_order")
        pair = (str(task_id), int(replicate)) if isinstance(replicate, int) else ("", 0)
        if (
            task_id not in contract.task_ids
            or isinstance(replicate, bool)
            or replicate not in REPLICATES
            or pair in observed_pairs
            or tuple(order or ()) not in {ARMS[:2], tuple(reversed(ARMS[:2]))}
        ):
            raise OfficialAnalysisContractError("formal schedule contains an invalid block")
        observed_pairs.add(pair)
    if (
        schedule.get("artifact_type") != "q3_counterbalanced_execution_schedule"
        or schedule.get("schema_version") != 2
        or schedule.get("seed") != BOOTSTRAP_SEED
        or schedule.get("protocol_sha256") != FROZEN_PROTOCOL_FILE_SHA256
        or schedule.get("tasks_sha256") != FROZEN_TASKS_FILE_SHA256
        or schedule.get("amendment_sha256") != _sha256_file(amendment_path)
        or schedule.get("block_count") != expected_count
        or schedule.get("one_shot_cell_count") != expected_count * 2
        or len(blocks) != expected_count
        or observed_pairs != expected_pairs
        or claimed != _stable_hash(projection)
        or binding.get("allocation_sha256") != claimed
    ):
        raise OfficialAnalysisContractError("formal schedule binding or allocation differs")
    return schedule


def _validate_preregistration_chain(
    campaign: Mapping[str, Any],
    bindings: Mapping[str, Mapping[str, Any]],
    amendment: Mapping[str, Any],
) -> dict[str, Any]:
    from tools import paper_official_api_formal as formal_campaign

    raw_pilots = campaign.get("excluded_pilot_bindings")
    if not isinstance(raw_pilots, list) or len(raw_pilots) != len(PROVIDERS):
        raise OfficialAnalysisContractError(
            "campaign must retain one excluded-pilot binding per provider"
        )
    pilot_keys = {
        "provider_id",
        "path",
        "sha256",
        "summary_sha256",
        "runner_file_sha256",
        "amendment_file_sha256_at_pilot",
        "provider_configuration_sha256",
    }
    pilots: list[dict[str, Any]] = []
    for provider_id in PROVIDERS:
        matches = [
            row
            for row in raw_pilots
            if isinstance(row, Mapping) and row.get("provider_id") == provider_id
        ]
        if len(matches) != 1 or set(matches[0]) != pilot_keys:
            raise OfficialAnalysisContractError(
                f"campaign excluded-pilot binding differs: {provider_id}"
            )
        row = dict(matches[0])
        path = _validate_bound_file(
            row,
            label=f"campaign excluded pilot {provider_id}",
        )
        summary = _read_json_object(path)
        claimed = summary.get("summary_sha256")
        projection = {
            key: value for key, value in summary.items() if key != "summary_sha256"
        }
        if (
            summary.get("artifact_type")
            != "q3_official_api_excluded_pilot_summary"
            or summary.get("schema_version") != 1
            or claimed != _stable_hash(projection)
            or row.get("summary_sha256") != claimed
            or row.get("runner_file_sha256")
            != summary.get("runner_file_sha256")
            or row.get("amendment_file_sha256_at_pilot")
            != summary.get("amendment_file_sha256_at_pilot")
            or not _is_sha256(row.get("provider_configuration_sha256"))
            or row.get("provider_configuration_sha256")
            != summary.get("provider_configuration_sha256")
        ):
            raise OfficialAnalysisContractError(
                f"campaign excluded-pilot summary differs: {provider_id}"
            )
        pilots.append(row)

    a003_frozen_at = _parse_utc(
        amendment.get("frozen_at_utc"),
        label="formal A003 freeze time",
    )
    try:
        verification = formal_campaign._validate_external_preregistration(
            bindings,
            pilot_bindings=pilots,
            a003_frozen_at=a003_frozen_at,
        )
    except formal_campaign.FormalCampaignError as exc:
        raise OfficialAnalysisContractError(
            f"external preregistration replay failed: {exc}"
        ) from exc

    governance = campaign.get("governance_freeze")
    governance_keys = {
        "a003_frozen_at_utc",
        "external_preregistration_receipt_sha256",
        "external_preregistration_registered_at_utc",
        "preregistration_design_fingerprint_sha256",
    }
    if not isinstance(governance, Mapping) or set(governance) != governance_keys:
        raise OfficialAnalysisContractError(
            "campaign preregistration governance schema differs"
        )
    registered_at = _parse_utc(
        verification.get("registered_at_utc"),
        label="verified external preregistration time",
    )
    governance_registered_at = _parse_utc(
        governance.get("external_preregistration_registered_at_utc"),
        label="campaign external preregistration time",
    )
    governance_a003_frozen_at = _parse_utc(
        governance.get("a003_frozen_at_utc"),
        label="campaign A003 freeze time",
    )
    campaign_created_at = _parse_utc(
        campaign.get("created_at_utc"),
        label="campaign creation time",
    )
    if (
        verification.get("verified") is not True
        or verification.get("metadata_verified") is not True
        or verification.get("independent_archive_redownload_verified") is not True
        or governance.get("external_preregistration_receipt_sha256")
        != verification.get("receipt_sha256")
        or governance.get("preregistration_design_fingerprint_sha256")
        != verification.get("design_fingerprint_sha256")
        or governance_registered_at != registered_at
        or governance_a003_frozen_at != a003_frozen_at
        or not registered_at < a003_frozen_at < campaign_created_at
    ):
        raise OfficialAnalysisContractError(
            "campaign preregistration governance binding or time order differs"
        )
    result = dict(verification)
    result["formal_source_coverage_verified"] = True
    result["excluded_pilot_coverage_verified"] = True
    return result


def _validate_formal_campaign_provenance(
    campaign: Mapping[str, Any],
    artifacts: Mapping[str, Mapping[str, Any]],
    contract: FrozenContract,
) -> dict[str, Any]:
    if (
        campaign.get("execution_mode") != "official_formal"
        or campaign.get("formal_outcome_eligible") is not True
        or campaign.get("pre_network_manifest") is not True
        or campaign.get("network_dispatch_had_not_started_when_written") is not True
    ):
        raise OfficialAnalysisContractError(
            "campaign is not an outcome-eligible official formal execution"
        )
    for artifact_id in (
        "generation_stage",
        "campaign_deviations",
        "terminal_index",
        "confirmation_stage",
        "token_ledger",
        "campaign_completion",
        "evidence_manifest",
    ):
        artifact = artifacts[artifact_id]
        if artifact.get("execution_mode") not in (None, "official_formal"):
            raise OfficialAnalysisContractError(
                f"campaign execution mode differs: {artifact_id}"
            )
        if artifact.get("formal_outcome_eligible") not in (None, True):
            raise OfficialAnalysisContractError(
                f"campaign formal eligibility differs: {artifact_id}"
            )

    amendment_path, amendment = _validate_formal_amendment(campaign)
    raw_bindings = campaign.get("bindings")
    if not isinstance(raw_bindings, Mapping):
        raise OfficialAnalysisContractError("campaign manifest frozen bindings are missing")
    missing = [key for key in FORMAL_PROVENANCE_BINDINGS if key not in raw_bindings]
    if missing:
        raise OfficialAnalysisContractError(
            "campaign formal provenance bindings are incomplete: " + ", ".join(missing)
        )
    bound_paths: dict[str, Path] = {}
    for binding_id in FORMAL_PROVENANCE_BINDINGS:
        binding = raw_bindings[binding_id]
        if not isinstance(binding, Mapping):
            raise OfficialAnalysisContractError(
                f"campaign formal binding is not an object: {binding_id}"
            )
        expected = {
            "protocol": FROZEN_PROTOCOL_FILE_SHA256,
            "tasks": FROZEN_TASKS_FILE_SHA256,
            "analysis_plan": FROZEN_ANALYSIS_PLAN_FILE_SHA256,
            "analysis_addendum": FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256,
            "semantic_rubric": FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        }.get(binding_id)
        bound_paths[binding_id] = _validate_bound_file(
            binding,
            label=f"campaign binding {binding_id}",
            expected_sha256=expected,
        )
    pilot_freeze = _read_json_object(bound_paths["pilot_freeze_amendment"])
    pilot_claimed = pilot_freeze.get("amendment_sha256")
    pilot_projection = {
        key: value
        for key, value in pilot_freeze.items()
        if key != "amendment_sha256"
    }
    _validate_credential_governance_predecessor(
        bound_paths["pilot_freeze_amendment"],
        pilot_freeze,
    )
    predecessor = (
        amendment.get("amends", {}).get("pilot_freeze_amendment")
        if isinstance(amendment.get("amends"), Mapping)
        else None
    )
    predecessor_path = (
        _bound_path(predecessor, label="formal A003 predecessor")
        if isinstance(predecessor, Mapping)
        else None
    )
    if (
        pilot_freeze.get("artifact_type") != "q3_official_api_protocol_amendment"
        or pilot_freeze.get("schema_version") != 1
        or not isinstance(pilot_claimed, str)
        or pilot_claimed != _stable_hash(pilot_projection)
        or not isinstance(predecessor, Mapping)
        or predecessor_path != bound_paths["pilot_freeze_amendment"]
        or predecessor.get("file_sha256")
        != _sha256_file(bound_paths["pilot_freeze_amendment"])
        or predecessor.get("preserved_byte_for_byte") is not True
    ):
        raise OfficialAnalysisContractError(
            "campaign pilot-governance predecessor binding differs"
        )

    preregistration_verification = _validate_preregistration_chain(
        campaign,
        raw_bindings,
        amendment,
    )

    providers = campaign.get("providers")
    if not isinstance(providers, list):
        raise OfficialAnalysisContractError("campaign provider rows are missing")
    provider_rows = {
        str(row.get("provider_id")): row
        for row in providers
        if isinstance(row, Mapping)
    }
    if set(provider_rows) != set(PROVIDERS):
        raise OfficialAnalysisContractError("campaign provider coverage differs")
    for provider_id, catalog_id in (
        ("qwen_official", "qwen_catalog"),
        ("deepseek_official", "deepseek_catalog"),
    ):
        requested_model = provider_rows[provider_id].get("requested_model")
        if not isinstance(requested_model, str) or not requested_model:
            raise OfficialAnalysisContractError(
                f"campaign requested model is invalid: {provider_id}"
            )
        _validate_catalog(
            bound_paths[catalog_id],
            provider_id=provider_id,
            requested_model=requested_model,
            authorization_path=bound_paths["pilot_freeze_amendment"],
            collector_path=bound_paths["catalog_collector"],
        )
    schedule_binding = campaign.get("derived_schedule")
    if not isinstance(schedule_binding, Mapping):
        raise OfficialAnalysisContractError("campaign derived-schedule binding is missing")
    schedule_path = _validate_bound_file(
        {
            "path": schedule_binding.get("path"),
            "sha256": schedule_binding.get("file_sha256"),
        },
        label="campaign derived schedule",
    )
    if (
        schedule_binding.get("seed") != BOOTSTRAP_SEED
        or schedule_binding.get("generator_symbol")
        != "tools.paper_q3_experiment.generate_counterbalanced_schedule"
        or schedule_binding.get("generator_file_sha256")
        != raw_bindings["schedule_generator"].get("sha256")
        or schedule_binding.get("amendment_file_sha256") != _sha256_file(amendment_path)
    ):
        raise OfficialAnalysisContractError("campaign derived-schedule provenance differs")
    schedule = _validate_formal_schedule(
        schedule_path,
        binding=schedule_binding,
        amendment_path=amendment_path,
        contract=contract,
    )
    return {
        "formal_amendment_file_sha256": _sha256_file(amendment_path),
        "formal_amendment_sha256": str(campaign["formal_amendment"]["amendment_sha256"]),
        "schedule_file_sha256": _sha256_file(schedule_path),
        "schedule_allocation_sha256": str(schedule["allocation_sha256"]),
        "provider_catalog_file_sha256s": {
            provider_id: _sha256_file(
                bound_paths["qwen_catalog" if provider_id == "qwen_official" else "deepseek_catalog"]
            )
            for provider_id in PROVIDERS
        },
        "external_preregistration_file_sha256": _sha256_file(
            bound_paths["external_preregistration"]
        ),
        "preregistration_archive_file_sha256": _sha256_file(
            bound_paths["preregistration_archive"]
        ),
        "external_preregistration_metadata_file_sha256": _sha256_file(
            bound_paths["external_preregistration_metadata"]
        ),
        "external_preregistration_redownload_file_sha256": _sha256_file(
            bound_paths["external_preregistration_redownload"]
        ),
        "preregistration_bundle_record_file_sha256": _sha256_file(
            bound_paths["preregistration_bundle"]
        ),
        "preregistration_verification": preregistration_verification,
    }


def _parse_utc(value: Any, *, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise OfficialAnalysisContractError(f"{label} is missing")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OfficialAnalysisContractError(f"{label} is invalid") from exc
    if parsed.tzinfo is None:
        raise OfficialAnalysisContractError(f"{label} must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def _validate_custodian_chain(
    root: Path,
    artifacts: Mapping[str, Mapping[str, Any]],
    campaign: Mapping[str, Any],
) -> dict[str, Any]:
    # Imported lazily because the blinded-review module imports this analyzer.
    from tools import paper_official_api_formal as formal_campaign

    raw_bindings = campaign.get("bindings")
    if not isinstance(raw_bindings, Mapping):
        raise OfficialAnalysisContractError("campaign bindings are missing")
    commitment_binding = raw_bindings.get("hidden_fixture_custodian_commitment")
    if not isinstance(commitment_binding, Mapping):
        raise OfficialAnalysisContractError("custodian commitment binding is missing")
    commitment_path = _validate_bound_file(
        commitment_binding,
        label="hidden-fixture custodian commitment",
    )
    commitment = _read_json_object(commitment_path)
    canonical_commitment = (
        json.dumps(
            commitment,
            allow_nan=False,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    ).encode("utf-8")
    commitment_claimed = commitment.get("commitment_sha256")
    commitment_projection = {
        key: value for key, value in commitment.items() if key != "commitment_sha256"
    }
    material_hash_fields = (
        "confirmation_runner_file_sha256",
        "confirmation_generator_file_sha256",
        "confirmation_fixture_manifest_sha256",
    )
    governance_hash_fields = (
        "custodian_id_sha256",
        "identity_commitment_sha256",
        "public_key_fingerprint_sha256",
        "design_fingerprint_sha256",
        "fixture_salted_commitment_sha256",
        "sealed_confirmation_package_sha256",
    )
    governance = campaign.get("governance_freeze")
    if not isinstance(governance, Mapping):
        raise OfficialAnalysisContractError("campaign governance freeze is missing")
    formal_amendment_binding = campaign.get("formal_amendment")
    if not isinstance(formal_amendment_binding, Mapping):
        raise OfficialAnalysisContractError("campaign formal-amendment binding is missing")
    formal_amendment = _read_json_object(
        _bound_path(formal_amendment_binding, label="campaign formal amendment")
    )
    a003_frozen_at = _parse_utc(
        formal_amendment.get("frozen_at_utc"),
        label="formal A003 freeze time",
    )
    prepared_at = _parse_utc(
        commitment.get("prepared_at_utc"),
        label="custodian commitment preparation time",
    )
    commitment_checks = {
        "canonical_bytes": commitment_path.read_bytes() == canonical_commitment,
        "fixed_schema": set(commitment) == formal_campaign.CUSTODIAN_COMMITMENT_KEYS,
        "artifact_type": (
            commitment.get("artifact_type")
            == "q3_hidden_fixture_custodian_commitment"
        ),
        "schema_version": commitment.get("schema_version") == 2,
        "frozen_status": commitment.get("status") == "frozen_before_formal_generation",
        "self_hash": commitment_claimed == _stable_hash(commitment_projection),
        "governance_hashes": all(
            _is_sha256(str(commitment.get(field) or ""))
            for field in governance_hash_fields
        ),
        "material_hashes": all(
            _is_sha256(str(commitment.get(field) or ""))
            for field in material_hash_fields
        ),
        "author_and_developer_independence": (
            commitment.get(
                "independent_of_manuscript_authors_and_system_developers"
            )
            is True
        ),
        "reviewer_independence": (
            commitment.get("independent_of_semantic_reviewers") is True
        ),
        "no_conflict": commitment.get("no_conflict_of_interest") is True,
        "design_fingerprint": (
            commitment.get("design_fingerprint_sha256")
            == governance.get("preregistration_design_fingerprint_sha256")
        ),
        "sealed_package": (
            commitment.get("sealed_confirmation_package_sha256")
            == raw_bindings.get("hidden_fixture_sealed_package", {}).get("sha256")
        ),
        "release_conditions": (
            commitment.get("release_conditions")
            == formal_campaign.CUSTODIAN_RELEASE_CONDITIONS
        ),
        "post_release_generation_prohibited": (
            commitment.get("post_release_generation_prohibited") is True
        ),
        "not_released_before_terminal_index": (
            commitment.get("fixture_payload_released_before_terminal_index") is False
        ),
        "prepared_before_a003": prepared_at < a003_frozen_at,
    }
    failed_checks = [
        label for label, passed in commitment_checks.items() if not passed
    ]
    if failed_checks:
        raise OfficialAnalysisContractError(
            "hidden-fixture custodian commitment is invalid: "
            + ", ".join(failed_checks)
        )
    try:
        formal_campaign._verify_custodian_signature(commitment)
    except formal_campaign.FormalCampaignError as exc:
        raise OfficialAnalysisContractError(
            f"hidden-fixture custodian commitment signature is invalid: {exc}"
        ) from exc

    release = artifacts["custodian_release"]
    terminal = artifacts["terminal_index"]
    deviations_path = root / "campaign_deviations.json"
    confirmation_commitment_sha256 = _stable_hash(
        {
            "oracle_manifest_sha256": str(raw_bindings["oracle_manifest"]["sha256"]),
            "runtime_oracle_sha256": str(raw_bindings["runtime_oracle"]["sha256"]),
            "custodian_commitment_file_sha256": str(commitment_binding["sha256"]),
            "custodian_commitment_sha256": commitment_claimed,
            **{field: commitment[field] for field in material_hash_fields},
            "endpoint": "confirmation",
        }
    )
    release_echo_fields = (
        "custodian_id_sha256",
        "identity_commitment_sha256",
        "public_key_fingerprint_sha256",
        "design_fingerprint_sha256",
        "fixture_salted_commitment_sha256",
        "sealed_confirmation_package_sha256",
    )
    if (
        release.get("status") != "released_after_terminal_index_validation"
        or release.get("execution_mode") != "official_formal"
        or release.get("campaign_manifest_file_sha256")
        != _sha256_file(root / "campaign_manifest.json")
        or release.get("terminal_index_file_sha256")
        != _sha256_file(root / "terminal_candidate_index.json")
        or release.get("terminal_index_sha256") != terminal.get("terminal_index_sha256")
        or release.get("campaign_deviations_file_sha256") != _sha256_file(deviations_path)
        or release.get("confirmation_commitment_sha256")
        != confirmation_commitment_sha256
        or release.get("custodian_commitment_file_sha256")
        != commitment_binding.get("sha256")
        or release.get("custodian_commitment_sha256") != commitment_claimed
        or any(
            release.get(field) != commitment.get(field)
            for field in release_echo_fields
        )
        or release.get("sealed_confirmation_package_file_sha256")
        != raw_bindings.get("hidden_fixture_sealed_package", {}).get("sha256")
        or any(release.get(field) != commitment.get(field) for field in material_hash_fields)
        or release.get("release_conditions")
        != formal_campaign.CUSTODIAN_RELEASE_CONDITIONS
        or release.get("post_release_generation_prohibited") is not True
        or release.get("confirmation_material_released") is not True
    ):
        raise OfficialAnalysisContractError("independent custodian release binding differs")
    material_path_fields = {
        "confirmation_runner_path": "confirmation_runner_file_sha256",
        "confirmation_generator_path": "confirmation_generator_file_sha256",
        "confirmation_fixture_manifest_path": "confirmation_fixture_manifest_sha256",
    }
    for path_field, hash_field in material_path_fields.items():
        raw_path = release.get(path_field)
        if not isinstance(raw_path, str) or not raw_path:
            raise OfficialAnalysisContractError(
                f"released confirmation material path is missing: {path_field}"
            )
        material_path = Path(raw_path)
        if not material_path.is_absolute():
            material_path = ROOT / material_path
        if (
            not material_path.is_file()
            or _sha256_file(material_path) != commitment.get(hash_field)
        ):
            raise OfficialAnalysisContractError(
                f"released confirmation material differs: {path_field}"
            )
    try:
        salt = formal_campaign._decode_base64url(
            release.get("fixture_commitment_salt_base64url"),
            label="released fixture commitment salt",
            minimum_bytes=16,
            maximum_bytes=64,
        )
    except formal_campaign.FormalCampaignError as exc:
        raise OfficialAnalysisContractError(
            f"released fixture commitment salt is invalid: {exc}"
        ) from exc
    fixture_manifest_path = Path(str(release["confirmation_fixture_manifest_path"]))
    if not fixture_manifest_path.is_absolute():
        fixture_manifest_path = ROOT / fixture_manifest_path
    salted_commitment = hashlib.sha256(
        salt + b"\x00" + fixture_manifest_path.read_bytes()
    ).hexdigest()
    if salted_commitment != commitment.get("fixture_salted_commitment_sha256"):
        raise OfficialAnalysisContractError(
            "released fixture salted commitment differs"
        )
    released_at = _parse_utc(release.get("released_at_utc"), label="custodian release time")
    campaign_created = _parse_utc(
        campaign.get("created_at_utc"), label="campaign creation time"
    )
    if released_at < campaign_created or released_at > datetime.now(timezone.utc):
        raise OfficialAnalysisContractError(
            "custodian release time is outside the observed campaign window"
        )
    release_file_sha256 = _sha256_file(root / "custodian_release.json")
    protocol_sha256 = _stable_hash(
        {
            "confirmation_commitment_sha256": confirmation_commitment_sha256,
            "custodian_release_file_sha256": release_file_sha256,
            "custodian_release_sha256": str(release["release_sha256"]),
            **{field: commitment[field] for field in material_hash_fields},
            "endpoint": "confirmation",
        }
    )
    confirmation_stage = artifacts["confirmation_stage"]
    if confirmation_stage.get("custodian_release_file_sha256") != release_file_sha256:
        raise OfficialAnalysisContractError(
            "confirmation stage custodian-release binding differs"
        )
    return {
        "custodian_commitment_file_sha256": str(commitment_binding["sha256"]),
        "custodian_commitment_sha256": str(commitment_claimed),
        "custodian_release_file_sha256": release_file_sha256,
        "custodian_release_sha256": str(release["release_sha256"]),
        "confirmation_protocol_sha256": protocol_sha256,
        "confirmation_material_file_sha256s": {
            field: str(commitment[field]) for field in material_hash_fields
        },
        "custodian_governance_sha256s": {
            field: str(commitment[field]) for field in release_echo_fields
        },
    }


def _validate_evidence_manifest(root: Path, manifest: Mapping[str, Any]) -> None:
    raw_files = manifest.get("files")
    if manifest.get("excluded_paths") != ["evidence_manifest.json"] or not isinstance(
        raw_files, list
    ):
        raise OfficialAnalysisContractError("formal evidence manifest structure differs")
    observed_paths: set[str] = set()
    expected_rows: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_files, start=1):
        if not isinstance(raw, Mapping):
            raise OfficialAnalysisContractError(f"evidence manifest row {index} is not an object")
        value = raw.get("path")
        if not isinstance(value, str) or not value or "\\" in value:
            raise OfficialAnalysisContractError(f"evidence manifest row {index} has an invalid path")
        pure = PurePosixPath(value)
        if pure.is_absolute() or ".." in pure.parts or value in observed_paths:
            raise OfficialAnalysisContractError(f"evidence manifest row {index} path is unsafe")
        observed_paths.add(value)
        candidate = root.joinpath(*pure.parts).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise OfficialAnalysisContractError(
                f"evidence manifest row {index} escapes the campaign root"
            ) from exc
        size = raw.get("size_bytes")
        digest = raw.get("sha256")
        if (
            not candidate.is_file()
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
            or not isinstance(digest, str)
            or not _is_sha256(digest)
            or candidate.stat().st_size != size
            or _sha256_file(candidate) != digest
        ):
            raise OfficialAnalysisContractError(
                f"evidence manifest file binding differs: {value}"
            )
        expected_rows.append({"path": value, "size_bytes": size, "sha256": digest})
    actual_paths = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.name != "evidence_manifest.json"
    }
    if actual_paths != observed_paths:
        missing = sorted(observed_paths - actual_paths, key=str.casefold)[:5]
        extra = sorted(actual_paths - observed_paths, key=str.casefold)[:5]
        raise OfficialAnalysisContractError(
            f"evidence manifest closure differs; missing={missing!r}, extra={extra!r}"
        )
    if expected_rows != sorted(expected_rows, key=lambda row: row["path"].casefold()):
        raise OfficialAnalysisContractError("evidence manifest rows are not deterministically sorted")


def _load_campaign_artifacts(
    campaign_root: Path,
    contract: FrozenContract,
) -> tuple[Path, dict[str, dict[str, Any]], dict[str, Any]]:
    root = Path(campaign_root).resolve()
    if not root.is_dir():
        raise OfficialAnalysisContractError(f"formal campaign root is not a directory: {root}")
    artifacts: dict[str, dict[str, Any]] = {}
    for artifact_id, (filename, artifact_type, hash_field) in CAMPAIGN_FILES.items():
        artifacts[artifact_id] = _validate_self_hashed_artifact(
            root / filename,
            artifact_type=artifact_type,
            hash_field=hash_field,
            schema_version=2 if artifact_id == "custodian_release" else 1,
        )
    _validate_evidence_manifest(root, artifacts["evidence_manifest"])

    completion = artifacts["campaign_completion"]
    if (
        completion.get("status") != "complete"
        or completion.get("execution_mode") != "official_formal"
        or completion.get("formal_outcome_eligible") is not True
        or completion.get("planned_policy_cell_count") != contract.planned_cell_count
        or completion.get("confirmed_policy_cell_count") != contract.planned_cell_count
    ):
        raise OfficialAnalysisContractError("formal campaign completion is not a complete 720-cell study")
    completion_bindings = {
        "campaign_manifest": "campaign_manifest_file_sha256",
        "generation_stage": "generation_stage_file_sha256",
        "one_shot_stage": "one_shot_stage_file_sha256",
        "repair_stage": "repair_stage_file_sha256",
        "campaign_deviations": "campaign_deviations_file_sha256",
        "terminal_index": "terminal_index_file_sha256",
        "custodian_release": "custodian_release_file_sha256",
        "confirmation_stage": "confirmation_stage_file_sha256",
        "token_ledger": "token_ledger_file_sha256",
        "provider_identity_gate": "provider_identity_gate_file_sha256",
    }
    for artifact_id, field in completion_bindings.items():
        filename = CAMPAIGN_FILES[artifact_id][0]
        if completion.get(field) != _sha256_file(root / filename):
            raise OfficialAnalysisContractError(f"campaign completion binding differs: {field}")

    campaign = artifacts["campaign_manifest"]
    provenance = _validate_formal_campaign_provenance(campaign, artifacts, contract)
    provenance["custodian_chain"] = _validate_custodian_chain(
        root,
        artifacts,
        campaign,
    )
    raw_bindings = campaign.get("bindings")
    if not isinstance(raw_bindings, Mapping):
        raise OfficialAnalysisContractError("campaign manifest frozen bindings are missing")
    required_bindings = {
        "analysis_plan": FROZEN_ANALYSIS_PLAN_FILE_SHA256,
        "analysis_addendum": FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256,
        "tasks": FROZEN_TASKS_FILE_SHA256,
        "semantic_rubric": FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
    }
    for binding_id, expected_hash in required_bindings.items():
        binding = raw_bindings.get(binding_id)
        if not isinstance(binding, Mapping) or binding.get("sha256") != expected_hash:
            raise OfficialAnalysisContractError(
                f"campaign manifest frozen binding differs: {binding_id}"
            )
    manifest_file_hash = _sha256_file(root / CAMPAIGN_FILES["campaign_manifest"][0])
    for stage_id in ("one_shot_stage", "repair_stage", "confirmation_stage"):
        if artifacts[stage_id].get("campaign_manifest_file_sha256") != manifest_file_hash:
            raise OfficialAnalysisContractError(f"{stage_id} campaign-manifest binding differs")
    terminal_file_hash = _sha256_file(root / CAMPAIGN_FILES["terminal_index"][0])
    if artifacts["confirmation_stage"].get("terminal_index_file_sha256") != terminal_file_hash:
        raise OfficialAnalysisContractError("confirmation-stage terminal-index binding differs")
    generation = artifacts["generation_stage"]
    deviations = artifacts["campaign_deviations"]
    if (
        generation.get("campaign_manifest_file_sha256") != manifest_file_hash
        or deviations.get("campaign_manifest_file_sha256") != manifest_file_hash
        or deviations.get("generation_stage_file_sha256")
        != _sha256_file(root / CAMPAIGN_FILES["generation_stage"][0])
        or deviations.get("generation_stage_sha256") != generation.get("stage_sha256")
        or deviations.get("terminal_generation_complete") is not True
        or deviations.get("planned_policy_cell_count") != contract.planned_cell_count
        or deviations.get("terminal_policy_cell_count") != contract.planned_cell_count
        or deviations.get("campaign_incomplete") is not False
        or not isinstance(deviations.get("deviations"), list)
        or deviations.get("deviation_count") != len(deviations.get("deviations"))
        or not isinstance(deviations.get("interruption_intervals"), list)
        or deviations.get("interruption_interval_count")
        != len(deviations.get("interruption_intervals"))
        or not isinstance(deviations.get("transport_pause_receipts"), list)
    ):
        raise OfficialAnalysisContractError("formal campaign deviation ledger differs")
    return root, artifacts, provenance


def _optional_bool(row: Mapping[str, Any], field: str, *, cell_id: str) -> bool | None:
    value = row.get(field)
    if value is None:
        return None
    if type(value) is not bool:
        raise OfficialAnalysisContractError(f"{cell_id}: {field} must be boolean or null")
    return value


def _optional_nonnegative_int(
    row: Mapping[str, Any], field: str, *, cell_id: str, maximum: int | None = None
) -> int | None:
    value = row.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise OfficialAnalysisContractError(
            f"{cell_id}: {field} must be a nonnegative integer or null"
        )
    if maximum is not None and value > maximum:
        raise OfficialAnalysisContractError(f"{cell_id}: {field} exceeds {maximum}")
    return value


def _optional_nonnegative_number(
    row: Mapping[str, Any], field: str, *, cell_id: str, maximum: float | None = None
) -> float | None:
    value = row.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise OfficialAnalysisContractError(f"{cell_id}: {field} must be numeric or null")
    normalized = float(value)
    if not math.isfinite(normalized) or normalized < 0:
        raise OfficialAnalysisContractError(
            f"{cell_id}: {field} must be finite and nonnegative"
        )
    if maximum is not None and normalized > maximum:
        raise OfficialAnalysisContractError(f"{cell_id}: {field} exceeds {maximum}")
    return normalized


def _optional_hash(row: Mapping[str, Any], field: str, *, cell_id: str) -> str:
    value = row.get(field)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise OfficialAnalysisContractError(f"{cell_id}: {field} must be a string or null")
    if len(value) == 64 and all(character in "0123456789abcdefABCDEF" for character in value):
        return value.lower()
    return value


def _is_sha256(value: str) -> bool:
    return len(value) == 64 and all(character in "0123456789abcdef" for character in value)


def _optional_diagnostic_layers(
    row: Mapping[str, Any], *, cell_id: str
) -> dict[str, bool] | None:
    value = row.get("diagnostic_layers")
    if value is None:
        return None
    if not isinstance(value, Mapping) or set(value) != set(DIAGNOSTIC_LAYER_IDS):
        raise OfficialAnalysisContractError(
            f"{cell_id}: diagnostic_layers must contain the exact frozen layer keys"
        )
    normalized: dict[str, bool] = {}
    for layer_id in DIAGNOSTIC_LAYER_IDS:
        passed = value.get(layer_id)
        if type(passed) is not bool:
            raise OfficialAnalysisContractError(
                f"{cell_id}: diagnostic layer {layer_id} must be boolean"
            )
        normalized[layer_id] = passed
    return normalized


def _diagnostic_layer_projection(
    report: Mapping[str, Any],
    *,
    source_sha256: str,
    label: str,
) -> dict[str, bool]:
    """Retain a bounded binary projection of the terminal diagnostic report."""

    if (
        report.get("artifact_type") != "paper_strategy_runtime_conformance"
        or report.get("schema_version") != RUNTIME_CONFORMANCE_SCHEMA_VERSION
        or report.get("endpoint") != "diagnostic"
    ):
        raise OfficialAnalysisContractError(
            f"formal diagnostic report schema differs: {label}"
        )
    static = report.get("static")
    runtime = report.get("runtime")
    if not isinstance(static, Mapping) or not isinstance(runtime, Mapping):
        raise OfficialAnalysisContractError(
            f"formal diagnostic report layers are missing: {label}"
        )
    required_booleans = {
        "report.passed": report.get("passed"),
        "report.endpoint_passed": report.get("endpoint_passed"),
        "static.accepted": static.get("accepted"),
        "runtime.attempted": runtime.get("attempted"),
        "runtime.passed": runtime.get("passed"),
        "runtime.endpoint_passed": runtime.get("endpoint_passed"),
    }
    invalid_boolean = next(
        (name for name, value in required_booleans.items() if type(value) is not bool),
        None,
    )
    if invalid_boolean is not None or runtime.get("endpoint") != "diagnostic":
        detail = invalid_boolean or "runtime.endpoint"
        raise OfficialAnalysisContractError(
            f"formal diagnostic report field differs ({detail}): {label}"
        )
    report_passed = required_booleans["report.passed"]
    static_accepted = required_booleans["static.accepted"]
    runtime_passed = required_booleans["runtime.passed"]
    if (
        required_booleans["report.endpoint_passed"] is not report_passed
        or required_booleans["runtime.endpoint_passed"] is not runtime_passed
        or report_passed is not bool(static_accepted and runtime_passed)
    ):
        raise OfficialAnalysisContractError(
            f"formal diagnostic report pass flags differ: {label}"
        )

    checks = runtime.get("checks")
    endpoints = runtime.get("endpoints")
    if not isinstance(checks, Mapping) or not isinstance(endpoints, Mapping):
        raise OfficialAnalysisContractError(
            f"formal diagnostic runtime layers are missing: {label}"
        )
    check_passes: dict[str, bool] = {}
    for check_id in DIAGNOSTIC_RUNTIME_CHECK_IDS:
        check = checks.get(check_id)
        if check is None:
            check_passes[check_id] = False
            continue
        if not isinstance(check, Mapping) or type(check.get("passed")) is not bool:
            raise OfficialAnalysisContractError(
                f"formal diagnostic runtime check differs ({check_id}): {label}"
            )
        check_passes[check_id] = bool(check["passed"])
    selected_endpoint = endpoints.get("diagnostic")
    if selected_endpoint is not None and (
        not isinstance(selected_endpoint, Mapping)
        or type(selected_endpoint.get("passed")) is not bool
    ):
        raise OfficialAnalysisContractError(
            f"formal diagnostic selected endpoint differs: {label}"
        )
    if runtime_passed and (
        not all(check_passes.values())
        or not isinstance(selected_endpoint, Mapping)
        or selected_endpoint.get("passed") is not True
    ):
        raise OfficialAnalysisContractError(
            f"passing formal diagnostic report has incomplete runtime layers: {label}"
        )
    if not required_booleans["runtime.attempted"] and any(check_passes.values()):
        raise OfficialAnalysisContractError(
            f"unattempted formal diagnostic has passing runtime layers: {label}"
        )

    source_bound = bool(
        _is_sha256(source_sha256)
        and report.get("source_sha256") == source_sha256
    )
    return {
        "diagnostic_source_bound": source_bound,
        "static_security_accepted": bool(source_bound and static_accepted),
        "runtime_attempted": bool(
            source_bound and required_booleans["runtime.attempted"]
        ),
        **{
            check_id: bool(source_bound and check_passes[check_id])
            for check_id in DIAGNOSTIC_RUNTIME_CHECK_IDS
        },
        "generic_diagnostic_runtime_passed": bool(source_bound and report_passed),
    }


def _campaign_cell_key(
    row: Mapping[str, Any],
    *,
    contract: FrozenContract,
    label: str,
) -> tuple[str, str, int, str]:
    task_id = row.get("task_id")
    provider_id = row.get("provider_id")
    replicate = row.get("replicate")
    arm = row.get("arm")
    if (
        not isinstance(task_id, str)
        or task_id not in contract.task_categories
        or provider_id not in PROVIDERS
        or isinstance(replicate, bool)
        or replicate not in REPLICATES
        or arm not in ARMS
    ):
        raise OfficialAnalysisContractError(f"{label} contains an invalid formal cell identity")
    return task_id, str(provider_id), int(replicate), str(arm)


def _campaign_row_map(
    payload: Mapping[str, Any],
    *,
    field: str,
    expected_count: int,
    contract: FrozenContract,
    label: str,
) -> dict[tuple[str, str, int, str], Mapping[str, Any]]:
    raw_rows = payload.get(field)
    if not isinstance(raw_rows, list) or len(raw_rows) != expected_count:
        raise OfficialAnalysisContractError(f"{label} does not contain {expected_count} rows")
    rows: dict[tuple[str, str, int, str], Mapping[str, Any]] = {}
    for raw in raw_rows:
        if not isinstance(raw, Mapping):
            raise OfficialAnalysisContractError(f"{label} contains a non-object row")
        key = _campaign_cell_key(raw, contract=contract, label=label)
        if key in rows:
            raise OfficialAnalysisContractError(f"{label} contains a duplicate cell: {key!r}")
        rows[key] = raw
    return rows


def _optional_provider_identity_value(
    value: Any,
    *,
    field: str,
    label: str,
) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not value
        or len(value) > MAX_PROVIDER_IDENTITY_VALUE_LENGTH
        or any(not 0x20 <= ord(character) <= 0x7E for character in value)
    ):
        raise OfficialAnalysisContractError(
            f"formal physical-attempt {field} is invalid: {label}"
        )
    return value


def _attempt_identity_record(
    attempt: Mapping[str, Any],
    *,
    attempt_path: Path,
    provider_id: str,
) -> dict[str, Any]:
    label = str(attempt_path)
    requested_model = attempt.get("requested_model")
    response_model = attempt.get("response_model")
    response_id = attempt.get("response_id")
    if not isinstance(requested_model, str) or not requested_model:
        raise OfficialAnalysisContractError(
            f"formal physical-attempt requested_model is invalid: {label}"
        )
    if not isinstance(response_model, str):
        raise OfficialAnalysisContractError(
            f"formal physical-attempt response_model is invalid: {label}"
        )
    if not isinstance(response_id, str):
        raise OfficialAnalysisContractError(
            f"formal physical-attempt response_id is invalid: {label}"
        )
    system_fingerprint = _optional_provider_identity_value(
        attempt.get("system_fingerprint"),
        field="system_fingerprint",
        label=label,
    )
    raw_request_ids = attempt.get("provider_request_ids")
    if (
        not isinstance(raw_request_ids, Mapping)
        or set(raw_request_ids) != set(PROVIDER_REQUEST_ID_HEADERS)
    ):
        raise OfficialAnalysisContractError(
            f"formal physical-attempt provider_request_ids are invalid: {label}"
        )
    request_ids = {
        header: _optional_provider_identity_value(
            raw_request_ids.get(header),
            field=f"provider_request_ids.{header}",
            label=label,
        )
        for header in PROVIDER_REQUEST_ID_HEADERS
    }
    started_at = attempt.get("started_at_utc")
    finished_at = attempt.get("finished_at_utc")
    started = _parse_utc(started_at, label=f"physical attempt start time: {label}")
    finished = _parse_utc(finished_at, label=f"physical attempt finish time: {label}")
    if finished < started:
        raise OfficialAnalysisContractError(
            f"formal physical-attempt time order is invalid: {label}"
        )
    http_status = attempt.get("http_status")
    transport_failure = attempt.get("transport_failure")
    if type(http_status) is not int or not 0 <= http_status <= 599:
        raise OfficialAnalysisContractError(
            f"formal physical-attempt http_status is invalid: {label}"
        )
    if type(transport_failure) is not bool:
        raise OfficialAnalysisContractError(
            f"formal physical-attempt transport_failure is invalid: {label}"
        )
    return {
        "path": attempt_path,
        "provider_id": provider_id,
        "requested_model": requested_model,
        "response_model": response_model,
        "response_id": response_id,
        "system_fingerprint": system_fingerprint,
        "provider_request_ids": request_ids,
        "started_at_utc": str(started_at),
        "finished_at_utc": str(finished_at),
        "http_status": http_status,
        "transport_failure": transport_failure,
    }


def _attempt_metrics(
    cell_dir: Path,
    *,
    arm: str,
    repairs_used: int,
    provider_id: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    logical_roots = (
        [cell_dir]
        if arm != "contract_bounded_repair"
        else [cell_dir / "repairs" / f"r{number:02d}" for number in range(1, repairs_used + 1)]
    )
    attempts: list[dict[str, Any]] = []
    elapsed_total = 0.0
    usage_complete = True
    token_totals = {key: 0 for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
    for logical_root in logical_roots:
        attempt_paths = sorted(
            (logical_root / "attempts").glob("a*/attempt.json"),
            key=lambda path: path.as_posix().casefold(),
        )
        if not attempt_paths:
            raise OfficialAnalysisContractError(f"logical generation call has no attempt: {logical_root}")
        for attempt_path in attempt_paths:
            attempt = _read_json_object(attempt_path)
            if (
                attempt.get("artifact_type") != "q3_official_api_attempt"
                or attempt.get("schema_version") != 1
                or attempt.get("provider_id") != provider_id
            ):
                raise OfficialAnalysisContractError(
                    f"formal physical-attempt binding differs: {attempt_path}"
                )
            elapsed = attempt.get("elapsed_sec")
            if (
                isinstance(elapsed, bool)
                or not isinstance(elapsed, (int, float))
                or not math.isfinite(float(elapsed))
                or elapsed < 0
            ):
                raise OfficialAnalysisContractError(
                    f"formal physical-attempt latency is invalid: {attempt_path}"
                )
            elapsed_total += float(elapsed)
            usage = attempt.get("usage")
            errors = attempt.get("usage_binding_errors")
            ledger_usage_errors = (
                list(errors)
                if isinstance(errors, list)
                else ["usage record missing"]
            )
            normalized: dict[str, int] = {}
            if isinstance(usage, Mapping) and errors == []:
                for token_field in token_totals:
                    value = usage.get(token_field)
                    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                        normalized = {}
                        usage_complete = False
                        break
                    normalized[token_field] = value
                if normalized and normalized["total_tokens"] < (
                    normalized["prompt_tokens"] + normalized["completion_tokens"]
                ):
                    raise OfficialAnalysisContractError(
                        f"formal physical-attempt token total is invalid: {attempt_path}"
                    )
            else:
                usage_complete = False
            for token_field, value in normalized.items():
                token_totals[token_field] += value
            identity = _attempt_identity_record(
                attempt,
                attempt_path=attempt_path,
                provider_id=provider_id,
            )
            attempts.append(
                {
                    **identity,
                    "elapsed_sec": float(elapsed),
                    "usage": normalized,
                    "usage_binding_errors": ledger_usage_errors,
                    "usage_complete": bool(normalized),
                }
            )
    metrics = {
        "generation_elapsed_sec": elapsed_total,
        "input_tokens": token_totals["prompt_tokens"] if usage_complete else None,
        "output_tokens": token_totals["completion_tokens"] if usage_complete else None,
        "total_tokens": token_totals["total_tokens"] if usage_complete else None,
        "logical_generation_calls": len(logical_roots),
        "physical_http_attempts": len(attempts),
    }
    return metrics, attempts


def _validate_token_ledger(
    ledger: Mapping[str, Any],
    attempts: Sequence[Mapping[str, Any]],
    logical_calls_by_provider: Mapping[str, int],
    *,
    campaign_root: Path,
) -> dict[str, Any]:
    totals = {key: 0 for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
    by_provider = {
        provider_id: {
            "logical_generation_call_count": int(logical_calls_by_provider[provider_id]),
            "physical_http_attempt_count": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }
        for provider_id in PROVIDERS
    }
    usage_complete = True
    for attempt in attempts:
        provider_id = str(attempt["provider_id"])
        by_provider[provider_id]["physical_http_attempt_count"] += 1
        usage = attempt["usage"]
        if attempt.get("usage_complete") is not True:
            usage_complete = False
        for key, value in usage.items():
            totals[key] += int(value)
            by_provider[provider_id][key] += int(value)
    if (
        ledger.get("usage_complete") is not usage_complete
        or ledger.get("logical_generation_call_count") != sum(logical_calls_by_provider.values())
        or ledger.get("physical_http_attempt_count") != len(attempts)
        or ledger.get("token_totals") != totals
        or ledger.get("by_provider") != by_provider
    ):
        raise OfficialAnalysisContractError("formal token ledger differs from cell-level evidence")
    raw_attempt_rows = ledger.get("attempts")
    if not isinstance(raw_attempt_rows, list) or len(raw_attempt_rows) != len(attempts):
        raise OfficialAnalysisContractError("formal token ledger attempt coverage differs")
    ledger_attempts: dict[str, Mapping[str, Any]] = {}
    ordered_paths: list[str] = []
    for raw in raw_attempt_rows:
        if (
            not isinstance(raw, Mapping)
            or set(raw) != set(TOKEN_LEDGER_ATTEMPT_KEYS)
            or not isinstance(raw.get("path"), str)
        ):
            raise OfficialAnalysisContractError("formal token ledger contains an invalid attempt row")
        path = str(raw["path"])
        if path in ledger_attempts:
            raise OfficialAnalysisContractError("formal token ledger contains a duplicate attempt path")
        ledger_attempts[path] = raw
        ordered_paths.append(path)
    if ordered_paths != sorted(ordered_paths, key=str.casefold):
        raise OfficialAnalysisContractError(
            "formal token ledger attempts are not deterministically path-sorted"
        )
    for attempt in attempts:
        path_value = attempt.get("path")
        if not isinstance(path_value, Path):
            raise OfficialAnalysisContractError("internal attempt path binding is invalid")
        relative = path_value.relative_to(campaign_root).as_posix()
        ledger_row = ledger_attempts.get(relative)
        expected_row = {
            "path": relative,
            **{
                key: attempt[key]
                for key in TOKEN_LEDGER_ATTEMPT_KEYS
                if key != "path"
            },
        }
        if ledger_row is None or dict(ledger_row) != expected_row:
            raise OfficialAnalysisContractError(
                f"formal token ledger attempt binding differs: {relative}"
            )
    return {
        "usage_complete": usage_complete,
        "logical_generation_call_count": sum(logical_calls_by_provider.values()),
        "physical_http_attempt_count": len(attempts),
        "token_totals": totals,
        "by_provider": by_provider,
    }


def _attempt_identity_projection(
    attempts: Sequence[Mapping[str, Any]],
    *,
    campaign_root: Path,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for attempt in attempts:
        path = attempt.get("path")
        if not isinstance(path, Path):
            raise OfficialAnalysisContractError(
                "internal physical-attempt identity path is invalid"
            )
        rows.append(
            {
                "path": path.relative_to(campaign_root).as_posix(),
                **{
                    key: attempt[key]
                    for key in ATTEMPT_IDENTITY_PROJECTION_KEYS
                    if key != "path"
                },
            }
        )
    return sorted(rows, key=lambda row: str(row["path"]).casefold())


def _normalize_attempt_identity_projection(
    raw_rows: Any,
) -> list[dict[str, Any]]:
    if not isinstance(raw_rows, list) or not raw_rows:
        raise OfficialAnalysisContractError(
            "campaign attempt-identity projection is missing"
        )
    rows: list[dict[str, Any]] = []
    observed_paths: set[str] = set()
    for index, raw in enumerate(raw_rows, start=1):
        label = f"campaign attempt-identity row {index}"
        if not isinstance(raw, Mapping) or set(raw) != set(
            ATTEMPT_IDENTITY_PROJECTION_KEYS
        ):
            raise OfficialAnalysisContractError(f"{label} schema differs")
        path = raw.get("path")
        provider_id = raw.get("provider_id")
        requested_model = raw.get("requested_model")
        response_model = raw.get("response_model")
        response_id = raw.get("response_id")
        if not isinstance(path, str) or not path or path in observed_paths:
            raise OfficialAnalysisContractError(f"{label} path is invalid")
        if provider_id not in PROVIDERS:
            raise OfficialAnalysisContractError(f"{label} provider is invalid")
        if not isinstance(requested_model, str) or not requested_model:
            raise OfficialAnalysisContractError(f"{label} requested_model is invalid")
        if not isinstance(response_model, str):
            raise OfficialAnalysisContractError(f"{label} response_model is invalid")
        if not isinstance(response_id, str):
            raise OfficialAnalysisContractError(f"{label} response_id is invalid")
        fingerprint = _optional_provider_identity_value(
            raw.get("system_fingerprint"),
            field="system_fingerprint",
            label=label,
        )
        raw_request_ids = raw.get("provider_request_ids")
        if (
            not isinstance(raw_request_ids, Mapping)
            or set(raw_request_ids) != set(PROVIDER_REQUEST_ID_HEADERS)
        ):
            raise OfficialAnalysisContractError(
                f"{label} provider_request_ids are invalid"
            )
        request_ids = {
            header: _optional_provider_identity_value(
                raw_request_ids.get(header),
                field=f"provider_request_ids.{header}",
                label=label,
            )
            for header in PROVIDER_REQUEST_ID_HEADERS
        }
        started_at = raw.get("started_at_utc")
        finished_at = raw.get("finished_at_utc")
        started = _parse_utc(started_at, label=f"{label} start time")
        finished = _parse_utc(finished_at, label=f"{label} finish time")
        if finished < started:
            raise OfficialAnalysisContractError(f"{label} time order is invalid")
        http_status = raw.get("http_status")
        transport_failure = raw.get("transport_failure")
        if type(http_status) is not int or not 0 <= http_status <= 599:
            raise OfficialAnalysisContractError(f"{label} http_status is invalid")
        if type(transport_failure) is not bool:
            raise OfficialAnalysisContractError(
                f"{label} transport_failure is invalid"
            )
        observed_paths.add(path)
        rows.append(
            {
                "path": path,
                "provider_id": str(provider_id),
                "requested_model": requested_model,
                "response_model": response_model,
                "response_id": response_id,
                "system_fingerprint": fingerprint,
                "provider_request_ids": request_ids,
                "started_at_utc": str(started_at),
                "finished_at_utc": str(finished_at),
                "http_status": http_status,
                "transport_failure": transport_failure,
            }
        )
    expected_order = sorted(rows, key=lambda row: str(row["path"]).casefold())
    if rows != expected_order:
        raise OfficialAnalysisContractError(
            "campaign attempt-identity projection is not path-sorted"
        )
    return rows


def _provider_identity_diagnostics(
    attempt_rows: Sequence[Mapping[str, Any]],
    *,
    frozen_requested_models: Mapping[str, str],
) -> dict[str, Any]:
    diagnostics: dict[str, Any] = {}
    for provider_id in PROVIDERS:
        frozen_requested = frozen_requested_models.get(provider_id)
        if not isinstance(frozen_requested, str) or not frozen_requested:
            raise OfficialAnalysisContractError(
                f"campaign frozen requested model is invalid: {provider_id}"
            )
        selected = [
            row for row in attempt_rows if row.get("provider_id") == provider_id
        ]
        if not selected:
            raise OfficialAnalysisContractError(
                f"campaign attempt-identity coverage is missing: {provider_id}"
            )
        requested = sorted(
            {str(row["requested_model"]) for row in selected}, key=str.casefold
        )
        returned = sorted(
            {
                str(row["response_model"])
                for row in selected
                if row.get("response_model")
            },
            key=str.casefold,
        )
        fingerprints = sorted(
            {
                str(row["system_fingerprint"])
                for row in selected
                if row.get("system_fingerprint") is not None
            },
            key=str.casefold,
        )
        requested_mismatches = sum(
            row.get("requested_model") != frozen_requested for row in selected
        )
        response_mismatches = sum(
            bool(row.get("response_model"))
            and row.get("response_model") != frozen_requested
            for row in selected
        )
        fingerprint_changed = len(fingerprints) > 1
        interruption_reasons: list[str] = []
        if requested_mismatches:
            interruption_reasons.append("requested_model_mismatch")
        if response_mismatches:
            interruption_reasons.append("response_model_mismatch")
        if fingerprint_changed:
            interruption_reasons.append("system_fingerprint_changed_during_campaign")
        first = min(
            selected,
            key=lambda row: _parse_utc(
                row.get("started_at_utc"),
                label=f"{provider_id} campaign attempt start time",
            ),
        )
        last = max(
            selected,
            key=lambda row: _parse_utc(
                row.get("finished_at_utc"),
                label=f"{provider_id} campaign attempt finish time",
            ),
        )
        diagnostics[provider_id] = {
            "frozen_requested_model": frozen_requested,
            "physical_http_attempt_count": len(selected),
            "requested_models_observed": requested,
            "nonempty_response_models_observed": returned,
            "system_fingerprints_observed": fingerprints,
            "response_model_observed_attempt_count": sum(
                bool(row.get("response_model")) for row in selected
            ),
            "response_model_missing_attempt_count": sum(
                not bool(row.get("response_model")) for row in selected
            ),
            "system_fingerprint_supplied_attempt_count": sum(
                row.get("system_fingerprint") is not None for row in selected
            ),
            "system_fingerprint_missing_attempt_count": sum(
                row.get("system_fingerprint") is None for row in selected
            ),
            "requested_model_mismatch_attempt_count": requested_mismatches,
            "response_model_mismatch_attempt_count": response_mismatches,
            "requested_model_consistent": requested == [frozen_requested],
            "nonempty_response_model_consistent": response_mismatches == 0,
            "system_fingerprint_consistent": not fingerprint_changed,
            "identity_interrupted": bool(interruption_reasons),
            "confirmatory_identity_eligible": not interruption_reasons,
            "identity_interruption_reasons": interruption_reasons,
            "campaign_window_utc": [
                str(first["started_at_utc"]),
                str(last["finished_at_utc"]),
            ],
        }
    return diagnostics


def _formal_provider_identity_summaries(
    attempt_rows: Sequence[Mapping[str, Any]],
    *,
    frozen_requested_models: Mapping[str, str],
) -> tuple[dict[str, dict[str, Any]], dict[str, datetime]]:
    # Keep terminal analysis on the same identity-continuity algorithm used to
    # close the formal campaign.
    from tools import paper_official_api_formal as formal_campaign

    configs: list[SimpleNamespace] = []
    for provider_id in PROVIDERS:
        frozen_model = frozen_requested_models.get(provider_id)
        if not isinstance(frozen_model, str) or not frozen_model:
            raise OfficialAnalysisContractError(
                f"formal identity gate frozen model is invalid: {provider_id}"
            )
        configs.append(SimpleNamespace(provider_id=provider_id, model=frozen_model))
    try:
        return formal_campaign._validate_provider_attempt_identity(
            SimpleNamespace(configs=tuple(configs)),
            attempt_rows,
        )
    except formal_campaign.FormalCampaignError as exc:
        raise OfficialAnalysisContractError(str(exc)) from exc


def _identity_gate_binding_path(value: Any, *, label: str) -> Path:
    if not isinstance(value, str) or not value or ".." in Path(value).parts:
        raise OfficialAnalysisContractError(f"{label} path is invalid")
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise OfficialAnalysisContractError(f"{label} file is missing: {candidate}") from exc
    if not resolved.is_file():
        raise OfficialAnalysisContractError(f"{label} path is not a file: {resolved}")
    return resolved


def _identity_gate_evidence_path(
    root: Path,
    value: Any,
    *,
    label: str,
) -> Path:
    if not isinstance(value, str) or not value or "\\" in value:
        raise OfficialAnalysisContractError(f"{label} path is invalid")
    pure = PurePosixPath(value)
    if pure.is_absolute() or ".." in pure.parts:
        raise OfficialAnalysisContractError(f"{label} path is invalid")
    candidate = root.joinpath(*pure.parts).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise OfficialAnalysisContractError(f"{label} path escapes campaign root") from exc
    if not candidate.is_file():
        raise OfficialAnalysisContractError(f"{label} file is missing: {value}")
    return candidate


def _post_campaign_state_binding(root: Path) -> dict[str, Any]:
    manifest_path = root / "campaign_manifest.json"
    stage_specs = (
        ("one_shot_stage", "one_shot_stage.json", "q3_official_api_one_shot_stage"),
        ("repair_stage", "repair_stage.json", "q3_official_api_repair_stage"),
        (
            "generation_stage",
            "generation_stage.json",
            "q3_official_api_generation_stage",
        ),
    )
    stage_bindings: dict[str, dict[str, str]] = {}
    for binding_id, filename, artifact_type in stage_specs:
        path = root / filename
        stage = _read_json_object(path)
        claimed = stage.get("stage_sha256")
        projection = {key: value for key, value in stage.items() if key != "stage_sha256"}
        if (
            stage.get("artifact_type") != artifact_type
            or stage.get("schema_version") != 1
            or stage.get("campaign_manifest_file_sha256")
            != _sha256_file(manifest_path)
            or claimed != _stable_hash(projection)
        ):
            raise OfficialAnalysisContractError(
                f"post-campaign state stage binding differs: {filename}"
            )
        stage_bindings[binding_id] = {
            "file_sha256": _sha256_file(path),
            "stage_sha256": str(claimed),
        }

    request_dirs: set[Path] = set()
    attempt_dirs: set[Path] = set()
    projection_rows: list[dict[str, str]] = []
    for request_path in sorted(
        root.rglob("request.json"), key=lambda item: item.as_posix().casefold()
    ):
        request = _read_json_object(request_path)
        if request.get("artifact_type") != "q3_official_api_request":
            raise OfficialAnalysisContractError(
                f"post-campaign state request binding differs: {request_path}"
            )
        if request.get("schema_version") != 1:
            raise OfficialAnalysisContractError(
                f"post-campaign state request schema differs: {request_path}"
            )
        request_dirs.add(request_path.parent.resolve())
        projection_rows.append(
            {
                "path": request_path.relative_to(root).as_posix(),
                "file_sha256": _sha256_file(request_path),
            }
        )
    finished_values: list[datetime] = []
    for attempt_path in sorted(
        root.rglob("attempt.json"), key=lambda item: item.as_posix().casefold()
    ):
        attempt = _read_json_object(attempt_path)
        if (
            attempt.get("artifact_type") != "q3_official_api_attempt"
            or attempt.get("schema_version") != 1
        ):
            raise OfficialAnalysisContractError(
                f"post-campaign state attempt binding differs: {attempt_path}"
            )
        attempt_dirs.add(attempt_path.parent.resolve())
        started = _parse_utc(
            attempt.get("started_at_utc"),
            label=f"post-campaign attempt start: {attempt_path}",
        )
        finished = _parse_utc(
            attempt.get("finished_at_utc"),
            label=f"post-campaign attempt finish: {attempt_path}",
        )
        if finished < started:
            raise OfficialAnalysisContractError(
                f"post-campaign attempt timestamps are reversed: {attempt_path}"
            )
        finished_values.append(finished)
        projection_rows.append(
            {
                "path": attempt_path.relative_to(root).as_posix(),
                "file_sha256": _sha256_file(attempt_path),
            }
        )
    if not finished_values or request_dirs != attempt_dirs:
        raise OfficialAnalysisContractError(
            "post-campaign request/attempt state is empty or incomplete"
        )
    projection_rows.sort(key=lambda row: row["path"].casefold())
    binding: dict[str, Any] = {
        "campaign_manifest_file_sha256": _sha256_file(manifest_path),
        **stage_bindings,
        "request_attempt_file_count": len(projection_rows),
        "request_attempt_projection_sha256": _stable_hash(projection_rows),
        "global_last_attempt_finished_at_utc": max(finished_values)
        .astimezone(timezone.utc)
        .isoformat(timespec="milliseconds"),
    }
    binding["state_sha256"] = _stable_hash(binding)
    return binding


def _validate_formal_provider_identity_gate(
    *,
    root: Path,
    gate: Mapping[str, Any],
    ledger: Mapping[str, Any],
    campaign: Mapping[str, Any],
    provider_rows: Mapping[str, Mapping[str, Any]],
    amendment_path: Path,
    amendment: Mapping[str, Any],
) -> dict[str, Any]:
    expected_gate_keys = {
        "artifact_type",
        "schema_version",
        "campaign_manifest_file_sha256",
        "generation_stage_file_sha256",
        "token_ledger_sha256",
        "attempt_identity_sha256",
        "a003_authorization",
        "pre_campaign_catalogs",
        "post_campaign_catalogs",
        "post_campaign_binding",
        "provider_identity",
        "post_campaign_catalog_observation_purpose",
        "identity_interrupted",
        "gate_passed",
        "identity_gate_sha256",
    }
    if set(gate) != expected_gate_keys:
        raise OfficialAnalysisContractError(
            "formal provider-identity gate schema differs"
        )
    raw_attempts = ledger.get("attempts")
    if not isinstance(raw_attempts, list) or any(
        not isinstance(row, Mapping) for row in raw_attempts
    ):
        raise OfficialAnalysisContractError(
            "formal provider-identity gate token attempts are missing"
        )
    frozen_models = {
        provider_id: str(provider_rows[provider_id]["requested_model"])
        for provider_id in PROVIDERS
    }
    expected_identity, _last_finished = _formal_provider_identity_summaries(
        raw_attempts,
        frozen_requested_models=frozen_models,
    )
    expected_post_campaign_binding = _post_campaign_state_binding(root)
    if (
        gate.get("campaign_manifest_file_sha256")
        != _sha256_file(root / "campaign_manifest.json")
        or gate.get("generation_stage_file_sha256")
        != _sha256_file(root / "generation_stage.json")
        or gate.get("token_ledger_sha256") != ledger.get("token_ledger_sha256")
        or gate.get("attempt_identity_sha256") != _stable_hash(raw_attempts)
        or gate.get("post_campaign_binding") != expected_post_campaign_binding
        or gate.get("provider_identity") != expected_identity
        or gate.get("post_campaign_catalog_observation_purpose")
        != POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE
        or gate.get("identity_interrupted") is not False
        or gate.get("gate_passed") is not True
    ):
        raise OfficialAnalysisContractError(
            "formal provider-identity gate binding or continuity differs"
        )

    a003_authorization = gate.get("a003_authorization")
    if (
        not isinstance(a003_authorization, Mapping)
        or set(a003_authorization)
        != {"path", "file_sha256", "self_sha256", "frozen_at_utc"}
        or _identity_gate_binding_path(
            a003_authorization.get("path"), label="identity-gate A003"
        )
        != amendment_path.resolve(strict=True)
        or a003_authorization.get("file_sha256") != _sha256_file(amendment_path)
        or a003_authorization.get("self_sha256")
        != amendment.get("amendment_sha256")
        or a003_authorization.get("frozen_at_utc") != amendment.get("frozen_at_utc")
    ):
        raise OfficialAnalysisContractError(
            "formal provider-identity gate A003 authorization differs"
        )
    formal_execution = amendment.get("formal_execution")
    frozen_post_rows = (
        formal_execution.get("post_campaign_catalog_bindings")
        if isinstance(formal_execution, Mapping)
        else None
    )
    if (
        not isinstance(formal_execution, Mapping)
        or formal_execution.get("provider_identity_gate")
        != POST_CAMPAIGN_IDENTITY_GATE_CONTRACT
        or not isinstance(frozen_post_rows, list)
        or len(frozen_post_rows) != len(PROVIDERS)
    ):
        raise OfficialAnalysisContractError(
            "formal A003 post-campaign identity commitment differs"
        )
    frozen_post_paths: dict[str, str] = {}
    for raw in frozen_post_rows:
        if not isinstance(raw, Mapping):
            raise OfficialAnalysisContractError(
                "formal A003 post-campaign catalog binding is invalid"
            )
        provider_id = raw.get("provider_id")
        if (
            set(raw)
            != {"provider_id", "path", "artifact_existed_at_a003_freeze"}
            or provider_id not in PROVIDERS
            or provider_id in frozen_post_paths
            or raw.get("artifact_existed_at_a003_freeze") is not False
        ):
            raise OfficialAnalysisContractError(
                "formal A003 post-campaign catalog binding differs"
            )
        raw_path = raw.get("path")
        if (
            not isinstance(raw_path, str)
            or not raw_path
            or ".." in Path(raw_path).parts
        ):
            raise OfficialAnalysisContractError(
                f"A003 post-campaign catalog path is invalid: {provider_id}"
            )
        frozen_post_paths[str(provider_id)] = raw_path
    if len({value.casefold() for value in frozen_post_paths.values()}) != len(PROVIDERS):
        raise OfficialAnalysisContractError(
            "formal A003 post-campaign catalog paths are not unique"
        )

    raw_bindings = campaign.get("bindings")
    pre_catalogs = gate.get("pre_campaign_catalogs")
    post_catalogs = gate.get("post_campaign_catalogs")
    if (
        not isinstance(raw_bindings, Mapping)
        or not isinstance(pre_catalogs, Mapping)
        or set(pre_catalogs) != set(PROVIDERS)
        or not isinstance(post_catalogs, Mapping)
        or set(post_catalogs) != set(PROVIDERS)
    ):
        raise OfficialAnalysisContractError(
            "formal provider-identity catalog coverage differs"
        )
    collector_binding = raw_bindings.get("catalog_collector")
    if not isinstance(collector_binding, Mapping):
        raise OfficialAnalysisContractError(
            "formal provider-identity collector binding is missing"
        )
    collector_path = _validate_bound_file(
        collector_binding,
        label="campaign identity-gate catalog collector",
    )
    pre_paths: dict[str, Path] = {}
    post_paths: dict[str, Path] = {}
    catalog_record_keys = {
        "evidence_path",
        "evidence_file_sha256",
        "source_file_sha256",
        "manifest_sha256",
        "observed_at_utc",
        "selected_request_model",
        "selected_request_model_observed",
        "observation_purpose",
    }
    for provider_id in PROVIDERS:
        binding_id = (
            "qwen_catalog" if provider_id == "qwen_official" else "deepseek_catalog"
        )
        campaign_binding = raw_bindings.get(binding_id)
        pre_row = pre_catalogs.get(provider_id)
        post_row = post_catalogs.get(provider_id)
        if (
            not isinstance(campaign_binding, Mapping)
            or not isinstance(pre_row, Mapping)
            or set(pre_row) != catalog_record_keys
            or not isinstance(post_row, Mapping)
            or set(post_row)
            != catalog_record_keys | {"a003_frozen_path_sha256"}
        ):
            raise OfficialAnalysisContractError(
                f"formal provider-identity catalog binding differs: {provider_id}"
            )
        pre_path = _identity_gate_evidence_path(
            root,
            pre_row.get("evidence_path"),
            label=f"identity-gate pre catalog {provider_id}",
        )
        expected_pre_path = _validate_bound_file(
            campaign_binding,
            label=f"campaign pre catalog {provider_id}",
        )
        post_path = _identity_gate_evidence_path(
            root,
            post_row.get("evidence_path"),
            label=f"identity-gate post catalog {provider_id}",
        )
        frozen_post_candidate = Path(frozen_post_paths[provider_id])
        if not frozen_post_candidate.is_absolute():
            frozen_post_candidate = ROOT / frozen_post_candidate
        if (
            pre_row.get("evidence_file_sha256") != _sha256_file(pre_path)
            or pre_row.get("source_file_sha256") != _sha256_file(expected_pre_path)
            or pre_row.get("source_file_sha256")
            != pre_row.get("evidence_file_sha256")
            or post_row.get("evidence_file_sha256") != _sha256_file(post_path)
            or post_row.get("source_file_sha256")
            != post_row.get("evidence_file_sha256")
            or post_row.get("a003_frozen_path_sha256")
            != _sha256_bytes(frozen_post_paths[provider_id].encode("utf-8"))
            or frozen_post_candidate.resolve() == expected_pre_path
            or post_path == pre_path
        ):
            raise OfficialAnalysisContractError(
                f"formal provider-identity pre/post catalog binding differs: {provider_id}"
            )
        manifest = _validate_catalog(
            post_path,
            provider_id=provider_id,
            requested_model=frozen_models[provider_id],
            authorization_path=amendment_path,
            collector_path=collector_path,
            authorization_amendment_id=str(amendment.get("amendment_id") or ""),
            authorization_recorded_at_field="frozen_at_utc",
            observation_purpose=POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE,
            request_after=_parse_utc(
                expected_post_campaign_binding[
                    "global_last_attempt_finished_at_utc"
                ],
                label="post-campaign global last attempt",
            ),
            expected_post_campaign_binding=expected_post_campaign_binding,
            post_campaign=True,
        )
        if (
            post_row.get("manifest_sha256") != manifest.get("manifest_sha256")
            or post_row.get("observed_at_utc") != manifest.get("observed_at_utc")
            or post_row.get("selected_request_model")
            != manifest.get("selected_request_model")
            or post_row.get("selected_request_model_observed") is not True
            or post_row.get("observation_purpose")
            != POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE
            or pre_row.get("selected_request_model")
            != frozen_models[provider_id]
            or pre_row.get("selected_request_model_observed") is not True
            or pre_row.get("observation_purpose") != CATALOG_OBSERVATION_PURPOSE
        ):
            raise OfficialAnalysisContractError(
                f"formal provider-identity post catalog manifest differs: {provider_id}"
            )
        pre_paths[provider_id] = pre_path
        post_paths[provider_id] = post_path
    if len(set(pre_paths.values()) | set(post_paths.values())) != len(PROVIDERS) * 2:
        raise OfficialAnalysisContractError(
            "formal provider-identity pre/post catalog paths are not distinct"
        )
    return dict(gate)


def _campaign_provider_identity_gate(
    campaign_evidence: Mapping[str, Any],
) -> dict[str, Any]:
    attempt_rows = _normalize_attempt_identity_projection(
        campaign_evidence.get("attempt_identity_projection")
    )
    if campaign_evidence.get("attempt_identity_projection_count") != len(
        attempt_rows
    ):
        raise OfficialAnalysisContractError(
            "campaign attempt-identity projection count differs"
        )
    request_accounting = campaign_evidence.get("request_accounting")
    raw_identity = campaign_evidence.get("provider_identity")
    if not isinstance(request_accounting, Mapping) or not isinstance(
        raw_identity, Mapping
    ):
        raise OfficialAnalysisContractError(
            "campaign provider-identity evidence is missing"
        )
    if set(raw_identity) != set(PROVIDERS):
        raise OfficialAnalysisContractError(
            "campaign provider-identity coverage differs"
        )
    frozen_requested_models = {
        provider_id: raw_identity[provider_id].get("frozen_requested_model")
        if isinstance(raw_identity[provider_id], Mapping)
        else None
        for provider_id in PROVIDERS
    }
    expected_identity = _provider_identity_diagnostics(
        attempt_rows,
        frozen_requested_models=frozen_requested_models,
    )
    if dict(raw_identity) != expected_identity:
        raise OfficialAnalysisContractError(
            "campaign provider-identity diagnostics differ from attempts"
        )
    formal_gate = campaign_evidence.get("provider_identity_gate")
    if not isinstance(formal_gate, Mapping):
        raise OfficialAnalysisContractError(
            "campaign formal provider-identity gate is missing"
        )
    formal_claimed = formal_gate.get("identity_gate_sha256")
    formal_projection = {
        key: value
        for key, value in formal_gate.items()
        if key != "identity_gate_sha256"
    }
    formal_post_binding = formal_gate.get("post_campaign_binding")
    post_binding_projection = (
        {
            key: value
            for key, value in formal_post_binding.items()
            if key != "state_sha256"
        }
        if isinstance(formal_post_binding, Mapping)
        else {}
    )
    formal_gate_keys = {
        "artifact_type",
        "schema_version",
        "campaign_manifest_file_sha256",
        "generation_stage_file_sha256",
        "token_ledger_sha256",
        "attempt_identity_sha256",
        "a003_authorization",
        "pre_campaign_catalogs",
        "post_campaign_catalogs",
        "post_campaign_binding",
        "provider_identity",
        "post_campaign_catalog_observation_purpose",
        "identity_interrupted",
        "gate_passed",
        "identity_gate_sha256",
    }
    frozen_models = {
        provider_id: str(expected_identity[provider_id]["frozen_requested_model"])
        for provider_id in PROVIDERS
    }
    expected_formal_identity, _last_finished = _formal_provider_identity_summaries(
        attempt_rows,
        frozen_requested_models=frozen_models,
    )
    if (
        set(formal_gate) != formal_gate_keys
        or formal_gate.get("artifact_type")
        != "q3_official_api_provider_identity_gate"
        or formal_gate.get("schema_version") != 1
        or not isinstance(formal_claimed, str)
        or formal_claimed != _stable_hash(formal_projection)
        or formal_gate.get("token_ledger_sha256")
        != campaign_evidence.get("token_ledger_sha256")
        or formal_gate.get("attempt_identity_sha256")
        != campaign_evidence.get("token_ledger_attempt_identity_sha256")
        or not isinstance(formal_post_binding, Mapping)
        or set(formal_post_binding) != set(POST_CAMPAIGN_STATE_KEYS)
        or formal_post_binding.get("state_sha256")
        != _stable_hash(post_binding_projection)
        or any(
            not isinstance(formal_post_binding.get(stage_id), Mapping)
            or set(formal_post_binding[stage_id])
            != set(POST_CAMPAIGN_STAGE_BINDING_KEYS)
            for stage_id in (
                "one_shot_stage",
                "repair_stage",
                "generation_stage",
            )
        )
        or type(formal_post_binding.get("request_attempt_file_count")) is not int
        or formal_post_binding.get("request_attempt_file_count", 0) <= 0
        or not _is_sha256(
            str(formal_post_binding.get("request_attempt_projection_sha256") or "")
        )
        or formal_gate.get("provider_identity") != expected_formal_identity
        or formal_gate.get("post_campaign_catalog_observation_purpose")
        != POST_CAMPAIGN_CATALOG_OBSERVATION_PURPOSE
        or formal_gate.get("identity_interrupted") is not False
        or formal_gate.get("gate_passed") is not True
    ):
        raise OfficialAnalysisContractError(
            "campaign formal provider-identity gate differs"
        )
    if request_accounting.get("physical_http_attempt_count") != len(attempt_rows):
        raise OfficialAnalysisContractError(
            "campaign attempt-identity coverage differs from request accounting"
        )
    accounting_by_provider = request_accounting.get("by_provider")
    if not isinstance(accounting_by_provider, Mapping) or any(
        not isinstance(accounting_by_provider.get(provider_id), Mapping)
        or accounting_by_provider[provider_id].get("physical_http_attempt_count")
        != expected_identity[provider_id]["physical_http_attempt_count"]
        for provider_id in PROVIDERS
    ):
        raise OfficialAnalysisContractError(
            "campaign provider-identity coverage differs by provider"
        )
    return {
        "gate": "pre_post_catalog_and_attempt_identity_continuity",
        "status": "passed",
        "confirmatory_identity_eligible": True,
        "identity_interrupted": False,
        "interrupted_providers": [],
        "identity_gate_sha256": formal_claimed,
        "by_provider": {
            provider_id: {
                "status": "passed",
                "identity_interruption_reasons": [],
                "system_fingerprint_status": expected_formal_identity[provider_id][
                    "system_fingerprint_status"
                ],
            }
            for provider_id in PROVIDERS
        },
    }


def build_analysis_input_from_campaign(
    campaign_root: Path,
    *,
    contract: FrozenContract | None = None,
) -> dict[str, Any]:
    """Validate a completed formal campaign and export its exact 720-cell ITT table."""

    frozen = contract or load_frozen_contract()
    root, artifacts, provenance = _load_campaign_artifacts(campaign_root, frozen)
    campaign = artifacts["campaign_manifest"]
    providers = campaign.get("providers")
    if not isinstance(providers, list) or len(providers) != len(PROVIDERS):
        raise OfficialAnalysisContractError("formal campaign provider manifest differs")
    provider_rows: dict[str, Mapping[str, Any]] = {}
    for row in providers:
        if not isinstance(row, Mapping) or row.get("provider_id") not in PROVIDERS:
            raise OfficialAnalysisContractError("formal campaign provider row is invalid")
        provider_id = str(row["provider_id"])
        configuration_hash = row.get("provider_configuration_sha256")
        if (
            provider_id in provider_rows
            or not isinstance(configuration_hash, str)
            or not _is_sha256(configuration_hash)
            or not isinstance(row.get("requested_model"), str)
            or not row.get("requested_model")
        ):
            raise OfficialAnalysisContractError("formal campaign provider identity is invalid")
        provider_rows[provider_id] = row
    if set(provider_rows) != set(PROVIDERS):
        raise OfficialAnalysisContractError("formal campaign provider coverage differs")

    terminal_index = artifacts["terminal_index"]
    experiment_bindings = terminal_index.get("experiment_bindings")
    if not isinstance(experiment_bindings, Mapping) or (
        experiment_bindings.get("analysis_plan_sha256") != FROZEN_ANALYSIS_PLAN_FILE_SHA256
        or experiment_bindings.get("analysis_addendum_sha256")
        != FROZEN_ANALYSIS_ADDENDUM_FILE_SHA256
        or experiment_bindings.get("tasks_sha256") != FROZEN_TASKS_FILE_SHA256
        or experiment_bindings.get("semantic_rubric_sha256")
        != FROZEN_SEMANTIC_RUBRIC_FILE_SHA256
    ):
        raise OfficialAnalysisContractError("terminal index frozen-design binding differs")
    candidate_rows = _campaign_row_map(
        terminal_index,
        field="candidates",
        expected_count=frozen.planned_cell_count,
        contract=frozen,
        label="terminal candidate index",
    )
    confirmation_rows = _campaign_row_map(
        artifacts["confirmation_stage"],
        field="rows",
        expected_count=frozen.planned_cell_count,
        contract=frozen,
        label="confirmation stage",
    )
    if terminal_index.get("candidate_count") != frozen.planned_cell_count or artifacts[
        "confirmation_stage"
    ].get("candidate_count") != frozen.planned_cell_count:
        raise OfficialAnalysisContractError("formal terminal/confirmation declared count differs")
    one_shot_rows = _campaign_row_map(
        artifacts["one_shot_stage"],
        field="rows",
        expected_count=len(frozen.task_ids) * len(PROVIDERS) * len(REPLICATES) * 2,
        contract=frozen,
        label="one-shot stage",
    )
    repair_rows = _campaign_row_map(
        artifacts["repair_stage"],
        field="rows",
        expected_count=len(frozen.task_ids) * len(PROVIDERS) * len(REPLICATES),
        contract=frozen,
        label="repair stage",
    )
    if artifacts["one_shot_stage"].get("row_count") != len(one_shot_rows) or artifacts[
        "repair_stage"
    ].get("row_count") != len(repair_rows):
        raise OfficialAnalysisContractError("formal generation-stage declared count differs")
    expected = {
        (task_id, provider_id, replicate, arm)
        for task_id in frozen.task_ids
        for provider_id in PROVIDERS
        for replicate in REPLICATES
        for arm in ARMS
    }
    if set(candidate_rows) != expected or set(confirmation_rows) != expected:
        raise OfficialAnalysisContractError("formal terminal/confirmation cell coverage differs")
    if set(one_shot_rows) != {key for key in expected if key[3] in ARMS[:2]} or set(
        repair_rows
    ) != {key for key in expected if key[3] == "contract_bounded_repair"}:
        raise OfficialAnalysisContractError("formal one-shot/repair stage coverage differs")

    order_groups: dict[tuple[str, str, int], list[str]] = {}
    raw_one_shot_rows = artifacts["one_shot_stage"].get("rows")
    if not isinstance(raw_one_shot_rows, list):
        raise OfficialAnalysisContractError("formal one-shot rows are missing")
    for raw in raw_one_shot_rows:
        if not isinstance(raw, Mapping):
            raise OfficialAnalysisContractError("formal one-shot stage contains a non-object row")
        key = _campaign_cell_key(raw, contract=frozen, label="one-shot stage")
        order_groups.setdefault(key[:3], []).append(key[3])
    for block_key, order in order_groups.items():
        if tuple(order) not in {ARMS[:2], tuple(reversed(ARMS[:2]))}:
            raise OfficialAnalysisContractError(
                f"formal one-shot stage order differs for block {block_key!r}"
            )

    confirmation_paths = sorted(
        root.rglob("confirmation.json"), key=lambda path: path.as_posix().casefold()
    )
    if len(confirmation_paths) != frozen.planned_cell_count:
        raise OfficialAnalysisContractError("formal campaign does not retain 720 cell confirmations")
    cell_dirs: dict[tuple[str, str, int, str], Path] = {}
    confirmation_records: dict[tuple[str, str, int, str], Mapping[str, Any]] = {}
    for path in confirmation_paths:
        record = _read_json_object(path)
        if (
            record.get("artifact_type") != "q3_official_api_candidate_confirmation"
            or record.get("schema_version") != 2
        ):
            raise OfficialAnalysisContractError(f"candidate confirmation schema differs: {path}")
        key = _campaign_cell_key(record, contract=frozen, label="candidate confirmation")
        if key in cell_dirs:
            raise OfficialAnalysisContractError(f"duplicate candidate confirmation: {key!r}")
        cell_dirs[key] = path.parent
        confirmation_records[key] = record
    if set(cell_dirs) != expected:
        raise OfficialAnalysisContractError("candidate confirmation filesystem coverage differs")

    cells: list[dict[str, Any]] = []
    all_attempts: list[dict[str, Any]] = []
    logical_calls_by_provider = {provider_id: 0 for provider_id in PROVIDERS}
    claim_cache: dict[str, Mapping[str, Any]] = {}
    custodian_chain = provenance["custodian_chain"]
    expected_confirmation_protocol = str(
        custodian_chain["confirmation_protocol_sha256"]
    )
    expected_confirmation_bindings = dict(
        custodian_chain["confirmation_material_file_sha256s"]
    )
    release_sha256 = str(custodian_chain["custodian_release_sha256"])
    for key in sorted(
        expected,
        key=lambda value: (
            value[0].casefold(),
            PROVIDERS.index(value[1]),
            value[2],
            ARMS.index(value[3]),
        ),
    ):
        task_id, provider_id, replicate, arm = key
        candidate = candidate_rows[key]
        confirmation_stage_row = confirmation_rows[key]
        confirmation = confirmation_records[key]
        cell_dir = cell_dirs[key]
        terminal_path = cell_dir / "cell.json"
        terminal = _read_json_object(terminal_path)
        terminal_hash = _sha256_file(terminal_path)
        expected_terminal_type = (
            "q3_official_api_repair_cell"
            if arm == "contract_bounded_repair"
            else "q3_official_api_cell"
        )
        provider_configuration_hash = provider_rows[provider_id][
            "provider_configuration_sha256"
        ]
        if (
            terminal.get("artifact_type") != expected_terminal_type
            or terminal.get("schema_version") != 1
            or terminal.get("provider_id") != provider_id
            or terminal.get("provider_configuration_sha256") != provider_configuration_hash
            or candidate.get("provider_configuration_sha256") != provider_configuration_hash
            or confirmation.get("provider_configuration_sha256")
            != provider_configuration_hash
            or candidate.get("terminal_sha256") != terminal_hash
            or confirmation.get("terminal_sha256") != terminal_hash
            or confirmation.get("terminal_index_sha256")
            != terminal_index.get("terminal_index_sha256")
        ):
            raise OfficialAnalysisContractError(f"formal terminal binding differs: {terminal_path}")
        if arm == "contract_bounded_repair":
            source = str(terminal.get("final_source") or "")
            source_hash = str(terminal.get("final_source_sha256") or "")
            repairs_used = terminal.get("repairs_used")
            stage_row = repair_rows[key]
            initial_key = (task_id, provider_id, replicate, "contract_one_shot")
            initial_terminal_path = cell_dirs[initial_key] / "cell.json"
            initial_terminal = _read_json_object(initial_terminal_path)
            initial_response = initial_terminal.get("response")
            initial_source = (
                str(initial_response.get("code") or "")
                if isinstance(initial_response, Mapping)
                else ""
            )
            initial_source_hash = hashlib.sha256(initial_source.encode("utf-8")).hexdigest()
            if (
                initial_terminal.get("artifact_type") != "q3_official_api_cell"
                or initial_terminal.get("schema_version") != 1
                or initial_terminal.get("provider_id") != provider_id
                or initial_terminal.get("provider_configuration_sha256")
                != provider_configuration_hash
                or not isinstance(initial_response, Mapping)
                or initial_terminal.get("source_sha256") != initial_source_hash
                or terminal.get("initial_source_sha256") != initial_source_hash
            ):
                raise OfficialAnalysisContractError(
                    f"formal repair initial-source pairing differs: {terminal_path}"
                )
        else:
            source = str((terminal.get("response") or {}).get("code") or "")
            source_hash = str(terminal.get("source_sha256") or "")
            repairs_used = 0
            stage_row = one_shot_rows[key]
        if (
            isinstance(repairs_used, bool)
            or not isinstance(repairs_used, int)
            or not 0 <= repairs_used <= 2
            or source_hash != hashlib.sha256(source.encode("utf-8")).hexdigest()
            or candidate.get("source_sha256") != source_hash
            or confirmation.get("source_sha256") != source_hash
            or stage_row.get("terminal_file_sha256") != terminal_hash
        ):
            raise OfficialAnalysisContractError(f"formal source/stage binding differs: {terminal_path}")
        report = terminal.get("diagnostic_report")
        if (
            not isinstance(report, Mapping)
            or report.get("endpoint") != "diagnostic"
            or candidate.get("diagnostic_report_sha256") != _stable_hash(report)
        ):
            raise OfficialAnalysisContractError(f"formal diagnostic binding differs: {terminal_path}")
        diagnostic_layers = _diagnostic_layer_projection(
            report,
            source_sha256=source_hash,
            label=str(terminal_path),
        )
        diagnostic_passed = type(report.get("passed")) is bool and report.get("passed") is True
        block_id = candidate.get("block_id")
        if (
            not isinstance(block_id, str)
            or not block_id
            or candidate.get("diagnostic_passed") is not diagnostic_passed
            or confirmation.get("block_id") != block_id
            or confirmation_stage_row.get("block_id") != block_id
            or stage_row.get("block_id") != block_id
            or confirmation.get("oracle_family") != candidate.get("oracle_family")
            or confirmation.get("custodian_release_sha256") != release_sha256
            or confirmation_stage_row.get("confirmation_claim_key")
            != confirmation.get("confirmation_claim_key")
        ):
            raise OfficialAnalysisContractError(
                f"formal candidate identity/outcome binding differs: {cell_dir}"
            )
        for field, expected_value in (
            ("diagnostic_passed", diagnostic_passed),
            ("confirmation_passed", confirmation.get("confirmation_passed") is True),
            (
                "all_required_endpoints_passed",
                diagnostic_passed and confirmation.get("confirmation_passed") is True,
            ),
        ):
            if confirmation_stage_row.get(field) is not expected_value or confirmation.get(
                field
            ) is not expected_value:
                raise OfficialAnalysisContractError(
                    f"formal confirmation outcome differs: {cell_dir}: {field}"
                )
        claim_key = confirmation.get("confirmation_claim_key")
        claim_hash = confirmation.get("confirmation_claim_sha256")
        expected_claim_key = _stable_hash(
            {
                "source_sha256": source_hash,
                "task_id": task_id,
                "oracle_family": str(candidate.get("oracle_family")),
                "confirmation_protocol_sha256": expected_confirmation_protocol,
            }
        )
        if (
            not isinstance(claim_key, str)
            or not _is_sha256(claim_key)
            or claim_key != expected_claim_key
        ):
            raise OfficialAnalysisContractError(f"formal confirmation claim key is invalid: {cell_dir}")
        if claim_key not in claim_cache:
            claim_cache[claim_key] = _validate_self_hashed_artifact(
                root / "confirmation_claims" / claim_key / "claim.json",
                artifact_type="q3_official_api_formal_confirmation_claim",
                hash_field="claim_sha256",
            )
        claim = claim_cache[claim_key]
        candidate_bindings = claim.get("candidate_bindings")
        expected_claim_binding = {
            "provider_id": provider_id,
            "provider_configuration_sha256": provider_configuration_hash,
            "arm": arm,
            "block_id": block_id,
            "task_id": task_id,
            "replicate": replicate,
            "terminal_sha256": terminal_hash,
        }
        if (
            claim.get("claim_sha256") != claim_hash
            or claim.get("source_sha256") != source_hash
            or claim.get("task_id") != task_id
            or claim.get("oracle_family") != candidate.get("oracle_family")
            or claim.get("confirmation_protocol_sha256")
            != expected_confirmation_protocol
            or claim.get("confirmation_bindings") != expected_confirmation_bindings
            or claim.get("confirmation_passed") is not confirmation.get("confirmation_passed")
            or not isinstance(candidate_bindings, list)
            or expected_claim_binding not in candidate_bindings
        ):
            raise OfficialAnalysisContractError(f"formal confirmation claim binding differs: {cell_dir}")
        metrics, attempts = _attempt_metrics(
            cell_dir,
            arm=arm,
            repairs_used=repairs_used,
            provider_id=provider_id,
        )
        logical_calls_by_provider[provider_id] += int(metrics["logical_generation_calls"])
        all_attempts.extend(attempts)
        usable = bool(source) and (
            arm == "contract_bounded_repair" or terminal.get("usable_terminal_record") is True
        )
        cells.append(
            {
                "task_id": task_id,
                "provider_id": provider_id,
                "replicate": replicate,
                "arm": arm,
                "scheduled_first_arm": order_groups[(task_id, provider_id, replicate)][0],
                "terminal_record_present": True,
                "usable_terminal_record": usable,
                "diagnostic_passed": diagnostic_passed,
                "confirmation_passed": confirmation.get("confirmation_passed") is True,
                "terminal_source_sha256": source_hash,
                "diagnostic_source_sha256": str(report.get("source_sha256") or ""),
                "confirmation_source_sha256": str(confirmation.get("source_sha256") or ""),
                "diagnostic_layers": diagnostic_layers,
                "semantic_full_match": None,
                "semantic_dimension_mean": None,
                "repairs_used": repairs_used,
                **metrics,
            }
        )

    request_accounting = _validate_token_ledger(
        artifacts["token_ledger"],
        all_attempts,
        logical_calls_by_provider,
        campaign_root=root,
    )
    amendment_path, amendment = _validate_formal_amendment(campaign)
    formal_identity_gate = _validate_formal_provider_identity_gate(
        root=root,
        gate=artifacts["provider_identity_gate"],
        ledger=artifacts["token_ledger"],
        campaign=campaign,
        provider_rows=provider_rows,
        amendment_path=amendment_path,
        amendment=amendment,
    )
    attempt_identity = _attempt_identity_projection(
        all_attempts,
        campaign_root=root,
    )
    identity_by_provider = _provider_identity_diagnostics(
        attempt_identity,
        frozen_requested_models={
            provider_id: str(provider_rows[provider_id]["requested_model"])
            for provider_id in PROVIDERS
        },
    )
    campaign_evidence = {
        "artifact_type": "q3_official_api_analysis_campaign_evidence",
        "schema_version": 1,
        "campaign_manifest_file_sha256": _sha256_file(root / "campaign_manifest.json"),
        "campaign_manifest_sha256": campaign["campaign_manifest_sha256"],
        "generation_stage_file_sha256": _sha256_file(root / "generation_stage.json"),
        "campaign_deviations_file_sha256": _sha256_file(
            root / "campaign_deviations.json"
        ),
        "campaign_deviations_sha256": artifacts["campaign_deviations"][
            "deviations_sha256"
        ],
        "deviations": {
            "deviation_count": artifacts["campaign_deviations"]["deviation_count"],
            "rows": artifacts["campaign_deviations"]["deviations"],
            "interruption_interval_count": artifacts["campaign_deviations"][
                "interruption_interval_count"
            ],
            "interruption_intervals": artifacts["campaign_deviations"][
                "interruption_intervals"
            ],
        },
        "terminal_index_file_sha256": _sha256_file(root / "terminal_candidate_index.json"),
        "terminal_index_sha256": terminal_index["terminal_index_sha256"],
        "confirmation_stage_file_sha256": _sha256_file(root / "confirmation_stage.json"),
        "token_ledger_file_sha256": _sha256_file(root / "token_ledger.json"),
        "token_ledger_sha256": artifacts["token_ledger"]["token_ledger_sha256"],
        "token_ledger_attempt_identity_sha256": _stable_hash(
            artifacts["token_ledger"]["attempts"]
        ),
        "provider_identity_gate_file_sha256": _sha256_file(
            root / "provider_identity_gate.json"
        ),
        "provider_identity_gate": formal_identity_gate,
        "campaign_completion_file_sha256": _sha256_file(root / "campaign_completion.json"),
        "evidence_manifest_file_sha256": _sha256_file(root / "evidence_manifest.json"),
        "request_accounting": request_accounting,
        "attempt_identity_projection_count": len(attempt_identity),
        "attempt_identity_projection": attempt_identity,
        "provider_identity": identity_by_provider,
        "formal_provenance": provenance,
    }
    payload: dict[str, Any] = {
        "artifact_type": "q3_official_api_analysis_input",
        "schema_version": 1,
        "bindings": dict(frozen.bindings),
        "campaign_evidence": campaign_evidence,
        "semantic_review_evidence": {"status": "not_evaluated"},
        "cells": cells,
    }
    payload["analysis_input_sha256"] = _stable_hash(payload)
    return payload


def validate_analysis_input(
    payload: Mapping[str, Any], contract: FrozenContract
) -> list[AnalysisCell]:
    """Validate a complete 720-row normalized ITT table."""

    if payload.get("artifact_type") != "q3_official_api_analysis_input":
        raise OfficialAnalysisContractError("analysis input artifact_type differs")
    if payload.get("schema_version") != 1:
        raise OfficialAnalysisContractError("analysis input schema_version differs")
    claimed_input_hash = payload.get("analysis_input_sha256")
    projection = {
        key: value for key, value in payload.items() if key != "analysis_input_sha256"
    }
    if (
        not isinstance(claimed_input_hash, str)
        or not _is_sha256(claimed_input_hash)
        or claimed_input_hash != _stable_hash(projection)
    ):
        raise OfficialAnalysisContractError("analysis input self-hash is missing or invalid")
    if payload.get("bindings") != dict(contract.bindings):
        raise OfficialAnalysisContractError("analysis input frozen bindings differ")
    campaign_evidence = payload.get("campaign_evidence")
    if campaign_evidence is not None and (
        not isinstance(campaign_evidence, Mapping)
        or campaign_evidence.get("artifact_type")
        != "q3_official_api_analysis_campaign_evidence"
        or campaign_evidence.get("schema_version") != 1
        or not isinstance(campaign_evidence.get("request_accounting"), Mapping)
        or not isinstance(campaign_evidence.get("provider_identity"), Mapping)
        or not isinstance(campaign_evidence.get("formal_provenance"), Mapping)
    ):
        raise OfficialAnalysisContractError("analysis input campaign-evidence binding differs")
    if isinstance(campaign_evidence, Mapping):
        _campaign_provider_identity_gate(campaign_evidence)
    raw_cells = payload.get("cells")
    if not isinstance(raw_cells, list):
        raise OfficialAnalysisContractError("analysis input cells must be a list")

    cells: list[AnalysisCell] = []
    observed: set[tuple[str, str, int, str]] = set()
    arm_rank = {arm: index for index, arm in enumerate(ARMS)}
    for index, raw in enumerate(raw_cells, start=1):
        if not isinstance(raw, Mapping):
            raise OfficialAnalysisContractError(f"analysis cell {index} must be an object")
        task_id = raw.get("task_id")
        provider_id = raw.get("provider_id")
        replicate = raw.get("replicate")
        arm = raw.get("arm")
        scheduled_first_arm = raw.get("scheduled_first_arm")
        if not isinstance(task_id, str) or task_id not in contract.task_categories:
            raise OfficialAnalysisContractError(f"analysis cell {index} has an invalid task_id")
        if not isinstance(provider_id, str) or provider_id not in PROVIDERS:
            raise OfficialAnalysisContractError(f"analysis cell {index} has an invalid provider_id")
        if isinstance(replicate, bool) or not isinstance(replicate, int) or replicate not in REPLICATES:
            raise OfficialAnalysisContractError(f"analysis cell {index} has an invalid replicate")
        if not isinstance(arm, str) or arm not in ARMS:
            raise OfficialAnalysisContractError(f"analysis cell {index} has an invalid arm")
        if scheduled_first_arm not in ARMS[:2]:
            raise OfficialAnalysisContractError(
                f"analysis cell {index} has an invalid scheduled_first_arm"
            )
        key = (task_id, provider_id, replicate, arm)
        cell_id = f"{task_id}|{provider_id}|r{replicate:02d}|{arm}"
        if key in observed:
            raise OfficialAnalysisContractError(f"duplicate analysis cell: {cell_id}")
        observed.add(key)
        terminal_present = _optional_bool(raw, "terminal_record_present", cell_id=cell_id)
        usable = _optional_bool(raw, "usable_terminal_record", cell_id=cell_id)
        diagnostic = _optional_bool(raw, "diagnostic_passed", cell_id=cell_id)
        confirmation = _optional_bool(raw, "confirmation_passed", cell_id=cell_id)
        semantic = _optional_bool(raw, "semantic_full_match", cell_id=cell_id)
        diagnostic_layers = _optional_diagnostic_layers(raw, cell_id=cell_id)
        repairs = _optional_nonnegative_int(
            raw,
            "repairs_used",
            cell_id=cell_id,
            maximum=2,
        )
        if arm != "contract_bounded_repair" and repairs not in (None, 0):
            raise OfficialAnalysisContractError(
                f"{cell_id}: one-shot cells cannot report repairs_used > 0"
            )
        cells.append(
            AnalysisCell(
                task_id=task_id,
                provider_id=provider_id,
                replicate=replicate,
                arm=arm,
                scheduled_first_arm=str(scheduled_first_arm),
                terminal_record_present=terminal_present is True,
                usable_terminal_record=usable is True,
                diagnostic_passed=diagnostic is True,
                confirmation_passed=confirmation is True,
                terminal_source_sha256=_optional_hash(
                    raw, "terminal_source_sha256", cell_id=cell_id
                ),
                diagnostic_source_sha256=_optional_hash(
                    raw, "diagnostic_source_sha256", cell_id=cell_id
                ),
                confirmation_source_sha256=_optional_hash(
                    raw, "confirmation_source_sha256", cell_id=cell_id
                ),
                diagnostic_layers=diagnostic_layers,
                semantic_full_match=semantic,
                semantic_dimension_mean=_optional_nonnegative_number(
                    raw,
                    "semantic_dimension_mean",
                    cell_id=cell_id,
                    maximum=1.0,
                ),
                repairs_used=repairs,
                generation_elapsed_sec=_optional_nonnegative_number(
                    raw, "generation_elapsed_sec", cell_id=cell_id
                ),
                input_tokens=_optional_nonnegative_int(
                    raw, "input_tokens", cell_id=cell_id
                ),
                output_tokens=_optional_nonnegative_int(
                    raw, "output_tokens", cell_id=cell_id
                ),
                total_tokens=_optional_nonnegative_int(
                    raw, "total_tokens", cell_id=cell_id
                ),
                logical_generation_calls=_optional_nonnegative_int(
                    raw, "logical_generation_calls", cell_id=cell_id
                ),
                physical_http_attempts=_optional_nonnegative_int(
                    raw, "physical_http_attempts", cell_id=cell_id
                ),
            )
        )

    expected = {
        (task_id, provider_id, replicate, arm)
        for task_id in contract.task_ids
        for provider_id in PROVIDERS
        for replicate in REPLICATES
        for arm in ARMS
    }
    if observed != expected:
        missing = sorted(expected - observed)[:5]
        unexpected = sorted(observed - expected)[:5]
        raise OfficialAnalysisContractError(
            "analysis input does not enumerate the exact 720-cell design; "
            f"missing examples={missing!r}, unexpected examples={unexpected!r}"
        )
    if len(cells) != contract.planned_cell_count:
        raise OfficialAnalysisContractError("analysis input cell count differs from the frozen design")
    layer_coverage = [cell.diagnostic_layers is not None for cell in cells]
    if any(layer_coverage) and not all(layer_coverage):
        raise OfficialAnalysisContractError(
            "analysis input diagnostic-layer coverage must be complete or absent"
        )
    if campaign_evidence is not None and not all(layer_coverage):
        raise OfficialAnalysisContractError(
            "campaign-derived analysis cells require diagnostic-layer projections"
        )
    for cell in cells:
        cell_id = f"{cell.task_id}|{cell.provider_id}|r{cell.replicate:02d}|{cell.arm}"
        if (
            cell.total_tokens is not None
            and cell.input_tokens is not None
            and cell.output_tokens is not None
            and cell.total_tokens < cell.input_tokens + cell.output_tokens
        ):
            raise OfficialAnalysisContractError(
                f"{cell_id}: total_tokens is smaller than its token components"
            )
        if (
            cell.logical_generation_calls is not None
            and cell.physical_http_attempts is not None
            and cell.physical_http_attempts < cell.logical_generation_calls
        ):
            raise OfficialAnalysisContractError(
                f"{cell_id}: physical_http_attempts is smaller than logical_generation_calls"
            )
        if (
            cell.arm == "contract_bounded_repair"
            and cell.repairs_used is not None
            and cell.logical_generation_calls is not None
            and cell.repairs_used != cell.logical_generation_calls
        ):
            raise OfficialAnalysisContractError(
                f"{cell_id}: repair logical-call count differs from repairs_used"
            )
        if cell.diagnostic_layers is not None:
            layers = cell.diagnostic_layers
            if layers["diagnostic_source_bound"] is not cell.diagnostic_binding_valid:
                raise OfficialAnalysisContractError(
                    f"{cell_id}: diagnostic source-binding layer differs"
                )
            expected_runtime_pass = bool(
                cell.diagnostic_passed and cell.diagnostic_binding_valid
            )
            if layers["generic_diagnostic_runtime_passed"] is not expected_runtime_pass:
                raise OfficialAnalysisContractError(
                    f"{cell_id}: generic diagnostic-runtime layer differs"
                )
            if expected_runtime_pass and not all(layers.values()):
                raise OfficialAnalysisContractError(
                    f"{cell_id}: passing diagnostic has incomplete layer outcomes"
                )
            if not layers["runtime_attempted"] and any(
                layers[check_id] for check_id in DIAGNOSTIC_RUNTIME_CHECK_IDS
            ):
                raise OfficialAnalysisContractError(
                    f"{cell_id}: unattempted diagnostic has passing runtime checks"
                )
    for task_id in contract.task_ids:
        for provider_id in PROVIDERS:
            first_by_replicate: dict[int, str] = {}
            for replicate in REPLICATES:
                values = {
                    cell.scheduled_first_arm
                    for cell in cells
                    if cell.task_id == task_id
                    and cell.provider_id == provider_id
                    and cell.replicate == replicate
                }
                if len(values) != 1:
                    raise OfficialAnalysisContractError(
                        "scheduled first-arm binding differs within a task/provider/replicate block"
                    )
                first_by_replicate[replicate] = values.pop()
            if set(first_by_replicate.values()) != set(ARMS[:2]):
                raise OfficialAnalysisContractError(
                    f"one-shot order is not counterbalanced: {task_id}|{provider_id}"
                )
    cells.sort(
        key=lambda cell: (
            cell.task_id.casefold(),
            PROVIDERS.index(cell.provider_id),
            cell.replicate,
            arm_rank[cell.arm],
        )
    )
    return cells


def _percentile(values: Sequence[float], probability: float) -> float:
    if not values:
        raise ValueError("percentile requires at least one value")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


@lru_cache(maxsize=2)
def _task_cluster_draws(
    task_count: int, draw_count: int, seed: int
) -> tuple[tuple[int, ...], ...]:
    generator = random.Random(seed)
    return tuple(
        tuple(generator.randrange(task_count) for _ in range(task_count))
        for _ in range(draw_count)
    )


def _task_cluster_summary(
    *,
    comparison_id: str,
    direction: str,
    first_arm: str,
    second_arm: str,
    task_numerators: Sequence[int],
    cells_per_task_arm: int,
    draws: Sequence[Sequence[int]],
) -> dict[str, Any]:
    task_count = len(task_numerators)
    point = sum(task_numerators) / (task_count * cells_per_task_arm)
    bootstrap = [
        sum(task_numerators[index] for index in sampled)
        / (task_count * cells_per_task_arm)
        for sampled in draws
    ]
    alpha = (1.0 - CONFIDENCE_LEVEL) / 2.0
    interval = [_percentile(bootstrap, alpha), _percentile(bootstrap, 1.0 - alpha)]
    return {
        "comparison_id": comparison_id,
        "direction": direction,
        "first_arm": first_arm,
        "second_arm": second_arm,
        "effect": point,
        "effect_percentage_points": round(point * 100.0, 2),
        "task_cluster_percentile_95_ci": interval,
        "task_cluster_percentile_95_ci_percentage_points": [
            round(value * 100.0, 2) for value in interval
        ],
        "bootstrap": {
            "cluster": "task",
            "draws": BOOTSTRAP_DRAWS,
            "method": "paired_task_cluster_percentile",
            "seed": BOOTSTRAP_SEED,
        },
        "equal_task_weight": 1.0 / task_count,
        "cells_per_task_arm": cells_per_task_arm,
    }


def _comparison_summary(
    *,
    comparison_id: str,
    task_numerators: Sequence[int],
    cells_per_task_arm: int,
    draws: Sequence[Sequence[int]],
) -> dict[str, Any]:
    first_arm, second_arm = COMPARISON_ARMS[comparison_id]
    return _task_cluster_summary(
        comparison_id=comparison_id,
        direction=f"{second_arm}_minus_{first_arm}",
        first_arm=first_arm,
        second_arm=second_arm,
        task_numerators=task_numerators,
        cells_per_task_arm=cells_per_task_arm,
        draws=draws,
    )


def _paired_sign_flip(task_numerators: Sequence[int]) -> dict[str, Any]:
    """Monte Carlo paired task sign flip with a predeclared plus-one convention."""

    observed_sum = abs(sum(task_numerators))
    generator = random.Random(SIGN_FLIP_SEED)
    extreme = 0
    task_count = len(task_numerators)
    for _ in range(SIGN_FLIP_DRAWS):
        bits = generator.getrandbits(task_count)
        signed_sum = 0
        for index, value in enumerate(task_numerators):
            signed_sum += value if bits & (1 << index) else -value
        if abs(signed_sum) >= observed_sum:
            extreme += 1
    return {
        "role": "descriptive_sensitivity",
        "cluster": "task",
        "two_sided": True,
        "draws": SIGN_FLIP_DRAWS,
        "seed": SIGN_FLIP_SEED,
        "extreme_draws": extreme,
        "p_value": (extreme + 1) / (SIGN_FLIP_DRAWS + 1),
        "monte_carlo_convention": "plus_one_in_numerator_and_denominator",
    }


def _holm_adjust(p_values: Mapping[str, float]) -> dict[str, float]:
    ordered = sorted(p_values.items(), key=lambda item: (item[1], item[0]))
    adjusted: dict[str, float] = {}
    running = 0.0
    total = len(ordered)
    for index, (comparison_id, value) in enumerate(ordered):
        running = max(running, min(1.0, (total - index) * value))
        adjusted[comparison_id] = running
    return adjusted


def _rate_summary(values: Sequence[int]) -> dict[str, Any]:
    successes = sum(values)
    denominator = len(values)
    rate = successes / denominator
    return {
        "successes": successes,
        "denominator": denominator,
        "rate": rate,
        "percentage": round(rate * 100.0, 1),
    }


def _numeric_summary(values: Sequence[float], planned: int, *, include_total: bool) -> dict[str, Any]:
    result: dict[str, Any] = {
        "observed": len(values),
        "planned": planned,
        "coverage": len(values) / planned,
    }
    if not values:
        return result
    ordered = sorted(values)
    result.update(
        {
            "median": statistics.median(ordered),
            "iqr": [_percentile(ordered, 0.25), _percentile(ordered, 0.75)],
            "p95": _percentile(ordered, 0.95),
        }
    )
    if include_total:
        result["total"] = sum(ordered)
    return result


def _process_bucket(cells: Sequence[AnalysisCell]) -> dict[str, Any]:
    planned = len(cells)
    return {
        "generation_elapsed_sec": _numeric_summary(
            [
                cell.generation_elapsed_sec
                for cell in cells
                if cell.generation_elapsed_sec is not None
            ],
            planned,
            include_total=False,
        ),
        "input_tokens": _numeric_summary(
            [float(cell.input_tokens) for cell in cells if cell.input_tokens is not None],
            planned,
            include_total=True,
        ),
        "output_tokens": _numeric_summary(
            [float(cell.output_tokens) for cell in cells if cell.output_tokens is not None],
            planned,
            include_total=True,
        ),
        "total_tokens": _numeric_summary(
            [float(cell.total_tokens) for cell in cells if cell.total_tokens is not None],
            planned,
            include_total=True,
        ),
        "logical_generation_calls": _numeric_summary(
            [
                float(cell.logical_generation_calls)
                for cell in cells
                if cell.logical_generation_calls is not None
            ],
            planned,
            include_total=True,
        ),
        "physical_http_attempts": _numeric_summary(
            [
                float(cell.physical_http_attempts)
                for cell in cells
                if cell.physical_http_attempts is not None
            ],
            planned,
            include_total=True,
        ),
        "repairs_used": _numeric_summary(
            [float(cell.repairs_used) for cell in cells if cell.repairs_used is not None],
            planned,
            include_total=True,
        ),
    }


def _process_summaries(cells: Sequence[AnalysisCell]) -> dict[str, Any]:
    return {
        "metric_scope": (
            "Generation metrics are incremental physical work attributed once: one-shot calls "
            "to their one-shot arm and repair calls to the bounded-repair arm."
        ),
        "overall": _process_bucket(cells),
        "by_arm": {
            arm: _process_bucket([cell for cell in cells if cell.arm == arm]) for arm in ARMS
        },
        "by_provider": {
            provider_id: _process_bucket(
                [cell for cell in cells if cell.provider_id == provider_id]
            )
            for provider_id in PROVIDERS
        },
        "by_provider_and_arm": {
            provider_id: {
                arm: _process_bucket(
                    [
                        cell
                        for cell in cells
                        if cell.provider_id == provider_id and cell.arm == arm
                    ]
                )
                for arm in ARMS
            }
            for provider_id in PROVIDERS
        },
    }


def _diagnostic_layer_summaries(cells: Sequence[AnalysisCell]) -> dict[str, Any]:
    if not cells or all(cell.diagnostic_layers is None for cell in cells):
        return {
            "status": "not_available_in_normalized_table",
            "planned_cells": len(cells),
            "observed_layer_projections": 0,
            "reason": (
                "The normalized table does not retain campaign-derived diagnostic layers."
            ),
        }
    if any(cell.diagnostic_layers is None for cell in cells):
        raise OfficialAnalysisContractError(
            "diagnostic-layer reporting requires complete cell coverage"
        )

    def layer_value(cell: AnalysisCell, layer_id: str) -> int:
        layers = cell.diagnostic_layers
        if layers is None:
            raise OfficialAnalysisContractError("diagnostic layer projection is missing")
        return int(layers[layer_id])

    return {
        "status": "available_from_validated_terminal_diagnostic_reports",
        "planned_cells": len(cells),
        "observed_layer_projections": len(cells),
        "missing_or_not_run_counted_as_failures": True,
        "source_binding_required_for_layer_pass": True,
        "by_layer": {
            layer_id: {
                "overall": _rate_summary(
                    [layer_value(cell, layer_id) for cell in cells]
                ),
                "by_arm": {
                    arm: _rate_summary(
                        [
                            layer_value(cell, layer_id)
                            for cell in cells
                            if cell.arm == arm
                        ]
                    )
                    for arm in ARMS
                },
                "by_provider_and_arm": {
                    provider_id: {
                        arm: _rate_summary(
                            [
                                layer_value(cell, layer_id)
                                for cell in cells
                                if cell.provider_id == provider_id and cell.arm == arm
                            ]
                        )
                        for arm in ARMS
                    }
                    for provider_id in PROVIDERS
                },
            }
            for layer_id in DIAGNOSTIC_LAYER_IDS
        },
    }


def _transition_bucket(values: Sequence[tuple[int, int]]) -> dict[str, Any]:
    transition_ids = (
        "fail_to_fail",
        "fail_to_pass",
        "pass_to_fail",
        "pass_to_pass",
    )
    counts = {transition_id: 0 for transition_id in transition_ids}
    for initial, final in values:
        initial_label = "pass" if initial else "fail"
        final_label = "pass" if final else "fail"
        counts[f"{initial_label}_to_{final_label}"] += 1
    paired_cells = len(values)
    initial_failures = counts["fail_to_fail"] + counts["fail_to_pass"]
    return {
        "paired_cells": paired_cells,
        "counts": counts,
        "rates": {
            transition_id: counts[transition_id] / paired_cells
            for transition_id in transition_ids
        },
        "percentages": {
            transition_id: round(counts[transition_id] / paired_cells * 100.0, 1)
            for transition_id in transition_ids
        },
        "initial_passes": counts["pass_to_fail"] + counts["pass_to_pass"],
        "final_passes": counts["fail_to_pass"] + counts["pass_to_pass"],
        "net_pass_gain": counts["fail_to_pass"] - counts["pass_to_fail"],
        "initial_failures": initial_failures,
        "recovered_among_initial_failures": counts["fail_to_pass"],
        "recovery_rate_among_initial_failures": (
            counts["fail_to_pass"] / initial_failures if initial_failures else None
        ),
    }


def _repair_transition_summaries(
    cells: Sequence[AnalysisCell],
    endpoint_getters: Mapping[str, Any],
) -> dict[str, Any]:
    by_key = {cell.key: cell for cell in cells}
    contract_cells = [cell for cell in cells if cell.arm == "contract_one_shot"]

    def paired_values(getter: Any, provider_id: str | None) -> list[tuple[int, int]]:
        values: list[tuple[int, int]] = []
        for initial in contract_cells:
            if provider_id is not None and initial.provider_id != provider_id:
                continue
            final = by_key[
                (
                    initial.task_id,
                    initial.provider_id,
                    initial.replicate,
                    "contract_bounded_repair",
                )
            ]
            values.append((int(getter(initial)), int(getter(final))))
        return values

    binary_transitions = {
        endpoint: {
            "overall": _transition_bucket(paired_values(getter, None)),
            "by_provider": {
                provider_id: _transition_bucket(
                    paired_values(getter, provider_id)
                )
                for provider_id in PROVIDERS
            },
        }
        for endpoint, getter in endpoint_getters.items()
    }
    if all(cell.diagnostic_layers is None for cell in cells):
        layer_transitions: dict[str, Any] = {
            "status": "not_available_in_normalized_table"
        }
    else:
        def layer_getter(layer_id: str) -> Any:
            def get_layer(cell: AnalysisCell) -> int:
                layers = cell.diagnostic_layers
                if layers is None:
                    raise OfficialAnalysisContractError(
                        "repair layer transition is missing a diagnostic projection"
                    )
                return int(layers[layer_id])

            return get_layer

        layer_transitions = {
            "status": "available_from_validated_terminal_diagnostic_reports",
            "by_layer": {
                layer_id: {
                    "overall": _transition_bucket(
                        paired_values(layer_getter(layer_id), None)
                    ),
                    "by_provider": {
                        provider_id: _transition_bucket(
                            paired_values(layer_getter(layer_id), provider_id)
                        )
                        for provider_id in PROVIDERS
                    },
                }
                for layer_id in DIAGNOSTIC_LAYER_IDS
            },
        }
    return {
        "role": "descriptive_paired_transition_accounting",
        "frozen_estimand_unchanged": True,
        "pairing": (
            "Same task, provider, and replicate; contract one-shot is the initial "
            "state and contract bounded repair is the final state."
        ),
        "binary_endpoints": binary_transitions,
        "diagnostic_layers": layer_transitions,
    }


def _semantic_review_gate(
    payload: Mapping[str, Any], cells: Sequence[AnalysisCell]
) -> dict[str, Any]:
    observed_values = sum(
        cell.semantic_full_match is not None or cell.semantic_dimension_mean is not None
        for cell in cells
    )
    evidence = payload.get("semantic_review_evidence")
    if evidence is None or (
        isinstance(evidence, Mapping) and evidence.get("status") == "not_evaluated"
    ):
        if observed_values:
            raise OfficialAnalysisContractError(
                "semantic outcomes require retained evidence from two independent reviewers"
            )
        return {
            "status": "not_evaluated_no_independent_reviewers",
            "semantic_effectiveness_claim_allowed": False,
            "reason": (
                "Two qualified independent reviewers and retained first-pass forms were not "
                "bound to the analysis input."
            ),
        }
    if not isinstance(evidence, Mapping):
        raise OfficialAnalysisContractError("semantic_review_evidence must be an object or null")
    artifact = evidence.get("artifact")
    artifact_file_sha256 = evidence.get("semantic_review_evidence_file_sha256")
    if (
        evidence.get("status") != "completed"
        or evidence.get("semantic_rubric_sha256") != FROZEN_SEMANTIC_RUBRIC_FILE_SHA256
        or evidence.get("independent_reviewer_count") != 2
        or evidence.get("independent_first_pass") is not True
        or evidence.get("retained_first_pass_forms") is not True
        or not isinstance(artifact, Mapping)
        or not isinstance(artifact_file_sha256, str)
        or not _is_sha256(artifact_file_sha256)
    ):
        raise OfficialAnalysisContractError(
            "semantic review evidence does not bind two independent retained first-pass reviews"
        )
    try:
        encoded_artifact = (
            json.dumps(
                dict(artifact),
                ensure_ascii=True,
                allow_nan=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise OfficialAnalysisContractError(
            f"semantic review artifact is not strict JSON: {exc}"
        ) from exc
    if hashlib.sha256(encoded_artifact).hexdigest() != artifact_file_sha256:
        raise OfficialAnalysisContractError("semantic review evidence file hash differs")
    claimed_artifact_hash = artifact.get("semantic_review_sha256")
    artifact_projection = {
        key: value for key, value in artifact.items() if key != "semantic_review_sha256"
    }
    if (
        claimed_artifact_hash != _stable_hash(artifact_projection)
        or evidence.get("semantic_review_sha256") != claimed_artifact_hash
    ):
        raise OfficialAnalysisContractError("semantic review artifact self-hash differs")

    chain = artifact.get("retained_review_chain")
    bindings = artifact.get("bindings")
    if not isinstance(chain, Mapping) or not isinstance(bindings, Mapping):
        raise OfficialAnalysisContractError("semantic review retained chain is missing")
    commitments = chain.get("reviewer_commitments")
    forms = chain.get("first_pass_forms")
    commitment_file_hashes = bindings.get("reviewer_commitment_file_sha256s")
    form_file_hashes = bindings.get("first_pass_form_file_sha256s")
    if (
        not isinstance(commitments, list)
        or len(commitments) != 2
        or not all(isinstance(value, Mapping) for value in commitments)
        or not isinstance(forms, list)
        or len(forms) != 2
        or not all(isinstance(value, Mapping) for value in forms)
        or not isinstance(commitment_file_hashes, list)
        or len(commitment_file_hashes) != 2
        or not isinstance(form_file_hashes, list)
        or len(form_file_hashes) != 2
    ):
        raise OfficialAnalysisContractError("semantic review retained forms are incomplete")
    try:
        from tools import paper_q3_blinded_review as blinded_review

        rebuilt = blinded_review.build_semantic_review_evidence(
            packet=chain["packet"],
            mapping=chain["private_mapping"],
            commitment_1=commitments[0],
            commitment_2=commitments[1],
            form_1=forms[0],
            form_2=forms[1],
            adjudication=chain["adjudication"],
            packet_file_sha256=str(bindings["packet_file_sha256"]),
            mapping_file_sha256=str(bindings["private_mapping_file_sha256"]),
            commitment_file_sha256s=(
                str(commitment_file_hashes[0]),
                str(commitment_file_hashes[1]),
            ),
            form_file_sha256s=(str(form_file_hashes[0]), str(form_file_hashes[1])),
            adjudication_file_sha256=str(bindings["adjudication_file_sha256"]),
            expected_cell_count=len(cells),
            expected_rubric_file_sha256=FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        )
    except (KeyError, TypeError, blinded_review.BlindedReviewError) as exc:
        raise OfficialAnalysisContractError(
            f"semantic review chain cannot be independently reconstructed: {exc}"
        ) from exc
    if dict(artifact) != rebuilt:
        raise OfficialAnalysisContractError(
            "semantic review artifact differs from its retained review chain"
        )

    outcome_by_key: dict[tuple[str, str, int, str], Mapping[str, Any]] = {}
    outcomes = artifact.get("analysis_cell_outcomes")
    adjudicated = artifact.get("adjudicated_items")
    if not isinstance(outcomes, list) or not isinstance(adjudicated, list):
        raise OfficialAnalysisContractError("semantic review derived outcomes are missing")
    item_scores = {
        str(row.get("item_id")): dict(row.get("scores") or {})
        for row in adjudicated
        if isinstance(row, Mapping)
    }
    for row in outcomes:
        if not isinstance(row, Mapping):
            raise OfficialAnalysisContractError("semantic review contains a non-object outcome")
        replicate = row.get("replicate")
        key = (
            str(row.get("task_id")),
            str(row.get("provider_id")),
            int(replicate) if type(replicate) is int else -1,
            str(row.get("arm")),
        )
        if key in outcome_by_key:
            raise OfficialAnalysisContractError("semantic review contains a duplicate cell")
        outcome_by_key[key] = row
    dimension_scores_by_cell: dict[tuple[str, str, int, str], dict[str, int]] = {}
    for cell in cells:
        row = outcome_by_key.get(cell.key)
        if row is None:
            raise OfficialAnalysisContractError("semantic review does not cover every formal cell")
        item_id = str(row.get("item_id"))
        scores = item_scores.get(item_id)
        if (
            scores is None
            or row.get("terminal_source_sha256") != cell.terminal_source_sha256
            or row.get("semantic_full_match") is not cell.semantic_full_match
            or float(row.get("semantic_dimension_mean", -1.0))
            != cell.semantic_dimension_mean
        ):
            raise OfficialAnalysisContractError(
                f"semantic review cell binding differs: {cell.key!r}"
            )
        dimension_scores_by_cell[cell.key] = scores
    if set(outcome_by_key) != {cell.key for cell in cells}:
        raise OfficialAnalysisContractError("semantic review cell coverage differs")

    reviewer_commitment_hashes = artifact.get("reviewer_commitment_sha256s")
    return {
        "status": "evaluated_by_two_independent_reviewers",
        "semantic_effectiveness_claim_allowed": True,
        "independent_reviewer_count": 2,
        "semantic_rubric_sha256": FROZEN_SEMANTIC_RUBRIC_FILE_SHA256,
        "reviewer_commitment_sha256s": list(reviewer_commitment_hashes),
        "semantic_review_evidence_file_sha256": artifact_file_sha256,
        "semantic_review_sha256": claimed_artifact_hash,
        "first_pass_agreement": artifact["first_pass_agreement"],
        "coverage": artifact["coverage"],
        "_dimension_scores_by_cell": dimension_scores_by_cell,
    }


def _semantic_summary(
    cells: Sequence[AnalysisCell],
    review_gate: Mapping[str, Any],
    task_ids: Sequence[str],
) -> dict[str, Any]:
    if review_gate.get("semantic_effectiveness_claim_allowed") is not True:
        return dict(review_gate)
    raw_dimension_scores = review_gate.get("_dimension_scores_by_cell")
    if not isinstance(raw_dimension_scores, Mapping):
        raise OfficialAnalysisContractError("semantic review dimension scores are missing")
    dimension_ids = sorted(
        {
            dimension
            for scores in raw_dimension_scores.values()
            if isinstance(scores, Mapping)
            for dimension in scores
        },
        key=str.casefold,
    )
    by_arm: dict[str, Any] = {}
    for arm in ARMS:
        selected = [cell for cell in cells if cell.arm == arm]
        reviewed = [cell for cell in selected if cell.semantic_full_match is not None]
        dimension_values = [
            cell.semantic_dimension_mean
            for cell in selected
            if cell.semantic_dimension_mean is not None
        ]
        by_arm[arm] = {
            "reviewed": len(reviewed),
            "planned": len(selected),
            "review_coverage": len(reviewed) / len(selected),
            "full_matches": sum(cell.semantic_full_match is True for cell in reviewed),
            "full_match_rate_among_reviewed": (
                sum(cell.semantic_full_match is True for cell in reviewed) / len(reviewed)
                if reviewed
                else None
            ),
            "dimension_mean_observed": len(dimension_values),
            "semantic_dimension_mean": (
                statistics.fmean(dimension_values) if dimension_values else None
            ),
            "adjudicated_dimension_score_distributions": {
                dimension: {
                    str(score): sum(
                        int(raw_dimension_scores[cell.key][dimension]) == score
                        for cell in selected
                    )
                    for score in (0, 1, 2)
                }
                for dimension in dimension_ids
            },
        }
    by_key = {cell.key: cell for cell in cells}
    draws = _task_cluster_draws(len(task_ids), BOOTSTRAP_DRAWS, BOOTSTRAP_SEED)
    arm_differences: dict[str, Any] = {}
    for comparison_id, (first_arm, second_arm) in COMPARISON_ARMS.items():
        full_match_numerators = [
            sum(
                int(by_key[(task_id, provider_id, replicate, second_arm)].semantic_full_match)
                - int(by_key[(task_id, provider_id, replicate, first_arm)].semantic_full_match)
                for provider_id in PROVIDERS
                for replicate in REPLICATES
            )
            for task_id in task_ids
        ]
        dimension_mean_numerators = [
            sum(
                float(
                    by_key[(task_id, provider_id, replicate, second_arm)].semantic_dimension_mean
                )
                - float(
                    by_key[(task_id, provider_id, replicate, first_arm)].semantic_dimension_mean
                )
                for provider_id in PROVIDERS
                for replicate in REPLICATES
            )
            for task_id in task_ids
        ]
        arm_differences[comparison_id] = {
            "semantic_full_match": _comparison_summary(
                comparison_id=comparison_id,
                task_numerators=full_match_numerators,
                cells_per_task_arm=len(PROVIDERS) * len(REPLICATES),
                draws=draws,
            ),
            "semantic_dimension_mean": _comparison_summary(
                comparison_id=comparison_id,
                task_numerators=dimension_mean_numerators,
                cells_per_task_arm=len(PROVIDERS) * len(REPLICATES),
                draws=draws,
            ),
        }
    public_gate = {
        key: value for key, value in review_gate.items() if not key.startswith("_")
    }
    return {
        **public_gate,
        "missing_reviews_are_not_imputed_as_failures": True,
        "by_arm": by_arm,
        "arm_differences_with_task_cluster_intervals": arm_differences,
    }


def _repair_recovery(cells: Sequence[AnalysisCell]) -> dict[str, Any]:
    by_key = {cell.key: cell for cell in cells}

    def summarize(provider_id: str | None) -> dict[str, Any]:
        eligible = 0
        recovered = 0
        for cell in cells:
            if cell.arm != "contract_one_shot" or (
                provider_id is not None and cell.provider_id != provider_id
            ):
                continue
            if cell.diagnostic_itt:
                continue
            eligible += 1
            repair = by_key[
                (cell.task_id, cell.provider_id, cell.replicate, "contract_bounded_repair")
            ]
            recovered += repair.all_required_endpoints_passed
        return {
            "eligible_contract_one_shot_diagnostic_failures": eligible,
            "recovered_both_endpoints": recovered,
            "recovery_rate": recovered / eligible if eligible else None,
            "recovery_percentage": round(recovered / eligible * 100.0, 1)
            if eligible
            else None,
        }

    return {
        "role": "descriptive_post_generation_conditioning",
        "conditioning_event": "contract_one_shot_failed_diagnostic_endpoint_under_itt",
        "overall": summarize(None),
        "by_provider": {provider_id: summarize(provider_id) for provider_id in PROVIDERS},
    }


def _order_stratified_summary(
    cells: Sequence[AnalysisCell],
    task_ids: Sequence[str],
    draws: Sequence[Sequence[int]],
) -> dict[str, Any]:
    by_key = {cell.key: cell for cell in cells}
    comparison_id = SECONDARY_COMPARISONS[0]
    first_arm, second_arm = COMPARISON_ARMS[comparison_id]
    stratum_numerators: dict[str, list[int]] = {arm: [] for arm in ARMS[:2]}
    for task_id in task_ids:
        for scheduled_first in ARMS[:2]:
            numerator = 0
            for provider_id in PROVIDERS:
                matching = [
                    replicate
                    for replicate in REPLICATES
                    if by_key[(task_id, provider_id, replicate, first_arm)].scheduled_first_arm
                    == scheduled_first
                ]
                if len(matching) != 1:
                    raise OfficialAnalysisContractError(
                        "scheduled order stratum does not identify exactly one replicate"
                    )
                replicate = matching[0]
                numerator += (
                    by_key[(task_id, provider_id, replicate, second_arm)].all_required_endpoints_passed
                    - by_key[(task_id, provider_id, replicate, first_arm)].all_required_endpoints_passed
                )
            stratum_numerators[scheduled_first].append(numerator)

    strata = {
        scheduled_first: _comparison_summary(
            comparison_id=comparison_id,
            task_numerators=numerators,
            cells_per_task_arm=len(PROVIDERS),
            draws=draws,
        )
        for scheduled_first, numerators in stratum_numerators.items()
    }
    interaction_numerators = [
        stratum_numerators["interface_one_shot"][index]
        - stratum_numerators["contract_one_shot"][index]
        for index in range(len(task_ids))
    ]
    interaction = _task_cluster_summary(
        comparison_id="interface_first_minus_contract_first_order_stratum_effect",
        direction="interface_first_effect_minus_contract_first_effect",
        first_arm="contract_one_shot_scheduled_first",
        second_arm="interface_one_shot_scheduled_first",
        task_numerators=interaction_numerators,
        cells_per_task_arm=len(PROVIDERS),
        draws=draws,
    )
    return {
        "role": "descriptive_internal_validity_check",
        "comparison_id": comparison_id,
        "by_scheduled_first_arm": strata,
        "order_stratum_effect_difference": interaction,
    }


def _descriptive_subgroups(
    cells: Sequence[AnalysisCell],
    contract: FrozenContract,
) -> dict[str, Any]:
    by_key = {cell.key: cell for cell in cells}

    def summarize(mapping: Mapping[str, str]) -> dict[str, Any]:
        groups: dict[str, list[str]] = {}
        for task_id in contract.task_ids:
            groups.setdefault(mapping[task_id], []).append(task_id)
        result: dict[str, Any] = {}
        for group_id in sorted(groups, key=str.casefold):
            task_ids = sorted(groups[group_id], key=str.casefold)
            draws = _task_cluster_draws(
                len(task_ids),
                BOOTSTRAP_DRAWS,
                BOOTSTRAP_SEED,
            )
            arm_values = {
                arm: [
                    by_key[(task_id, provider_id, replicate, arm)].all_required_endpoints_passed
                    for task_id in task_ids
                    for provider_id in PROVIDERS
                    for replicate in REPLICATES
                ]
                for arm in ARMS
            }
            comparisons: dict[str, Any] = {}
            for comparison_id, (first_arm, second_arm) in COMPARISON_ARMS.items():
                numerators = [
                    sum(
                        by_key[
                            (task_id, provider_id, replicate, second_arm)
                        ].all_required_endpoints_passed
                        - by_key[
                            (task_id, provider_id, replicate, first_arm)
                        ].all_required_endpoints_passed
                        for provider_id in PROVIDERS
                        for replicate in REPLICATES
                    )
                    for task_id in task_ids
                ]
                comparisons[comparison_id] = _comparison_summary(
                    comparison_id=comparison_id,
                    task_numerators=numerators,
                    cells_per_task_arm=len(PROVIDERS) * len(REPLICATES),
                    draws=draws,
                )
            result[group_id] = {
                "task_count": len(task_ids),
                "task_ids": task_ids,
                "by_arm": {
                    arm: _rate_summary(values) for arm, values in arm_values.items()
                },
                "comparisons": comparisons,
            }
        return result

    return {
        "role": "descriptive_no_multiplicity_adjusted_claim",
        "by_task_category": summarize(contract.task_categories),
        "by_oracle_family": summarize(contract.task_oracle_families),
    }


def _technical_input_projection(payload: Mapping[str, Any]) -> dict[str, Any]:
    projection = {
        key: value
        for key, value in payload.items()
        if key not in {"analysis_input_sha256", "semantic_review_evidence"}
    }
    cells = projection.get("cells")
    if not isinstance(cells, list):
        return projection
    normalized_cells: list[Any] = []
    for raw in cells:
        if not isinstance(raw, Mapping):
            normalized_cells.append(raw)
            continue
        row = dict(raw)
        row["semantic_full_match"] = None
        row["semantic_dimension_mean"] = None
        normalized_cells.append(row)
    projection["cells"] = normalized_cells
    return projection


def _verify_campaign_origin(
    payload: Mapping[str, Any],
    *,
    campaign_root: Path,
    contract: FrozenContract,
) -> None:
    rebuilt = build_analysis_input_from_campaign(campaign_root, contract=contract)
    if _stable_hash(_technical_input_projection(payload)) != _stable_hash(
        _technical_input_projection(rebuilt)
    ):
        raise OfficialAnalysisContractError(
            "analysis input does not match the revalidated formal campaign root"
        )


def analyze_official_study(
    payload: Mapping[str, Any],
    *,
    contract: FrozenContract | None = None,
    verified_campaign_root: Path | None = None,
) -> dict[str, Any]:
    """Produce the deterministic preregistered report from a normalized table."""

    frozen = contract or load_frozen_contract()
    cells = validate_analysis_input(payload, frozen)
    campaign_evidence = payload.get("campaign_evidence")
    identity_gate = (
        _campaign_provider_identity_gate(campaign_evidence)
        if isinstance(campaign_evidence, Mapping)
        else {
            "gate": "attempt_response_model_and_system_fingerprint_continuity",
            "status": "not_available_without_campaign_evidence",
            "confirmatory_identity_eligible": False,
            "identity_interrupted": False,
            "interrupted_providers": [],
            "by_provider": {},
        }
    )
    campaign_root_revalidated = verified_campaign_root is not None
    if verified_campaign_root is not None:
        _verify_campaign_origin(
            payload,
            campaign_root=Path(verified_campaign_root),
            contract=frozen,
        )
    campaign_verified = bool(
        campaign_root_revalidated
        and identity_gate["confirmatory_identity_eligible"]
    )
    semantic_gate = _semantic_review_gate(payload, cells)
    by_key = {cell.key: cell for cell in cells}
    endpoint_getters = {
        "all_required_endpoints_passed": lambda cell: cell.all_required_endpoints_passed,
        "usable_terminal_record": lambda cell: cell.usable_itt,
        "diagnostic_passed": lambda cell: cell.diagnostic_itt,
        "confirmation_passed": lambda cell: cell.confirmation_itt,
    }
    binary_outcomes: dict[str, Any] = {}
    for endpoint, getter in endpoint_getters.items():
        binary_outcomes[endpoint] = {
            "analysis_population": "intention_to_treat",
            "by_arm": {
                arm: _rate_summary([getter(cell) for cell in cells if cell.arm == arm])
                for arm in ARMS
            },
            "by_provider_and_arm": {
                provider_id: {
                    arm: _rate_summary(
                        [
                            getter(cell)
                            for cell in cells
                            if cell.provider_id == provider_id and cell.arm == arm
                        ]
                    )
                    for arm in ARMS
                }
                for provider_id in PROVIDERS
            },
        }

    task_numerators: dict[str, list[int]] = {
        comparison_id: [] for comparison_id in COMPARISON_ARMS
    }
    provider_numerators: dict[str, dict[str, list[int]]] = {
        provider_id: {comparison_id: [] for comparison_id in COMPARISON_ARMS}
        for provider_id in PROVIDERS
    }
    task_contributions: list[dict[str, Any]] = []
    for task_id in frozen.task_ids:
        arm_successes = {
            arm: sum(
                by_key[(task_id, provider_id, replicate, arm)].all_required_endpoints_passed
                for provider_id in PROVIDERS
                for replicate in REPLICATES
            )
            for arm in ARMS
        }
        comparison_values: dict[str, float] = {}
        provider_values: dict[str, dict[str, float]] = {provider_id: {} for provider_id in PROVIDERS}
        for comparison_id, (first_arm, second_arm) in COMPARISON_ARMS.items():
            numerator = arm_successes[second_arm] - arm_successes[first_arm]
            task_numerators[comparison_id].append(numerator)
            comparison_values[comparison_id] = numerator / (len(PROVIDERS) * len(REPLICATES))
            for provider_id in PROVIDERS:
                provider_numerator = sum(
                    by_key[(task_id, provider_id, replicate, second_arm)].all_required_endpoints_passed
                    - by_key[(task_id, provider_id, replicate, first_arm)].all_required_endpoints_passed
                    for replicate in REPLICATES
                )
                provider_numerators[provider_id][comparison_id].append(provider_numerator)
                provider_values[provider_id][comparison_id] = provider_numerator / len(REPLICATES)
        task_contributions.append(
            {
                "task_id": task_id,
                "category": frozen.task_categories[task_id],
                "arm_rates": {
                    arm: arm_successes[arm] / (len(PROVIDERS) * len(REPLICATES))
                    for arm in ARMS
                },
                "comparisons": comparison_values,
                "provider_stratified_comparisons": provider_values,
            }
        )

    cluster_draws = _task_cluster_draws(
        len(frozen.task_ids),
        BOOTSTRAP_DRAWS,
        BOOTSTRAP_SEED,
    )
    comparisons = {
        comparison_id: _comparison_summary(
            comparison_id=comparison_id,
            task_numerators=numerators,
            cells_per_task_arm=len(PROVIDERS) * len(REPLICATES),
            draws=cluster_draws,
        )
        for comparison_id, numerators in task_numerators.items()
    }
    provider_stratified = {
        provider_id: {
            comparison_id: _comparison_summary(
                comparison_id=comparison_id,
                task_numerators=numerators,
                cells_per_task_arm=len(REPLICATES),
                draws=cluster_draws,
            )
            for comparison_id, numerators in provider_numerators[provider_id].items()
        }
        for provider_id in PROVIDERS
    }

    primary = comparisons[PRIMARY_COMPARISON]
    primary_rule_met = bool(
        primary["effect"] > 0.0
        and primary["task_cluster_percentile_95_ci"][0] > 0.0
    )
    primary_sign_flip = _paired_sign_flip(task_numerators[PRIMARY_COMPARISON])
    if primary_rule_met:
        raw_secondary = {
            comparison_id: _paired_sign_flip(task_numerators[comparison_id])["p_value"]
            for comparison_id in SECONDARY_COMPARISONS
        }
        adjusted = _holm_adjust(raw_secondary)
        secondary_family = {
            "status": "evaluated_after_primary_gate_opened",
            "familywise_alpha": FAMILYWISE_ALPHA,
            "method": "Holm",
            "comparisons": {
                comparison_id: {
                    "raw_sign_flip_p_value": raw_secondary[comparison_id],
                    "holm_adjusted_p_value": adjusted[comparison_id],
                    "reject_at_familywise_alpha_0_05": adjusted[comparison_id]
                    <= FAMILYWISE_ALPHA,
                }
                for comparison_id in SECONDARY_COMPARISONS
            },
        }
    else:
        secondary_family = {
            "status": "not_evaluated_primary_gate_closed",
            "familywise_alpha": FAMILYWISE_ALPHA,
            "method": "Holm",
            "comparisons": {
                comparison_id: {
                    "raw_sign_flip_p_value": None,
                    "holm_adjusted_p_value": None,
                    "reject_at_familywise_alpha_0_05": False,
                }
                for comparison_id in SECONDARY_COMPARISONS
            },
        }

    negative_providers = [
        provider_id
        for provider_id in PROVIDERS
        if provider_stratified[provider_id][PRIMARY_COMPARISON]["effect"] < 0.0
    ]
    terminal_present = sum(cell.terminal_record_present for cell in cells)
    invalid_diagnostic_bindings = sum(
        cell.diagnostic_passed and not cell.diagnostic_binding_valid for cell in cells
    )
    invalid_confirmation_bindings = sum(
        cell.confirmation_passed and not cell.confirmation_binding_valid for cell in cells
    )
    report: dict[str, Any] = {
        "artifact_type": (
            "q3_official_api_confirmatory_analysis"
            if campaign_verified
            else "q3_official_api_nonconfirmatory_table_analysis"
        ),
        "schema_version": 1,
        "status": (
            "deterministic_campaign_analysis_complete"
            if campaign_verified
            else "nonconfirmatory_normalized_table_analysis_complete"
        ),
        "bindings": dict(frozen.bindings),
        "analysis_input_sha256": payload.get("analysis_input_sha256") or _stable_hash(payload),
        "confirmatory_campaign_integrity_bound": campaign_verified,
        "campaign_root_revalidated": campaign_root_revalidated,
        "provider_identity_gate": identity_gate,
        "campaign_evidence": dict(campaign_evidence)
        if isinstance(campaign_evidence, Mapping)
        else None,
        "design": {
            "task_clusters": len(frozen.task_ids),
            "providers": list(PROVIDERS),
            "replicates_per_task_provider": len(REPLICATES),
            "arms": list(ARMS),
            "planned_policy_cells": frozen.planned_cell_count,
            "task_is_cluster_unit": True,
        },
        "intention_to_treat": {
            "scheduled_cells": len(cells),
            "terminal_records_present": terminal_present,
            "missing_terminal_records_counted_as_failures": len(cells) - terminal_present,
            "claimed_diagnostic_passes_with_invalid_source_binding_counted_as_failures": (
                invalid_diagnostic_bindings
            ),
            "claimed_confirmation_passes_with_invalid_source_binding_counted_as_failures": (
                invalid_confirmation_bindings
            ),
            "binary_missingness_rule": "only an exactly true, source-bound endpoint passes",
        },
        "binary_outcomes": binary_outcomes,
        "comparisons": comparisons,
        "primary_decision": {
            "comparison_id": PRIMARY_COMPARISON,
            "claim_status": (
                "confirmatory"
                if campaign_verified
                else "descriptive_nonconfirmatory"
            ),
            "point_estimate_positive": primary["effect"] > 0.0,
            "bootstrap_interval_lower_bound_positive": (
                primary["task_cluster_percentile_95_ci"][0] > 0.0
            ),
            "primary_support_rule_met": primary_rule_met,
            "paired_task_sign_flip_sensitivity": primary_sign_flip,
        },
        "multiplicity": {
            "gate": "primary support rule before two secondary arm comparisons",
            "primary_gate_opened": primary_rule_met,
            "secondary_family": secondary_family,
        },
        "provider_stratified_comparisons": provider_stratified,
        "provider_stratified_direction_check": {
            "negative_provider_point_estimates": negative_providers,
            "heterogeneous_direction_warning_required": bool(
                primary_rule_met and negative_providers
            ),
            "interpretation": (
                "A supported pooled effect with a negative provider estimate must not be "
                "described as a generally reliable repair benefit."
            ),
        },
        "diagnostic_layers": _diagnostic_layer_summaries(cells),
        "repair_transitions": _repair_transition_summaries(
            cells,
            endpoint_getters,
        ),
        "repair_recovery": _repair_recovery(cells),
        "scheduled_order": _order_stratified_summary(
            cells,
            frozen.task_ids,
            cluster_draws,
        ),
        "descriptive_subgroups": _descriptive_subgroups(cells, frozen),
        "semantic_review": _semantic_summary(cells, semantic_gate, frozen.task_ids),
        "process_outcomes": _process_summaries(cells),
        "task_contributions": task_contributions,
        "reporting_notes": [
            "Effects target this fixed task corpus and the two frozen provider configurations.",
            "The paired sign-flip analysis is descriptive; the bootstrap interval is primary.",
            (
                "Semantic effectiveness is not evaluated without two independent reviewers "
                "and retained first-pass forms."
            ),
            "No profitability or population-wide model claim is supported by this report.",
            (
                "Confirmatory interpretation requires live revalidation of the complete formal "
                "campaign root and a passing provider-identity continuity gate; a normalized "
                "table alone is descriptive, and an identity-interrupted campaign is rejected "
                "before report construction."
            ),
        ],
    }
    report["report_sha256"] = _stable_hash(report)
    return report


def validate_report_self_hash(report: Mapping[str, Any]) -> None:
    claimed = report.get("report_sha256")
    projection = {key: value for key, value in report.items() if key != "report_sha256"}
    if claimed != _stable_hash(projection):
        raise OfficialAnalysisContractError("analysis report self-hash is invalid")


def write_analysis_input(path: Path, payload: Mapping[str, Any]) -> None:
    claimed = payload.get("analysis_input_sha256")
    projection = {key: value for key, value in payload.items() if key != "analysis_input_sha256"}
    if claimed != _stable_hash(projection):
        raise OfficialAnalysisContractError("analysis input self-hash is invalid")
    destination = Path(path)
    encoded = (
        json.dumps(
            dict(payload),
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    )
    if destination.exists():
        try:
            existing = destination.read_text(encoding="utf-8")
        except OSError as exc:
            raise OfficialAnalysisContractError(
                f"cannot read existing normalized input: {exc}"
            ) from exc
        if existing != encoded:
            raise OfficialAnalysisContractError(
                f"refusing to replace a different normalized analysis input: {destination}"
            )
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(encoded, encoding="utf-8")


def write_report(path: Path, report: Mapping[str, Any]) -> None:
    validate_report_self_hash(report)
    destination = Path(path)
    encoded = (
        json.dumps(
            report,
            ensure_ascii=True,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    )
    if destination.exists():
        try:
            existing = destination.read_text(encoding="utf-8")
        except OSError as exc:
            raise OfficialAnalysisContractError(f"cannot read existing report: {exc}") from exc
        if existing != encoded:
            raise OfficialAnalysisContractError(
                f"refusing to replace a different analysis report: {destination}"
            )
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(encoded, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="normalized 720-cell JSON table")
    source.add_argument(
        "--campaign-root",
        type=Path,
        help="completed formal campaign directory to validate and normalize",
    )
    parser.add_argument(
        "--reviewed-input",
        type=Path,
        help=(
            "semantic-review-enriched normalized input; requires --campaign-root "
            "so its technical projection is rebuilt and revalidated"
        ),
    )
    parser.add_argument("--output", type=Path, required=True, help="self-hashed analysis report")
    parser.add_argument(
        "--normalized-output",
        type=Path,
        help="optional immutable normalized input exported from --campaign-root",
    )
    args = parser.parse_args(argv)

    if args.reviewed_input is not None and args.campaign_root is None:
        parser.error("--reviewed-input requires --campaign-root")

    contract = load_frozen_contract()
    if args.campaign_root is not None:
        technical_payload = build_analysis_input_from_campaign(
            args.campaign_root,
            contract=contract,
        )
        if args.normalized_output is not None:
            write_analysis_input(args.normalized_output, technical_payload)
        payload = (
            _read_json_object(args.reviewed_input)
            if args.reviewed_input is not None
            else technical_payload
        )
    else:
        if args.normalized_output is not None:
            parser.error("--normalized-output is only valid with --campaign-root")
        payload = _read_json_object(args.input)
    report = analyze_official_study(
        payload,
        contract=contract,
        verified_campaign_root=args.campaign_root,
    )
    write_report(args.output, report)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "primary_effect": report["comparisons"][PRIMARY_COMPARISON]["effect"],
                "primary_support_rule_met": report["primary_decision"][
                    "primary_support_rule_met"
                ],
                "report_sha256": report["report_sha256"],
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
