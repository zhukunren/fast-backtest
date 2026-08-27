"""Batch stock-local S8 capture against an explicit real Parquet panel slice."""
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
CAPTURE_TOOL = ROOT / "tools" / "strategy_migration_local_capture.py"


def _module_for_owner(owner: str) -> str | None:
    normalized = str(owner).replace("\\", "/")
    if not normalized.endswith(".py"):
        return None
    return normalized[:-3].replace("/", ".")


def _source_for_owner(owner: str) -> Path | None:
    normalized = str(owner).replace("\\", "/")
    if normalized.startswith("strategy_library/") or normalized.startswith("web/strategy_library/"):
        path = ROOT / Path(normalized)
        return path if path.is_file() else None
    return None


def _safe_name(index: int, owner: str) -> str:
    stem = owner.replace("\\", "_").replace("/", "_").replace(".py", "")
    return f"{index:03d}_{stem}"


def _json_output(stdout: str) -> dict[str, Any] | None:
    decoder = json.JSONDecoder()
    try:
        value = json.loads(stdout.strip())
    except json.JSONDecodeError:
        value = None
    if isinstance(value, dict):
        return value
    candidates: list[dict[str, Any]] = []
    for index, char in enumerate(stdout):
        if char != "{":
            continue
        try:
            value, _end = decoder.raw_decode(stdout[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            candidates.append(value)
    for value in reversed(candidates):
        if "status" in value or "captured_matrix" in value:
            return value
    if candidates:
        return candidates[-1]
    for line in reversed(stdout.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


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


def _run_capture(
    *,
    module: str,
    output_dir: Path,
    panel_path: Path,
    stock_basic: Path,
    trade_calendar: Path,
    auxiliary_data_dir: Path | None,
    allow_index: bool,
    board_member_path: Path | None,
    source_path: Path | None,
    owner_name: str,
    config_path: Path | None,
    stock_codes: str,
    start: str,
    end: str,
    timeout_sec: int,
) -> tuple[int, str, dict[str, Any] | None]:
    completed = subprocess.run(
        [
            sys.executable,
            str(CAPTURE_TOOL),
            "--output-dir",
            str(output_dir),
            "--module",
            module,
            "--panel-path",
            str(panel_path),
            "--stock-basic",
            str(stock_basic),
            "--trade-calendar",
            str(trade_calendar),
            *(["--source-path", str(source_path), "--owner", owner_name] if source_path is not None else []),
            *( ["--config-path", str(config_path)] if config_path is not None else []),
            *(
                ["--auxiliary-data-dir", str(auxiliary_data_dir), "--allow-index"]
                if allow_index and auxiliary_data_dir is not None
                else []
            ),
            *( ["--board-member-path", str(board_member_path)] if board_member_path is not None else []),
            "--stock-codes",
            stock_codes,
            "--start",
            start,
            "--end",
            end,
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=max(1, int(timeout_sec)),
        check=False,
    )
    return completed.returncode, completed.stdout[-5000:], _json_output(completed.stdout)


def batch_local_capture(
    matrix_path: Path,
    output_dir: Path,
    *,
    panel_path: Path,
    stock_basic: Path,
    trade_calendar: Path,
    auxiliary_data_dir: Path | None = None,
    allow_index: bool = False,
    board_member_path: Path | None = None,
    stock_codes: str,
    start: str,
    end: str,
    timeout_sec: int = 120,
) -> dict[str, Any]:
    matrix = _normalize_matrix(_read_json(matrix_path), strict=False)
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    current_matrix = output_dir / "matrix_inventory.json"
    _write_json(current_matrix, matrix)
    results: list[dict[str, Any]] = []
    for index, item in enumerate(matrix["owners"]):
        owner = item["owner"]
        module = _module_for_owner(owner)
        source_path = _source_for_owner(owner)
        if module is None or source_path is None:
            reason = "owner_scope_not_supported"
            blocked = output_dir / f"matrix_blocked_{index:03d}.json"
            _mark_blocked(current_matrix, owner, reason, blocked)
            current_matrix = blocked
            results.append({"owner": owner, "status": "unsupported_on_local_panel", "reason": reason})
            continue
        capture_dir = output_dir / "captures" / _safe_name(index, owner)
        try:
            returncode, stdout, payload = _run_capture(
                module=module,
                output_dir=capture_dir,
                panel_path=panel_path,
                stock_basic=stock_basic,
                trade_calendar=trade_calendar,
                auxiliary_data_dir=auxiliary_data_dir,
                allow_index=allow_index,
                board_member_path=board_member_path,
                source_path=source_path if owner.startswith("web/") else None,
                owner_name=owner,
                config_path=(source_path.parent / "config.ini") if owner.startswith("web/") else None,
                stock_codes=stock_codes,
                start=start,
                end=end,
                timeout_sec=timeout_sec,
            )
        except subprocess.TimeoutExpired:
            returncode, stdout, payload = 124, "", None
        if returncode != 0 or not isinstance(payload, dict) or payload.get("status") != "captured":
            reason = payload.get("error") if isinstance(payload, dict) else "local_capture_failed"
            status = "unsupported_on_local_panel" if "unsupported_on_local_panel" in stdout else "failed"
            blocked = output_dir / f"matrix_blocked_{index:03d}.json"
            _mark_blocked(current_matrix, owner, str(reason), blocked)
            current_matrix = blocked
            results.append({"owner": owner, "status": status, "reason": reason, "stdout_tail": stdout})
            continue
        try:
            captured = output_dir / f"matrix_captured_{index:03d}.json"
            record_evidence(
                current_matrix,
                owner_name=owner,
                stage_manifest_path=capture_dir / "stage_evidence" / "manifest.json",
                financial_manifest_path=capture_dir / "financial_evidence" / "manifest.json",
                output_path=captured,
            )
            current_matrix = captured
        except (MigrationDigestError, OSError, KeyError, TypeError) as exc:
            results.append({"owner": owner, "status": "failed", "reason": f"record_failed: {exc}"})
            continue
        results.append({
            "owner": owner,
            "status": "captured",
            "stage_overall_digest": payload.get("stage_overall_digest"),
            "financial_digest": payload.get("financial_digest"),
        })
    final_matrix = output_dir / "matrix_final.json"
    final_matrix.write_bytes(current_matrix.read_bytes())
    counts: dict[str, int] = {}
    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    report = {
        "schema_version": 1,
        "kind": "strategy_migration_local_capture_batch",
        "owner_count": len(results),
        "counts": counts,
        "results": results,
        "matrix_final": str(final_matrix),
    }
    _write_json(output_dir / "report.json", report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Batch local Parquet S8 capture for stock-local owners.")
    parser.add_argument("--matrix", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--panel-path", type=Path, required=True)
    parser.add_argument("--stock-basic", type=Path, required=True)
    parser.add_argument("--trade-calendar", type=Path, required=True)
    parser.add_argument("--auxiliary-data-dir", type=Path)
    parser.add_argument("--allow-index", action="store_true")
    parser.add_argument("--board-member-path", type=Path)
    parser.add_argument("--stock-codes", required=True)
    parser.add_argument("--start", default="20250102")
    parser.add_argument("--end", default="20250331")
    parser.add_argument("--timeout-sec", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        report = batch_local_capture(
            args.matrix,
            args.output_dir,
            panel_path=args.panel_path,
            stock_basic=args.stock_basic,
            trade_calendar=args.trade_calendar,
            auxiliary_data_dir=args.auxiliary_data_dir,
            allow_index=args.allow_index,
            board_member_path=args.board_member_path,
            stock_codes=args.stock_codes,
            start=args.start,
            end=args.end,
            timeout_sec=args.timeout_sec,
        )
        print(json.dumps({"counts": report["counts"], "matrix_final": report["matrix_final"]}, ensure_ascii=True))
        return 0
    except (MigrationDigestError, OSError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["batch_local_capture", "main"]
