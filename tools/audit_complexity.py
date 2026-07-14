from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_THRESHOLD = 30
ACTIVE_SOURCE_PATHS = (
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "runtime_lifecycle",
    "src",
    "strategies",
    "strategy_library",
    "tests",
    "tests_support",
    "tools",
    "trading",
    "web",
)

# Keep this empty while the active source tree has no threshold exceptions.
COMPLEXITY_BUDGETS: dict[str, int] = {}

_MESSAGE_RE = re.compile(r"^`(?P<symbol>.+)` is too complex \((?P<complexity>\d+) > \d+\)$")


@dataclass(frozen=True, slots=True)
class ComplexityRecord:
    path: str
    symbol: str
    complexity: int
    line: int

    @property
    def key(self) -> str:
        return f"{self.path}::{self.symbol}"


def parse_ruff_diagnostics(payload: Iterable[Mapping[str, Any]], *, root: Path = ROOT) -> list[ComplexityRecord]:
    records: list[ComplexityRecord] = []
    root_resolved = root.resolve()
    for item in payload:
        if str(item.get("code") or "") != "C901":
            continue
        match = _MESSAGE_RE.match(str(item.get("message") or ""))
        if match is None:
            raise ValueError(f"unrecognized Ruff C901 message: {item.get('message')!r}")
        raw_path = Path(str(item.get("filename") or ""))
        resolved_path = raw_path.resolve() if raw_path.is_absolute() else (root_resolved / raw_path).resolve()
        relative_path = resolved_path.relative_to(root_resolved).as_posix()
        location = item.get("location")
        line = int(location.get("row") or 0) if isinstance(location, Mapping) else 0
        records.append(
            ComplexityRecord(
                path=relative_path,
                symbol=match.group("symbol"),
                complexity=int(match.group("complexity")),
                line=line,
            )
        )
    return sorted(records, key=lambda item: (item.path.casefold(), item.line, item.symbol.casefold()))


def evaluate_complexity(
    records: Iterable[ComplexityRecord],
    *,
    threshold: int = DEFAULT_THRESHOLD,
    budgets: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    effective_budgets = dict(COMPLEXITY_BUDGETS if budgets is None else budgets)
    hotspots = sorted(
        (record for record in records if record.complexity > threshold),
        key=lambda item: (-item.complexity, item.path.casefold(), item.symbol.casefold()),
    )
    violations: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in hotspots:
        seen.add(record.key)
        budget = effective_budgets.get(record.key)
        if budget is None:
            violations.append({"kind": "unbudgeted_complexity", **asdict(record), "threshold": threshold})
        elif record.complexity > int(budget):
            violations.append(
                {"kind": "complexity_budget_exceeded", **asdict(record), "budget": int(budget)}
            )

    stale_budgets = sorted(set(effective_budgets) - seen, key=str.casefold)
    for key in stale_budgets:
        violations.append(
            {
                "kind": "stale_complexity_budget",
                "key": key,
                "budget": int(effective_budgets[key]),
                "threshold": threshold,
            }
        )
    return {
        "ok": not violations,
        "threshold": int(threshold),
        "hotspots": [asdict(record) for record in hotspots],
        "budgets": effective_budgets,
        "stale_budgets": stale_budgets,
        "violations": violations,
    }


def collect_complexity(*, root: Path = ROOT, threshold: int = DEFAULT_THRESHOLD) -> list[ComplexityRecord]:
    command = [
        sys.executable,
        "-m",
        "ruff",
        "check",
        *ACTIVE_SOURCE_PATHS,
        "--select",
        "C901",
        "--config",
        f"lint.mccabe.max-complexity={int(threshold)}",
        "--output-format",
        "json",
    ]
    completed = subprocess.run(
        command,
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode not in {0, 1}:
        raise RuntimeError(completed.stderr.strip() or f"Ruff complexity scan failed: rc={completed.returncode}")
    payload = json.loads(completed.stdout or "[]")
    if not isinstance(payload, list):
        raise RuntimeError("Ruff complexity output must be a JSON list")
    return parse_ruff_diagnostics(payload, root=root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit cyclomatic-complexity debt ceilings for active Python source.")
    parser.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD)
    parser.add_argument("--json-out", default="")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    payload = evaluate_complexity(
        collect_complexity(root=ROOT, threshold=args.threshold),
        threshold=args.threshold,
    )
    if args.json_out:
        out = Path(args.json_out)
        out = out if out.is_absolute() else ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")
    if payload["violations"]:
        for violation in payload["violations"]:
            print(f"[FAIL] {violation['kind']}: {violation.get('key') or violation.get('path')}")
        return 1
    if not args.quiet:
        print(f"[OK] complexity audit: hotspots={len(payload['hotspots'])} threshold={payload['threshold']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
