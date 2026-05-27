from __future__ import annotations

import ast
import json
import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping

from .llm_client import LLMClient

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_ALLOWED_OVERRIDE_SECTIONS = {
    "portfolio",
    "execution",
    "tradability",
    "fees_taxes",
    "settlement",
    "margin",
    "short_borrow",
    "order_controls",
    "liquidity",
    "observability",
    "compatibility",
}


def ensure_engine_v2_importable(repo_root: Path | str = ".") -> None:
    src_path = Path(repo_root).resolve() / "projects" / "engine_v2" / "src"
    if not src_path.is_dir():
        raise FileNotFoundError(f"Engine V2 source path does not exist: {src_path}")
    src_text = str(src_path)
    if not any(Path(path).resolve() == src_path for path in sys.path if path):
        sys.path.insert(0, src_text)


class V2RuleGenerator:
    """Generate template-constrained Engine V2 rule profiles from natural language."""

    def __init__(
        self,
        client: LLMClient,
        *,
        repo_root: Path | str = ".",
        temperature: float = 0.2,
        max_tokens: int = 2500,
    ) -> None:
        self.client = client
        self.repo_root = Path(repo_root)
        self.temperature = temperature
        self.max_tokens = max_tokens

    def generate(
        self,
        request: str,
        *,
        template_id: str = "cn_a_share_cash_v1",
        owner: str = "ai_rule_generator",
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        ensure_engine_v2_importable(self.repo_root)
        from engine_v2.rules import build_ai_rule_authoring_contract, build_ai_draft_rule_profile
        from engine_v2.rules.validators import validate_rule_profile_schema, validate_rule_profile_semantics

        contract = build_ai_rule_authoring_contract()
        prompt = self._build_prompt(request=request, contract=contract, template_id=template_id)
        response = self.client.chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你是 Engine V2 交易规则生成器。只输出 JSON 对象，"
                        "不要输出 Python 代码或 Markdown 解释。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=self.max_tokens if max_tokens is None else max_tokens,
        )
        overrides = extract_rule_overrides_json(response)
        draft = build_ai_draft_rule_profile(template_id=template_id, owner=owner, overrides=overrides)
        validate_rule_profile_schema(draft)
        validate_rule_profile_semantics(draft, runtime_mode=draft.metadata.runtime_scope)
        approved = approve_generated_rule_profile(draft, approved_by=owner, note="ai generated local rule")
        compiled = compile_generated_rule_profile(approved, repo_root=self.repo_root)
        return {
            "overrides": overrides,
            "draft_profile": draft,
            "approved_profile": approved,
            "compiled_rules": compiled,
        }

    def _build_prompt(self, *, request: str, contract: Mapping[str, Any], template_id: str) -> str:
        contract_json = json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True)
        return f"""
请根据用户需求生成 Engine V2 回测/交易规则 overrides。

用户需求:
{request}

基础模板:
{template_id}

输出要求:
1. 只输出 JSON 对象，不要 Markdown，不要代码块。
2. JSON 顶层只能包含这些 section 的子集: portfolio, execution, tradability, fees_taxes, settlement, margin, short_borrow, order_controls, liquidity, observability, compatibility。
3. 不要输出 metadata。审批状态由系统控制。
4. 只使用 contract 中 implemented 的 production 可编译组合。
5. planned 规则族只能在说明中出现，不能进入 JSON。
6. 如果用户需求超出当前 implemented 能力，选择最接近的 implemented 组合，并保持可编译。

Engine V2 authoring contract:
{contract_json}
""".strip()


def extract_rule_overrides_json(text: str) -> dict[str, dict[str, Any]]:
    raw = _extract_json_text(text)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"v2_rule_json_invalid: {exc}") from None
    if not isinstance(payload, dict):
        raise ValueError("v2_rule_json_invalid: root must be an object.")
    if "metadata" in payload:
        raise ValueError("v2_rule_json_invalid: metadata overrides are not allowed.")
    normalized: dict[str, dict[str, Any]] = {}
    for section, value in payload.items():
        section_name = str(section)
        if section_name not in _ALLOWED_OVERRIDE_SECTIONS:
            raise ValueError(f"v2_rule_json_invalid: unsupported section {section_name!r}.")
        if not isinstance(value, dict):
            raise ValueError(f"v2_rule_json_invalid: section {section_name!r} must be an object.")
        normalized[section_name] = dict(value)
    return normalized


def approve_generated_rule_profile(spec: Any, *, approved_by: str, note: str) -> Any:
    return replace(
        spec,
        metadata=replace(
            spec.metadata,
            approval_status="approved",
            approved_by=str(approved_by),
            approval_note=str(note),
        ),
    )


def compile_generated_rule_profile(spec: Any, *, repo_root: Path | str = ".") -> Any:
    ensure_engine_v2_importable(repo_root)
    from engine_v2.rules import compile_rule_profile

    return compile_rule_profile(spec, runtime_mode=spec.metadata.runtime_scope)


def render_rule_module(profile: Any) -> str:
    manifest = profile.to_manifest()
    return (
        "from __future__ import annotations\n\n"
        "from engine_v2.rules.serialization import deserialize_rule_profile\n\n"
        f"_RULE_PROFILE_PAYLOAD = {repr(manifest)}\n\n"
        "def build_rule_profile():\n"
        "    return deserialize_rule_profile(_RULE_PROFILE_PAYLOAD)\n\n"
        "RuleProfile = build_rule_profile()\n"
    )


def write_rule_module(profile: Any, path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    code = render_rule_module(profile)
    ast.parse(code)
    target.write_text(code, encoding="utf-8")
    return target


def _extract_json_text(text: str) -> str:
    body = str(text or "").strip()
    fence = _JSON_FENCE_RE.search(body)
    if fence:
        return fence.group(1).strip()
    start = body.find("{")
    end = body.rfind("}")
    if start >= 0 and end > start:
        return body[start : end + 1].strip()
    return body


__all__ = [
    "V2RuleGenerator",
    "approve_generated_rule_profile",
    "compile_generated_rule_profile",
    "ensure_engine_v2_importable",
    "extract_rule_overrides_json",
    "render_rule_module",
    "write_rule_module",
]
