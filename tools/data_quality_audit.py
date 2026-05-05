"""Run explicit data-quality audit checks with validation enabled."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.data_quality import check_price_frame_quality


def build_audit_env(*, sample_size: int) -> dict[str, str]:
    env = os.environ.copy()
    env["PYDANTIC_VALIDATE"] = "1"
    env["PYDANTIC_VALIDATE_SAMPLE"] = str(int(sample_size))
    env.setdefault("RUN_QUIET", "1")
    return env


def build_audit_command(*, target: str) -> list[str]:
    normalized = str(target or "").strip().lower()
    if normalized == "offline-smoke":
        return [sys.executable, "tests/test_offline_smoke.py"]
    if normalized == "pytest-offline-smoke":
        return [sys.executable, "tests/test_offline_smoke.py"]
    if normalized == "local-source":
        return [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_local_source.py",
            "tests/test_trade_calendar_local.py",
            "tests/test_thsindex_local_source.py",
            "-q",
        ]
    if normalized == "trade-calendar":
        return [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_trade_calendar_local.py",
            "tests/test_trade_calendar_offsets.py",
            "-q",
        ]
    if normalized == "stock-basic":
        return [sys.executable, "-m", "pytest", "tests/test_stock_basic_local.py", "-q"]
    if normalized == "mysql-boundary-dry-run":
        return [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_mysql_support.py",
            "tests/test_read_daily_aliases.py",
            "tests/test_read_ohlcv_fallback.py",
            "-q",
        ]
    if normalized == "price-cache-normalization":
        return [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_price_frame_cache.py",
            "tests/test_runtime_cache_diagnostics.py",
            "-q",
        ]
    if normalized == "price-frame-quality":
        return []
    raise ValueError(f"unsupported audit target: {target!r}")


def _iter_price_csv_files(input_path: Path) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    candidates: list[Path] = []
    roots = [input_path]
    prices_dir = input_path / "prices"
    if prices_dir.is_dir():
        roots = [prices_dir]
    for root in roots:
        if not root.is_dir():
            continue
        candidates.extend(path for path in root.glob("*.csv") if path.is_file())
    return sorted(set(candidates), key=lambda path: str(path).casefold())


def run_price_frame_quality_audit(
    *,
    input_path: Path,
    max_files: int = 0,
    max_abs_daily_return: float = 0.5,
) -> dict[str, Any]:
    files = _iter_price_csv_files(input_path)
    if max_files > 0:
        files = files[:max_files]
    reports: list[dict[str, Any]] = []
    for path in files:
        try:
            df = pd.read_csv(path)
            report = check_price_frame_quality(
                df,
                source=str(path),
                max_abs_daily_return=max_abs_daily_return,
            )
            payload = report.to_dict()
        except Exception as exc:
            payload = {
                "artifact_type": "data_quality_report",
                "source": str(path),
                "ok": False,
                "issues": [
                    {
                        "severity": "error",
                        "code": "read_failed",
                        "message": str(exc),
                        "count": 1,
                        "sample": [],
                    }
                ],
            }
        reports.append(payload)
    failed = [report for report in reports if not bool(report.get("ok"))]
    return {
        "ok": not failed and bool(files),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "target": "price-frame-quality",
        "input_path": str(input_path),
        "file_count": len(files),
        "failed_count": len(failed),
        "reports": reports,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True), encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="运行显式数据质量审计，并临时打开 Pydantic 记录级校验。",
    )
    parser.add_argument(
        "--target",
        choices=(
            "offline-smoke",
            "pytest-offline-smoke",
            "local-source",
            "trade-calendar",
            "stock-basic",
            "mysql-boundary-dry-run",
            "price-cache-normalization",
            "price-frame-quality",
        ),
        default="offline-smoke",
        help="审计目标。",
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=int(os.environ.get("PYDANTIC_VALIDATE_SAMPLE", "200") or "200"),
        help="Pydantic 抽样行数；<=0 表示全量。",
    )
    parser.add_argument(
        "--json-out",
        default="",
        help="可选：写出审计摘要 JSON。",
    )
    parser.add_argument(
        "--input",
        default="",
        help="price-frame-quality 目标的 CSV 文件或目录；默认使用 LOCAL_DATA_DIR/SAMPLE_DATA_DIR。",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=0,
        help="price-frame-quality 最多检查文件数；0 表示不限。",
    )
    parser.add_argument(
        "--max-abs-daily-return",
        type=float,
        default=0.5,
        help="price-frame-quality 的单日收盘收益绝对值告警阈值。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if str(args.target).strip().lower() == "price-frame-quality":
        input_raw = args.input or os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR") or ""
        if not input_raw:
            payload = {
                "ok": False,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "target": args.target,
                "reason": "missing_input",
            }
        else:
            payload = run_price_frame_quality_audit(
                input_path=Path(input_raw),
                max_files=int(args.max_files or 0),
                max_abs_daily_return=float(args.max_abs_daily_return),
            )
        if args.json_out:
            _write_json(Path(args.json_out), payload)
        if payload["ok"]:
            print(
                f"[OK] data_quality_audit target={args.target} files={payload.get('file_count', 0)} "
                f"failed={payload.get('failed_count', 0)}"
            )
            return 0
        print(
            f"[FAIL] data_quality_audit target={args.target} files={payload.get('file_count', 0)} "
            f"failed={payload.get('failed_count', 0)}"
        )
        return 1

    command = build_audit_command(target=args.target)
    env = build_audit_env(sample_size=args.sample_size)
    completed = subprocess.run(command, cwd=str(ROOT), env=env, check=False)
    payload = {
        "ok": completed.returncode == 0,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "target": args.target,
        "command": command,
        "returncode": int(completed.returncode),
        "env": {
            "PYDANTIC_VALIDATE": env["PYDANTIC_VALIDATE"],
            "PYDANTIC_VALIDATE_SAMPLE": env["PYDANTIC_VALIDATE_SAMPLE"],
            "RUN_QUIET": env.get("RUN_QUIET", ""),
        },
    }
    if args.json_out:
        _write_json(Path(args.json_out), payload)
    if completed.returncode == 0:
        print(f"[OK] data_quality_audit target={args.target} sample={args.sample_size}")
    else:
        print(f"[FAIL] data_quality_audit target={args.target} rc={completed.returncode}")
    return int(completed.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
