"""Run the existing V1 TuShare collector from the user's own terminal."""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("auto", "full", "incremental"), default="auto")
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not (WORKSPACE / ".jshs-release.json").is_file():
        parser.error("Extract this collector into the installed JSHS V1 workspace.")
    if not args.start_date and args.mode == "full":
        parser.error("Choose --start-date for a first full download.")
    env = os.environ.copy()
    if not args.dry_run and not env.get("TUSHARE_TOKEN", "").strip():
        if not sys.stdin.isatty():
            parser.error("Run in your terminal or configure TUSHARE_TOKEN in that terminal.")
        token = getpass.getpass("TuShare token: ").strip()
        if not token:
            parser.error("A TuShare token is required to download market data.")
        env["TUSHARE_TOKEN"] = token
    panel = WORKSPACE / "market-data" / "tushare" / "stock_daily.parquet"
    if not args.start_date and args.mode == "auto" and not panel.is_file():
        parser.error("Choose --start-date for a first download.")
    command = [
        sys.executable,
        "-B",
        str(WORKSPACE / "tools" / "update_panel_online.py"),
        "--mode",
        args.mode,
        "--start-date",
        args.start_date,
        "--end-date",
        args.end_date,
        "--output",
        str(panel),
        "--verify",
    ]
    if args.dry_run:
        command.append("--dry-run")
    return subprocess.run(command, cwd=WORKSPACE, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
