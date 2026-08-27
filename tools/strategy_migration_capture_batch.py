"""Batch offline S8 capture diagnostics without production-path integration."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    from .strategy_migration_digest import MigrationDigestError, _read_json
    from .strategy_migration_evidence import record_evidence
    from .strategy_migration_matrix import _normalize_matrix, _write_json
except ImportError:
    from strategy_migration_digest import MigrationDigestError, _read_json
    from strategy_migration_evidence import record_evidence
    from strategy_migration_matrix import _normalize_matrix, _write_json


ROOT = Path(__file__).resolve().parents[1]
CAPTURE_TOOL = ROOT / "tools" / "strategy_migration_capture.py"


def _module_for_owner(owner: str) -> str | None:
    normalized = str(owner).replace("\\", "/")
    if not normalized.startswith("strategy_library/") or not normalized.endswith(".py"):
        return None
    return normalized[:-3].replace("/", ".")


def _safe_capture_name(index: int, owner: str) -> str:
    stem = owner.replace("\\", "_").replace("/", "_").replace(".py", "")
    return f"{index:03d}_{stem}"


def _json_tail(stdout: str) -> dict[str, Any] | None:
    try:
        value = json.loads(stdout.strip())
    except json.JSONDecodeError:
        value = None
    if isinstance(value, dict):
        return value
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _capture_one(*, module: str, output_dir: Path, timeout_sec: int) -> tuple[int, str, dict[str, Any] | None]:
    completed = subprocess.run(
        [
            sys.executable,
            str(CAPTURE_TOOL),
            "--output-dir",
            str(output_dir),
            "--module",
            module,
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=max(1, int(timeout_sec)),
        check=False,
    )
    return completed.returncode, completed.stdout[-4000:], _json_tail(completed.stdout)


def _mark_blocked(matrix_path: Path, owner: str, reason: str, output_path: Path) -> None:
    matrix = _normalize_matrix(_read_json(matrix_path), strict=False)
    for item in matrix["owners"]:
        if item["owner"] == owner:
            item["migration_status"] = "blocked"
            item["block_reason"] = reason
            break
    else:
        raise MigrationDigestError(f"unknown matrix owner: {owner}")
    _write_json(output_path, _normalize_matrix(matrix, strict=False))


def batch_capture(
    inventory_path: Path,
    output_dir: Path,
    *,
    timeout_sec: int = 120,
) -> dict[str, Any]:
    matrix = _normalize_matrix(_read_json(inventory_path), strict=False)
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    current_matrix = output_dir / "matrix_inventory.json"
    _write_json(current_matrix, matrix)
    results: list[dict[str, Any]] = []
    for index, owner_item in enumerate(matrix["owners"]):
        owner = owner_item["owner"]
        module = _module_for_owner(owner)
        if module is None:
            blocked_matrix = output_dir / f"matrix_blocked_{len(results) + 1:03d}.json"
            _mark_blocked(current_matrix, owner, "owner_scope_not_supported", blocked_matrix)
            current_matrix = blocked_matrix
            results.append(
                {"owner": owner, "status": "unsupported_on_fixture", "reason": "owner_scope_not_supported"}
            )
            continue
        capture_dir = output_dir / "captures" / _safe_capture_name(index, owner)
        try:
            returncode, stdout, payload = _capture_one(
                module=module,
                output_dir=capture_dir,
                timeout_sec=timeout_sec,
            )
        except subprocess.TimeoutExpired as exc:
            blocked_matrix = output_dir / f"matrix_blocked_{len(results) + 1:03d}.json"
            _mark_blocked(current_matrix, owner, "timeout", blocked_matrix)
            current_matrix = blocked_matrix
            results.append(
                {"owner": owner, "status": "failed", "reason": "timeout", "detail": str(exc)}
            )
            continue
        if returncode != 0 or not isinstance(payload, dict) or payload.get("status") != "captured":
            status = "unsupported_on_fixture" if "unsupported_on_fixture" in stdout else "failed"
            reason = payload.get("error") if isinstance(payload, dict) else "capture_failed"
            blocked_matrix = output_dir / f"matrix_blocked_{len(results) + 1:03d}.json"
            _mark_blocked(current_matrix, owner, str(reason), blocked_matrix)
            current_matrix = blocked_matrix
            results.append(
                {
                    "owner": owner,
                    "status": status,
                    "reason": reason,
                    "stdout_tail": stdout,
                }
            )
            continue
        try:
            next_matrix = output_dir / f"matrix_captured_{len(results) + 1:03d}.json"
            record_evidence(
                current_matrix,
                owner_name=owner,
                stage_manifest_path=capture_dir / "stage_evidence" / "manifest.json",
                financial_manifest_path=capture_dir / "financial_evidence" / "manifest.json",
                output_path=next_matrix,
            )
            current_matrix = next_matrix
        except (MigrationDigestError, OSError, KeyError, TypeError) as exc:
            results.append({"owner": owner, "status": "failed", "reason": f"record_failed: {exc}"})
            continue
        results.append(
            {
                "owner": owner,
                "status": "captured",
                "stage_overall_digest": payload.get("stage_overall_digest"),
                "financial_digest": payload.get("financial_digest"),
            }
        )

    final_matrix = output_dir / "matrix_final.json"
    final_matrix.write_bytes(current_matrix.read_bytes())
    counts: dict[str, int] = {}
    for result in results:
        status = str(result["status"])
        counts[status] = counts.get(status, 0) + 1
    report = {
        "schema_version": 1,
        "kind": "strategy_migration_capture_batch",
        "owner_count": len(results),
        "counts": counts,
        "results": results,
        "matrix_final": str(final_matrix),
    }
    _write_json(output_dir / "report.json", report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Batch stock-local offline S8 capture diagnostics.")
    parser.add_argument("--matrix", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--timeout-sec", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        report = batch_capture(args.matrix, args.output_dir, timeout_sec=args.timeout_sec)
        print(json.dumps({"counts": report["counts"], "matrix_final": report["matrix_final"]}, ensure_ascii=True))
        return 0
    except (MigrationDigestError, OSError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["batch_capture", "main"]
