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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence

import httpx


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = "20260720"
MAX_RESPONSE_BODY_BYTES = 2_000_000
DEFAULT_TIMEOUT_SEC = 30
MODEL_ID_MAX_CHARS = 256
AUTHORIZATION_AMENDMENT_ID = "Q3-A002k-post-a002j-credential-rotation-confirmation"
DEFAULT_AUTHORIZATION_AMENDMENT = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002k.json"
)
DEFAULT_PREDECESSOR_AMENDMENT = (
    ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002j.json"
)
PREDECESSOR_AMENDMENT_ID = "Q3-A002j-unsupported-a002i-attestation-audit-correction"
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
    output_name: str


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
        output_name=f"deepseek_official_catalog_{SNAPSHOT_DATE}.json",
    ),
    "qwen_official": ProviderSpec(
        provider_id="qwen_official",
        provider_organization="Alibaba Cloud DashScope",
        official_endpoint="https://dashscope.aliyuncs.com/compatible-mode/v1/models",
        credential_environment_variable="DASHSCOPE_API_KEY",
        selected_request_model="qwen3-coder-plus-2025-09-23",
        output_name=f"qwen_official_catalog_{SNAPSHOT_DATE}.json",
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


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = _strict_json_loads(Path(path).read_bytes())
    except (OSError, UnicodeError, ValueError) as exc:
        raise CatalogSnapshotError(
            f"authorization amendment is not strict JSON: {type(exc).__name__}"
        ) from None
    if not isinstance(payload, dict):
        raise CatalogSnapshotError("authorization amendment must be a JSON object")
    return payload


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
    claimed = payload.get("amendment_sha256")
    projection = {
        key: value for key, value in payload.items() if key != "amendment_sha256"
    }
    authorization = payload.get("authorization_scope")
    gate = payload.get("execution_freeze_gate")
    observability = payload.get("observability_at_freeze")
    confirmation = payload.get("post_a002j_user_confirmation")
    amends = payload.get("amends")
    predecessor_binding = (
        amends.get("official_api_amendment_002j")
        if isinstance(amends, Mapping)
        else None
    )
    predecessor_payload = _read_json_object(predecessor_path)
    predecessor_claimed = predecessor_payload.get("amendment_sha256")
    predecessor_projection = {
        key: value
        for key, value in predecessor_payload.items()
        if key != "amendment_sha256"
    }
    if (
        payload.get("artifact_type") != "q3_official_api_protocol_amendment"
        or payload.get("schema_version") != 1
        or payload.get("amendment_id") != AUTHORIZATION_AMENDMENT_ID
        or not isinstance(claimed, str)
        or claimed != _stable_hash(projection)
        or predecessor_payload.get("artifact_type")
        != "q3_official_api_protocol_amendment"
        or predecessor_payload.get("schema_version") != 1
        or predecessor_payload.get("amendment_id") != PREDECESSOR_AMENDMENT_ID
        or not isinstance(predecessor_claimed, str)
        or predecessor_claimed != _stable_hash(predecessor_projection)
        or not isinstance(predecessor_binding, Mapping)
        or predecessor_binding.get("path")
        != paths.predecessor_amendment_public_path
        or predecessor_binding.get("file_sha256") != _sha256_file(predecessor_path)
        or predecessor_binding.get("self_sha256") != predecessor_claimed
        or predecessor_binding.get("preserved_byte_for_byte") is not True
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
        or not isinstance(authorization, Mapping)
        or authorization.get("authenticated_catalog_observation_calls_allowed") is not True
        or authorization.get("new_excluded_pilot_generation_authorized_by_this_artifact") is not False
        or authorization.get("formal_generation_authorized") is not False
        or authorization.get("schedule_creation_authorized") is not False
        or not isinstance(gate, Mapping)
        or gate.get("formal_model_generation_allowed") is not False
        or gate.get("schedule_creation_allowed") is not False
        or gate.get("ready_for_schedule") is not False
        or not isinstance(observability, Mapping)
        or observability.get("formal_official_api_generation_attempt_count_observed_in_workspace") != 0
        or observability.get("formal_schedule_exists") is not False
        or observability.get("q3_a003_exists") is not False
    ):
        raise CatalogSnapshotError("A002i does not authorize this catalog observation")
    recorded_at_utc = str(payload.get("recorded_at_utc") or "")
    recorded_at = _parse_utc(recorded_at_utc, label="A002k recorded_at_utc")
    return CatalogAuthorization(
        amendment_id=AUTHORIZATION_AMENDMENT_ID,
        amendment_public_path=paths.authorization_amendment_public_path,
        amendment_file_sha256=_sha256_file(amendment_path),
        amendment_self_sha256=claimed,
        recorded_at_utc=recorded_at_utc,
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
        if path.exists():
            raise CatalogSnapshotError(f"catalog artifact appeared during collection: {path}")
        os.replace(temporary, path)
    except BaseException:
        if temporary.exists():
            temporary.unlink()
        raise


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
) -> dict[str, Any]:
    spec = PROVIDERS.get(provider_id)
    if spec is None:
        raise CatalogSnapshotError(f"unsupported provider: {provider_id}")
    output_path = Path(output_path)
    if output_path.exists():
        raise CatalogSnapshotError(f"catalog artifact already exists: {output_path}")
    authorization = authorize_catalog_observation(governance_paths)
    if spec.credential_environment_variable not in environment:
        raise CatalogSnapshotError(
            f"required credential environment variable is unavailable: "
            f"{spec.credential_environment_variable}"
        )
    credential = environment[spec.credential_environment_variable]
    request_started_at_utc = clock()
    request_started = _parse_utc(
        request_started_at_utc,
        label="catalog request_started_at_utc",
    )
    if request_started <= _parse_utc(
        authorization.recorded_at_utc,
        label="A002k recorded_at_utc",
    ):
        raise CatalogSnapshotError("catalog observation does not postdate A002k")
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
    content_type = _header(response.headers, "content-type")
    if not content_type.casefold().startswith("application/json"):
        raise CatalogSnapshotError("catalog response content type is not application/json")
    rows = _model_rows(response.body)
    provider_fields, selected_observed = _provider_observation(spec, rows)
    postflight_authorization = authorize_catalog_observation(governance_paths)
    if postflight_authorization != authorization:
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
        "observation_purpose": "fresh_pre_schedule_revalidation",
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
    payload.update(provider_fields)
    payload["manifest_sha256"] = _stable_hash(payload)
    _write_new_artifact(output_path, payload)
    return payload


def _default_output(provider_id: str) -> Path:
    return ROOT / "paper" / "control_plane" / "provider_manifests" / PROVIDERS[
        provider_id
    ].output_name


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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    output_path = args.output or _default_output(args.provider)
    try:
        payload = collect_catalog(
            provider_id=args.provider,
            output_path=output_path,
            transport=HttpxCatalogTransport(),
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
