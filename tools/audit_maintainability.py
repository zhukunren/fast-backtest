from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LINE_LIMIT = 1200
ACTIVE_SOURCE_ROOTS = {
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "runtime_lifecycle",
    "strategies",
    "strategy_library",
    "tests",
    "tests_support",
    "tools",
    "trading",
    "web",
}

OVERSIZE_FILE_BUDGETS: dict[str, int] = {
    "backtest/netvalue/positions.py": 1770,
    "data/market_data.py": 1471,
    "strategies/templates/template.py": 1212,
    "tests/test_agent_runtime.py": 1399,
    "tests/test_broker_edge_regressions.py": 1203,
    "tests/test_batch_session_cache.py": 3115,
    "tools/updata_localdata.py": 1583,
    "web/exporter.py": 1869,
    "web/library.py": 3953,
    "web/tests/test_library_regressions.py": 2409,
}


@dataclass(frozen=True, slots=True)
class FileSizeRecord:
    path: str
    lines: int


def collect_python_files(root: Path = ROOT) -> list[Path]:
    try:
        completed = subprocess.run(
            ["git", "ls-files", "*.py"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=True,
        )
        raw_paths = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
        paths = [root / raw for raw in raw_paths]
    except Exception:
        paths = list(root.rglob("*.py"))
    return sorted((path for path in paths if _is_active_source_path(root, path)), key=lambda path: _relative(root, path).casefold())


def measure_files(paths: Iterable[Path], *, root: Path = ROOT) -> list[FileSizeRecord]:
    records: list[FileSizeRecord] = []
    for path in paths:
        try:
            line_count = len(path.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            continue
        records.append(FileSizeRecord(path=_relative(root, path), lines=line_count))
    return sorted(records, key=lambda item: (-item.lines, item.path.casefold()))


def evaluate_file_sizes(
    records: Iterable[FileSizeRecord],
    *,
    line_limit: int = DEFAULT_LINE_LIMIT,
    budgets: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    budgets = dict(OVERSIZE_FILE_BUDGETS if budgets is None else budgets)
    oversize = [record for record in records if record.lines > line_limit]
    violations: list[dict[str, Any]] = []
    for record in oversize:
        budget = budgets.get(record.path)
        if budget is None:
            violations.append(
                {
                    "kind": "unbudgeted_oversize_file",
                    "path": record.path,
                    "lines": record.lines,
                    "line_limit": line_limit,
                }
            )
        elif record.lines > budget:
            violations.append(
                {
                    "kind": "oversize_file_budget_exceeded",
                    "path": record.path,
                    "lines": record.lines,
                    "budget": budget,
                }
            )

    missing_budget_paths = sorted(path for path in budgets if not any(record.path == path for record in records))
    return {
        "ok": not violations,
        "line_limit": int(line_limit),
        "oversize": [{"path": record.path, "lines": record.lines} for record in oversize],
        "budgets": budgets,
        "missing_budget_paths": missing_budget_paths,
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit active Python files for maintainability size budgets.")
    parser.add_argument("--line-limit", type=int, default=DEFAULT_LINE_LIMIT)
    parser.add_argument("--json-out", default="", help="Optional JSON report output path.")
    parser.add_argument("--quiet", action="store_true", help="Only print failures.")
    args = parser.parse_args(argv)

    records = measure_files(collect_python_files(ROOT), root=ROOT)
    payload = evaluate_file_sizes(records, line_limit=args.line_limit)
    if args.json_out:
        out = Path(args.json_out)
        out = out if out.is_absolute() else ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    if payload["violations"]:
        for violation in payload["violations"]:
            print(f"[FAIL] {violation['kind']}: {violation['path']} lines={violation['lines']}")
        return 1
    if not args.quiet:
        print(f"[OK] maintainability audit: oversize={len(payload['oversize'])} limit={args.line_limit}")
    return 0


def _is_active_source_path(root: Path, path: Path) -> bool:
    relative = Path(_relative(root, path))
    if not relative.parts:
        return False
    if relative.parts[0] not in ACTIVE_SOURCE_ROOTS:
        return False
    lowered = tuple(part.casefold() for part in relative.parts)
    if "__pycache__" in lowered or "node_modules" in lowered:
        return False
    return True


def _relative(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


if __name__ == "__main__":
    raise SystemExit(main())
