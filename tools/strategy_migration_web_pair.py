"""Compare Web strategy owners with their retired root-source counterparts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.benchmark_v1_financial_digest import compare_financial_snapshots
from tools.strategy_migration_digest import compare_manifests
from tools.strategy_migration_local_capture import capture_local_panel
from tools.strategy_migration_matrix import _write_json


WEB_ROOT = ROOT / "web" / "strategy_library"
STRATEGY_ROOT = ROOT / "strategy_library"
STAR_OVERRIDE = "codex_2021_now_star_chinext_3x2"


def _web_names() -> tuple[str, ...]:
    return tuple(
        path.name
        for path in sorted(WEB_ROOT.iterdir(), key=lambda item: item.name.casefold())
        if path.is_dir() and (path / "strategy.py").is_file() and (path / "config.ini").is_file()
    )


def _legacy_path(name: str) -> Path:
    if name == STAR_OVERRIDE:
        path = STRATEGY_ROOT / "generated" / f"{name}.py"
        if path.is_file():
            return path
    candidates = sorted(
        (path for path in STRATEGY_ROOT.rglob(f"{name}.py") if path.is_file()),
        key=lambda path: str(path).casefold(),
    )
    if len(candidates) != 1:
        raise ValueError(f"legacy mapping for {name!r} is ambiguous: {candidates}")
    return candidates[0]


def _module_name(path: Path) -> str:
    return ".".join(path.relative_to(ROOT).with_suffix("").parts)


def _candidate_dir(candidate_root: Path, index: int, name: str) -> Path:
    expected = candidate_root / "captures" / (
        f"{index:03d}_web_strategy_library_{name}_strategy"
    )
    if expected.is_dir():
        return expected
    matches = sorted(
        candidate_root.glob(f"captures/*_web_strategy_library_{name}_strategy"),
        key=lambda path: str(path).casefold(),
    )
    if len(matches) != 1:
        raise ValueError(f"candidate capture for {name!r} is missing or ambiguous: {matches}")
    return matches[0]


def _paired_manifest(baseline_dir: Path, candidate_manifest: Path) -> Path:
    payload = json.loads((baseline_dir / "stage_evidence" / "manifest.json").read_text(encoding="utf-8"))
    candidate = json.loads(candidate_manifest.read_text(encoding="utf-8"))
    payload["identity"]["strategy_name"] = candidate["identity"]["strategy_name"]
    output = baseline_dir / "stage_evidence" / "manifest_web_identity.json"
    output.write_text(json.dumps(payload, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    return output


def pair_web_strategy(
    *,
    candidate_root: Path,
    output_dir: Path,
    panel_path: Path,
    stock_basic: Path,
    trade_calendar: Path,
    auxiliary_data_dir: Path,
    stock_codes: tuple[str, ...],
    start: str,
    end: str,
) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    candidate_root = candidate_root.resolve()
    results: list[dict[str, Any]] = []
    for index, name in enumerate(_web_names()):
        web_dir = WEB_ROOT / name
        legacy = _legacy_path(name)
        baseline_dir = output_dir / f"{index:03d}_{name}"
        capture_local_panel(
            baseline_dir,
            module=_module_name(legacy),
            panel_path=panel_path,
            stock_basic_path=stock_basic,
            trade_calendar_path=trade_calendar,
            auxiliary_data_dir=auxiliary_data_dir,
            allow_index=True,
            source_path=legacy,
            owner_name=f"baseline/{legacy.relative_to(ROOT).as_posix()}",
            config_path=web_dir / "config.ini",
            stock_codes=stock_codes,
            start=start,
            end=end,
        )
        candidate_dir = _candidate_dir(candidate_root, index, name)
        candidate_stage = candidate_dir / "stage_evidence" / "manifest.json"
        baseline_stage = _paired_manifest(baseline_dir, candidate_stage)
        stage = compare_manifests(baseline_stage, candidate_stage)
        financial = compare_financial_snapshots(
            baseline_dir / "financial_evidence" / "manifest.json",
            candidate_dir / "financial_evidence" / "manifest.json",
        )
        results.append(
            {
                "owner": f"web/strategy_library/{name}/strategy.py",
                "legacy_source": legacy.relative_to(ROOT).as_posix(),
                "source_sha256": {
                    "legacy": stage["source_identity"]["baseline"],
                    "web": stage["source_identity"]["candidate"],
                },
                "stage_equal": bool(stage["equal"]),
                "financial_equal": bool(financial["equal"]),
                "stage": stage,
                "financial": financial,
            }
        )
    passed = [item for item in results if item["stage_equal"] and item["financial_equal"]]
    report = {
        "schema_version": 1,
        "kind": "strategy_migration_web_pair",
        "scope": "web_strategy_library",
        "baseline_kind": "retired_root_strategy",
        "candidate_kind": "web_canonical_strategy",
        "owner_count": len(results),
        "passed_count": len(passed),
        "failed_count": len(results) - len(passed),
        "source_equivalence": len(results) > 0 and len(passed) == len(results),
        "decision_program_equivalence": False,
        "results": results,
    }
    _write_json(output_dir / "report.json", report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare Web owners with retired root implementations.")
    parser.add_argument("--candidate-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--panel-path", required=True, type=Path)
    parser.add_argument("--stock-basic", required=True, type=Path)
    parser.add_argument("--trade-calendar", required=True, type=Path)
    parser.add_argument("--auxiliary-data-dir", required=True, type=Path)
    parser.add_argument("--stock-codes", required=True)
    parser.add_argument("--start", default="20250102")
    parser.add_argument("--end", default="20250331")
    args = parser.parse_args(argv)
    try:
        codes = tuple(sorted({item.strip().upper() for item in args.stock_codes.split(",") if item.strip()}, key=str.casefold))
        if not codes:
            raise ValueError("stock-codes must be non-empty")
        report = pair_web_strategy(
            candidate_root=args.candidate_root,
            output_dir=args.output_dir,
            panel_path=args.panel_path,
            stock_basic=args.stock_basic,
            trade_calendar=args.trade_calendar,
            auxiliary_data_dir=args.auxiliary_data_dir,
            stock_codes=codes,
            start=args.start,
            end=args.end,
        )
        print(json.dumps({"owner_count": report["owner_count"], "passed_count": report["passed_count"], "failed_count": report["failed_count"]}, ensure_ascii=True))
        return 0 if report["failed_count"] == 0 else 1
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["main", "pair_web_strategy"]
