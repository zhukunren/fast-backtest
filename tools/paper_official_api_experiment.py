"""Run excluded engineering pilots against explicitly authorized official APIs."""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import math
import os
import re
import stat
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol, Sequence
from urllib.parse import urlsplit

import httpx


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import paper_local_model_experiment as local
from tools import paper_q3_experiment as q3
from tools import paper_runtime_conformance as runtime_conformance


DEFAULT_AMENDMENT = ROOT / "paper" / "control_plane" / "q3_official_api_amendment_002k.json"
DEFAULT_OUTPUT_ROOT = ROOT / "output" / "paper_control_plane" / "q3_official_api_pilots"
PILOT_TASK = {
    "id": "official_api_pilot_ema_8_23_retry_exact",
    "category": "excluded_engineering_pilot",
    "oracle_family": "trend_crossover",
    "request": (
        "Construct a daily strategy using 8-day and 23-day exponential moving averages. "
        "Enter only on an upward crossover, exit only on a downward crossover, and rank "
        "by a finite normalized EMA spread."
    ),
}
PYTHON_FENCE = re.compile(r"\A```python[ \t]*\r?\n(?P<code>[\s\S]*?)\r?\n```\Z", re.IGNORECASE)
ENV_NAME = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*\Z")
SAFE_RESPONSE_HEADERS = {
    "content-type",
    "date",
    "request-id",
    "retry-after",
    "x-request-id",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
}
PROVIDER_REQUEST_ID_HEADERS = ("request-id", "x-request-id")
MAX_PROVIDER_IDENTITY_VALUE_LENGTH = 256
DEFAULT_RETRY_DELAY_SEC = 1.0
MAX_RETRY_AFTER_SEC = 30.0
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
PILOT_ONLY_STATUS = "pending_excluded_pilots"
PILOT_GENERIC_CONFIRMATION_SCOPE = "sacrificial_pilot_generic"
OFFICIAL_PROVIDER_BASE_URLS = {
    "deepseek_official": "https://api.deepseek.com",
    "qwen_official": "https://dashscope.aliyuncs.com/compatible-mode/v1",
}
OFFICIAL_PROVIDER_CREDENTIAL_ENVIRONMENT_VARIABLES = {
    "deepseek_official": "DEEPSEEK_API_KEY",
    "qwen_official": "DASHSCOPE_API_KEY",
}


class OfficialApiContractError(ValueError):
    """Raised when an API experiment input or evidence binding is invalid."""


class RetryableTransportError(RuntimeError):
    """Raised only for network/timeout failures that qualify for one retry."""


@dataclass(frozen=True)
class ProviderConfig:
    provider_id: str
    base_url: str
    model: str
    api_key_env: tuple[str, ...]
    max_tokens: int
    temperature: float
    top_p: float
    timeout_sec: int

    @property
    def identity_payload(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "base_url": self.base_url.rstrip("/"),
            "model": self.model,
            "api_key_env": list(self.api_key_env),
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "timeout_sec": self.timeout_sec,
            "seed_sent_to_provider": False,
        }

    @property
    def identity_sha256(self) -> str:
        return q3._stable_hash(self.identity_payload)


@dataclass(frozen=True)
class HttpResult:
    status_code: int
    headers: Mapping[str, str]
    body: bytes


class ApiTransport(Protocol):
    def post(
        self,
        *,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout_sec: int,
    ) -> HttpResult:
        """Send one non-streaming chat-completions request."""


class HttpxTransport:
    def post(
        self,
        *,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout_sec: int,
    ) -> HttpResult:
        try:
            with httpx.Client(
                timeout=max(1, int(timeout_sec)),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.post(url, headers=dict(headers), json=dict(payload))
        except httpx.TransportError as exc:
            raise RetryableTransportError(str(exc)) from exc
        return HttpResult(
            status_code=int(response.status_code),
            headers={str(key): str(value) for key, value in response.headers.items()},
            body=bytes(response.content),
        )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    _write_bytes_atomic(
        path,
        (json.dumps(dict(value), ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    destination = Path(path)
    _assert_path_components_no_links(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _assert_path_components_no_links(destination)
    temporary = destination.with_name(f".{destination.name}.tmp")
    _assert_path_components_no_links(temporary)
    if os.path.lexists(temporary):
        raise OfficialApiContractError(f"stale temporary evidence file requires audit: {temporary}")
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _assert_path_components_no_links(destination)
        _assert_path_components_no_links(temporary)
        os.replace(temporary, destination)
        _assert_path_components_no_links(destination)
    except BaseException:
        if os.path.lexists(temporary):
            temporary.unlink()
        raise


def _read_json(path: Path) -> dict[str, Any]:
    _assert_path_components_no_links(Path(path))
    try:
        value = _strict_json_loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise OfficialApiContractError(f"invalid JSON artifact: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise OfficialApiContractError(f"JSON artifact must be an object: {path}")
    return value


def _metadata_is_link_or_reparse(metadata: os.stat_result) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & reparse_flag
    )


def _assert_path_components_no_links(path: Path) -> None:
    absolute = Path(os.path.abspath(path))
    parts = absolute.parts
    if not parts:
        raise OfficialApiContractError(f"evidence path is invalid: {path}")
    current = Path(parts[0])
    candidates = [current]
    for part in parts[1:]:
        current = current / part
        candidates.append(current)
    for candidate in candidates:
        try:
            metadata = candidate.lstat()
        except FileNotFoundError:
            break
        except OSError as exc:
            raise OfficialApiContractError(
                f"evidence path component is unavailable: {candidate}: {exc}"
            ) from exc
        if _metadata_is_link_or_reparse(metadata):
            raise OfficialApiContractError(
                f"evidence path is a link or reparse point: {candidate}"
            )


def _evidence_tree_files(root: Path) -> tuple[Path, ...]:
    """Return regular evidence files without following links or reparse points."""
    root = Path(root)
    _assert_path_components_no_links(root)
    try:
        root_metadata = root.lstat()
    except OSError as exc:
        raise OfficialApiContractError(f"evidence root is unavailable: {root}: {exc}") from exc
    if _metadata_is_link_or_reparse(root_metadata):
        raise OfficialApiContractError(
            f"evidence path is a link or reparse point: {root}"
        )
    if not stat.S_ISDIR(root_metadata.st_mode):
        raise OfficialApiContractError(f"evidence root is not a directory: {root}")
    try:
        resolved_root = root.resolve(strict=True)
    except OSError as exc:
        raise OfficialApiContractError(f"evidence root is unavailable: {root}: {exc}") from exc

    files: list[Path] = []
    pending = [root]
    while pending:
        current = pending.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda item: item.name.casefold())
        except OSError as exc:
            raise OfficialApiContractError(
                f"cannot enumerate evidence directory: {current}: {exc}"
            ) from exc
        directories: list[Path] = []
        for path in entries:
            try:
                metadata = path.lstat()
            except OSError as exc:
                raise OfficialApiContractError(
                    f"evidence path is unavailable: {path}: {exc}"
                ) from exc
            if _metadata_is_link_or_reparse(metadata):
                raise OfficialApiContractError(
                    f"evidence path is a link or reparse point: {path}"
                )
            try:
                resolved = path.resolve(strict=True)
                resolved.relative_to(resolved_root)
            except (OSError, ValueError) as exc:
                raise OfficialApiContractError(
                    f"evidence path escapes its root or is unavailable: {path}"
                ) from exc
            if stat.S_ISDIR(metadata.st_mode):
                directories.append(path)
            elif stat.S_ISREG(metadata.st_mode):
                files.append(path)
            else:
                raise OfficialApiContractError(
                    f"evidence path is not a regular file or directory: {path}"
                )
        pending.extend(reversed(directories))
    return tuple(sorted(files, key=lambda item: item.as_posix().casefold()))


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant is forbidden: {value}")


def _strict_json_loads(text: str) -> Any:
    return json.loads(
        text,
        object_pairs_hook=_strict_object,
        parse_constant=_reject_json_constant,
    )


def _validate_transport_retries(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value not in (0, 1):
        raise OfficialApiContractError("transport_retries must be exactly 0 or 1")
    return value


def _validate_provider_endpoint(config: ProviderConfig) -> None:
    expected = OFFICIAL_PROVIDER_BASE_URLS.get(config.provider_id)
    if expected is None:
        raise OfficialApiContractError(f"provider is not in the official endpoint allowlist: {config.provider_id}")
    raw = config.base_url
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise OfficialApiContractError(f"provider base_url is invalid: {exc}") from exc
    if parsed.scheme != "https":
        raise OfficialApiContractError("provider base_url must use https")
    if parsed.username is not None or parsed.password is not None:
        raise OfficialApiContractError("provider base_url must not contain userinfo")
    if parsed.query or parsed.fragment:
        raise OfficialApiContractError("provider base_url must not contain a query or fragment")
    if port is not None:
        raise OfficialApiContractError("provider base_url must not contain an explicit port")
    hostname = (parsed.hostname or "").casefold()
    if not hostname or hostname == "localhost" or hostname.endswith(".localhost"):
        raise OfficialApiContractError("provider base_url host is invalid")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise OfficialApiContractError("provider base_url must not use an IP address")
    expected_parts = urlsplit(expected)
    if hostname != (expected_parts.hostname or "").casefold() or raw != expected:
        raise OfficialApiContractError(
            f"provider base_url differs from the pinned official endpoint for {config.provider_id}"
        )


def _validate_provider_config(config: ProviderConfig) -> None:
    _validate_provider_endpoint(config)
    expected_environment_name = OFFICIAL_PROVIDER_CREDENTIAL_ENVIRONMENT_VARIABLES.get(
        config.provider_id
    )
    if config.api_key_env != (expected_environment_name,):
        raise OfficialApiContractError(
            "provider credential environment variable must be exactly "
            f"{expected_environment_name}: {config.provider_id}"
        )
    if not config.model.strip():
        raise OfficialApiContractError("provider model is empty")
    if not isinstance(config.max_tokens, int) or isinstance(config.max_tokens, bool) or config.max_tokens <= 0:
        raise OfficialApiContractError("provider max_tokens must be a positive integer")
    if not math.isfinite(config.temperature) or not 0.0 <= config.temperature <= 2.0:
        raise OfficialApiContractError("provider temperature is outside [0, 2]")
    if not math.isfinite(config.top_p) or not 0.0 < config.top_p <= 1.0:
        raise OfficialApiContractError("provider top_p is outside (0, 1]")
    if not isinstance(config.timeout_sec, int) or isinstance(config.timeout_sec, bool) or config.timeout_sec <= 0:
        raise OfficialApiContractError("provider timeout_sec must be a positive integer")


def _redact_secret_value(value: Any, secret: str) -> tuple[Any, bool]:
    if isinstance(value, str):
        return _redact_secret_text(value, secret)
    if isinstance(value, bytes):
        return _redact_secret_bytes(value, secret)
    if isinstance(value, Mapping):
        redacted: dict[Any, Any] = {}
        changed = False
        for key, item in value.items():
            safe_key, key_changed = _redact_secret_value(key, secret)
            safe_item, item_changed = _redact_secret_value(item, secret)
            if safe_key in redacted:
                raise OfficialApiContractError("secret redaction created a duplicate evidence key")
            redacted[safe_key] = safe_item
            changed = changed or key_changed or item_changed
        return redacted, changed
    if isinstance(value, list):
        result: list[Any] = []
        changed = False
        for item in value:
            safe_item, item_changed = _redact_secret_value(item, secret)
            result.append(safe_item)
            changed = changed or item_changed
        return result, changed
    if isinstance(value, tuple):
        result, changed = _redact_secret_value(list(value), secret)
        return tuple(result), changed
    return value, False


def _require_secret_absent_from_value(label: str, value: Any, secret: str) -> None:
    _safe, changed = _redact_secret_value(value, secret)
    if changed:
        raise OfficialApiContractError(f"{label} contains the API key")


def parse_python_response(text: str) -> tuple[str, str, str]:
    """Accept raw Python or exactly one complete Python fence, without salvage."""
    raw = str(text or "").strip()
    if not raw:
        return "", "empty_model_response", ""
    if "\x00" in raw:
        return "", "nul_byte_in_model_response", ""
    if "```" not in raw:
        return raw, "", "raw_python"
    match = PYTHON_FENCE.fullmatch(raw)
    if not match:
        return "", "response_must_be_raw_python_or_one_python_fence", ""
    source = match.group("code").strip()
    if not source or "```" in source:
        return "", "python_fence_is_empty_or_nested", ""
    return source, "", "single_python_fence"


def _shared_interface(task: Mapping[str, str]) -> str:
    return f"""Create one complete V1 A-share daily strategy module for this request:

{task['request']}

Return only complete Python source. Raw Python is preferred; exactly one
```python fenced block is also accepted. Do not emit JSON, prose, more than one
code block, or any text before or after the source.

The source must satisfy this exact repository interface:
- Import only these project helpers: from trading.signal_guardrails import finalize_signals, preprocess_ohlcv
- Import the binding exactly as: from strategies.factory import create_strategy_class
- Define STRATEGY_META with name, hypothesis, sort_spec, portfolio_num_j, portfolio_num_i, required_fields, universe_assumption, validation, and expected_market_regimes.
- Use sort_spec=["-score"] and create a finite numeric score column.
- Define a top-level trade_function(df) that returns finalize_signals(df, buy_cond, sell_cond).
- End with exactly: Strategy = create_strategy_class(trade_function=trade_function, strategy_meta=STRATEGY_META)
"""


def build_prompt(task: Mapping[str, str], *, arm: str) -> str:
    if arm not in q3.ONE_SHOT_ARMS:
        raise OfficialApiContractError(f"unsupported one-shot arm: {arm}")
    prompt = _shared_interface(task)
    if arm == "interface_one_shot":
        return prompt
    return prompt + """
Follow this full authoring contract in addition to the shared interface:
- Work on a copy, normalize with preprocess_ohlcv, and preserve every input row and original OHLCV value.
- Sort by stock_code and trade_date before every rolling, shift, ewm, or pct_change calculation.
- Use only current and past information: no negative periods, centered windows, future rows, or next-bar values.
- Do not use filesystem, network, subprocess, database, dynamic-code, configuration, environment, or reflection APIs.
- Do not write standard signal or direction columns directly; use finalize_signals.
- Make buy_cond and sell_cond index-aligned boolean Series and call fillna(False) on both before finalization.
- Handle warm-up values, missing values, and zero denominators explicitly; score must be numeric and finite on rankable rows.
- Keep the implementation concise and deterministic.
"""


def build_repair_prompt(
    task: Mapping[str, str],
    *,
    source: str,
    diagnostics: list[dict[str, str]],
    repair_number: int,
) -> str:
    ordered = sorted(
        (
            {"code": str(item.get("code") or ""), "message": str(item.get("message") or "")}
            for item in diagnostics
        ),
        key=lambda item: (item["code"].casefold(), item["message"].casefold()),
    )
    return (
        _shared_interface(task)
        + """
Apply the full authoring contract: preserve rows and OHLCV; remain prefix-causal;
use no prohibited APIs; sort before temporal operations; finalize aligned
fillna(False) boolean conditions through finalize_signals; and emit a finite
numeric score. Return a complete replacement module, not a patch.
"""
        + f"\nRepair number: {int(repair_number)}\nDiagnostics:\n"
        + json.dumps(ordered, ensure_ascii=True, indent=2, sort_keys=True)
        + "\nPrevious source:\n"
        + source
        + "\n"
    )


def load_api_amendment(path: Path = DEFAULT_AMENDMENT, *, require_frozen: bool = False) -> dict[str, Any]:
    payload = _read_json(path)
    if payload.get("artifact_type") != "q3_official_api_protocol_amendment":
        raise OfficialApiContractError("unexpected official API amendment artifact_type")
    if payload.get("schema_version") != 1:
        raise OfficialApiContractError("unsupported official API amendment schema_version")
    claimed = str(payload.get("amendment_sha256") or "")
    projection = {key: value for key, value in payload.items() if key != "amendment_sha256"}
    if claimed != q3._stable_hash(projection):
        raise OfficialApiContractError("official API amendment self-hash is invalid")
    authorization = payload.get("authorization_scope")
    if not isinstance(authorization, Mapping) or authorization.get("official_api_calls_authorized") is not True:
        raise OfficialApiContractError("official API calls are not authorized by the amendment")
    if require_frozen:
        gate = payload.get("execution_freeze_gate")
        if (
            payload.get("status") != "frozen_for_execution"
            or not isinstance(gate, Mapping)
            or gate.get("formal_model_generation_allowed") is not True
            or gate.get("blocking_fields") != []
        ):
            raise OfficialApiContractError("official API amendment is not frozen for formal execution")
    return payload


def provider_config(amendment: Mapping[str, Any], provider_id: str) -> ProviderConfig:
    providers = amendment.get("providers")
    if not isinstance(providers, list):
        raise OfficialApiContractError("official API provider list is missing")
    matches = [row for row in providers if isinstance(row, Mapping) and row.get("provider_id") == provider_id]
    if len(matches) != 1:
        raise OfficialApiContractError(f"provider id is not uniquely configured: {provider_id}")
    row = matches[0]
    environment_names = row.get("api_key_env")
    if not isinstance(environment_names, list) or len(environment_names) != 1:
        raise OfficialApiContractError(
            "provider API key environment variable must contain exactly one name"
        )
    if not isinstance(environment_names[0], str) or not ENV_NAME.fullmatch(environment_names[0]):
        raise OfficialApiContractError("provider API key environment variable is invalid")
    config = ProviderConfig(
        provider_id=str(row["provider_id"]),
        base_url=str(row["base_url"]),
        model=str(row["model"]),
        api_key_env=(str(environment_names[0]),),
        max_tokens=int(row["max_tokens"]),
        temperature=float(row["temperature"]),
        top_p=float(row["top_p"]),
        timeout_sec=int(row["timeout_sec"]),
    )
    _validate_provider_config(config)
    return config


def load_api_key(
    config: ProviderConfig,
    *,
    environment: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    _validate_provider_config(config)
    name = config.api_key_env[0]
    source = os.environ if environment is None else environment
    value = source.get(name)
    if value and value.strip():
        return value.strip(), name
    raise OfficialApiContractError(
        f"configured API key environment variable is unavailable: {name}"
    )


def _request_payload(config: ProviderConfig, prompt: str) -> dict[str, Any]:
    return {
        "model": config.model,
        "messages": [
            {
                "role": "system",
                "content": "You are a precise Python strategy-module author. Return only the requested source module.",
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": config.temperature,
        "top_p": config.top_p,
        "max_tokens": config.max_tokens,
        "stream": False,
    }


def _normalize_optional_provider_identity(
    value: object,
    *,
    field_name: str,
) -> tuple[str | None, str]:
    if value is None:
        return None, ""
    if not isinstance(value, str):
        return None, f"{field_name} must be a string or null"
    if not value:
        return None, f"{field_name} must not be empty when present"
    if len(value) > MAX_PROVIDER_IDENTITY_VALUE_LENGTH:
        return None, (
            f"{field_name} exceeds {MAX_PROVIDER_IDENTITY_VALUE_LENGTH} characters"
        )
    if any(not 0x20 <= ord(character) <= 0x7E for character in value):
        return None, f"{field_name} must contain only printable ASCII"
    return value, ""


def _system_fingerprint(payload: Mapping[str, Any]) -> tuple[str | None, str]:
    return _normalize_optional_provider_identity(
        payload.get("system_fingerprint"),
        field_name="system_fingerprint",
    )


def _provider_request_ids(
    headers: Mapping[str, Any],
) -> tuple[dict[str, str | None], list[str]]:
    values: dict[str, str | None] = {}
    errors: list[str] = []
    for header_name in PROVIDER_REQUEST_ID_HEADERS:
        normalized, error = _normalize_optional_provider_identity(
            headers.get(header_name),
            field_name=f"response header {header_name}",
        )
        values[header_name] = normalized
        if error:
            errors.append(error)
    return values, errors


def _validated_retained_response_headers(
    headers: Mapping[str, Any],
    *,
    path: Path,
) -> dict[str, str]:
    validated: dict[str, str] = {}
    for key, value in headers.items():
        if key != key.casefold() or key not in SAFE_RESPONSE_HEADERS:
            raise OfficialApiContractError(
                f"retained response header name is not allowed: {path}: {key!r}"
            )
        if not isinstance(value, str):
            raise OfficialApiContractError(
                f"retained response header value is not a string: {path}: {key!r}"
            )
        validated[key] = value
    return validated


def _response_content(body: bytes) -> tuple[str, dict[str, Any], str]:
    try:
        payload = _strict_json_loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        return "", {}, f"invalid_response_json: {exc}"
    if not isinstance(payload, dict):
        return "", {}, "response_json_is_not_an_object"
    _fingerprint, fingerprint_error = _system_fingerprint(payload)
    if fingerprint_error:
        return "", payload, f"invalid_response_system_fingerprint: {fingerprint_error}"
    response_id = payload.get("id")
    if not isinstance(response_id, str) or not response_id.strip():
        return "", payload, "response_id_is_missing"
    response_model = payload.get("model")
    if not isinstance(response_model, str) or not response_model.strip():
        return "", payload, "response_model_is_missing"
    _usage, usage_errors = _normalize_usage(payload.get("usage"))
    if usage_errors:
        return "", payload, "invalid_response_usage: " + "; ".join(usage_errors)
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], Mapping):
        return "", payload, "response_must_contain_exactly_one_choice"
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        return "", payload, "response_finish_reason_must_be_stop"
    message = choice.get("message")
    if not isinstance(message, Mapping) or message.get("role") != "assistant":
        return "", payload, "response_message_role_must_be_assistant"
    if message.get("refusal") not in (None, ""):
        return "", payload, "response_contains_refusal"
    if message.get("tool_calls") not in (None, []):
        return "", payload, "response_contains_tool_calls"
    content = message.get("content") if isinstance(message, Mapping) else None
    if not isinstance(content, str) or not content.strip():
        return "", payload, "response_message_content_is_missing"
    return content, payload, ""


def _normalize_usage(value: object) -> tuple[dict[str, int], list[str]]:
    usage = value if isinstance(value, Mapping) else {}
    normalized: dict[str, int] = {}
    errors: list[str] = []
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        item = usage.get(key)
        if not isinstance(item, int) or isinstance(item, bool) or item < 0:
            errors.append(f"usage.{key} is missing or not a nonnegative integer")
        else:
            normalized[key] = item
    if not errors and normalized["total_tokens"] < (
        normalized["prompt_tokens"] + normalized["completion_tokens"]
    ):
        errors.append("usage.total_tokens is smaller than the component sum")
    return normalized, errors


def _safe_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {
        str(key).casefold(): str(value)
        for key, value in headers.items()
        if str(key).casefold() in SAFE_RESPONSE_HEADERS
    }


def _redact_secret_bytes(data: bytes, secret: str) -> tuple[bytes, bool]:
    secret_bytes = secret.encode("utf-8")
    if not secret_bytes or secret_bytes not in data:
        return data, False
    return data.replace(secret_bytes, b"[REDACTED_API_KEY]"), True


def _redact_secret_text(value: object, secret: str) -> tuple[str, bool]:
    text = str(value)
    if not secret or secret not in text:
        return text, False
    return text.replace(secret, "[REDACTED_API_KEY]"), True


def _assert_secret_absent(root: Path, secret: str) -> None:
    _assert_secret_absent_files(_evidence_tree_files(root), secret)


def _assert_secret_absent_files(paths: Sequence[Path], secret: str) -> None:
    needle = secret.encode("utf-8")
    if not needle:
        raise OfficialApiContractError("API key is empty")
    for path in sorted(paths, key=lambda item: item.as_posix().casefold()):
        if needle in path.read_bytes():
            raise OfficialApiContractError(f"API key leaked into evidence artifact: {path}")


def _failed_report(message: str, source: str = "") -> dict[str, Any]:
    report = local._failed_runtime_report(message, source=source)
    report["input_error"] = {"type": "OfficialApiResponseError", "message": message}
    return report


def _runtime_report_binding_errors(
    report: Mapping[str, Any],
    *,
    source_hash: str,
    endpoint: str,
) -> list[str]:
    """Validate report identity and require the full oracle schema for a pass."""
    errors: list[str] = []
    if report.get("artifact_type") != "paper_strategy_runtime_conformance":
        errors.append("runtime report artifact_type differs")
    if report.get("schema_version") != runtime_conformance.SCHEMA_VERSION:
        errors.append("runtime report schema_version differs")
    if str(report.get("source_sha256") or "") != source_hash:
        errors.append("runtime report source hash differs")
    if report.get("endpoint") != endpoint:
        errors.append(f"runtime report endpoint is not {endpoint}")
    passed = report.get("passed")
    endpoint_passed = report.get("endpoint_passed")
    if type(passed) is not bool:
        errors.append("runtime report passed is not boolean")
    if type(endpoint_passed) is not bool or endpoint_passed is not passed:
        errors.append("runtime report endpoint_passed is not the bound boolean outcome")
    static = report.get("static")
    runtime = report.get("runtime")
    if not isinstance(static, Mapping):
        errors.append("runtime report static section is missing")
    if not isinstance(runtime, Mapping):
        errors.append("runtime report runtime section is missing")
        return errors
    if runtime.get("endpoint") != endpoint:
        errors.append(f"runtime section endpoint is not {endpoint}")
    if type(runtime.get("passed")) is not bool:
        errors.append("runtime section passed is not boolean")
    if type(runtime.get("endpoint_passed")) is not bool:
        errors.append("runtime section endpoint_passed is not boolean")
    if passed is not True:
        return errors
    if static.get("accepted") is not True:
        errors.append("passing runtime report was not statically accepted")
    if runtime.get("passed") is not True or runtime.get("endpoint_passed") is not True:
        errors.append("passing runtime report has a failing runtime outcome")
    checks = runtime.get("checks")
    if not isinstance(checks, Mapping):
        errors.append("passing runtime report checks are missing")
    else:
        for name in runtime_conformance.CHECK_NAMES:
            check = checks.get(name)
            if not isinstance(check, Mapping) or check.get("passed") is not True:
                errors.append(f"passing runtime report check is absent or false: {name}")
    endpoints = runtime.get("endpoints")
    selected = endpoints.get(endpoint) if isinstance(endpoints, Mapping) else None
    if not isinstance(selected, Mapping) or selected.get("passed") is not True:
        errors.append("passing runtime report selected endpoint is absent or false")
    else:
        endpoint_checks = selected.get("checks")
        if not isinstance(endpoint_checks, Mapping):
            errors.append("passing runtime report endpoint checks are missing")
        else:
            for name in runtime_conformance.ENDPOINT_CHECK_NAMES:
                check = endpoint_checks.get(name)
                if not isinstance(check, Mapping) or check.get("passed") is not True:
                    errors.append(f"passing endpoint check is absent or false: {name}")
    return errors


def run_api_attempt(
    *,
    attempt_dir: Path,
    prompt: str,
    request_seed: int,
    config: ProviderConfig,
    api_key: str,
    api_key_env_used: str,
    transport: ApiTransport,
    evaluator: Callable[[str], dict[str, Any]] = runtime_conformance.evaluate_source,
) -> dict[str, Any]:
    if not api_key.strip():
        raise OfficialApiContractError("API key is empty")
    _validate_provider_config(config)
    if api_key_env_used not in config.api_key_env or not ENV_NAME.fullmatch(api_key_env_used):
        raise OfficialApiContractError("API key environment binding is invalid")
    payload = _request_payload(config, prompt)
    sanitized_request = {
        "artifact_type": "q3_official_api_request",
        "schema_version": 1,
        "provider_configuration": config.identity_payload,
        "api_key_env_used": api_key_env_used,
        "request_seed_not_sent": int(request_seed),
        "payload": payload,
    }
    _require_secret_absent_from_value("attempt path", str(attempt_dir), api_key)
    _require_secret_absent_from_value("request evidence", sanitized_request, api_key)
    _assert_path_components_no_links(attempt_dir)
    if attempt_dir.exists():
        raise OfficialApiContractError(f"attempt directory already exists: {attempt_dir}")
    attempt_dir.mkdir(parents=True)
    prompt_bytes = prompt.encode("utf-8")
    _write_bytes_atomic(attempt_dir / "prompt.txt", prompt_bytes)
    _write_json(attempt_dir / "request.json", sanitized_request)
    started_at = _utc_now()
    started = time.perf_counter()
    network_error = ""
    network_error_credential_redacted = False
    http_result = HttpResult(status_code=0, headers={}, body=b"")
    try:
        http_result = transport.post(
            url=f"{config.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            payload=payload,
            timeout_sec=config.timeout_sec,
        )
    except RetryableTransportError as exc:
        detail, network_error_credential_redacted = _redact_secret_text(exc, api_key)
        network_error = f"{type(exc).__name__}: {detail}"
    elapsed = time.perf_counter() - started
    finished_at = _utc_now()
    response_body, response_body_credential_redacted = _redact_secret_bytes(http_result.body, api_key)
    safe_headers: dict[str, str] = {}
    response_header_credential_redacted = False
    for key, value in _safe_headers(http_result.headers).items():
        safe_value, redacted = _redact_secret_text(value, api_key)
        safe_headers[key] = safe_value
        response_header_credential_redacted = response_header_credential_redacted or redacted
    provider_request_ids, provider_request_id_errors = _provider_request_ids(safe_headers)
    _write_bytes_atomic(attempt_dir / "response_body.bin", response_body)
    _write_json(attempt_dir / "response_headers.json", safe_headers)
    content = ""
    response_payload: dict[str, Any] = {}
    response_error = network_error
    if not network_error and 200 <= http_result.status_code < 300:
        content, response_payload, response_error = _response_content(response_body)
    elif not network_error:
        response_error = f"http_status_{int(http_result.status_code)}"
    source, parse_error, framing = parse_python_response(content) if content else ("", response_error, "")
    evaluator_report_credential_redacted = False
    if source:
        try:
            raw_report: Any = evaluator(source, endpoint="diagnostic")
        except Exception as exc:
            safe_detail, evaluator_report_credential_redacted = _redact_secret_text(exc, api_key)
            raw_report = _failed_report(
                f"diagnostic evaluator failed: {type(exc).__name__}: {safe_detail}",
                source,
            )
        safe_report, report_redacted = _redact_secret_value(raw_report, api_key)
        evaluator_report_credential_redacted = (
            evaluator_report_credential_redacted or report_redacted
        )
        report = dict(safe_report) if isinstance(safe_report, Mapping) else _failed_report(
            f"diagnostic evaluator returned {type(safe_report).__name__}", source
        )
    else:
        report = _failed_report(parse_error or response_error or "source unavailable")
    source_hash = _sha256_bytes(source.encode("utf-8"))
    system_fingerprint, _fingerprint_error = _system_fingerprint(response_payload)
    binding_errors: list[str] = list(provider_request_id_errors)
    if source:
        binding_errors.extend(
            _runtime_report_binding_errors(
                report,
                source_hash=source_hash,
                endpoint="diagnostic",
            )
        )
    response_model = str(response_payload.get("model") or "")
    if source and response_model != config.model:
        binding_errors.append(
            f"response model differs from frozen request: expected {config.model!r}, observed {response_model!r}"
        )
    if (
        response_body_credential_redacted
        or response_header_credential_redacted
        or network_error_credential_redacted
        or evaluator_report_credential_redacted
    ):
        binding_errors.append("API key was redacted from provider or evaluator evidence")
    if binding_errors:
        report = _failed_report("; ".join(binding_errors), source)
    transport_failure = bool(
        network_error
        or http_result.status_code in RETRYABLE_HTTP_STATUSES
    )
    usage, usage_errors = _normalize_usage(response_payload.get("usage"))
    choice = (
        response_payload.get("choices", [{}])[0]
        if isinstance(response_payload.get("choices"), list) and response_payload.get("choices")
        else {}
    )
    result = {
        "artifact_type": "q3_official_api_attempt",
        "schema_version": 1,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "elapsed_sec": elapsed,
        "provider_id": config.provider_id,
        "requested_model": config.model,
        "response_model": response_model,
        "response_id": str(response_payload.get("id") or ""),
        "system_fingerprint": system_fingerprint,
        "provider_request_ids": provider_request_ids,
        "http_status": int(http_result.status_code),
        "network_error": network_error,
        "network_error_credential_redacted": network_error_credential_redacted,
        "response_error": response_error,
        "transport_failure": transport_failure,
        "usable_source": bool(source and not parse_error and not binding_errors),
        "response_framing": framing,
        "parse_error": parse_error,
        "source": source,
        "source_sha256": source_hash,
        "diagnostic_report": report,
        "diagnostic_report_binding_errors": binding_errors,
        "request_seed_not_sent": int(request_seed),
        "prompt_sha256": _sha256_bytes(prompt_bytes),
        "request_file_sha256": q3._sha256_file(attempt_dir / "request.json"),
        "response_body_received_sha256": _sha256_bytes(http_result.body),
        "response_body_file_sha256": _sha256_bytes(response_body),
        "response_body_credential_redacted": response_body_credential_redacted,
        "response_header_credential_redacted": response_header_credential_redacted,
        "evaluator_report_credential_redacted": evaluator_report_credential_redacted,
        "response_headers_file_sha256": q3._sha256_file(attempt_dir / "response_headers.json"),
        "finish_reason": str(choice.get("finish_reason") or "") if isinstance(choice, Mapping) else "",
        "usage": usage,
        "usage_binding_errors": usage_errors,
    }
    _require_secret_absent_from_value("attempt evidence", result, api_key)
    attempt_path = attempt_dir / "attempt.json"
    _write_json(attempt_path, result)
    _assert_secret_absent_files(
        (
            attempt_dir / "prompt.txt",
            attempt_dir / "request.json",
            attempt_dir / "response_body.bin",
            attempt_dir / "response_headers.json",
            attempt_path,
        ),
        api_key,
    )
    return result


def _validate_api_attempt(
    *,
    attempt_dir: Path,
    prompt: str,
    request_seed: int,
    config: ProviderConfig,
    api_key: str,
    api_key_env_used: str,
) -> dict[str, Any]:
    _evidence_tree_files(attempt_dir)
    prompt_path = attempt_dir / "prompt.txt"
    request_path = attempt_dir / "request.json"
    body_path = attempt_dir / "response_body.bin"
    headers_path = attempt_dir / "response_headers.json"
    attempt_path = attempt_dir / "attempt.json"
    required = (prompt_path, request_path, body_path, headers_path, attempt_path)
    if any(not path.is_file() for path in required):
        raise OfficialApiContractError(f"attempt evidence is incomplete: {attempt_dir}")
    expected_entries = sorted((path.name for path in required), key=str.casefold)
    actual_entries = sorted((path.name for path in attempt_dir.iterdir()), key=str.casefold)
    if actual_entries != expected_entries:
        raise OfficialApiContractError(f"attempt contains unbound evidence: {attempt_dir}")
    prompt_bytes = prompt.encode("utf-8")
    if prompt_path.read_bytes() != prompt_bytes:
        raise OfficialApiContractError(f"attempt prompt differs from current prompt: {attempt_dir}")
    request = _read_json(request_path)
    expected_request = {
        "artifact_type": "q3_official_api_request",
        "schema_version": 1,
        "provider_configuration": config.identity_payload,
        "api_key_env_used": api_key_env_used,
        "request_seed_not_sent": int(request_seed),
        "payload": _request_payload(config, prompt),
    }
    if request != expected_request:
        raise OfficialApiContractError(f"attempt request binding differs: {attempt_dir}")
    result = _read_json(attempt_path)
    if result.get("artifact_type") != "q3_official_api_attempt" or result.get("schema_version") != 1:
        raise OfficialApiContractError(f"attempt artifact type or schema differs: {attempt_dir}")
    fixed_bindings = {
        "provider_id": config.provider_id,
        "requested_model": config.model,
        "request_seed_not_sent": int(request_seed),
        "prompt_sha256": _sha256_bytes(prompt_bytes),
        "request_file_sha256": q3._sha256_file(request_path),
        "response_body_file_sha256": q3._sha256_file(body_path),
        "response_headers_file_sha256": q3._sha256_file(headers_path),
    }
    for key, expected in fixed_bindings.items():
        if result.get(key) != expected:
            raise OfficialApiContractError(f"attempt {key} binding differs: {attempt_dir}")
    retained_headers = _validated_retained_response_headers(
        _read_json(headers_path),
        path=headers_path,
    )
    expected_request_ids, request_id_errors = _provider_request_ids(retained_headers)
    if result.get("provider_request_ids") != expected_request_ids:
        raise OfficialApiContractError(
            f"attempt provider_request_ids differ from retained headers: {attempt_dir}"
        )
    source = str(result.get("source") or "")
    source_hash = _sha256_bytes(source.encode("utf-8"))
    if result.get("source_sha256") != source_hash:
        raise OfficialApiContractError(f"attempt source hash differs: {attempt_dir}")
    body = body_path.read_bytes()
    parsed_payload: dict[str, Any] = {}
    parsed_content = ""
    parsed_error = str(result.get("network_error") or "")
    status_code = result.get("http_status")
    if not parsed_error and isinstance(status_code, int) and 200 <= status_code < 300:
        parsed_content, parsed_payload, parsed_error = _response_content(body)
    elif not parsed_error:
        parsed_error = f"http_status_{status_code}"
    expected_source, expected_parse_error, expected_framing = (
        parse_python_response(parsed_content) if parsed_content else ("", parsed_error, "")
    )
    if (
        source != expected_source
        or result.get("parse_error") != expected_parse_error
        or result.get("response_framing") != expected_framing
    ):
        raise OfficialApiContractError(f"attempt parsed response differs from retained body: {attempt_dir}")
    expected_usage, expected_usage_errors = _normalize_usage(parsed_payload.get("usage"))
    if result.get("usage") != expected_usage or result.get("usage_binding_errors") != expected_usage_errors:
        raise OfficialApiContractError(f"attempt usage binding differs: {attempt_dir}")
    choices = parsed_payload.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], Mapping) else {}
    response_bindings = {
        "response_model": str(parsed_payload.get("model") or ""),
        "response_id": str(parsed_payload.get("id") or ""),
        "system_fingerprint": _system_fingerprint(parsed_payload)[0],
        "finish_reason": str(choice.get("finish_reason") or ""),
        "response_error": parsed_error,
    }
    for key, expected in response_bindings.items():
        if result.get(key) != expected:
            raise OfficialApiContractError(f"attempt {key} differs from retained body: {attempt_dir}")
    expected_transport_failure = bool(
        result.get("network_error")
        or status_code in RETRYABLE_HTTP_STATUSES
    )
    if result.get("transport_failure") is not expected_transport_failure:
        raise OfficialApiContractError(f"attempt transport-failure state differs: {attempt_dir}")
    report = result.get("diagnostic_report")
    if not isinstance(report, Mapping) or report.get("endpoint") != "diagnostic":
        raise OfficialApiContractError(f"attempt diagnostic endpoint differs: {attempt_dir}")
    if source and report.get("source_sha256") != source_hash:
        raise OfficialApiContractError(f"attempt diagnostic source hash differs: {attempt_dir}")
    binding_errors = result.get("diagnostic_report_binding_errors")
    if not isinstance(binding_errors, list) or any(not isinstance(item, str) for item in binding_errors):
        raise OfficialApiContractError(f"attempt binding-error record is invalid: {attempt_dir}")
    if any(error not in binding_errors for error in request_id_errors):
        raise OfficialApiContractError(
            f"attempt request-ID validation errors are not bound: {attempt_dir}"
        )
    expected_usable = bool(source and not result.get("parse_error") and not binding_errors)
    if result.get("usable_source") is not expected_usable:
        raise OfficialApiContractError(f"attempt usable-source state differs: {attempt_dir}")
    if source and result.get("response_model") != config.model and not binding_errors:
        raise OfficialApiContractError(f"attempt response-model mismatch was not rejected: {attempt_dir}")
    if (
        result.get("response_body_credential_redacted")
        or result.get("response_header_credential_redacted")
        or result.get("network_error_credential_redacted")
        or result.get("evaluator_report_credential_redacted")
    ):
        if "API key was redacted from provider or evaluator evidence" not in binding_errors:
            raise OfficialApiContractError(f"attempt secret-redaction state is not bound: {attempt_dir}")
    received_hash = str(result.get("response_body_received_sha256") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", received_hash):
        raise OfficialApiContractError(f"attempt received-body hash is invalid: {attempt_dir}")
    _assert_secret_absent_files(required, api_key)
    return result


def _retry_decision(
    attempt: Mapping[str, Any],
    *,
    attempt_dir: Path,
    retry_available: bool,
) -> tuple[bool, str, float]:
    should_retry = bool(
        retry_available and attempt.get("transport_failure") and not attempt.get("usable_source")
    )
    if not should_retry:
        return False, "", 0.0
    status = int(attempt.get("http_status") or 0)
    reason = "network_exception" if attempt.get("network_error") else f"http_status_{status}"
    headers = _read_json(attempt_dir / "response_headers.json")
    retry_after = headers.get("retry-after")
    delay = DEFAULT_RETRY_DELAY_SEC
    if isinstance(retry_after, str):
        try:
            parsed = float(retry_after.strip())
        except ValueError:
            parsed = -1.0
        if 0.0 <= parsed <= MAX_RETRY_AFTER_SEC:
            delay = parsed
    return True, reason, delay


def _validate_api_cell(
    *,
    cell_dir: Path,
    prompt: str,
    request_seed: int,
    config: ProviderConfig,
    api_key: str,
    api_key_env_used: str,
    transport_retries: int,
) -> dict[str, Any]:
    retry_budget = _validate_transport_retries(transport_retries)
    _evidence_tree_files(cell_dir)
    terminal_path = cell_dir / "cell.json"
    terminal = _read_json(terminal_path)
    cell_entries = {
        path.name: path
        for path in sorted(cell_dir.iterdir(), key=lambda item: item.name.casefold())
    }
    allowed_cell_entries = {
        "attempts",
        "cell.json",
        "confirmation.json",
        "pilot_generic_confirmation.json",
    }
    if (
        "attempts" not in cell_entries
        or not cell_entries["attempts"].is_dir()
        or "cell.json" not in cell_entries
        or not cell_entries["cell.json"].is_file()
        or set(cell_entries) - allowed_cell_entries
        or any(
            not path.is_file()
            for name, path in cell_entries.items()
            if name != "attempts"
        )
    ):
        raise OfficialApiContractError(f"cell contains unbound evidence: {cell_dir}")
    if terminal.get("artifact_type") != "q3_official_api_cell" or terminal.get("schema_version") != 1:
        raise OfficialApiContractError(f"cell artifact type or schema differs: {cell_dir}")
    attempts = terminal.get("attempts")
    if not isinstance(attempts, list) or not attempts or len(attempts) > 1 + retry_budget:
        raise OfficialApiContractError(f"cell attempt list is invalid: {cell_dir}")
    validated: list[dict[str, Any]] = []
    expected_attempt_rows: list[dict[str, Any]] = []
    for number, row in enumerate(attempts, start=1):
        if not isinstance(row, Mapping) or row.get("attempt_number") != number:
            raise OfficialApiContractError(f"cell attempt sequence differs: {cell_dir}")
        attempt_dir = cell_dir / "attempts" / f"a{number:02d}"
        result = _validate_api_attempt(
            attempt_dir=attempt_dir,
            prompt=prompt,
            request_seed=request_seed,
            config=config,
            api_key=api_key,
            api_key_env_used=api_key_env_used,
        )
        validated.append(result)
        retry_scheduled, retry_reason, retry_delay = _retry_decision(
            result,
            attempt_dir=attempt_dir,
            retry_available=number < 1 + retry_budget,
        )
        expected_attempt_rows.append(
            {
                "attempt_number": number,
                "attempt_file_sha256": q3._sha256_file(attempt_dir / "attempt.json"),
                "transport_failure": bool(result["transport_failure"]),
                "usable_source": bool(result["usable_source"]),
                "retry_scheduled": retry_scheduled,
                "retry_reason": retry_reason,
                "retry_delay_sec": retry_delay,
            }
        )
    if attempts != expected_attempt_rows:
        raise OfficialApiContractError(f"cell attempt hashes or states differ: {cell_dir}")
    expected_dirs = [f"a{number:02d}" for number in range(1, len(attempts) + 1)]
    actual_attempt_entries = sorted(
        (path.name for path in (cell_dir / "attempts").iterdir()),
        key=str.casefold,
    )
    if actual_attempt_entries != expected_dirs:
        raise OfficialApiContractError(f"cell contains unbound attempt directories: {cell_dir}")
    for index, prior in enumerate(validated[:-1]):
        if (
            prior["usable_source"]
            or not prior["transport_failure"]
            or not expected_attempt_rows[index]["retry_scheduled"]
        ):
            raise OfficialApiContractError(f"cell contains an unauthorized retry: {cell_dir}")
    final = validated[-1]
    fixed_bindings = {
        "provider_id": config.provider_id,
        "provider_configuration_sha256": config.identity_sha256,
        "requested_model": config.model,
        "api_key_env_used": api_key_env_used,
        "request_seed_not_sent": int(request_seed),
        "prompt_sha256": _sha256_bytes(prompt.encode("utf-8")),
        "attempt_count": len(attempts),
        "usable_terminal_record": bool(final["usable_source"]),
        "response": {"code": str(final.get("source") or "")},
        "source_sha256": str(final.get("source_sha256") or ""),
        "diagnostic_report": final["diagnostic_report"],
        "terminal_attempt_file_sha256": expected_attempt_rows[-1]["attempt_file_sha256"],
        "response_model": str(final.get("response_model") or ""),
        "system_fingerprint": final.get("system_fingerprint"),
        "provider_request_ids": final["provider_request_ids"],
    }
    for key, expected in fixed_bindings.items():
        if terminal.get(key) != expected:
            raise OfficialApiContractError(f"cell {key} binding differs: {cell_dir}")
    _assert_secret_absent_files(
        tuple(path for path in cell_entries.values() if path.is_file()),
        api_key,
    )
    return terminal


def run_api_cell(
    *,
    cell_dir: Path,
    prompt: str,
    request_seed: int,
    config: ProviderConfig,
    api_key: str,
    api_key_env_used: str,
    transport: ApiTransport,
    transport_retries: int = 1,
    sleeper: Callable[[float], None] = time.sleep,
    evaluator: Callable[[str], dict[str, Any]] = runtime_conformance.evaluate_source,
) -> dict[str, Any]:
    retry_budget = _validate_transport_retries(transport_retries)
    terminal_path = cell_dir / "cell.json"
    _assert_path_components_no_links(cell_dir)
    if os.path.lexists(cell_dir):
        _evidence_tree_files(cell_dir)
    if terminal_path.is_file():
        return _validate_api_cell(
            cell_dir=cell_dir,
            prompt=prompt,
            request_seed=request_seed,
            config=config,
            api_key=api_key,
            api_key_env_used=api_key_env_used,
            transport_retries=retry_budget,
        )
    if cell_dir.exists() and any(cell_dir.iterdir()):
        raise OfficialApiContractError(f"incomplete API cell requires manual audit: {cell_dir}")
    attempts: list[dict[str, Any]] = []
    for number in range(1, 2 + retry_budget):
        attempt_dir = cell_dir / "attempts" / f"a{number:02d}"
        attempt = run_api_attempt(
            attempt_dir=attempt_dir,
            prompt=prompt,
            request_seed=request_seed,
            config=config,
            api_key=api_key,
            api_key_env_used=api_key_env_used,
            transport=transport,
            evaluator=evaluator,
        )
        attempt_row = {
            "attempt_number": number,
            "attempt_file_sha256": q3._sha256_file(attempt_dir / "attempt.json"),
            "transport_failure": bool(attempt["transport_failure"]),
            "usable_source": bool(attempt["usable_source"]),
            "retry_scheduled": False,
            "retry_reason": "",
            "retry_delay_sec": 0.0,
        }
        attempts.append(attempt_row)
        retry_scheduled, retry_reason, retry_delay = _retry_decision(
            attempt,
            attempt_dir=attempt_dir,
            retry_available=number < 1 + retry_budget,
        )
        attempt_row.update(
            {
                "retry_scheduled": retry_scheduled,
                "retry_reason": retry_reason,
                "retry_delay_sec": retry_delay,
            }
        )
        if not retry_scheduled:
            break
        sleeper(retry_delay)
    final = _read_json(cell_dir / "attempts" / f"a{len(attempts):02d}" / "attempt.json")
    terminal = {
        "artifact_type": "q3_official_api_cell",
        "schema_version": 1,
        "provider_id": config.provider_id,
        "provider_configuration_sha256": config.identity_sha256,
        "requested_model": config.model,
        "api_key_env_used": api_key_env_used,
        "request_seed_not_sent": int(request_seed),
        "prompt_sha256": _sha256_bytes(prompt.encode("utf-8")),
        "attempt_count": len(attempts),
        "attempts": attempts,
        "usable_terminal_record": bool(final["usable_source"]),
        "response": {"code": str(final.get("source") or "")},
        "source_sha256": str(final.get("source_sha256") or ""),
        "diagnostic_report": final["diagnostic_report"],
        "terminal_attempt_file_sha256": attempts[-1]["attempt_file_sha256"],
        "response_model": str(final.get("response_model") or ""),
        "system_fingerprint": final.get("system_fingerprint"),
        "provider_request_ids": final["provider_request_ids"],
    }
    _write_json(terminal_path, terminal)
    return _validate_api_cell(
        cell_dir=cell_dir,
        prompt=prompt,
        request_seed=request_seed,
        config=config,
        api_key=api_key,
        api_key_env_used=api_key_env_used,
        transport_retries=retry_budget,
    )


def _model_identity(config: ProviderConfig) -> str:
    provider = re.sub(r"[^A-Za-z0-9._-]+", "_", config.provider_id).strip("._-") or "provider"
    model = re.sub(r"[^A-Za-z0-9._-]+", "_", config.model).strip("._-") or "model"
    return f"official_api/{provider}/{model}__{config.identity_sha256[:16]}"


def run_one_shot_blocks(
    *,
    blocks: list[q3.Block],
    tasks: list[dict[str, str]],
    output_root: Path,
    config: ProviderConfig,
    api_key: str,
    api_key_env_used: str,
    transport: ApiTransport,
    evaluator: Callable[[str], dict[str, Any]] = runtime_conformance.evaluate_source,
) -> list[dict[str, Any]]:
    task_by_id = {task["id"]: task for task in tasks}
    rows: list[dict[str, Any]] = []
    identity = _model_identity(config)
    for block in blocks:
        for arm in block.order:
            seed = local._stable_seed(config.identity_sha256, block.task_id, block.replicate, arm)
            cell_dir = q3._cell_dir(
                output_root,
                model_id=identity,
                arm=arm,
                task_id=block.task_id,
                replicate=block.replicate,
            )
            terminal = run_api_cell(
                cell_dir=cell_dir,
                prompt=build_prompt(task_by_id[block.task_id], arm=arm),
                request_seed=seed,
                config=config,
                api_key=api_key,
                api_key_env_used=api_key_env_used,
                transport=transport,
                evaluator=evaluator,
            )
            rows.append(
                {
                    "block_id": block.block_id,
                    "task_id": block.task_id,
                    "replicate": block.replicate,
                    "arm": arm,
                    "usable": bool(terminal["usable_terminal_record"]),
                    "diagnostic_passed": bool(terminal["diagnostic_report"].get("passed")),
                }
            )
    return rows


def run_repair_blocks(
    *,
    blocks: list[q3.Block],
    tasks: list[dict[str, str]],
    output_root: Path,
    config: ProviderConfig,
    api_key: str,
    api_key_env_used: str,
    transport: ApiTransport,
    maximum_repairs: int = 2,
    evaluator: Callable[[str], dict[str, Any]] = runtime_conformance.evaluate_source,
) -> list[dict[str, Any]]:
    task_by_id = {task["id"]: task for task in tasks}
    identity = _model_identity(config)
    rows: list[dict[str, Any]] = []
    for block in blocks:
        initial_dir = q3._cell_dir(
            output_root,
            model_id=identity,
            arm="contract_one_shot",
            task_id=block.task_id,
            replicate=block.replicate,
        )
        initial = _validate_api_cell(
            cell_dir=initial_dir,
            prompt=build_prompt(task_by_id[block.task_id], arm="contract_one_shot"),
            request_seed=local._stable_seed(
                config.identity_sha256,
                block.task_id,
                block.replicate,
                "contract_one_shot",
            ),
            config=config,
            api_key=api_key,
            api_key_env_used=api_key_env_used,
            transport_retries=1,
        )
        repair_dir = q3._cell_dir(
            output_root,
            model_id=identity,
            arm=q3.REPAIR_ARM,
            task_id=block.task_id,
            replicate=block.replicate,
        )
        _assert_path_components_no_links(repair_dir)
        if os.path.lexists(repair_dir):
            _evidence_tree_files(repair_dir)
        terminal_path = repair_dir / "cell.json"
        existing = _read_json(terminal_path) if terminal_path.is_file() else None
        if existing is not None:
            existing_count = existing.get("repairs_used")
            if not isinstance(existing_count, int) or isinstance(existing_count, bool):
                raise OfficialApiContractError(f"repair count is invalid: {terminal_path}")
            if not 0 <= existing_count <= max(0, int(maximum_repairs)):
                raise OfficialApiContractError(f"repair count exceeds the frozen budget: {terminal_path}")
            execution_limit = existing_count
        else:
            execution_limit = max(0, int(maximum_repairs))
        source = str((initial.get("response") or {}).get("code") or "")
        report = initial.get("diagnostic_report") or _failed_report("initial source unavailable", source)
        if not isinstance(report, Mapping) or report.get("endpoint") != "diagnostic":
            raise OfficialApiContractError(f"initial diagnostic report is invalid: {initial_dir}")
        if source and report.get("source_sha256") != _sha256_bytes(source.encode("utf-8")):
            raise OfficialApiContractError(f"initial diagnostic source binding differs: {initial_dir}")
        chain: list[dict[str, Any]] = []
        if source and not bool(report.get("passed")):
            for repair_number in range(1, execution_limit + 1):
                prompt = build_repair_prompt(
                    task_by_id[block.task_id],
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
                attempt = run_api_cell(
                    cell_dir=repair_dir / "repairs" / f"r{repair_number:02d}",
                    prompt=prompt,
                    request_seed=seed,
                    config=config,
                    api_key=api_key,
                    api_key_env_used=api_key_env_used,
                    transport=transport,
                    evaluator=evaluator,
                )
                chain.append(
                    {
                        "repair_number": repair_number,
                        "cell_file_sha256": q3._sha256_file(
                            repair_dir / "repairs" / f"r{repair_number:02d}" / "cell.json"
                        ),
                        "usable_source": bool(attempt["usable_terminal_record"]),
                        "diagnostic_passed": bool(attempt["diagnostic_report"].get("passed")),
                    }
                )
                if attempt["usable_terminal_record"]:
                    source = str((attempt.get("response") or {}).get("code") or "")
                    report = attempt["diagnostic_report"]
                if bool(report.get("passed")):
                    break
        if existing is not None and len(chain) != execution_limit:
            raise OfficialApiContractError(f"repair chain continued after a passing candidate: {terminal_path}")
        if (
            existing is not None
            and execution_limit < max(0, int(maximum_repairs))
            and source
            and not bool(report.get("passed"))
        ):
            raise OfficialApiContractError(f"repair chain stopped before its frozen budget: {terminal_path}")
        final_source_hash = _sha256_bytes(source.encode("utf-8"))
        if source and report.get("source_sha256") != final_source_hash:
            raise OfficialApiContractError(f"repair diagnostic source binding differs: {terminal_path}")
        terminal = {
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
            "final_source_sha256": final_source_hash,
            "diagnostic_report": report,
            "diagnostic_passed": bool(report.get("passed")),
        }
        if existing is not None:
            if existing != terminal:
                raise OfficialApiContractError(f"repair terminal binding differs: {terminal_path}")
        else:
            _write_json(terminal_path, terminal)
        rows.append(
            {
                "block_id": block.block_id,
                "task_id": block.task_id,
                "replicate": block.replicate,
                "repairs_used": int(terminal["repairs_used"]),
                "diagnostic_passed": bool(terminal["diagnostic_passed"]),
            }
        )
    return rows


def _terminal_candidates(
    *,
    blocks: list[q3.Block],
    output_root: Path,
    config: ProviderConfig,
) -> list[dict[str, Any]]:
    identity = _model_identity(config)
    candidates: list[dict[str, Any]] = []
    for block in sorted(blocks, key=lambda item: item.sequence):
        for arm in (*q3.ONE_SHOT_ARMS, q3.REPAIR_ARM):
            cell_dir = q3._cell_dir(
                output_root,
                model_id=identity,
                arm=arm,
                task_id=block.task_id,
                replicate=block.replicate,
            )
            terminal_path = cell_dir / "cell.json"
            _evidence_tree_files(cell_dir)
            terminal = _read_json(terminal_path)
            if arm == q3.REPAIR_ARM:
                source = str(terminal.get("final_source") or "")
                source_hash = str(terminal.get("final_source_sha256") or "")
            else:
                source = str((terminal.get("response") or {}).get("code") or "")
                source_hash = str(terminal.get("source_sha256") or "")
            if source_hash != _sha256_bytes(source.encode("utf-8")):
                raise OfficialApiContractError(f"terminal source hash mismatch: {terminal_path}")
            report = terminal.get("diagnostic_report")
            if not isinstance(report, Mapping) or report.get("endpoint") != "diagnostic":
                raise OfficialApiContractError(f"terminal diagnostic report is invalid: {terminal_path}")
            if source and report.get("source_sha256") != source_hash:
                raise OfficialApiContractError(f"terminal diagnostic source hash mismatch: {terminal_path}")
            expected_artifact = (
                "q3_official_api_repair_cell" if arm == q3.REPAIR_ARM else "q3_official_api_cell"
            )
            if (
                terminal.get("artifact_type") != expected_artifact
                or terminal.get("schema_version") != 1
                or terminal.get("provider_configuration_sha256") != config.identity_sha256
            ):
                raise OfficialApiContractError(f"terminal evidence binding is invalid: {terminal_path}")
            candidates.append(
                {
                    "arm": arm,
                    "block_id": block.block_id,
                    "task_id": block.task_id,
                    "replicate": block.replicate,
                    "cell_dir": cell_dir,
                    "terminal_sha256": q3._sha256_file(terminal_path),
                    "source": source,
                    "source_sha256": source_hash,
                    "diagnostic_passed": bool(report.get("passed")),
                }
            )
    return candidates


def _validate_pilot_generic_claim(
    *,
    claim_dir: Path,
    source: str,
    source_hash: str,
    bindings: list[dict[str, Any]],
    config: ProviderConfig,
    experiment_bindings: Mapping[str, str],
) -> dict[str, Any]:
    _evidence_tree_files(claim_dir)
    request_path = claim_dir / "request.json"
    report_path = claim_dir / "report.json"
    claim_path = claim_dir / "claim.json"
    expected_entries = sorted(
        (path.name for path in (request_path, report_path, claim_path)),
        key=str.casefold,
    )
    actual_entries = sorted((path.name for path in claim_dir.iterdir()), key=str.casefold)
    if actual_entries != expected_entries:
        raise OfficialApiContractError(f"confirmation claim evidence is incomplete: {claim_dir}")
    expected_request = {
        "artifact_type": "q3_official_api_pilot_generic_confirmation_request",
        "schema_version": 1,
        "evaluation_scope": PILOT_GENERIC_CONFIRMATION_SCOPE,
        "evaluator_endpoint": "confirmation",
        "source": source,
        "source_sha256": source_hash,
        "provider_configuration_sha256": config.identity_sha256,
        "candidate_bindings": bindings,
        "experiment_bindings": dict(experiment_bindings),
    }
    request = _read_json(request_path)
    if request != expected_request:
        raise OfficialApiContractError(f"pilot generic request binding differs: {claim_dir}")
    report = _read_json(report_path)
    errors: list[str] = []
    errors.extend(
        _runtime_report_binding_errors(
            report,
            source_hash=source_hash,
            endpoint="confirmation",
        )
    )
    evaluator_report_credential_redacted = bool(
        report.get("pilot_evaluator_credential_redacted") is True
    )
    if evaluator_report_credential_redacted:
        errors.append("API key was redacted from pilot generic evaluator evidence")
    expected_projection = {
        "artifact_type": "q3_official_api_pilot_generic_confirmation_claim",
        "schema_version": 1,
        "source_sha256": source_hash,
        "provider_configuration_sha256": config.identity_sha256,
        "candidate_bindings": bindings,
        "experiment_bindings": dict(experiment_bindings),
        "request_file_sha256": q3._sha256_file(request_path),
        "report_file_sha256": q3._sha256_file(report_path),
        "report_binding_errors": errors,
        "evaluator_report_credential_redacted": evaluator_report_credential_redacted,
        "pilot_generic_confirmation_passed": bool(not errors and report.get("passed") is True),
    }
    claim = _read_json(claim_path)
    projection = {key: value for key, value in claim.items() if key != "claim_sha256"}
    if projection != expected_projection or claim.get("claim_sha256") != q3._stable_hash(expected_projection):
        raise OfficialApiContractError(f"pilot generic claim binding differs: {claim_dir}")
    return claim


def run_pilot_generic_confirmation(
    *,
    blocks: list[q3.Block],
    output_root: Path,
    config: ProviderConfig,
    api_key: str,
    experiment_bindings: Mapping[str, str],
    evaluator: Callable[[str], dict[str, Any]] = runtime_conformance.evaluate_source,
) -> list[dict[str, Any]]:
    candidates = _terminal_candidates(blocks=blocks, output_root=output_root, config=config)
    groups: dict[str, list[dict[str, Any]]] = {}
    sources: dict[str, str] = {}
    for candidate in candidates:
        source_hash = str(candidate["source_sha256"])
        if source_hash in sources and sources[source_hash] != str(candidate["source"]):
            raise OfficialApiContractError("distinct terminal sources share one SHA-256")
        sources[source_hash] = str(candidate["source"])
        groups.setdefault(source_hash, []).append(
            {
                "arm": candidate["arm"],
                "block_id": candidate["block_id"],
                "task_id": candidate["task_id"],
                "replicate": candidate["replicate"],
                "terminal_sha256": candidate["terminal_sha256"],
            }
        )
    claim_root = Path(output_root) / _model_identity(config) / "pilot_generic_confirmation_claims"
    claims: dict[str, dict[str, Any]] = {}
    for source_hash in sorted(groups, key=str.casefold):
        bindings = sorted(
            groups[source_hash],
            key=lambda item: (str(item["task_id"]), int(item["replicate"]), str(item["arm"])),
        )
        claim_dir = claim_root / source_hash
        _assert_path_components_no_links(claim_dir)
        claim_path = claim_dir / "claim.json"
        if claim_path.is_file():
            claim = _validate_pilot_generic_claim(
                claim_dir=claim_dir,
                source=sources[source_hash],
                source_hash=source_hash,
                bindings=bindings,
                config=config,
                experiment_bindings=experiment_bindings,
            )
        else:
            if claim_dir.exists() and any(claim_dir.iterdir()):
                raise OfficialApiContractError(f"incomplete pilot generic claim: {claim_dir}")
            claim_dir.mkdir(parents=True)
            _assert_path_components_no_links(claim_dir)
            request = {
                "artifact_type": "q3_official_api_pilot_generic_confirmation_request",
                "schema_version": 1,
                "evaluation_scope": PILOT_GENERIC_CONFIRMATION_SCOPE,
                "evaluator_endpoint": "confirmation",
                "source": sources[source_hash],
                "source_sha256": source_hash,
                "provider_configuration_sha256": config.identity_sha256,
                "candidate_bindings": bindings,
                "experiment_bindings": dict(experiment_bindings),
            }
            _require_secret_absent_from_value("pilot generic request", request, api_key)
            _write_json(claim_dir / "request.json", request)
            evaluator_report_credential_redacted = False
            try:
                raw_report: Any = evaluator(sources[source_hash], endpoint="confirmation")
            except Exception as exc:
                safe_detail, evaluator_report_credential_redacted = _redact_secret_text(exc, api_key)
                raw_report = _failed_report(
                    f"pilot generic evaluator failed: {type(exc).__name__}: {safe_detail}",
                    sources[source_hash],
                )
                raw_report["endpoint"] = "confirmation"
            safe_report, report_redacted = _redact_secret_value(raw_report, api_key)
            evaluator_report_credential_redacted = (
                evaluator_report_credential_redacted or report_redacted
            )
            report = dict(safe_report) if isinstance(safe_report, Mapping) else {}
            report["pilot_evaluator_credential_redacted"] = evaluator_report_credential_redacted
            _require_secret_absent_from_value("pilot generic report", report, api_key)
            _write_json(claim_dir / "report.json", report)
            errors: list[str] = []
            errors.extend(
                _runtime_report_binding_errors(
                    report,
                    source_hash=source_hash,
                    endpoint="confirmation",
                )
            )
            if evaluator_report_credential_redacted:
                errors.append("API key was redacted from pilot generic evaluator evidence")
            claim = {
                "artifact_type": "q3_official_api_pilot_generic_confirmation_claim",
                "schema_version": 1,
                "source_sha256": source_hash,
                "provider_configuration_sha256": config.identity_sha256,
                "candidate_bindings": bindings,
                "experiment_bindings": dict(experiment_bindings),
                "request_file_sha256": q3._sha256_file(claim_dir / "request.json"),
                "report_file_sha256": q3._sha256_file(claim_dir / "report.json"),
                "report_binding_errors": errors,
                "evaluator_report_credential_redacted": evaluator_report_credential_redacted,
                "pilot_generic_confirmation_passed": bool(
                    not errors and report.get("passed") is True
                ),
            }
            claim["claim_sha256"] = q3._stable_hash(claim)
            _require_secret_absent_from_value("pilot generic claim", claim, api_key)
            _write_json(claim_path, claim)
            claim = _validate_pilot_generic_claim(
                claim_dir=claim_dir,
                source=sources[source_hash],
                source_hash=source_hash,
                bindings=bindings,
                config=config,
                experiment_bindings=experiment_bindings,
            )
        claims[source_hash] = claim
    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        claim = claims[str(candidate["source_sha256"])]
        record = {
            "artifact_type": "q3_official_api_candidate_pilot_generic_confirmation",
            "schema_version": 1,
            "arm": candidate["arm"],
            "block_id": candidate["block_id"],
            "task_id": candidate["task_id"],
            "replicate": candidate["replicate"],
            "source_sha256": candidate["source_sha256"],
            "terminal_sha256": candidate["terminal_sha256"],
            "diagnostic_passed": candidate["diagnostic_passed"],
            "pilot_generic_confirmation_passed": bool(
                claim["pilot_generic_confirmation_passed"]
            ),
            "pilot_generic_evidence_valid": not bool(claim["report_binding_errors"]),
            "pilot_generic_chain_passed": bool(
                candidate["diagnostic_passed"]
                and claim["pilot_generic_confirmation_passed"]
            ),
            "pilot_generic_claim_sha256": claim["claim_sha256"],
        }
        confirmation_path = Path(candidate["cell_dir"]) / "pilot_generic_confirmation.json"
        if confirmation_path.is_file():
            if _read_json(confirmation_path) != record:
                raise OfficialApiContractError(f"candidate confirmation binding differs: {confirmation_path}")
        else:
            _write_json(confirmation_path, record)
        rows.append({key: record[key] for key in (
            "block_id", "task_id", "replicate", "arm", "diagnostic_passed",
            "pilot_generic_confirmation_passed", "pilot_generic_evidence_valid",
            "pilot_generic_chain_passed"
        )})
    return rows


def _evidence_manifest(root: Path, *, excluded: set[Path] | None = None) -> list[dict[str, Any]]:
    excluded_resolved = {path.resolve() for path in (excluded or set())}
    rows: list[dict[str, Any]] = []
    for path in _evidence_tree_files(root):
        if path.resolve() in excluded_resolved:
            continue
        rows.append(
            {
                "path": path.relative_to(root).as_posix(),
                "size_bytes": path.stat().st_size,
                "sha256": q3._sha256_file(path),
            }
        )
    return rows


def _http_attempt_ledger(root: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    usage_complete = True
    for path in (
        item for item in _evidence_tree_files(root) if item.name == "attempt.json"
    ):
        attempt = _read_json(path)
        usage = attempt.get("usage")
        errors = attempt.get("usage_binding_errors")
        if not isinstance(usage, Mapping) or errors:
            usage_complete = False
            normalized = {}
        else:
            normalized = {key: int(usage[key]) for key in totals}
            for key, value in normalized.items():
                totals[key] += value
        rows.append(
            {
                "path": path.relative_to(root).as_posix(),
                "http_status": int(attempt.get("http_status") or 0),
                "requested_model": str(attempt.get("requested_model") or ""),
                "response_model": str(attempt.get("response_model") or ""),
                "response_id": str(attempt.get("response_id") or ""),
                "system_fingerprint": attempt.get("system_fingerprint"),
                "provider_request_ids": attempt.get("provider_request_ids"),
                "transport_failure": bool(attempt.get("transport_failure")),
                "usage": normalized,
                "usage_binding_errors": list(errors) if isinstance(errors, list) else ["usage record missing"],
            }
        )
    return {
        "physical_http_attempt_count": len(rows),
        "usage_complete": usage_complete,
        "token_totals": totals,
        "attempts": rows,
    }


def _validate_pilot_gate(amendment: Mapping[str, Any], provider_id: str) -> Mapping[str, Any]:
    if amendment.get("status") != PILOT_ONLY_STATUS:
        raise OfficialApiContractError("official API pilot is not in the pilot-only lifecycle state")
    authorization = amendment.get("authorization_scope")
    authorized_providers = (
        authorization.get("providers_authorized") if isinstance(authorization, Mapping) else None
    )
    if not isinstance(authorized_providers, list) or provider_id not in authorized_providers:
        raise OfficialApiContractError(f"provider is not authorized for the excluded pilot: {provider_id}")
    pilot = amendment.get("engineering_pilot")
    if not isinstance(pilot, Mapping) or pilot.get("allowed") is not True:
        raise OfficialApiContractError("official API engineering pilot is not authorized")
    required_flags = {
        "confirmation_is_local_only": True,
        "formal_q3_task_ids_allowed": False,
        "included_in_confirmatory_denominator": False,
    }
    if any(pilot.get(key) is not expected for key, expected in required_flags.items()):
        raise OfficialApiContractError("official API pilot exclusion boundary is invalid")
    frozen_task = pilot.get("pilot_task")
    expected_task = {key: PILOT_TASK[key] for key in ("id", "category", "oracle_family")}
    if not isinstance(frozen_task, Mapping) or dict(frozen_task) != expected_task:
        raise OfficialApiContractError("official API pilot task binding differs")
    required_providers = pilot.get("required_providers")
    if not isinstance(required_providers, list) or provider_id not in required_providers:
        raise OfficialApiContractError(f"provider is not required by the excluded pilot: {provider_id}")
    gate = amendment.get("execution_freeze_gate")
    if (
        not isinstance(gate, Mapping)
        or gate.get("formal_model_generation_allowed") is not False
        or gate.get("ready_for_schedule") is not False
    ):
        raise OfficialApiContractError("formal execution must remain locked during excluded pilots")
    blocking_fields = gate.get("blocking_fields")
    expected_blocker = f"engineering_pilot.{provider_id}"
    if not isinstance(blocking_fields, list) or expected_blocker not in blocking_fields:
        raise OfficialApiContractError("provider pilot blocker is absent from the formal freeze gate")
    return pilot


def _pilot_readiness_errors(
    *,
    one_shot: list[dict[str, Any]],
    repair: list[dict[str, Any]],
    pilot_generic: list[dict[str, Any]],
    ledger: Mapping[str, Any],
    pilot_policy: Mapping[str, Any],
) -> list[str]:
    errors: list[str] = []
    if len(one_shot) != len(q3.ONE_SHOT_ARMS) or any(not row.get("usable") for row in one_shot):
        errors.append("one-shot API responses were incomplete or unusable")
    repairs_used = repair[0].get("repairs_used") if len(repair) == 1 else None
    if (
        len(repair) != 1
        or not isinstance(repairs_used, int)
        or isinstance(repairs_used, bool)
        or not 0 <= repairs_used <= 2
    ):
        errors.append("bounded-repair policy did not produce a valid terminal record")
    by_arm = {str(row.get("arm")): row for row in pilot_generic}
    if len(pilot_generic) != 3 or set(by_arm) != {*q3.ONE_SHOT_ARMS, q3.REPAIR_ARM}:
        errors.append("pilot generic confirmation rows are incomplete")
    else:
        for arm in (*q3.ONE_SHOT_ARMS, q3.REPAIR_ARM):
            if by_arm[arm].get("pilot_generic_evidence_valid") is not True:
                errors.append(f"{arm} has invalid sacrificial pilot evaluator evidence")
    if ledger.get("usage_complete") is not True:
        errors.append("provider usage metadata is incomplete")
    attempts = ledger.get("attempts")
    if not isinstance(attempts, list) or any(
        not row.get("response_id") or not row.get("response_model")
        for row in attempts
        if isinstance(row, Mapping) and not row.get("transport_failure")
    ):
        errors.append("successful provider responses lack identity metadata")
    physical_attempts = ledger.get("physical_http_attempt_count")
    maximum_physical = pilot_policy.get("maximum_physical_http_attempts_per_provider")
    if (
        not isinstance(physical_attempts, int)
        or not isinstance(maximum_physical, int)
        or isinstance(maximum_physical, bool)
        or physical_attempts > maximum_physical
    ):
        errors.append("pilot physical HTTP attempt budget is invalid or exceeded")
    logical_calls = len(one_shot) + repairs_used if isinstance(repairs_used, int) else None
    maximum_logical = pilot_policy.get("maximum_logical_generation_calls_per_provider")
    if (
        not isinstance(logical_calls, int)
        or not isinstance(maximum_logical, int)
        or isinstance(maximum_logical, bool)
        or logical_calls > maximum_logical
    ):
        errors.append("pilot logical generation budget is invalid or exceeded")
    return errors


def run_pilot(
    *,
    amendment_path: Path,
    provider_id: str,
    output_root: Path,
    transport: ApiTransport | None = None,
    evaluator: Callable[[str], dict[str, Any]] = runtime_conformance.evaluate_source,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    amendment = load_api_amendment(amendment_path, require_frozen=False)
    pilot = _validate_pilot_gate(amendment, provider_id)
    config = provider_config(amendment, provider_id)
    requested_output_root = Path(output_root)
    _assert_path_components_no_links(requested_output_root)
    api_key, key_name = load_api_key(config, environment=environment)
    campaign_root = requested_output_root.resolve() / PILOT_TASK["id"]
    if os.path.lexists(campaign_root):
        _evidence_tree_files(campaign_root)
    model_root = campaign_root / _model_identity(config)
    _require_secret_absent_from_value("pilot output path", str(model_root), api_key)
    _require_secret_absent_from_value("pilot provider configuration", config.identity_payload, api_key)
    summary_path = model_root / "pilot_summary.json"
    existing_summary: dict[str, Any] | None = None
    if summary_path.is_file():
        existing_summary = _read_json(summary_path)
        projection = {key: value for key, value in existing_summary.items() if key != "summary_sha256"}
        if existing_summary.get("summary_sha256") != q3._stable_hash(projection):
            raise OfficialApiContractError("official API pilot summary self-hash is invalid")
    active_transport = transport or HttpxTransport()
    block = q3.Block(sequence=1, task_id=PILOT_TASK["id"], replicate=1, order=q3.ONE_SHOT_ARMS)
    one_shot = run_one_shot_blocks(
        blocks=[block],
        tasks=[PILOT_TASK],
        output_root=campaign_root,
        config=config,
        api_key=api_key,
        api_key_env_used=key_name,
        transport=active_transport,
        evaluator=evaluator,
    )
    repair = run_repair_blocks(
        blocks=[block],
        tasks=[PILOT_TASK],
        output_root=campaign_root,
        config=config,
        api_key=api_key,
        api_key_env_used=key_name,
        transport=active_transport,
        evaluator=evaluator,
    )
    pilot_generic = run_pilot_generic_confirmation(
        blocks=[block],
        output_root=campaign_root,
        config=config,
        api_key=api_key,
        experiment_bindings={
            "pilot_excluded": "true",
            "confirmation_scope": PILOT_GENERIC_CONFIRMATION_SCOPE,
            "amendment_file_sha256": q3._sha256_file(amendment_path),
            "runner_file_sha256": q3._sha256_file(Path(__file__)),
        },
        evaluator=evaluator,
    )
    ledger = _http_attempt_ledger(model_root)
    readiness_errors = _pilot_readiness_errors(
        one_shot=one_shot,
        repair=repair,
        pilot_generic=pilot_generic,
        ledger=ledger,
        pilot_policy=pilot,
    )
    _assert_secret_absent(model_root, api_key)
    summary: dict[str, Any] = {
        "artifact_type": "q3_official_api_excluded_pilot_summary",
        "schema_version": 1,
        "status": "completed_excluded",
        "execution_completed": True,
        "pilot_readiness_passed": not readiness_errors,
        "pilot_readiness_errors": readiness_errors,
        "formal_unlock_allowed": False,
        "included_in_confirmatory_denominator": False,
        "provider_configuration": config.identity_payload,
        "provider_configuration_sha256": config.identity_sha256,
        "pilot_task": PILOT_TASK,
        "one_shot_rows": one_shot,
        "repair_rows": repair,
        "pilot_generic_confirmation_scope": PILOT_GENERIC_CONFIRMATION_SCOPE,
        "pilot_generic_confirmation_rows": pilot_generic,
        "amendment_file_sha256_at_pilot": q3._sha256_file(amendment_path),
        "runner_file_sha256": q3._sha256_file(Path(__file__)),
        "http_attempt_ledger": ledger,
        "evidence_manifest": _evidence_manifest(model_root, excluded={summary_path}),
    }
    summary["summary_sha256"] = q3._stable_hash(summary)
    _require_secret_absent_from_value("pilot summary", summary, api_key)
    if existing_summary is not None:
        if existing_summary != summary:
            raise OfficialApiContractError("existing official API pilot summary differs from validated evidence")
    else:
        _write_json(summary_path, summary)
    _assert_secret_absent(model_root, api_key)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--amendment", type=Path, default=DEFAULT_AMENDMENT)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--phase", choices=("pilot",), default="pilot")
    args = parser.parse_args(argv)
    summary = run_pilot(
        amendment_path=args.amendment,
        provider_id=args.provider,
        output_root=args.output_root,
    )
    print(
        json.dumps(
            {
                "provider_id": args.provider,
                "status": summary["status"],
                "summary_sha256": summary["summary_sha256"],
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
