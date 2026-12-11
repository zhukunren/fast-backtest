"""Discover managed Python sources and derive tool registry documentation."""

from __future__ import annotations

import ast
import json
import os
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INVENTORY = ROOT / "config" / "module_inventory.json"
TOOL_CATEGORIES = frozenset({"public", "automation", "worker", "internal"})
_FACTOR_PROJECT = PurePosixPath("projects/factor_research")


def import_relative_path(relative: str) -> str:
    """Translate a physical workspace path to its Python import-root-relative path."""
    path = PurePosixPath(relative.replace("\\", "/"))
    for source_root in (PurePosixPath("src"), _FACTOR_PROJECT / "src"):
        if path.is_relative_to(source_root):
            return path.relative_to(source_root).as_posix()
    return path.as_posix()


def factor_project_source_path(relative: str) -> str | None:
    """Return the public package path for a shipped factor project file."""
    path = PurePosixPath(relative.replace("\\", "/"))
    if path == _FACTOR_PROJECT / "__main__.py":
        return path.as_posix()
    if path in {
        _FACTOR_PROJECT / "src/factor_library/__init__.py",
        _FACTOR_PROJECT / "src/factor_library/generated/__init__.py",
    }:
        return import_relative_path(relative)
    if path.parent == _FACTOR_PROJECT / "src/factor_runtime" and path.suffix == ".py":
        return f"factor_runtime/{path.name}"
    if path.parent == _FACTOR_PROJECT / "src/factor_library/templates" and (
        path.name in {"__init__.py", "README.md"} or path.name.endswith(("_template.py", "_template.config.ini"))
    ):
        return f"factor_library/templates/{path.name}"
    return None


def workspace_python_paths(root: Path = ROOT) -> list[str]:
    """List existing tracked and non-ignored Python files, including Unicode paths."""
    try:
        completed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=str(root),
            capture_output=True,
            check=True,
        )
        paths = {
            item.decode("utf-8", errors="surrogateescape").replace("\\", "/")
            for item in completed.stdout.split(b"\0")
            if item and item.lower().endswith(b".py")
        }
    except (OSError, subprocess.SubprocessError):
        paths = {path.relative_to(root).as_posix() for path in root.rglob("*.py")}
    return sorted((path for path in paths if (root / path).is_file()), key=str.casefold)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate inventory key: {key}")
        result[key] = value
    return result


def load_inventory(path: Path = DEFAULT_INVENTORY) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)


def tool_entries(payload: object) -> dict[str, dict[str, Any]]:
    policy = payload.get("tool_entrypoint_policy") if isinstance(payload, Mapping) else None
    entries = policy.get("entries") if isinstance(policy, Mapping) else None
    if not isinstance(entries, dict) or not entries:
        raise ValueError("tool_entrypoint_policy.entries must be a non-empty object")
    for path, entry in entries.items():
        if (
            not isinstance(path, str)
            or not path.startswith(("tools/", "research/paper_q2_study/", "research/eswa_experiments/"))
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
    return tool_entries(load_inventory(path))


def tool_paths_for_category(payload: Mapping[str, Any], category: str) -> list[str]:
    return sorted(
        (path for path, entry in tool_entries(payload).items() if entry["category"] == category), key=str.casefold
    )


def render_tools_index(root: Path = ROOT, *, inventory: Mapping[str, Any] | None = None) -> str:
    inventory = load_inventory(root / "config" / "module_inventory.json") if inventory is None else inventory
    entries = tool_entries(inventory)
    research_patterns = tuple(
        pattern
        for family in inventory.get("module_families", [])
        if family["id"].startswith("research.") or family["id"] == "governance.research_archive"
        for pattern in family["paths"]
    )
    sections: dict[str, list[str]] = {name: [] for name in ("public", "automation", "internal", "research")}
    for relative in workspace_python_paths(root):
        if not relative.startswith(("tools/", "research/paper_q2_study/", "research/eswa_experiments/")):
            continue
        path = root / relative
        name = Path(os.path.relpath(path, root / "tools")).as_posix()
        doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8-sig"))) or ""
        description = next(
            (
                line.strip().removeprefix("- ")
                for line in doc.splitlines()
                if line.strip() not in {"", "用途:", "用途：", "用法:", "用法："}
            ),
            "—",
        ).replace("|", "\\|")
        category = entries.get(relative, {}).get("category", "internal")
        section = "research" if any(fnmatchcase(relative, pattern) for pattern in research_patterns) else category
        sections["internal" if section == "worker" else section].append(
            f"| [{name}]({name}) | {category} | {description} |"
        )
    lines = [
        "# 工具索引",
        "",
        "Status: active",
        "",
        "本页由 `python tools/audit_module_inventory.py --write-index` 自动生成，请勿手工编辑。",
        "入口类别、验证归属和维护性范围以 `config/module_inventory.json` 为准；用途取自模块 docstring。",
        "常用命令和完整协议见 [工具使用说明](README.md)。内部模块和 worker 由上层入口调用。",
        "日常从公共命令开始；自动化、内部实现和独立研究按需展开。分组不改变任何入口或验证要求。",
        "研究归属取自同一清单的 module_families；冻结源码、协议和产物仍由各研究目录维护。",
        "",
    ]
    titles = {
        "public": "公共命令",
        "automation": "自动化与验收",
        "internal": "内部实现与 worker",
        "research": "独立研究与归档",
    }
    for section, rows in sections.items():
        if not rows:
            continue
        title = f"{titles[section]}（{len(rows)} 个模块）"
        if section == "public":
            lines.extend([f"## {title}", ""])
        else:
            lines.extend(["<details>", f"<summary>{title}</summary>", ""])
        lines.extend(["| 模块 | 类别 | 用途 |", "| --- | --- | --- |", *rows, ""])
        if section != "public":
            lines.extend(["</details>", ""])
    return "\n".join(lines).rstrip() + "\n"
