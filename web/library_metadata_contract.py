"""Web strategy source identity and authored-description contract owner."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

_STRATEGY_DESCRIPTION_MANIFEST_NAME = "strategy_description.json"
_STRATEGY_DESCRIPTION_SCHEMA_VERSION = 2
_CANONICAL_STRATEGY_MODULE_PREFIX = "strategy_library."
_DESCRIPTION_PROFILE_FIELDS = (
    "title",
    "summary",
    "buy_logic",
    "sell_logic",
    "position_text",
    "style_label",
)
_FAMILY_SPECS: tuple[tuple[str, str, str], ...] = (
    ("strategy_library.builtin", "builtin", "内置"),
    ("strategy_library.generated", "generated", "生成"),
    ("strategy_library.custom", "custom", "自定义"),
    ("strategy_library.validated", "validated", "已验证"),
)
_LOCAL_FAMILY = ("library", "策略库")
_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def module_basename(module: str) -> str:
    return module.rsplit(".", 1)[-1] if "." in module else module


def is_local_strategy_module(module: Any) -> bool:
    text = str(module or "").strip()
    return bool(text) and ("/" in text or "\\" in text or text.lower().endswith(".py"))


def is_canonical_strategy_module(module: Any) -> bool:
    text = str(module or "").strip()
    return text.startswith(_CANONICAL_STRATEGY_MODULE_PREFIX)


def resolve_library_strategy_file(directory: Path, module: Any) -> Path | None:
    """Resolve a local strategy file without allowing directory traversal."""
    text = str(module or "").strip()
    if not is_local_strategy_module(text):
        return None
    candidate = Path(text)
    if candidate.is_absolute():
        return None
    try:
        base = directory.resolve()
        resolved = (directory / candidate).resolve()
        resolved.relative_to(base)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved if resolved.is_file() else None


def library_strategy_source_issue(directory: Path, module: Any) -> str:
    text = str(module or "").strip()
    if not text:
        return "missing_strategy_module"
    if not is_local_strategy_module(text):
        return "external_module_reference"
    if resolve_library_strategy_file(directory, text) is None:
        return "strategy_file_not_found"
    return ""


def local_source_file_name(directory: Path, source_path: Path | None) -> str | None:
    if source_path is None:
        return None
    try:
        return source_path.resolve().relative_to(directory.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        try:
            return source_path.resolve().relative_to(_PROJECT_ROOT.resolve()).as_posix()
        except (OSError, RuntimeError, ValueError):
            return source_path.name


def source_file_signature(directory: Path, source_path: Path | None) -> dict[str, Any]:
    if source_path is None or not source_path.is_file():
        return {}
    try:
        data = source_path.read_bytes()
    except OSError:
        return {}
    return {
        "file": local_source_file_name(directory, source_path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


def stable_payload_hash(payload: Any) -> str:
    text = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def short_hash(value: Any, length: int = 12) -> str:
    text = str(value or "").strip()
    return text[:length] if text else ""


def expected_source_signature(
    directory: Path | None,
    strat_cfg: dict[str, Any],
) -> dict[str, Any]:
    if directory is None:
        return {}
    module = strat_cfg.get("strategy.module")
    return source_file_signature(
        directory,
        resolve_library_strategy_file(directory, module),
    )


def normalize_module_id(module: Any) -> str:
    text = str(module or "").strip().replace("\\", ".").replace("/", ".")
    return ".".join(part for part in text.split(".") if part)


def pretty_name(value: str) -> str:
    tokens = re.split(r"[_\-\s]+", value.strip())
    output: list[str] = []
    for token in tokens:
        if not token:
            continue
        if token.isdigit() or token.isupper():
            output.append(token)
        elif len(token) <= 3 and token.isalpha():
            output.append(token.upper())
        else:
            output.append(token.capitalize())
    return " ".join(output) or value


def family_info(module: str) -> tuple[str, str]:
    if is_local_strategy_module(module):
        return _LOCAL_FAMILY
    for prefix, family, label in _FAMILY_SPECS:
        if module.startswith(prefix):
            return family, label
    return "unknown", "未知"


def description_result(
    status: str,
    diagnostics: list[str],
    *,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "manifest_file": _STRATEGY_DESCRIPTION_MANIFEST_NAME,
        "diagnostics": diagnostics,
        "manifest": manifest,
    }


def validate_profile(profile: Any) -> list[str]:
    if not isinstance(profile, dict):
        return ["profile 必须是对象"]
    failures: list[str] = []
    for field in _DESCRIPTION_PROFILE_FIELDS:
        value = profile.get(field)
        if not isinstance(value, str) or not value.strip():
            failures.append(f"profile.{field} 必须是非空字符串")
    return failures


def validate_runtime(runtime: Any) -> list[str]:
    if not isinstance(runtime, dict):
        return ["runtime 必须是对象"]
    failures: list[str] = []
    for field in ("top_n", "portfolio_num_j", "portfolio_num_i"):
        value = runtime.get(field)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
        ):
            failures.append(f"runtime.{field} 必须是正整数")
    for field in ("use_index_timing", "use_board_timing", "require_board_member"):
        value = runtime.get(field)
        if value is not None and not isinstance(value, bool):
            failures.append(f"runtime.{field} 必须是布尔值")
    risk_control = runtime.get("risk_control")
    if risk_control is not None and not isinstance(risk_control, dict):
        failures.append("runtime.risk_control 必须是对象或 null")
    return failures


def validate_investor_explanation(explanation: Any) -> list[str]:
    if not isinstance(explanation, dict):
        return ["investor_explanation 必须是对象"]
    failures: list[str] = []
    for side in ("buy", "sell"):
        section = explanation.get(side)
        if not isinstance(section, dict):
            failures.append(f"investor_explanation.{side} 必须是对象")
            continue
        if not isinstance(section.get("summary"), str) or not section["summary"].strip():
            failures.append(f"investor_explanation.{side}.summary 必须是非空字符串")
        groups = section.get("groups")
        if not isinstance(groups, list) or not groups:
            failures.append(f"investor_explanation.{side}.groups 必须是非空数组")
            continue
        for group_index, group in enumerate(groups):
            prefix = f"investor_explanation.{side}.groups[{group_index}]"
            if not isinstance(group, dict):
                failures.append(f"{prefix} 必须是对象")
                continue
            if not isinstance(group.get("title"), str) or not group["title"].strip():
                failures.append(f"{prefix}.title 必须是非空字符串")
            items = group.get("items")
            if not isinstance(items, list) or not items:
                failures.append(f"{prefix}.items 必须是非空数组")
                continue
            for item_index, item in enumerate(items):
                item_prefix = f"{prefix}.items[{item_index}]"
                if not isinstance(item, dict):
                    failures.append(f"{item_prefix} 必须是对象")
                    continue
                for field in ("title", "description"):
                    value = item.get(field)
                    if not isinstance(value, str) or not value.strip():
                        failures.append(f"{item_prefix}.{field} 必须是非空字符串")
    return failures


def validate_indicators(indicators: Any) -> list[str]:
    if indicators is None:
        return []
    if not isinstance(indicators, list):
        return ["indicators 必须是数组"]
    failures: list[str] = []
    for index, indicator in enumerate(indicators):
        prefix = f"indicators[{index}]"
        if not isinstance(indicator, dict):
            failures.append(f"{prefix} 必须是对象")
            continue
        if not isinstance(indicator.get("name"), str) or not indicator["name"].strip():
            failures.append(f"{prefix}.name 必须是非空字符串")
        formula = indicator.get("formula")
        valid_formula = isinstance(formula, str) and bool(formula.strip())
        valid_formula = valid_formula or (
            isinstance(formula, list)
            and bool(formula)
            and all(isinstance(line, str) and line.strip() for line in formula)
        )
        if not valid_formula:
            failures.append(f"{prefix}.formula 必须是非空字符串或字符串数组")
    return failures


def read_strategy_description_manifest(
    directory: Path,
    source_path: Path | None,
) -> dict[str, Any]:
    """Read and verify one authored description against its local source."""
    manifest_path = directory / _STRATEGY_DESCRIPTION_MANIFEST_NAME
    if not manifest_path.is_file():
        return description_result(
            "missing",
            [f"缺少 {_STRATEGY_DESCRIPTION_MANIFEST_NAME}"],
        )
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return description_result(
            "invalid",
            [f"{_STRATEGY_DESCRIPTION_MANIFEST_NAME} JSON 格式无效：第 {exc.lineno} 行"],
        )
    except (OSError, UnicodeError) as exc:
        return description_result(
            "unavailable",
            [f"无法读取 {_STRATEGY_DESCRIPTION_MANIFEST_NAME}：{exc}"],
        )
    if not isinstance(raw, dict):
        return description_result("invalid", ["策略描述顶层必须是对象"])

    failures: list[str] = []
    if raw.get("schema_version") != _STRATEGY_DESCRIPTION_SCHEMA_VERSION:
        failures.append(f"schema_version 必须为 {_STRATEGY_DESCRIPTION_SCHEMA_VERSION}")
    authoring = raw.get("authoring")
    if not isinstance(authoring, dict):
        failures.append("authoring 必须是对象")
    elif authoring.get("method") != "llm_source_review":
        failures.append("authoring.method 必须为 llm_source_review")
    failures.extend(validate_profile(raw.get("profile")))
    failures.extend(validate_runtime(raw.get("runtime")))
    failures.extend(validate_investor_explanation(raw.get("investor_explanation")))
    failures.extend(validate_indicators(raw.get("indicators")))
    for side in ("buy", "sell"):
        if not isinstance(raw.get(side), (list, dict)) or not raw[side]:
            failures.append(f"{side} 必须是非空数组或对象")

    source = raw.get("source")
    if not isinstance(source, dict):
        failures.append("source 必须是对象")
        source = {}
    declared_file = str(source.get("file") or "").strip().replace("\\", "/")
    declared_sha256 = str(source.get("sha256") or "").strip().casefold()
    if not re.fullmatch(r"[0-9a-f]{64}", declared_sha256):
        failures.append("source.sha256 必须是 64 位小写十六进制摘要")
    resolved_source_path = source_path
    expected_file = local_source_file_name(directory, resolved_source_path)
    if resolved_source_path is None or expected_file is None:
        failures.append("策略源码不存在，无法绑定描述")
    elif declared_file != expected_file:
        failures.append(
            f"source.file={declared_file or '<empty>'} 与策略文件 {expected_file} 不一致"
        )
    if failures:
        return description_result("invalid", failures)

    assert resolved_source_path is not None
    try:
        actual_sha256 = hashlib.sha256(resolved_source_path.read_bytes()).hexdigest()
    except OSError as exc:
        return description_result("unavailable", [f"无法读取策略源码：{exc}"])
    if actual_sha256 != declared_sha256:
        return description_result(
            "stale",
            ["策略描述的 source.sha256 与当前策略源码不一致"],
        )
    return description_result("verified", [], manifest=raw)


__all__ = [
    "description_result",
    "expected_source_signature",
    "family_info",
    "is_canonical_strategy_module",
    "is_local_strategy_module",
    "library_strategy_source_issue",
    "local_source_file_name",
    "module_basename",
    "normalize_module_id",
    "pretty_name",
    "read_strategy_description_manifest",
    "resolve_library_strategy_file",
    "short_hash",
    "source_file_signature",
    "stable_payload_hash",
    "validate_indicators",
    "validate_investor_explanation",
    "validate_profile",
    "validate_runtime",
]
