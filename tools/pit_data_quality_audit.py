"""CLI owner for versioned bitemporal PIT dataset audits."""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from core.pit_data_quality import check_pit_dataset_frame


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--key-columns", default="stock_code", help="PIT key 列，逗号分隔。")
    parser.add_argument("--effective-from-col", default="effective_from", help="有效起始日列。")
    parser.add_argument("--effective-to-col", default="effective_to", help="有效结束日列。")
    parser.add_argument(
        "--allow-open-ended",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="是否允许 effective_to 为空。",
    )
    parser.add_argument(
        "--reference-trade-date-col",
        default="",
        help="可选：用于校验 available_at <= trade_date 的列名。",
    )


def run_pit_dataset_audit(
    *,
    input_path: Path,
    key_columns: tuple[str, ...],
    effective_from_col: str,
    effective_to_col: str,
    available_at_col: str,
    trade_date_col: str | None,
    allow_open_ended: bool,
) -> dict[str, Any]:
    try:
        suffix = input_path.suffix.casefold()
        if suffix == ".parquet":
            frame = pd.read_parquet(input_path)
        elif suffix in {".csv", ".txt"}:
            frame = pd.read_csv(input_path)
        elif suffix in {".xlsx", ".xls"}:
            frame = pd.read_excel(input_path)
        else:
            raise ValueError(f"unsupported tabular input type: {input_path}")
        report = check_pit_dataset_frame(
            frame,
            source=str(input_path),
            key_columns=key_columns,
            effective_from_col=effective_from_col,
            effective_to_col=effective_to_col,
            available_at_col=available_at_col,
            trade_date_col=trade_date_col,
            allow_open_ended=allow_open_ended,
        )
        report_payload = report.to_dict()
    except Exception as exc:
        report_payload = {
            "artifact_type": "data_quality_report",
            "dataset_type": "pit_dataset",
            "source": str(input_path),
            "ok": False,
            "issues": [
                {
                    "severity": "error",
                    "code": "pit_dataset_read_failed",
                    "message": str(exc),
                    "count": 1,
                    "sample": [],
                }
            ],
        }
    return {
        "ok": bool(report_payload.get("ok")),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "target": "pit-dataset",
        "input_path": str(input_path),
        "report": report_payload,
    }


def run_target(
    args: argparse.Namespace,
    *,
    resolve_input_path: Callable[[str], Path],
    write_json: Callable[[Path, dict[str, Any]], None],
) -> int:
    input_path = resolve_input_path(args.input)
    if not input_path:
        payload = {
            "ok": False,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "target": args.target,
            "reason": "missing_input",
        }
    else:
        payload = run_pit_dataset_audit(
            input_path=input_path,
            key_columns=tuple(
                item.strip()
                for item in str(args.key_columns or "stock_code").split(",")
                if item.strip()
            ),
            effective_from_col=str(args.effective_from_col or "effective_from"),
            effective_to_col=str(args.effective_to_col or "effective_to"),
            available_at_col=str(args.available_at_col or "available_at"),
            trade_date_col=str(args.reference_trade_date_col).strip() or None,
            allow_open_ended=bool(args.allow_open_ended),
        )
    if args.json_out:
        write_json(Path(args.json_out), payload)
    status = "[OK]" if payload["ok"] else "[FAIL]"
    print(f"{status} data_quality_audit target={args.target} input={payload.get('input_path', '')}")
    return 0 if payload["ok"] else 1


__all__ = ["add_arguments", "run_pit_dataset_audit", "run_target"]
