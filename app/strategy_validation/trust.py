from __future__ import annotations

from pathlib import Path
from typing import Any

from core.research_identity import resolve_strategy_source


def _is_generated_source(path: Path, *, repo_root: Path) -> bool:
    generated_root = (repo_root / "strategy_library" / "generated").resolve()
    try:
        path.resolve().relative_to(generated_root)
    except ValueError:
        return False
    return True


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def build_validation_preflight(module: str, *, repo_root: Path) -> dict[str, Any]:
    source_path = resolve_strategy_source(module, repo_root=repo_root)
    issues: list[dict[str, str]] = []
    static_check: dict[str, Any] = {}
    security_check: dict[str, Any] = {"required": False, "ok": True, "status": "not_required"}

    if source_path is None:
        issues.append(
            {
                "severity": "error",
                "code": "strategy_source_unresolved",
                "message": f"strategy source could not be resolved: {module}",
            }
        )
    else:
        source = source_path.read_text(encoding="utf-8")
        from tools.strategy_static_check import check_strategy_source

        static_check = check_strategy_source(source, path=str(source_path))
        for item in static_check.get("issues", []) or []:
            if isinstance(item, dict) and str(item.get("severity") or "").casefold() == "error":
                issues.append(dict(item))

        in_repo = _is_within(source_path, repo_root)
        in_generated = _is_generated_source(source_path, repo_root=repo_root)
        declared_generated = str(module or "").strip().startswith("strategy_library.generated.")
        if not in_repo:
            issues.append(
                {
                    "severity": "error",
                    "code": "strategy_source_outside_repo",
                    "message": f"strategy source must resolve inside repository: {source_path}",
                }
            )
        if declared_generated and not in_generated:
            issues.append(
                {
                    "severity": "error",
                    "code": "generated_strategy_scope_invalid",
                    "message": f"generated strategy resolved outside strategy_library/generated: {source_path}",
                }
            )

        if in_generated:
            security_check = {"required": True, "ok": True, "status": "pass"}
            try:
                from tools.strategy_authoring.security import validate_strategy_code_security

                validate_strategy_code_security(source, source=str(source_path))
            except Exception as exc:
                security_check = {
                    "required": True,
                    "ok": False,
                    "status": "fail",
                    "error": str(exc),
                }
                issues.append(
                    {
                        "severity": "error",
                        "code": "strategy_security_failed",
                        "message": str(exc),
                    }
                )

    return {
        "ok": not issues,
        "status": "pass" if not issues else "fail",
        "module": str(module or "").strip(),
        "source_path": str(source_path) if source_path is not None else "",
        "static_check": static_check,
        "security_check": security_check,
        "issues": issues,
    }


__all__ = ["build_validation_preflight", "resolve_strategy_source"]
