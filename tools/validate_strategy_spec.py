"""Validate a strategy module's declarative runtime/research contract."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _issue(*, severity: str, code: str, message: str) -> dict[str, str]:
    return {"severity": severity, "code": code, "message": message}


def _default_strategy_module() -> str:
    from config import get_config

    return str(get_config(reload=True).strategy.module)


def _looks_like_file_path(module_path: str) -> bool:
    return "/" in module_path or "\\" in module_path or module_path.endswith(".py")


def _strategy_source_path(strategy: object, *, module_path: str) -> Path | None:
    if _looks_like_file_path(module_path):
        path = Path(module_path)
        if path.suffix == "":
            path = path.with_suffix(".py")
        if path.is_file():
            return path
    module_name = getattr(getattr(strategy, "__class__", None), "__module__", "")
    module = sys.modules.get(str(module_name))
    raw_path = getattr(module, "__file__", None)
    if not raw_path:
        return None
    path = Path(raw_path)
    return path if path.is_file() else None


def _status_from_issues(issues: list[dict[str, str]], *, strict: bool) -> str:
    if any(issue["severity"] == "error" for issue in issues):
        return "fail"
    if strict and any(issue["severity"] == "warning" for issue in issues):
        return "fail"
    if any(issue["severity"] == "warning" for issue in issues):
        return "warn"
    return "pass"


def validate_strategy_spec_module(
    module_path: str,
    *,
    strict: bool = False,
    include_static: bool = True,
    allow_get_config: bool = False,
) -> dict[str, Any]:
    from core.strategy_spec import get_strategy_runtime_specs, validate_strategy_contract
    from strategies import load_strategy

    issues: list[dict[str, str]] = []
    try:
        strategy = load_strategy(str(module_path).strip())
        spec, risk_cfg = get_strategy_runtime_specs(module=strategy)
    except Exception as exc:
        issues.append(
            _issue(
                severity="error",
                code="strategy_load_failed",
                message=f"{type(exc).__name__}: {exc}",
            )
        )
        return {
            "ok": False,
            "status": "fail",
            "strict": bool(strict),
            "module": str(module_path),
            "strategy_spec": None,
            "risk_control": None,
            "static_check": None,
            "contract_check": {"ok": False, "status": "fail", "issues": issues},
            "issues": issues,
            "summary": {"error": 1, "warning": 0},
        }

    contract_check = validate_strategy_contract(spec, strict=strict)
    issues.extend(contract_check["issues"])

    static_check = None
    if include_static:
        source_path = _strategy_source_path(strategy, module_path=str(module_path))
        if source_path is None:
            issues.append(
                _issue(
                    severity="warning",
                    code="strategy_source_unavailable",
                    message="Strategy source path is unavailable; static source checks were skipped.",
                )
            )
        else:
            from tools.strategy_static_check import check_strategy_source

            static_check = check_strategy_source(
                source_path.read_text(encoding="utf-8"),
                path=str(source_path),
                allow_get_config=bool(allow_get_config),
            )
            issues.extend(static_check.get("issues") or [])

    status = _status_from_issues(issues, strict=strict)
    summary = {
        "error": sum(1 for issue in issues if issue["severity"] == "error"),
        "warning": sum(1 for issue in issues if issue["severity"] == "warning"),
    }
    return {
        "ok": status != "fail",
        "status": status,
        "strict": bool(strict),
        "module": str(module_path),
        "strategy_spec": spec.to_dict(),
        "risk_control": risk_cfg.to_dict(),
        "static_check": static_check,
        "contract_check": contract_check,
        "issues": issues,
        "summary": summary,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate STRATEGY_META as a declarative strategy contract.")
    parser.add_argument("module", nargs="?", help="Strategy module import path or repo-scoped .py path.")
    parser.add_argument("--module", dest="module_opt", default="", help="Strategy module import path.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat missing optional research-contract fields as a failing result.",
    )
    parser.add_argument("--skip-static", action="store_true", help="Skip AST/static source checks.")
    parser.add_argument(
        "--allow-get-config",
        action="store_true",
        help="Allow legacy strategies that call get_config() during static checks.",
    )
    parser.add_argument("--json-out", default="", help="Optional output JSON path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    module = str(args.module_opt or args.module or "").strip() or _default_strategy_module()
    payload = validate_strategy_spec_module(
        module,
        strict=bool(args.strict),
        include_static=not bool(args.skip_static),
        allow_get_config=bool(args.allow_get_config),
    )
    if str(args.json_out or "").strip():
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    print(
        json.dumps(
            {
                "ok": payload["ok"],
                "status": payload["status"],
                "module": payload["module"],
                "summary": payload["summary"],
            },
            ensure_ascii=True,
            sort_keys=True,
        )
    )
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
