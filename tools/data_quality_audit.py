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


ROOT = Path(__file__).resolve().parents[1]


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
    raise ValueError(f"unsupported audit target: {target!r}")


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
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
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
