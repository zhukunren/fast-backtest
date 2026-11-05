"""Read the single tool registry and derive its documentation."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INVENTORY = ROOT / "config" / "module_inventory.json"
TOOL_CATEGORIES = frozenset({"public", "automation", "worker", "internal"})


def tool_entries(payload: object) -> dict[str, dict[str, Any]]:
    policy = payload.get("tool_entrypoint_policy") if isinstance(payload, Mapping) else None
    entries = policy.get("entries") if isinstance(policy, Mapping) else None
    if not isinstance(entries, dict) or not entries:
        raise ValueError("tool_entrypoint_policy.entries must be a non-empty object")
    for path, entry in entries.items():
        if (
            not isinstance(path, str)
            or not path.startswith("tools/")
            or not path.endswith(".py")
            or "\\" in path
            or ".." in Path(path).parts
        ):
            raise ValueError(f"invalid tool path: {path!r}")
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("category"), str)
            or entry["category"] not in TOOL_CATEGORIES
        ):
            raise ValueError(f"invalid tool category: {path}")
        if not isinstance(entry.get("maintainability_exempt", False), bool):
            raise ValueError(f"maintainability_exempt must be a boolean: {path}")
        if "change_rule" in entry and (not isinstance(entry["change_rule"], str) or not entry["change_rule"].strip()):
            raise ValueError(f"change_rule must be a non-empty string: {path}")
        if set(entry) - {"category", "change_rule", "maintainability_exempt"}:
            raise ValueError(f"unknown tool registry fields: {path}")
    return entries


def load_tool_entries(path: Path = DEFAULT_INVENTORY) -> dict[str, dict[str, Any]]:
    return tool_entries(json.loads(path.read_text(encoding="utf-8")))


def tool_paths_for_category(payload: Mapping[str, Any], category: str) -> list[str]:
    return sorted(
        (path for path, entry in tool_entries(payload).items() if entry["category"] == category), key=str.casefold
    )


def render_tools_index(root: Path = ROOT, *, entries: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    entries = load_tool_entries(root / "config" / "module_inventory.json") if entries is None else entries
    lines = [
        "# 工具索引",
        "",
        "Status: active",
        "",
        "本页由 `python tools/audit_module_inventory.py --write-index` 自动生成，请勿手工编辑。",
        "入口类别、验证归属和维护性范围以 `config/module_inventory.json` 为准；用途取自模块 docstring。",
        "常用命令和完整协议见 [工具使用说明](README.md)。内部模块和 worker 由上层入口调用。",
        "",
        "| 模块 | 类别 | 用途 |",
        "| --- | --- | --- |",
    ]
    for path in sorted((root / "tools").rglob("*.py"), key=lambda item: item.as_posix().casefold()):
        relative = path.relative_to(root).as_posix()
        name = path.relative_to(root / "tools").as_posix()
        doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8-sig"))) or ""
        description = doc.splitlines()[0].strip().replace("|", "\\|") if doc else "—"
        category = entries.get(relative, {}).get("category", "internal")
        lines.append(f"| [{name}]({name}) | {category} | {description} |")
    return "\n".join(lines) + "\n"
