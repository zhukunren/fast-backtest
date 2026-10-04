"""Audit active execution code for retired terminal-close branches."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_ACTIVE_ROOTS = ("app", "backtest", "config", "core", "data", "strategies", "trading", "web")
_LEGACY_TOKENS = ("tradable_only", "forced_window_close", "force_sell_at_end", "exit_is_forced")
_COMPATIBILITY_FILES = {
    "backtest/force_close.py",
    "config/models.py",
    "config/sections_trading.py",
    "core/config_validator.py",
}


def _source_files(root: Path) -> list[Path]:
    paths: list[Path] = []
    for name in _ACTIVE_ROOTS:
        base = root / name
        if not base.is_dir():
            continue
        paths.extend(path for path in base.rglob("*.py") if path.is_file() and "__pycache__" not in path.parts)
    return sorted(set(paths), key=lambda path: str(path.relative_to(root)).casefold())


def audit(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root).resolve()
    violations: list[dict[str, Any]] = []
    scanned = 0
    for path in _source_files(root):
        relative = path.relative_to(root).as_posix()
        if relative.startswith("web/strategy_library/"):
            continue
        scanned += 1
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            violations.append({"path": relative, "line": 0, "token": "read_failed", "message": str(exc)})
            continue
        for line_number, line in enumerate(lines, start=1):
            for token in _LEGACY_TOKENS:
                if token in line:
                    violations.append({"path": relative, "line": line_number, "token": token})
            if "force_close_mode" in line and relative not in _COMPATIBILITY_FILES:
                violations.append({"path": relative, "line": line_number, "token": "force_close_mode"})

    merge_path = root / "backtest" / "netvalue" / "merge.py"
    try:
        merge_source = merge_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        violations.append(
            {"path": "backtest/netvalue/merge.py", "line": 0, "token": "read_failed", "message": str(exc)}
        )
    else:
        if "setattr(" in merge_source:
            violations.append({"path": "backtest/netvalue/merge.py", "line": 0, "token": "runtime_setattr"})

    selection_path = root / "backtest" / "panel_native" / "selection.py"
    try:
        selection_source = selection_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        violations.append(
            {"path": "backtest/panel_native/selection.py", "line": 0, "token": "read_failed", "message": str(exc)}
        )
    else:
        if "np.argpartition" not in selection_source:
            violations.append(
                {"path": "backtest/panel_native/selection.py", "line": 0, "token": "missing_argpartition_topn"}
            )

    return {
        "schema_version": 1,
        "kind": "mark_to_market_active_path_audit",
        "ok": not violations,
        "scanned_python_files": scanned,
        "compatibility_files": sorted(_COMPATIBILITY_FILES, key=str.casefold),
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit active execution paths for retired terminal-close branches.")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)
    payload = audit(args.root)
    if args.json_out:
        output = args.json_out if args.json_out.is_absolute() else ROOT / args.json_out
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    if payload["ok"]:
        print(f"[OK] mark-to-market path audit files={payload['scanned_python_files']}")
        return 0
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
